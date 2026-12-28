"""Read-only model inspection. File metadata is never used as runtime values."""
from dataclasses import dataclass
from hashlib import sha256
import json
import math
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "fixtures/head-planar/portrait.model3.json"
FPS = 60


class Problem(Exception):
    """A user-facing diagnostic. Only use fixed wording and numeric positions."""


@dataclass(frozen=True)
class Motion:
    group: str
    index: int
    duration: float
    fps: float

    @property
    def end(self):
        return max(1, round(self.duration * FPS))


@dataclass(frozen=True)
class ModelInfo:
    path: Path
    moc_hash: str
    motions: tuple[Motion, ...]
    labels: dict[str, tuple[str, str]]
    expressions: tuple[str, ...]
    textures: tuple[tuple[int, int], ...]
    drawables: int
    physics: bool
    planar: bool

    @property
    def demo(self):
        return next((i for i, m in enumerate(self.motions)
                     if m.group == "Demo" and m.index == 0 and m.end >= 9 * FPS), None)


def require(test, message):
    if not test:
        raise Problem(message)


def valid_name(value):
    return isinstance(value, str) and bool(value.strip()) and "\0" not in value


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def read_json(path, part):
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        raise Problem(f"{part} 无法读取或 JSON 格式错误") from None
    require(isinstance(data, dict), f"{part} 顶层必须为对象")
    return data


def items(data, label):
    require(isinstance(data, list) and all(isinstance(d, dict) for d in data),
            f"{label} 应为对象列表")
    return data


def check_motion(data, label):
    meta = data.get("Meta")
    require(isinstance(meta, dict), f"{label} 缺少 Meta")
    duration, fps = meta.get("Duration"), meta.get("Fps", 30)
    require(number(duration) and 0 < duration <= (2**31 - 1) / FPS
            and number(fps) and fps > 0, f"{label} 时间或帧率无效")
    curves = items(data.get("Curves"), label)
    segments = points = 0
    for c in curves:
        seq = c.get("Segments")
        require(valid_name(c.get("Id")) and valid_name(c.get("Target"))
                and isinstance(seq, list) and len(seq) >= 2 and all(map(number, seq)),
                f"{label} 曲线无效")
        points += 1
        i = 2
        while i < len(seq):
            kind = seq[i]
            require(kind in (0, 1, 2, 3), f"{label} 含未知曲线段")
            n = 3 if kind == 1 else 1
            i += 1 + 2 * n
            points += n
            segments += 1
        require(i == len(seq), f"{label} 曲线段不完整")
    for key, actual in [("CurveCount", len(curves)), ("TotalPointCount", points),
                        ("TotalSegmentCount", segments)]:
        require(meta.get(key, actual) == actual, f"{label} 的 {key} 与曲线不符")
    return duration, fps


def inspect_model(filename) -> ModelInfo:
    try:
        return _inspect(Path(filename).expanduser())
    except Problem:
        raise
    except (OSError, OverflowError, ValueError, RuntimeError, TypeError):
        raise Problem("无法检查模型，请确认文件可读、引用格式正确") from None


