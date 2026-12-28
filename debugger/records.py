"""Evidence is derived only from a completed frame and its matching readback."""
import csv
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from functools import lru_cache
import json
from pathlib import Path

from .assets import ROOT, require
from .engine import View

OUTPUT = ROOT / "outputs"
BACKGROUNDS = {"grid": "棋盘", "dark": "深色", "light": "浅色", "clear": "透明"}


@dataclass
class Shot:
    state: dict
    view: View
    rgba: bytes
    timestamp: str

    @property
    def visible(self):
        return bool(self.rgba[3::4].strip(b"\0"))


def utc():
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def new_record(kind, root=OUTPUT):
    root = Path(root)
    require(not root.is_symlink(), "输出目录不能是符号链接")
    folder = root / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ") + "_" + kind)
    folder.mkdir(parents=True, exist_ok=False)
    return folder


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                    encoding="utf-8")


@lru_cache(maxsize=1)
def checker():
    from PyQt6.QtGui import QImage, QColor, QPainter
    tile = QImage(40, 40, QImage.Format.Format_RGB32)
    tile.fill(QColor("#242b35"))
    with QPainter(tile) as painter:
        for i in (0, 20):
            painter.fillRect(i, i, 20, 20, QColor("#303844"))
    return tile


def compose(shot, background):
    from PyQt6.QtGui import QBrush, QColor, QImage, QPainter
    w, h = shot.view.width, shot.view.height
    fmt = QImage.Format.Format_RGBA8888_Premultiplied
    require(len(shot.rgba) == 4 * w * h, "渲染帧大小异常")
    model = QImage(shot.rgba, w, h, w * 4, fmt).mirrored(False, True)
    if background == "clear":
        return model
    image = QImage(w, h, fmt)
    brush = QBrush(checker()) if background == "grid" else QColor(
        "#f1f3f6" if background == "light" else "#101319")
    with QPainter(image) as painter:
        painter.fillRect(image.rect(), brush)
        painter.drawImage(0, 0, model)
    return image


def save_shot(folder, name, shot, meta, background):
    require(compose(shot, background).save(str(folder / (name + ".png"))),
            "PNG 写入失败，请检查输出目录")
    write_json(folder / (name + ".json"), dict(
        **meta, **shot.state, view=asdict(shot.view), background=background,
        captured_utc=shot.timestamp, visible_alpha=shot.visible))


def compare(a, b):
    """Exact comparisons, without visual tolerances or mesh inference."""
    import numpy as np
    require(a.view == b.view, "视图不同，不能直接对照")
    left, right = (np.frombuffer(s.rgba, dtype=np.uint8).reshape(-1, 4) for s in (a, b))
    x, y = a.state["outputs"], b.state["outputs"]
    return dict(changed_pixels=int(np.count_nonzero(np.any(left != right, axis=1))),
                output_delta={key: y[key] - x[key] for key in x if y[key] != x[key]})


def save_pair(folder, shots, meta, background):
    for name, shot in zip(("demo_7", "demo_9"), shots):
        save_shot(folder, name, shot, meta, background)
    diff = compare(*shots)
    write_json(folder / "difference.json", diff)
    return diff


def save_trace(folder, states, meta):
    # Stream long ranges, publish the manifest only after both files are complete.
    import itertools
    states = iter(states)
    first = next(states)
    keys = list(first["outputs"])
    with (folder / "trace.json").open("x", encoding="utf-8") as js, \
            (folder / "trace.csv").open("x", encoding="utf-8-sig", newline="") as table:
        writer = csv.writer(table)
        writer.writerow(["frame", "seconds", "fps", "mode", "physics"]
                        + [f"{side}.{k}" for side in ("inputs", "outputs") for k in keys])
        js.write("[\n")
        for i, state in enumerate(itertools.chain([first], states)):
            if i:
                js.write(",\n")
            json.dump(state, js, ensure_ascii=False, allow_nan=False)
            writer.writerow([state[k] for k in ("frame", "seconds", "fps", "mode", "physics")]
                            + [state[side][k] for side in ("inputs", "outputs") for k in keys])
        js.write("\n]\n")
    write_json(folder / "manifest.json", dict(**meta, exported_utc=utc(), motion=first["motion"],
                                              first=first["frame"], last=state["frame"]))
