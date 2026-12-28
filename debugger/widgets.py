"""Presentation only. No SDK imports or synthetic model images."""
from dataclasses import replace

from PyQt6.QtCore import Qt, QPointF, QSignalBlocker, pyqtSignal
from PyQt6.QtGui import QColor, QPainter, QPen, QPolygonF
from PyQt6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QScrollArea, QSizePolicy, QSlider, QVBoxLayout, QWidget,
)

from .engine import View

STYLE = """
QWidget { background: #14181f; color: #e1e7ef; font-size: 13px; }
QFrame#panel, QWidget#panel { background: #1b2029; border-radius: 10px; }
QLabel, QCheckBox, QSlider, QWidget#plain { background: transparent; }
QLabel#heading { font-size: 16px; font-weight: 650; }
QLabel#headline { font-size: 19px; font-weight: 650; }
QLabel#muted { color: #a2afc1; font-size: 12px; }
QLabel#value { color: #73dfcc; font-weight: 600; }
QLabel#tag { color: #7ee7d3; background: #193933; border-radius: 5px; padding: 4px 9px; }
QLabel#warn { color: #f2c085; background: #392f26; border-radius: 6px; padding: 7px; }
QLabel#error { color: #ffbe97; }
QLineEdit, QComboBox, QAbstractSpinBox, QPushButton {
  background: #272e3a; padding: 5px 9px; border: 1px solid #343e4e; border-radius: 6px;
  min-height: 19px; selection-background-color: #2f726b;
}
QAbstractSpinBox { padding: 3px 4px; min-height: 20px; }
QComboBox { padding-right: 20px; }
QComboBox::drop-down { border: none; width: 19px; }
QComboBox QAbstractItemView { padding: 4px; background: #222935; selection-background-color: #295551; }
QPushButton:hover, QComboBox:hover, QLineEdit:focus, QAbstractSpinBox:focus {
  border-color: #6ac7ba; background: #303a47;
}
QPushButton:pressed { background: #374655; }
QPushButton#primary { color: #0e2727; background: #6be1c7; border-color: #6be1c7; font-weight: 650; }
QPushButton#primary:hover { background: #8aedd7; }
QPushButton#subtle { background: transparent; color: #aabbcf; border: none; }
QPushButton#subtle:hover { color: #83e9d1; background: #263a41; }
QPushButton:disabled, QPushButton#primary:disabled, QAbstractSpinBox:disabled, QComboBox:disabled {
  background: #202530; color: #79879a; border-color: #2c3441;
}
QCheckBox:disabled { color: #8591a3; }
QSlider::groove:horizontal { height: 4px; border-radius: 2px; background: #3c4757; }
QSlider::sub-page:horizontal { background: #55bcac; border-radius: 2px; }
QSlider::handle:horizontal { background: #8de9d9; margin: -5px 0; width: 14px; border-radius: 7px; }
QSlider::handle:horizontal:disabled, QSlider::sub-page:horizontal:disabled { background: #59697c; }
QSlider:horizontal { min-height: 20px; }
QSplitter::handle { background: #14181f; }
QSplitter::handle:hover { background: #426e70; }
QScrollArea { background: transparent; border: 0; }
QScrollBar:vertical { background: #191f28; width: 7px; margin: 0; }
QScrollBar::handle:vertical { background: #435062; border-radius: 3px; min-height: 30px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QFrame#row { background: #1b2029; border-bottom: 1px solid #2a3340; }
QToolTip { color: #e2e8f1; background: #273446; border: 1px solid #4c5d72; padding: 4px; }
"""

ALIASES = {
    "AngleX": "转头 X", "AngleY": "抬头 Y", "AngleZ": "侧倾 Z", "EyeLOpen": "左眼开合",
    "EyeROpen": "右眼开合", "EyeLSmile": "左眼笑", "EyeRSmile": "右眼笑",
    "EyeBallX": "视线 X", "EyeBallY": "视线 Y", "EyeBallForm": "眼球形变",
    "BrowLY": "左眉", "BrowRY": "右眉", "MouthForm": "嘴型", "MouthOpenY": "张口",
    "BodyAngleX": "身体 X", "BodyAngleY": "身体 Y", "BodyAngleZ": "身体 Z",
    "BodyLean": "身体倾斜", "Proportion": "比例", "Breath": "呼吸",
    "HairFront": "前发", "HairBack": "后发",
}
GROUPS = {"Face": "面部", "Eyes": "眼睛", "Brows": "眉毛", "Mouth": "嘴部",
          "Body": "身体", "Physics": "物理"}


def label(text, style=""):
    item = QLabel(text)
    item.setTextFormat(Qt.TextFormat.PlainText)
    item.setObjectName(style)
    return item


def button(text, action, tip="", style=""):
    item = QPushButton(text)
    item.setObjectName(style)
    item.setToolTip(tip)
    item.setCursor(Qt.CursorShape.PointingHandCursor)
    item.clicked.connect(lambda: action())
    return item


