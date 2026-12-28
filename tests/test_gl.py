"""Real EGL framebuffer test with a simulated model API. No Cubism code."""
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from debugger.assets import SAMPLE, inspect_model
from debugger.engine import View
from debugger.native import Native
from debugger.records import Shot, compose
from debugger.worker import Renderer


def check_half_red(shot):
    # GL rows start at the bottom. Qt maps GL (1, 0) to (1, height - 1).
    raw = tuple(shot.rgba[4:8])
    # 0.5 * 255 lands exactly between two adjacent RGBA8 values.
    assert raw in ((127, 0, 0, 255), (128, 0, 0, 255)), raw
    image = compose(shot, "clear")
    assert image.pixelColor(1, shot.view.height - 1).getRgb() == raw
    return image


def exercise_gl():
    events = []

    class SimulatedAPI:
        __version__ = "0.0"

        def init(self):
            events.append("init")

        def glInit(self):
            self.gl = backend.surface.gl
            events.append("context")

        def clearBuffer(self, *args):
            self.gl.glClearColor(*args)
            self.gl.glClear(self.gl.GL_COLOR_BUFFER_BIT)

        def Model(self):
            events.append("create")
            return SimulatedModel()

        def dispose(self):
            events.append("dispose")

    class SimulatedModel:
        def LoadModelJson(self, path):
            assert path.endswith(".model3.json")

        def Resize(self, w, h):
            self.width, self.height = w, h

        def SetAutoBlink(self, yes):
            assert not yes

        def StopAllMotions(self):
            events.append("stop")

        def GetParamIds(self):
            return ["Synthetic"]

        def GetParamMinById(self, key):
            return 0.

        def GetParamDefaultById(self, key):
            return .5

        def GetParamMaxById(self, key):
            return 1.

        def GetParamValueById(self, key):
            return self.value

        def SetParamById(self, key, value):
            self.value = value

        def UpdatePhysics(self, dt):
            self.value -= dt

        def StartMotion(self, group, index, priority):
            assert (group, index, priority) == ("Demo", 0, 3)
            events.append("start")

        def Update(self, dt):
            self.value += dt

        def Draw(self):
            # Known color in the bottom-left quadrant, all other pixels transparent.
            g = backend.surface.gl
            g.glEnable(g.GL_SCISSOR_TEST)
            g.glScissor(0, 0, self.width // 2, self.height // 2)
            api.clearBuffer(self.value, 0., 0., 1.)
            g.glDisable(g.GL_SCISSOR_TEST)

    from .model_fixture import make_model
    with tempfile.TemporaryDirectory() as temp:
        info = inspect_model(make_model(temp))
    api = SimulatedAPI()
    backend = Native(info)
    backend.name = "SIMULATED"
    try:
        with patch.dict(os.environ, LIVE2D_GL="egl"), \
                patch("debugger.native.util.find_spec", return_value=True), \
                patch("debugger.native.import_module", return_value=api), \
                patch("debugger.native.metadata.version", return_value="0.0"):
            backend.open()
        renderer = Renderer(info, backend)
        view = View(120, 80)
        initial = renderer.request("load", view)
        assert initial["meta"]["auto_disabled"] == ["SetAutoBlink"]
        assert initial["meta"]["backend"] == "SIMULATED"
        image = check_half_red(initial["shot"])
        assert image.pixelColor(1, 1).alpha() == 0
        assert image.pixelColor(119, 79).alpha() == 0
        large = View(220, 180).scale(2).pan(.1, .1)
        edited = renderer.request("edit", large, {"Synthetic": 2.})["shot"]
        assert compose(edited, "clear").pixelColor(0, 179).red() == 255
        gl = backend.surface.gl
        assert tuple(gl.glGetIntegerv(gl.GL_VIEWPORT)) == large.viewport()
        renderer.request("physics", large, True)
        assert renderer.request("step", large)["shot"].state["outputs"]["Synthetic"] < 1.
        renderer.request("select", large, info.demo)
        assert renderer.request("step", large)["shot"].state["outputs"]["Synthetic"] > .5
    finally:
        backend.close()
    assert events == ["init", "context", "create", "stop", "create", "stop",
                      "create", "stop", "start", "dispose"]


class OpenGLReadback(unittest.TestCase):
    def test_only_half_red_rounding_may_vary(self):
        def shot(rgba):
            return Shot({}, View(2, 1), bytes(4) + bytes(rgba), "")

        for red in (127, 128):
            check_half_red(shot((red, 0, 0, 255)))
        for bad in ((126, 0, 0, 255), (129, 0, 0, 255), (127, 1, 0, 255),
                    (127, 0, 1, 255), (127, 0, 0, 254)):
            with self.subTest(rgba=bad), self.assertRaises(AssertionError):
                check_half_red(shot(bad))
        # Even independently acceptable red values must match across GL and Qt.
        with patch(__name__ + ".compose", return_value=compose(shot((128, 0, 0, 255)), "clear")):
            with self.assertRaises(AssertionError):
                check_half_red(shot((127, 0, 0, 255)))

    def test_real_egl_with_simulated_api(self):
        # Avoid sharing OpenGL's global platform selection with the Qt tests.
        result = subprocess.run([sys.executable, "-B", "-m", "tests.test_gl"],
                                capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, "EGL 读帧失败，可单跑 python -B -m tests.test_gl 检查")


if __name__ == "__main__":
    exercise_gl()
