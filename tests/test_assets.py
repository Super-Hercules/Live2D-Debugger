import json
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from debugger.assets import SAMPLE, Problem, inspect_model


class Inspection(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "custom.model3.json"
        (self.root / "test.moc3").write_bytes(b"MOC3" + bytes(80))
        Image.new("RGBA", (8, 8)).save(self.root / "tile.png")
        self.refs = {"Moc": "test.moc3", "Textures": ["tile.png"]}

    def load(self):
        self.path.write_text(json.dumps(dict(Version=3, FileReferences=self.refs)))
        return inspect_model(self.path)

    @unittest.skipUnless(SAMPLE.is_file(), "Optional private native regression fixture")
    def test_sample_references(self):
        info = inspect_model(SAMPLE)
        self.assertTrue(info.planar)
        self.assertEqual((len(info.labels), info.drawables, len(info.expressions)), (22, 21, 4))
        self.assertEqual(info.textures, ((4096, 4096),))
        self.assertEqual(info.motions[info.demo].end, 720)
        self.assertEqual([m.group for m in info.motions], ["Idle", "Blink", "Nod", "Shake", "Demo"])

    def test_optional_metadata_absent(self):
        model = self.load()
        self.assertFalse(model.planar)
        self.assertIsNone(model.demo)
        self.assertEqual((model.motions, model.labels), ((), {}))

    def test_wrong_extension_broken_json_and_moc(self):
        for path in (self.root / "tile.png", self.path):
            with self.assertRaises(Problem):
                inspect_model(path)
        self.path.write_text("[]")
        with self.assertRaises(Problem):
            inspect_model(self.path)
        self.path.write_text("{")
        with self.assertRaises(Problem):
            inspect_model(self.path)
        (self.root / "test.moc3").write_bytes(bytes(80))
        with self.assertRaisesRegex(Problem, "Moc"):
            self.load()

    def test_reference_boundaries_and_redacted_errors(self):
        (self.root / "alias.png").symlink_to("tile.png")
        for name in ["../private.png", str(self.root / "tile.png"), "alias.png",
                     "https://invalid.example/file", "absent.png", [], None]:
            self.refs["Textures"] = [name]
            with self.subTest(name=type(name)), self.assertRaises(Problem) as error:
                self.load()
            self.assertNotIn(str(self.root), str(error.exception))
            self.assertNotIn("private", str(error.exception))

    def test_intermediate_symlink_rejected(self):
        (self.root / "nested").mkdir()
        Image.new("RGBA", (8, 8)).save(self.root / "nested" / "tile.png")
        (self.root / "alias-dir").symlink_to("nested", target_is_directory=True)
        self.refs["Textures"] = ["alias-dir/tile.png"]
        with self.assertRaises(Problem):
            self.load()

    def test_bad_png(self):
        (self.root / "tile.png").write_bytes(b"broken")
        with self.assertRaisesRegex(Problem, "PNG"):
            self.load()

    def test_bad_components(self):
        p = self.root / "component.json"
        for key, ref, data in [
            ("DisplayInfo", p.name, {"Parameters": [{"Id": "X"}, {"Id": "X"}]}),
            ("Physics", p.name, {}),
            ("Expressions", [{"Name": "ok", "File": p.name}], {"Parameters": [1]}),
            ("Motions", {"G": [{"File": p.name}]}, {"Meta": {"Duration": -1}}),
            ("Motions", {"G": [{"File": p.name}]}, {"Meta": {"Duration": 1},
             "Curves": [{"Id": "X", "Target": "Parameter", "Segments": [0, 0, 1, 0]}]}),
            ("Motions", {"G": [{"File": p.name, "Sound": "missing.wav"}]},
             {"Meta": {"Duration": 1}, "Curves": []})
        ]:
            p.write_text(json.dumps(data))
            self.refs[key] = ref
            with self.subTest(key=key), self.assertRaises(Problem):
                self.load()
            self.refs.pop(key)