def line(*widgets):
    layout = QHBoxLayout()
    layout.setSpacing(8)
    for item in widgets:
        if item is None:
            layout.addStretch()
        elif isinstance(item, tuple):
            layout.addWidget(*item)
        else:
            layout.addWidget(item)
    return layout


def column(panel, margin=14, spacing=10):
    panel.setObjectName("panel")
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(margin, margin, margin, margin)
    layout.setSpacing(spacing)
    return layout


class Emblem(QWidget):
    def __init__(self, size):
        super().__init__()
        self.setFixedSize(size, size)
        self.setObjectName("plain")

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.scale(self.width() / 40, self.height() / 40)
            p.setPen(Qt.PenStyle.NoPen)
            for y, color in ((14, "#317676"), (8, "#4fb6a9"), (2, "#89f0cf")):
                p.setBrush(QColor(color))
                p.drawPolygon(QPolygonF([QPointF(x, y + dy) for x, dy in
                                         [(1, 11), (20, 0), (39, 11), (20, 22)]]))
            p.setBrush(QColor("#1e4d50"))
            p.drawEllipse(QPointF(20, 13), 4, 4)


class Canvas(QWidget):
    retry = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.image = None
        self.view = View()
        self.drag = None
        self.setMinimumSize(320, 245)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.overlay = QWidget(self)
        self.overlay.setObjectName("plain")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 8, 12, 8)
        outer.addWidget(self.overlay)
        layout = QVBoxLayout(self.overlay)
        layout.setSpacing(12)
        layout.addStretch()
        self.title = label("", "headline")
        self.hint = label("", "muted")
        self.hint.setWordWrap(True)
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.reload = button("重新加载", self.retry.emit)
        for w in (Emblem(54), self.title, self.hint, self.reload):
            if w is self.hint:
                layout.addWidget(w)
            else:
                layout.addWidget(w, alignment=Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch()

    def message(self, title, hint="", retry=False):
        self.image = None
        self.title.setText(title)
        self.hint.setText(hint)
        self.reload.setVisible(retry)
        self.overlay.show()
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.update()

    def display(self, image):
        self.overlay.hide()
        self.image = image
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.update()

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.fillRect(self.rect(), QColor("#10141b"))
            if self.image is not None:
                p.drawImage(self.rect(), self.image)
            else:
                p.setPen(QPen(QColor("#202934")))
                for x in range(self.width() // 2 % 36, self.width(), 36):
                    for y in range(self.height() // 2 % 36, self.height(), 36):
                        p.drawPoint(x, y)
                p.setPen(QPen(QColor("#425365"), 2))
                for x, sx in ((18, 1), (self.width() - 18, -1)):
                    for y, sy in ((18, 1), (self.height() - 18, -1)):
                        p.drawLine(x, y, x + sx * 14, y)
                        p.drawLine(x, y, x, y + sy * 14)

    def current_view(self):
        dpr = self.devicePixelRatioF()
        return replace(self.view, width=round(self.width() * dpr),
                       height=round(self.height() * dpr))

    def wheelEvent(self, event):
        if self.image is not None:
            p = event.position()
            self.view = self.view.scale(1.15 ** (event.angleDelta().y() / 120),
                                        p.x() / self.width() - .5, p.y() / self.height() - .5)

    def mousePressEvent(self, event):
        if self.image is not None and event.button() == Qt.MouseButton.LeftButton:
            self.drag = event.position()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, event):
        if self.drag is not None:
            delta = event.position() - self.drag
            self.view = self.view.pan(delta.x() / self.width(), delta.y() / self.height())
            self.drag = event.position()

    def mouseReleaseEvent(self, event):
        self.drag = None
        if self.image is not None:
            self.setCursor(Qt.CursorShape.OpenHandCursor)

    def mouseDoubleClickEvent(self, event):
        self.view = self.view.fit()


class Number(QDoubleSpinBox):
    def wheelEvent(self, event):
        event.ignore()


class Slider(QSlider):
    def __init__(self):
        super().__init__(Qt.Orientation.Horizontal)

    def wheelEvent(self, event):
        event.ignore()


class ParamRow(QFrame):
    def __init__(self, key, name, group, spec, panel, limited):
        super().__init__()
        self.setObjectName("row")
        self.group = group
        alias = ALIASES.get(key.removeprefix("Param"), name)
        self.search = " ".join([alias, name, key, group]).casefold()
        title = label(alias, "error" if limited else "")
        title.setToolTip(name)
        title.setMinimumWidth(44)
        title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        pid = label(key, "muted")
        pid.setToolTip(key)
        pid.setMinimumWidth(80)
        pid.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(1, 9, 5, 9)
        layout.setSpacing(4)
        if not spec:
            layout.addLayout(line((title, 2), (pid, 3), label("CDI", "muted")))
            return
        self.slider = Slider()
        self.slider.setRange(0, 10000)
        self.number = Number()
        self.number.setDecimals(5)
        self.number.setRange(spec.low, spec.high)
        self.number.setKeyboardTracking(False)
        self.number.setSingleStep((spec.high - spec.low) / 100)
        self.number.setFixedWidth(106)
        self.number.setToolTip(f"范围 {spec.low:g} 至 {spec.high:g}   默认 {spec.default:g}")
        self.reset = button("↺", lambda: panel.reset.emit(key), f"恢复为 {spec.default:g}", "subtle")
        self.reset.setFixedWidth(31)
        self.spec = spec
        layout.addLayout(line((title, 2), (pid, 3), self.reset))
        layout.addLayout(line(label(f"{spec.low:g}", "muted"), (self.slider, 1),
                              label(f"{spec.high:g}", "muted"), self.number))
        self.slider.valueChanged.connect(
            lambda n: self.change(panel, key, spec.low + (spec.high - spec.low) * n / 10000))
        self.number.valueChanged.connect(lambda v: self.change(panel, key, v))

    def change(self, panel, key, value):
        self.update_value(value)
        panel.edited.emit(key, value)

    def update_value(self, value):
        s = self.spec
        with QSignalBlocker(self.slider), QSignalBlocker(self.number):
            if s.high != s.low:
                self.slider.setValue(round(10000 * (value - s.low) / (s.high - s.low)))
            if not self.number.hasFocus() or self.number.value() != round(value, 5):
                self.number.setValue(value)

    def editable(self, yes):
        for item in (self.slider, self.number, self.reset):
            item.setEnabled(yes and self.spec.low < self.spec.high)


class Inspector(QFrame):
    edited = pyqtSignal(str, float)
    reset = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        layout = column(self)
        self.setMinimumWidth(335)
        self.rows = {}
        self.heading = label("参数", "heading")
        self.clear = button("全部复位", lambda: self.reset.emit(""), "清空手动关键帧并回到默认姿态")
        self.clear.setEnabled(False)
        layout.addLayout(line(self.heading, None, self.clear))
        self.note = label("等待模型", "muted")
        self.note.setWordWrap(True)
        layout.addWidget(self.note)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("搜索名称或参数 ID")
        self.filter.setClearButtonEnabled(True)
        self.group = QComboBox()
        self.group.setMaximumWidth(130)
        layout.addLayout(line((self.filter, 1), self.group))
        self.warning = label("平面样例 · 角度 X / Y 几乎不改变透视，不能据此判定转脸有效。", "warn")
        self.warning.setWordWrap(True)
        self.warning.hide()
        layout.addWidget(self.warning)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        layout.addWidget(self.scroll, 1)
        self.filter.textChanged.connect(self.apply_filter)
        self.group.currentIndexChanged.connect(self.apply_filter)
        self.hint = label("", "muted")
        self.hint.setWordWrap(True)
        layout.addWidget(self.hint)

    def build(self, info, specs=None):
        self.rows.clear()
        self.filter.clear()
        self.group.clear()
        self.group.addItem("全部分组")
        body = QWidget()
        rows = column(body, 0, 0)
        self.warning.setVisible(info.planar)
        dimensions = "、".join(f"{x}×{y}" for x, y in info.textures)
        clips = "、".join(m.group for m in info.motions) or "无"
        self.note.setToolTip(f"纹理 {dimensions}\n动作 {clips}")
        keys = specs if specs is not None else info.labels
        self.heading.setText(("运行时参数" if specs is not None else "CDI 清单") + f"  {len(keys)}")
        self.note.setText(f"{len(info.textures)} 张纹理  ·  {len(info.motions)} 个动作  ·  "
                          f"{len(info.expressions)} 个表情  ·  {info.drawables} 个 CDI 图层")
        self.hint.setText("数值为运行库读回。可设基准比较画面，网格影响未经测量。"
                          if specs is not None else "仅显示文件中的名称。加载运行库后读取范围、默认值和当前值。")
        for key in keys:
            name, group = info.labels.get(key, (key, "其他"))
            group = GROUPS.get(group, group)
            if self.group.findText(group) < 0:
                self.group.addItem(group)
            row = ParamRow(key, name, group, specs[key] if specs is not None else None, self,
                           info.planar and key in ("ParamAngleX", "ParamAngleY"))
            self.rows[key] = row
            rows.addWidget(row)
        rows.addStretch()
        self.scroll.setWidget(body)
        self.clear.setEnabled(False)

    def apply_filter(self):
        query = self.filter.text().strip().casefold()
        for row in self.rows.values():
            row.setVisible(query in row.search and
                           (self.group.currentIndex() <= 0 or row.group == self.group.currentText()))

    def editable(self, yes):
        self.clear.setEnabled(yes)
        for row in self.rows.values():
            row.editable(yes)
