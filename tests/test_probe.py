"""Host-check orchestration only. No runtime or model rendering in this test."""
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from debugger import probe
from debugger.engine import Parameter, View
from debugger.records import new_record
from debugger.worker import Renderer
from .doubles import Simulated
from .model_fixture import make_model


class ProbeDouble(Simulated):
    def restart(self, clip):
        specs = super().restart(clip)
        for key in ("ParamMouthOpenY", "ParamMouthForm", "ParamEyeBallX",
                    "ParamAngleZ", "ParamAngleX", "ParamAngleY"):
            specs[key] = Parameter(-1., 0., 1.)
            self.params[key] = 0.
        return specs


class SimulatedProbe(unittest.TestCase):
    def test_check_collects_both_repetitions_and_reports_no_change(self):
        backend = ProbeDouble()

        class Local:
            def __init__(self, info):
                self.renderer = Renderer(info, backend)

            def call(self, *args):
                return self.renderer.request(*args)

            def close(self):
                backend.close()

        with tempfile.TemporaryDirectory() as temp:
            folder = new_record("SIMULATED", Path(temp))
            with patch.object(probe, "Worker", Local), patch.object(probe, "View", return_value=View(16, 16)), \
                    patch.object(probe, "new_record", return_value=folder), redirect_stdout(io.StringIO()):
                probe.check(make_model(Path(temp) / "synthetic"))
            self.assertTrue(backend.closed)
            for name in ("manual", "demo_7", "demo_9", "repeat_7", "repeat_9", "physics",
                         "idle_1", "left_eye", "right_eye", "mouth_open", "mouth_form", "tilt"):
                self.assertTrue((folder / (name + ".png")).exists())
                record = json.loads((folder / (name + ".json")).read_text())
                self.assertEqual(record["backend"], "SIMULATED")
            report = json.loads((folder / "report.json").read_text())
            self.assertEqual(report["repeat_7"]["changed_pixels"], 0)
            self.assertEqual(report["repeat_9"]["output_delta"], {})
            self.assertEqual(report["angle_x"]["changed_pixels"], 0)
            self.assertTrue(report["angle_x"]["output_delta"])

    def test_check_model_without_motions_or_standard_mouth(self):
        backend = Simulated()

        class Local:
            def __init__(self, info):
                self.renderer = Renderer(info, backend)

            def call(self, *args):
                return self.renderer.request(*args)

            def close(self):
                backend.close()

        with tempfile.TemporaryDirectory() as temp:
            folder = new_record("SIMULATED", Path(temp))
            source = make_model(Path(temp) / "minimal", motions=False, metadata=False)
            with patch.object(probe, "Worker", Local), patch.object(probe, "View", return_value=View(16, 16)), \
                    patch.object(probe, "new_record", return_value=folder), redirect_stdout(io.StringIO()) as out:
                probe.check(source)
            report = json.loads((folder / "report.json").read_text())
            self.assertIn("repeat_initial", report)
            self.assertNotIn("demo_7_to_9", report)
            self.assertNotIn("mouth_open", report)
            self.assertIn("ParamMouthOpenY", out.getvalue())
            self.assertEqual(report["repeat_initial"]["changed_pixels"], 0)
            self.assertTrue(backend.closed)
