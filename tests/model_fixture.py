"""Generate structural test files only; NEVER pass their fake MOC to Cubism Core."""
import json
from pathlib import Path
from PIL import Image


def make_model(directory, *, motions=True, metadata=True):
    root = Path(directory)
    root.mkdir(parents=True, exist_ok=True)
    path = root / "synthetic.model3.json"
    (root / "synthetic.moc3").write_bytes(b"MOC3" + b"\0" * 80)
    Image.new("RGBA", (8, 8), (255, 0, 0, 255)).save(root / "tile.png")

    def write(name, data):
        (root / name).write_text(json.dumps(data), encoding="utf-8")
        return name

    refs = {"Moc": "synthetic.moc3", "Textures": ["tile.png"]}
    if metadata:
        refs["DisplayInfo"] = write("display.cdi3.json", {
            "Parameters": [
                {"Id": "ParamEyeLOpen", "Name": "左眼", "GroupId": "Eyes"},
                {"Id": "ParamEyeROpen", "Name": "右眼", "GroupId": "Eyes"},
                {"Id": "Custom", "Name": "Custom"}],
            "ParameterGroups": [{"Id": "Eyes", "Name": "眼睛"}],
            "Drawables": [{"Id": "TestDrawable", "Name": "TestDrawable"}]})
        refs["Physics"] = write("physics.json", {"Meta": {"PhysicsSettingCount": 0},
                                                "PhysicsSettings": []})
    if motions:
        refs["Motions"] = {}
        for group, duration in (("Idle", 3), ("Blink", 1.2), ("Demo", 12)):
            name = write(group + ".motion3.json", {"Meta": {"Duration": duration, "Fps": 30},
                                                  "Curves": []})
            refs["Motions"][group] = [{"File": name}]
    write(path.name, {"Version": 3, "FileReferences": refs})
    return path