def _inspect(path):
    from PIL import Image
    require(path.name.lower().endswith(".model3.json") and path.is_file()
            and not path.is_symlink(), "请选择本地 .model3.json 常规文件")
    path = path.resolve()
    data = read_json(path, "模型")
    refs = data.get("FileReferences")
    require(data.get("Version") == 3 and isinstance(refs, dict),
            "需要 Cubism 3 格式的 Version 和 FileReferences")

    def local(name, label):
        require(valid_name(name) and ":" not in name and "\\" not in name
                and not Path(name).is_absolute() and ".." not in Path(name).parts,
                f"{label} 需要模型目录内的相对路径")
        p = path.parent / name
        require(p.resolve().is_relative_to(path.parent)
                and not any(part.is_symlink() for part in (p, *p.parents)
                            if part != path.parent and part.is_relative_to(path.parent))
                and p.is_file() and p.stat().st_size > 0, f"{label} 缺失、为空或路径越界")
        return p

    moc = local(refs.get("Moc"), "Moc")
    with moc.open("rb") as f:
        require(f.read(4) == b"MOC3" and moc.stat().st_size > 64, "Moc 文件头无效")
        f.seek(0)
        digest = sha256()
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    moc_hash = digest.hexdigest()
    textures = []
    require(isinstance(refs.get("Textures"), list) and refs["Textures"], "缺少纹理列表")
    for i, name in enumerate(refs["Textures"]):
        p = local(name, f"纹理 #{i + 1}")
        try:
            with Image.open(p, formats=("PNG",)) as im:
                im.verify()
            with Image.open(p, formats=("PNG",)) as im:
                im.load()
                textures.append(im.size)
        except Exception:
            raise Problem(f"纹理 #{i + 1} 不是可解码的 PNG") from None

    optional = {}
    for key in ("Physics", "Pose", "UserData", "DisplayInfo"):
        if key in refs:
            optional[key] = read_json(local(refs[key], key), key)
    if "Physics" in optional:
        physics = optional["Physics"]
        settings = items(physics.get("PhysicsSettings"), "Physics")
        meta = physics.get("Meta")
        require(isinstance(meta, dict) and meta.get("PhysicsSettingCount") == len(settings),
                "Physics 设置数量不匹配")
        for row in settings:
            for key in ("Input", "Output", "Vertices"):
                items(row.get(key), "Physics " + key)
    if "Pose" in optional:
        require(isinstance(optional["Pose"].get("Groups"), list), "Pose 缺少 Groups")
    if "UserData" in optional:
        items(optional["UserData"].get("UserData"), "UserData")

    cdi = optional.get("DisplayInfo", {})
    groups, labels = {}, {}
    for group in items(cdi.get("ParameterGroups", []), "CDI 分组"):
        require(valid_name(group.get("Id")) and valid_name(group.get("Name")), "CDI 分组无效")
        groups[group["Id"]] = group["Name"]
    if "DisplayInfo" in optional:
        require(any(k in cdi for k in ("Parameters", "Drawables", "Parts", "ParameterGroups")),
                "CDI 缺少显示信息")
    for row in items(cdi.get("Parameters", []), "CDI 参数"):
        pid = row.get("Id")
        require(valid_name(pid) and pid not in labels and valid_name(row.get("Name", pid)),
                "CDI 参数 ID 错误或重复")
        labels[pid] = row.get("Name", pid), groups.get(row.get("GroupId"), "其他")
    drawables = len(items(cdi.get("Drawables", []), "CDI 图层"))

    expressions, motions = [], []
    for i, row in enumerate(items(refs.get("Expressions", []), "表情")):
        label = f"表情 #{i + 1}"
        require(valid_name(row.get("Name")), label + " 缺少名称")
        exp = read_json(local(row.get("File"), label), label)
        for p in items(exp.get("Parameters"), label):
            require(valid_name(p.get("Id")) and number(p.get("Value")), label + " 参数无效")
        expressions.append(row["Name"])
    require(isinstance(refs.get("Motions", {}), dict), "动作分组格式错误")
    for group, rows in refs.get("Motions", {}).items():
        require(valid_name(group), "动作组名无效")
        for i, row in enumerate(items(rows, "动作")):
            label = f"动作 #{len(motions) + 1}"
            motion = read_json(local(row.get("File"), label), label)
            if "Sound" in row:
                local(row["Sound"], label + " 声音")
            motions.append(Motion(group, i, *check_motion(motion, label)))

    # The private regression sample is optional and deliberately not distributed.
    manifest_file = ROOT / "reference/fixture-manifest.json"
    planar = False
    if manifest_file.is_file():
        try:
            manifest = read_json(manifest_file, "样例清单")
            planar = any(isinstance(r, dict) and str(r.get("file", "")).endswith(".moc3")
                         and r.get("sha256") == moc_hash for r in manifest.get("files", []))
        except (Problem, TypeError):
            pass  # Optional metadata must never prevent opening another model.
    return ModelInfo(path, moc_hash, tuple(motions), labels, tuple(expressions),
                     tuple(textures), drawables, "Physics" in optional, planar)
