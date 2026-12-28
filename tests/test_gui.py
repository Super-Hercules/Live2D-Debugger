import importlib.util
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PyQt6.QtCore import Qt, QMimeData, QPoint, QPointF, QUrl
from PyQt6.QtGui import QDragEnterEvent, QDropEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QDialog, QPushButton, QSpinBox

from debugger.assets import SAMPLE, Problem
from debugger.gui import Window
from debugger.records import new_record
from .doubles import Loopback
from .model_fixture import make_model


class QtCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setQuitOnLastWindowClosed(False)

    def wait_for(self, condition, timeout=3):
        start = time.monotonic()
        while not condition() and time.monotonic() - start < timeout:
            QTest.qWait(10)
        self.assertTrue(condition(), self.w.canvas.hint.text() + " " + self.w.message.text())

    def idle(self):
        self.wait_for(lambda: self.w.shot is not None and not self.w.queue and
                      not self.w.worker.pending and self.w.canvas.current_view() == self.w.shot.view)


class SimulatedGui(QtCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = make_model(temp.name)
        self.w = Window(Loopback)
        self.w.show()
        self.addCleanup(self.w.close)
        self.w.load(self.path)
        self.idle()

    def test_control_and_pause(self):
        w = self.w
        left = w.inspector.rows["ParamEyeLOpen"]
        self.assertEqual(w.meta["backend"], "SIMULATED")
        left.slider.setValue(2000)
        left.slider.setValue(2500)
        self.idle()
        self.assertEqual(w.shot.state["outputs"]["ParamEyeLOpen"], .25)
        self.assertEqual(w.shot.state["outputs"]["ParamEyeROpen"], 1)
        self.assertEqual(w.shot.state["frame"], 0)
        self.assertEqual(left.number.value(), .25)
        left.reset.click()
        self.idle()
        self.assertEqual(left.number.value(), 1)
        w.inspector.filter.setText("左眼")
        self.assertFalse(left.isHidden())
        self.assertTrue(w.inspector.rows["Custom"].isHidden())
        w.inspector.filter.clear()
        w.inspector.group.setCurrentText("眼睛")
        self.assertTrue(w.inspector.rows["Custom"].isHidden())
        w.physics.click()
        self.idle()
        self.assertEqual(w.shot.state["physics"], "on")
        w.mode.activated.emit(w.info.demo + 1)
        self.idle()
        self.assertFalse(left.slider.isEnabled())
        self.assertFalse(w.physics.isEnabled())
        w.play.click()
        self.wait_for(lambda: w.shot.state["frame"] >= 3)
        w.play.click()
        self.idle()
        here = w.shot.state["frame"]
        QTest.qWait(65)
        self.assertEqual(w.shot.state["frame"], here)
        w.next.click()
        self.idle()
        self.assertEqual(w.shot.state["frame"], here + 1)
        w.back.click()
        self.idle()
        self.assertEqual(w.shot.state["frame"], here)
        w.time.setValue(7.)
        w.jump.click()
        self.idle()
        self.assertEqual(w.shot.state["frame"], 420)
        w.mode.activated.emit(0)
        self.idle()
        self.assertTrue(left.slider.isEnabled())

    def test_quick_pose(self):
        w = self.w
        self.assertTrue(w.pose.isEnabled())
        self.assertEqual(w.pose.findText("全张嘴"), -1)  # not supported by this test model
        w.inspector.rows["Custom"].number.setValue(2.)
        self.idle()
        w.pose.activated.emit(w.pose.findText("双眼闭合"))
        self.idle()
        self.assertEqual(w.shot.state["outputs"]["ParamEyeLOpen"], 0.)
        self.assertEqual(w.shot.state["outputs"]["ParamEyeROpen"], 0.)
        self.assertEqual(w.shot.state["outputs"]["Custom"], .25)
        w.mode.activated.emit(1)
        self.idle()
        self.assertFalse(w.pose.isEnabled())

    def test_record_compare_and_range(self):
        w = self.w
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            save = lambda kind: new_record(kind, root)
            with patch("debugger.gui.new_record", save), patch("debugger.worker.new_record", save):
                w.bg.setCurrentIndex(3)
                w.inspector.rows["Custom"].number.setValue(2.125)
                w.save.click()
                self.idle()
                path = next(root.glob("*_shot/frame.json"))
                self.assertTrue(path.with_suffix(".png").is_file())
                self.assertEqual(json.loads(path.read_text())["background"], "clear")
                self.assertEqual(json.loads(path.read_text())["outputs"]["Custom"], 2.125)
                w.baseline.click()
                w.inspector.rows["ParamEyeLOpen"].number.setValue(.125)
                self.idle()
                w.diff.click()
                self.app.processEvents()
                diff = json.loads(next(root.glob("*_diff/difference.json")).read_text())
                self.assertGreater(diff["changed_pixels"], 0)
                self.assertEqual(diff["output_delta"], {"ParamEyeLOpen": -.875})
                self.app.activeModalWidget().accept()
                w.pair.click()
                self.idle()
                self.assertEqual(w.shot.state["frame"], 540)
                self.assertEqual(len(list(root.glob("*_pair/*.png"))), 2)
                self.app.activeModalWidget().accept()
                w.export.click()
                dlg = self.app.activeModalWidget()
                self.assertIsInstance(dlg, QDialog)
                start, end = dlg.findChildren(QSpinBox)
                start.setValue(420)
                end.setValue(423)
                next(b for b in dlg.findChildren(QPushButton) if b.text() == "导出范围").click()
                self.idle()
                trace = next(root.glob("*_range/trace.json"))
                self.assertEqual(len(json.loads(trace.read_text())), 4)
                self.assertTrue(trace.with_suffix(".csv").is_file())
                self.assertEqual(w.shot.state["frame"], 540)

    def test_view_resize_and_drop(self):
        w = self.w
        w.plus.click()
        self.idle()
        self.assertGreater(w.shot.view.zoom, 1)
        QTest.mousePress(w.canvas, Qt.MouseButton.LeftButton, pos=QPoint(85, 80))
        QTest.mouseMove(w.canvas, QPoint(163, 190))
        QTest.mouseRelease(w.canvas, Qt.MouseButton.LeftButton, pos=QPoint(163, 190))
        self.idle()
        self.assertGreater(w.shot.view.x, 0)
        w.fit.click()
        w.resize(970, 660)
        self.idle()
        self.assertEqual(w.shot.view.width, round(w.canvas.width()*w.canvas.devicePixelRatioF()))
        self.assertEqual(w.shot.view.zoom, 1)
        worker = w.worker
        w.load("not_a_file.model3.json")
        self.assertIs(w.worker, worker)
        self.assertNotIn("not_a_file", w.message.text())
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(self.path))])
        args = (Qt.DropAction.CopyAction, mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)
        enter = QDragEnterEvent(QPoint(200, 200), *args)
        self.app.sendEvent(w, enter)
        self.assertTrue(enter.isAccepted())
        self.app.sendEvent(w, QDropEvent(QPointF(200, 200), *args))
        self.idle()
        self.assertTrue(worker.backend.closed)
        self.assertIsNot(w.worker, worker)

    def test_runtime_failure_recovery_and_close(self):
        w = self.w
        with patch.object(w.worker, "poll", side_effect=Problem("渲染测试失败")):
            w.next.click()
            self.wait_for(lambda: w.worker is None)
        self.assertFalse(w.save.isEnabled())
        self.assertIsNone(w.canvas.image)
        w.canvas.reload.click()
        self.idle()
        backend = w.worker.backend
        w.close()
        self.assertTrue(backend.closed)
        self.assertFalse(w.timer.isActive())


@unittest.skipIf(importlib.util.find_spec("live2d") or os.getenv("LIVE2D_RUNTIME"),
                 "Installed native backend, use ./start.sh --check")
class MissingRuntime(QtCase):
    def test_real_worker_without_sdk(self):
        self.w = w = Window()
        w.show()
        self.addCleanup(w.close)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        w.load(make_model(temp.name))
        self.wait_for(lambda: w.worker is None)
        self.assertIn("live2d-py", w.canvas.hint.text())
        hint = w.canvas.hint
        self.assertGreaterEqual(hint.height(), hint.heightForWidth(hint.width()))
        self.assertFalse(w.save.isEnabled())
        self.assertFalse(w.play.isEnabled())
        self.assertIsNone(w.canvas.image)
        self.assertIn("CDI", w.inspector.heading.text())
        self.assertFalse(hasattr(w.inspector.rows["ParamEyeLOpen"], "slider"))
        self.assertFalse(w.inspector.warning.isVisible())
