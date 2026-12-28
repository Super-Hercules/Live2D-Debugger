"""Qt application. The GUI never owns a native model or GL context."""
from collections import deque
import sys
from time import monotonic

from PyQt6.QtCore import Qt, QTimer, QUrl
from PyQt6.QtGui import QDesktopServices, QFont, QKeySequence, QPixmap, QShortcut
from PyQt6.QtWidgets import (
    QAbstractSlider, QApplication, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QMainWindow,
    QSizePolicy, QSpinBox, QSplitter, QVBoxLayout, QWidget,
)

from .assets import FPS, Problem, inspect_model
from .engine import DT, MANUAL, available_poses, pose_values
from .records import (BACKGROUNDS, OUTPUT, compare, compose, new_record, save_pair, save_shot,
                      save_trace, write_json)
from .widgets import (STYLE, Canvas, Emblem, Inspector, Number, Slider, button, column,
                      label, line)
from .worker import Worker


class Window(QMainWindow):
    def __init__(self, worker_factory=Worker):
        super().__init__()
        self.setWindowTitle("Live2D 动态调试器")
        self.setStyleSheet(STYLE)
        self.resize(1280, 840)
        self.setAcceptDrops(True)
        self.factory = worker_factory
        self.worker = self.info = self.shot = self.base = None
        self.queue = deque()
        self.playing = False
        self.action = ""
        self.meta = {}
        self.specs = {}
        self.locked = False
        self.rendered = 0
        self.measured = self.due = monotonic()

        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(16, 12, 16, 8)
        layout.setSpacing(12)
        self.file = label("未打开模型", "muted")
        self.file.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.badge = label("等待载入", "tag")
        self.save = button("截图记录", lambda: self.record("shot"), "保存 PNG 和本帧 JSON  ·  Ctrl+S", "primary")
        layout.addLayout(line(Emblem(34), label("Live2D  动态调试器", "heading"),
                              label("  /  ", "muted"), (self.file, 1), self.badge,
                              button("打开模型", self.choose, "打开 .model3.json  ·  Ctrl+O"),
                              button("记录目录", self.open_records, "打开本机保存的截图与轨迹"), self.save))

        self.split = QSplitter()
        self.split.setChildrenCollapsible(False)
        self.split.setHandleWidth(10)
        layout.addWidget(self.split, 1)
        left = QWidget()
        area = QVBoxLayout(left)
        area.setContentsMargins(0, 0, 0, 0)
        area.setSpacing(10)
        area.addWidget(self.preview(), 1)
        area.addWidget(self.timeline())
        self.inspector = Inspector()
        self.inspector.edited.connect(self.edit)
        self.inspector.reset.connect(lambda key: self.command("reset", key or None))
        self.split.addWidget(left)
        self.split.addWidget(self.inspector)
        self.split.setSizes([860, 365])
        self.split.setStretchFactor(0, 1)
        self.split.setStretchFactor(1, 0)
        self.message = label("", "muted")
        self.message.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.runtime = label("本地模式  ·  60 Hz", "muted")
        layout.addLayout(line((self.message, 1), self.runtime))
        for keys, item in [("Ctrl+S", self.save), ("Space", self.play),
                           ("Ctrl+Right", self.next), ("Ctrl+Left", self.back)]:
            QShortcut(QKeySequence(keys), self, activated=item.click)
        QShortcut(QKeySequence("Ctrl+O"), self, activated=self.choose)
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.pump)
        self.timer.start(5)
        self.enable(False)
        self.canvas.message("打开 Live2D 模型", "将 .model3.json 拖到窗口，或点击右上角「打开模型」。\n模型保持只读；选择快速姿态即可开始检查。")

    def preview(self):
        pane = QFrame()
        layout = column(pane, 10, 8)
        self.canvas = Canvas()
        self.canvas.retry.connect(self.retry)
        self.fps = label("— FPS", "muted")
        self.zoom = label("100 %", "muted")
        self.bg = QComboBox()
        for key, text in BACKGROUNDS.items():
            self.bg.addItem(text, key)
        self.bg.currentIndexChanged.connect(self.redraw)
        self.minus = button("−", lambda: self.scale(1/1.2), "缩小")
        self.plus = button("＋", lambda: self.scale(1.2), "放大")
        self.fit = button("适应", lambda: self.scale(0), "适应画布并居中  ·  双击")
        layout.addLayout(line(label("  预览", "heading"), self.fps, None, self.bg,
                              self.minus, self.zoom, self.plus, self.fit))
        layout.addWidget(self.canvas, 1)
        self.view_text = label("拖入 .model3.json 打开模型", "muted")
        self.view_text.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.baseline = button("设为基准", lambda: self.record("base"), "记住当前视图和参数")
        self.diff = button("对比基准", lambda: self.record("diff"), "检查原始 RGBA 和参数差异")
        layout.addLayout(line((self.view_text, 1), self.baseline, self.diff))
        return pane

    def timeline(self):
        pane = QFrame()
        layout = column(pane, 12, 8)
        self.mode = QComboBox()
        self.mode.setMinimumWidth(124)
        self.mode.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.mode.activated.connect(lambda index: self.command("select", index - 1))
        self.physics = QCheckBox("手动物理")
        self.physics.clicked.connect(lambda yes: self.command("physics", yes))
        self.physics.setToolTip("手动时逐帧调用 UpdatePhysics。自动模式由运行库管理。")
        self.pair = button("Demo  7 s / 9 s", lambda: self.command("pair"),
                           "从零复播两次，保存第 420 和 540 帧并排对照")
        self.export = button("导出轨迹", self.export_dialog, "导出当前帧或连续帧区间的 JSON 和 CSV")
        layout.addLayout(line((self.mode, 1), self.physics, self.pair, self.export))
        self.pose = QComboBox()
        self.pose.addItem("快速姿态…", None)
        self.pose.setToolTip("按模型真实范围设置当前帧：其余参数恢复默认。不改模型文件。")
        self.pose.activated.connect(self.apply_pose)
        layout.addLayout(line(label("姿态检查", "muted"), (self.pose, 1),
                              label("手动模式 · 用于快速复现", "muted")))

        self.progress = Slider()
        self.progress.sliderPressed.connect(self.pause)
        self.progress.sliderReleased.connect(lambda: self.command("seek", self.progress.value()))
        self.progress.sliderMoved.connect(self.show_target)
        self.progress.actionTriggered.connect(self.slider_action)
        self.clock = label("0.000 s", "value")
        self.frame = label("第 0 帧", "muted")
        layout.addLayout(line(self.clock, (self.progress, 1), self.frame))

        self.play = button("播放", self.toggle, "播放 / 暂停  ·  空格", "primary")
        self.next = button("下一帧", lambda: self.command("step"), "Ctrl+→")
        self.back = button("上一帧", self.previous, "从零复播至上一帧  ·  Ctrl+←")
        self.time = Number()
        self.time.setDecimals(3)
        self.time.setSuffix(" s")
        self.time.setSingleStep(DT)
        self.time.setKeyboardTracking(False)
        self.time.setMinimumWidth(102)
        self.jump = button("跳转", lambda: self.command("seek", round(self.time.value() * FPS)),
                           "就近取整到 1/60 秒，重新加载并从零复播")
        self.transport = label("未载入", "muted")
        layout.addLayout(line(self.back, self.play, self.next, self.transport, None,
                              self.time, self.jump))
        return pane

    def status(self, text, error=False):
        self.message.setText(text)
        self.message.setToolTip(text)
        self.message.setObjectName("error" if error else "muted")
        self.message.style().polish(self.message)

    def open_records(self):
        try:
            OUTPUT.mkdir(parents=True, exist_ok=True)
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(OUTPUT))):
                self.status("无法打开记录目录，请从文件管理器访问 outputs。", True)
        except OSError:
            self.status("无法创建记录目录，请检查项目目录权限。", True)

    def apply_pose(self, index):
        name = self.pose.itemData(index)
        self.pose.setCurrentIndex(0)
        if name is None or not self.shot or self.shot.state["mode"] != MANUAL:
            return
        self.pause()
        self.queue.append(("edit", pose_values(self.specs, name)))
        self.status("快速姿态已排队：" + name + "。其余参数恢复默认。")

    def choose(self):
        self.pause()
        initial = str(self.info.path.parent) if self.info else ""
        filename, _ = QFileDialog.getOpenFileName(self, "打开本地模型", initial, "Cubism (*.model3.json)")
        if filename:
            self.load(filename)

    def dragEnterEvent(self, event):
        urls = event.mimeData().urls()
        if len(urls) == 1 and urls[0].isLocalFile():
            event.acceptProposedAction()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if len(urls) == 1 and urls[0].isLocalFile():
            event.acceptProposedAction()
            self.load(urls[0].toLocalFile())

    def load(self, path):
        self.pause()
        try:
            info = inspect_model(path)
        except Problem as exc:
            self.status(str(exc), True)
            if self.info is None:
                self.canvas.message("模型校验失败", str(exc) + "。请打开其他模型。")
                self.badge.setText("文件错误")
            return
        self.stop()
        self.info = info
        self.file.setText(info.path.name)
        self.inspector.build(info)
        self.mode.clear()
        self.mode.addItem("手动调参")
        for clip in info.motions:
            self.mode.addItem(f"{clip.group}  ·  #{clip.index + 1}  ·  {clip.duration:.3f} s")
        self.physics.setChecked(False)
        self.canvas.view = self.canvas.view.fit()
        self.zoom.setText("100 %")
        self.canvas.message("正在载入", "文件检查通过，正在初始化原生渲染…")
        self.badge.setText("文件已校验")
        self.status("正在读取模型参数…")
        try:
            self.worker = self.factory(info)
            self.send("load")
        except Exception:
            self.failed("渲染进程启动失败，请检查本地 Python 环境")

    def retry(self):
        if self.info:
            self.load(self.info.path)

    def stop(self):
        self.pause()
        self.queue.clear()
        if self.worker:
            self.worker.close()
            self.worker = None
        self.shot = self.base = None
        self.meta = {}
        self.specs = {}
        self.pose.clear()
        self.pose.addItem("快速姿态…", None)
        self.action = ""
        self.enable(False)
        self.transport.setText("未载入")
        self.runtime.setText("本地模式  ·  60 Hz")
        self.view_text.setText("拖入 .model3.json 打开模型")
        self.fps.setText("— FPS")
        self.frame.setText("第 0 帧")
        self.clock.setText("0.000 s")
        self.time.setValue(0)
        self.progress.setValue(0)
        self.mode.setCurrentIndex(0)
        self.physics.setChecked(False)

    def failed(self, message):
        self.stop()
        self.badge.setText("未渲染")
        if self.info:
            self.inspector.build(self.info)
        self.canvas.message("原生渲染不可用", message, True)
        self.status("模型文件校验通过，尚未获得原生画面。", True)

    def closeEvent(self, event):
        self.timer.stop()
        self.stop()
        super().closeEvent(event)

    def enable(self, yes):
        for w in (self.save, self.mode, self.play, self.time, self.jump, self.progress,
                  self.baseline, self.export, self.minus, self.plus, self.fit, self.bg):
            w.setEnabled(yes)
        self.diff.setEnabled(yes and self.base is not None)
        self.pair.setEnabled(yes and self.info.demo is not None)
        self.back.setEnabled(yes and self.shot.state["frame"] > 0)
        self.next.setEnabled(yes and self.shot.state["frame"] < self.limit())
        manual = yes and self.shot.state["mode"] == MANUAL
        self.physics.setEnabled(manual and self.meta["manual_physics"])
        self.pose.setEnabled(manual)
        if self.meta:
            self.inspector.editable(manual)

    def limit(self):
        mode = self.shot.state["mode"]
        return self.info.motions[mode].end if mode != MANUAL else 2**31 - 1

    def pause(self):
        self.playing = False
        self.play.setText("播放")
        if self.shot:
            self.transport.setText("已暂停")

    def toggle(self):
        if self.playing:
            self.pause()
        else:
            if self.shot.state["frame"] >= self.limit():
                self.queue.append(("seek", 0))
            self.playing = True
            self.play.setText("暂停")
            self.transport.setText("播放中")
            self.due = monotonic()

    def previous(self):
        self.command("seek", max(0, self.shot.state["frame"] - 1))

    def show_target(self, frame):
        self.clock.setText(f"{frame / FPS:.3f} s")
        self.frame.setText(f"第 {frame} 帧")

    def slider_action(self, action):
        if not self.progress.isSliderDown() and action != QAbstractSlider.SliderAction.SliderMove.value:
            self.command("seek", self.progress.sliderPosition())

    def scale(self, factor):
        view = self.canvas.view
        self.canvas.view = view.scale(factor) if factor else view.fit()

    def edit(self, key, value):
        # Coalesce fast slider movements, preserving the last value of each ID.
        if self.queue and self.queue[-1][0] == "edit":
            self.queue[-1][1][key] = value
        else:
            self.queue.append(("edit", {key: value}))

    def command(self, action, value=None):
        self.pause()
        self.queue.append((action, value))
        if action in ("seek", "select", "reset", "physics", "range", "pair"):
            self.locked = True
            self.enable(False)
            self.transport.setText("处理中…")
            self.status("正在重新加载模型并按 1/60 秒复播…")

    def send(self, action, value=None):
        self.action = action
        self.worker.send(action, self.canvas.current_view(), value)

    def pump(self):
        if not self.worker:
            return
        try:
            if self.worker.pending:
                packet = self.worker.poll()
                if packet is None:
                    return
                self.accept_frame(packet)
            now = monotonic()
            if self.queue:
                command, payload = self.queue.popleft()
                if command == "record":
                    self.record(payload, ready=True)
                else:
                    self.send(command, payload)
            elif self.playing and now >= self.due:
                self.due = max(self.due + DT, now)
                self.send("step")
            elif self.canvas.current_view() != self.shot.view:
                self.send("view")
            if now - self.measured >= 1:
                self.fps.setText(f"{self.rendered / (now - self.measured):.1f} FPS")
                self.measured, self.rendered = now, 0
        except Problem as exc:
            self.failed(str(exc))
        except Exception:
            self.failed("渲染帧处理失败，请核对运行库和图形环境")

    def accept_frame(self, packet):
        if "meta" in packet:
            self.meta = packet["meta"]
            self.specs = packet["specs"]
            self.inspector.build(self.info, self.specs)
            self.pose.clear()
            self.pose.addItem("快速姿态…", None)
            for name in available_poses(self.specs):
                self.pose.addItem(name, name)
            self.runtime.setText(f"live2d-py {self.meta['version']}  ·  {self.meta['gl']}  ·  60 Hz")
            self.status("已读取运行时参数。滚轮缩放，拖动画布平移，双击适应。")
        if self.action in ("seek", "reset", "select", "physics"):
            self.status("已按固定步长重建姿态。自动动作中的物理由运行库管理。")
        self.shot = packet["shot"]
        self.rendered += 1
        state = self.shot.state
        manual = state["mode"] == MANUAL
        self.mode.setCurrentIndex(state["mode"] + 1)
        if manual:
            self.physics.setChecked(state["physics"] == "on")
        self.badge.setText("原生画面" if self.shot.visible else "全透明帧")
        current, limit = state["frame"], self.limit()
        if current >= limit:
            self.pause()
        self.transport.setText("播放中" if self.playing else "已暂停")
        if not self.progress.isSliderDown():
            self.progress.setRange(0, limit if not manual else min(limit, max(600, current + 60)))
            self.progress.setValue(current)
            self.show_target(current)
        self.time.setMaximum(limit / FPS)
        if not self.time.hasFocus():
            self.time.setValue(current / FPS)
        pending = {key for name, edits in self.queue if name == "edit" for key in edits}
        for key, value in state["outputs"].items():
            if key not in pending:
                self.inspector.rows[key].update_value(value)
        self.redraw()
        if not self.queue:
            self.locked = False
        if not self.locked:
            self.enable(True)
        if "warning" in packet:
            self.status(packet["warning"], True)
        elif "folder" in packet:
            self.status("已导出 JSON 和 CSV  ·  outputs/" + packet["folder"])
        elif "first" in packet:
            self.record("pair", packet["first"])

    def redraw(self):
        if self.shot:
            self.canvas.display(compose(self.shot, self.bg.currentData()))
            view = self.shot.view
            self.zoom.setText(f"{view.zoom:.0%}")
            self.view_text.setText(f"{view.width} × {view.height} px  ·  "
                                   + ("手动" if self.shot.state["mode"] == MANUAL else "动作 · SDK 物理"))

    def record(self, kind, first=None, ready=False):
        self.pause()
        if not self.shot:
            return
        # Flush an in-flight edit or final playback tick before freezing the evidence.
        if not ready and kind != "pair" and (self.queue or self.worker.pending):
            self.queue.append(("record", kind))
            return
        bg = self.bg.currentData()
        try:
            if kind == "base":
                self.base = self.shot
                self.diff.setEnabled(True)
                self.status("已记住基准帧，调整参数后点击「对比基准」。请保持相同视图。")
                return
            if kind == "diff":
                first = self.base
                diff = compare(first, self.shot)
            folder = new_record(kind)
            if kind == "shot":
                save_shot(folder, "frame", self.shot, self.meta, bg)
            elif kind == "trace":
                save_trace(folder, [self.shot.state], self.meta)
            elif kind == "pair":
                diff = save_pair(folder, (first, self.shot), self.meta, bg)
            elif kind == "diff":
                save_shot(folder, "before", first, self.meta, bg)
                save_shot(folder, "after", self.shot, self.meta, bg)
                write_json(folder / "difference.json", diff)
            self.status("已保存  ·  outputs/" + folder.name)
            if kind in ("pair", "diff"):
                self.compare_dialog(first, self.shot, diff, bg)
        except Problem as exc:
            self.status(str(exc), True)
        except Exception:
            self.status("记录写入失败，请检查依赖、磁盘空间及 outputs 目录权限", True)

    def compare_dialog(self, first, last, diff, bg):
        dialog = QDialog(self)
        dialog.setWindowTitle("画面对照")
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(16, 16, 16, 16)
        pics = []
        for shot in (first, last):
            item = label("")
            pix = QPixmap.fromImage(compose(shot, bg))
            item.setPixmap(pix.scaled(min(520, self.width() // 2 - 36), min(600, self.height() - 140),
                                      Qt.AspectRatioMode.KeepAspectRatio,
                                      Qt.TransformationMode.SmoothTransformation))
            pics.append(item)
        layout.addLayout(line(*pics))
        layout.addWidget(label(f"{first.state['seconds']:.3f} s  →  {last.state['seconds']:.3f} s    ·    "
                               f"{diff['changed_pixels']:,} 个像素不同    ·    "
                               f"{len(diff['output_delta'])} 项输出变化", "value"))
        layout.addWidget(label("对照采用原始 RGBA。像素变化不能证明网格形变，完整分辨率已保存。", "muted"))
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.open()

    def export_dialog(self):
        self.pause()
        dialog = QDialog(self)
        dialog.setWindowTitle("导出参数轨迹")
        layout = QVBoxLayout(dialog)
        layout.addWidget(label("帧范围  ·  含首尾，按 60 Hz 从零复播", "heading"))
        start, end = QSpinBox(), QSpinBox()
        for box in (start, end):
            box.setRange(0, self.limit())
        end.setValue(self.shot.state["frame"] if self.shot.state["mode"] == MANUAL else self.limit())
        start.valueChanged.connect(end.setMinimum)
        layout.addLayout(line(label("起始"), start, label("结束"), end))
        layout.addWidget(label("当前帧直接记录，无需复播。两种方式均保存 JSON 与 CSV。", "muted"))

        def export(current):
            dialog.accept()
            if current:
                self.record("trace")
            else:
                self.command("range", (start.value(), end.value()))

        layout.addLayout(line(None, button("仅当前帧", lambda: export(True)),
                              button("导出范围", lambda: export(False), style="primary")))
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.open()


def launch(filename):
    app = QApplication([sys.argv[0]])
    app.setFont(QFont("Noto Sans CJK SC", 10))
    window = Window()
    window.show()
    if filename is not None:
        window.load(filename)
    return app.exec()
