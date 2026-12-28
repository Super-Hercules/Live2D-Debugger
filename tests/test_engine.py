import csv
import json
from pathlib import Path
import tempfile
import unittest

from debugger.assets import SAMPLE, Problem, inspect_model
from debugger.engine import DT, MANUAL, Session, View
from debugger.records import Shot, compare, compose, save_pair, save_trace
from debugger.worker import Renderer
from .doubles import Simulated
from .model_fixture import make_model


class SimulatedSession(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.path = make_model(temp.name)
        cls.info = inspect_model(cls.path)

    def setUp(self):
        self.backend = Simulated()
        self.s = Session(self.info, self.backend)

    def test_clamp_reset_and_unknown_id(self):
        s = self.s
        s.edit({"Custom": 100, "ParamEyeLOpen": -2})
        self.assertEqual(s.outputs, {"ParamEyeLOpen": 0, "ParamEyeROpen": 1, "Custom": 3})
        self.assertEqual(s.frame, 0)
        s.reset("ParamEyeLOpen")
        self.assertEqual(s.outputs["ParamEyeLOpen"], 1.)
        self.assertEqual(s.outputs["Custom"], 3)
        for changes in [{"unknown": 1}, {"Custom": float("nan")}]:
            with self.assertRaises(Problem):
                s.edit(changes)
        s.reset()
        self.assertEqual(s.outputs["Custom"], .25)
        self.assertFalse(s.edits)

    def test_manual_replay_with_physics_and_edits(self):
        s = self.s
        s.set_physics(True)
        s.edit({"ParamEyeLOpen": .5})
        s.step()
        s.edit({"ParamEyeROpen": .3})
        s.step()
        state = s.snapshot()
        self.assertNotEqual(state["inputs"]["Custom"], state["outputs"]["Custom"])
        s.seek(2)
        self.assertEqual(state, s.snapshot())
        s.seek(0)
        self.assertEqual(s.outputs["ParamEyeROpen"], 1.)
        s.set_physics(False)
        s.seek(2)
        self.assertEqual(s.outputs["Custom"], .25)
        self.assertEqual(s.outputs["ParamEyeROpen"], .3)

    def test_automatic_isolation_and_end(self):
        s = self.s
        s.edit({"Custom": -1})
        s.select(1)
        self.assertEqual(s.outputs["Custom"], .25)
        with self.assertRaises(Problem):
            s.edit({"Custom": 1})
        with self.assertRaises(Problem):
            s.set_physics(True)
        s.seek(s.limit)
        s.step()
        self.assertEqual(s.frame, 72)
        with self.assertRaises(Problem):
            s.seek(73)
        s.select(MANUAL)
        self.assertEqual(s.outputs["Custom"], -1)

    def test_exact_fixed_steps_recreate(self):
        s = self.s
        s.select(self.info.demo)
        s.seek(540)
        self.assertEqual(self.backend.steps, [DT] * 540)
        original = s.snapshot()
        s.seek(420)
        self.assertEqual(s.snapshot()["seconds"], 7.)
        s.seek(540)
        self.assertEqual(s.snapshot(), original)
        self.assertEqual(len(self.backend.starts), 5)
        self.assertEqual(len(self.backend.steps), 540 * 2 + 420)

    def test_range_inclusive_restore_and_serialization(self):
        s = self.s
        s.select(0)
        s.seek(37)
        before = s.snapshot()
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            save_trace(folder, s.trace(5, 9), {"backend": "SIMULATED"})
            data = json.loads((folder / "trace.json").read_text())
            self.assertEqual([d["frame"] for d in data], [5, 6, 7, 8, 9])
            self.assertEqual(data[1]["inputs"], data[0]["outputs"])
            with (folder / "trace.csv").open(encoding="utf-8-sig") as f:
                table = list(csv.DictReader(f))
            self.assertEqual(len(table), 5)
            self.assertIn("inputs.Custom", table[0])
            self.assertEqual(float(table[-1]["outputs.ParamEyeLOpen"]),
                             data[-1]["outputs"]["ParamEyeLOpen"])
            self.assertNotIn(str(self.path.parent), (folder / "manifest.json").read_text())
        self.assertEqual(before, s.snapshot())

    def test_pair_and_repetition(self):
        renderer = Renderer(self.info, self.backend)
        pair = renderer.request("pair", View(8, 12))
        shots = pair["first"], pair["shot"]
        self.assertEqual([s.state["frame"] for s in shots], [420, 540])
        repeat = renderer.request("seek", View(8, 12), 420)["shot"]
        self.assertEqual(compare(shots[0], repeat), {"changed_pixels": 0, "output_delta": {}})
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            save_pair(folder, shots, renderer.meta, "grid")
            self.assertEqual(len(list(folder.glob("*.png"))), 2)
            meta = json.loads((folder / "demo_9.json").read_text())
            self.assertEqual(meta["backend"], "SIMULATED")
            self.assertTrue(meta["captured_utc"].endswith("+00:00"))
            self.assertNotIn(str(self.path.parent), str(meta))

    def test_view_and_image_orientation(self):
        v = View(100, 200)
        self.assertEqual(v.scale(9).zoom, 8)
        self.assertEqual(v.scale(.01).zoom, .25)
        self.assertEqual(v.scale(2, .25, .25).viewport(), (-75, -50, 200, 400))
        self.assertEqual(v.pan(.1, .2).viewport(), (10, -40, 100, 200))
        self.assertEqual(v.scale(2).pan(.5, .5).fit(), v)
        shot = Shot({}, View(1, 2), bytes([0, 0, 0, 0, 255, 0, 0, 255]), "")
        self.assertEqual(compose(shot, "clear").pixelColor(0, 0).red(), 255)
        self.assertEqual(compose(shot, "clear").pixelColor(0, 1).alpha(), 0)
        for bg in ("dark", "light", "grid"):
            self.assertEqual(compose(shot, bg).pixelColor(0, 1).alpha(), 255)
