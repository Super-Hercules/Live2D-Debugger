"""Fixed-step control shared by the renderer, probes and unit tests."""
from dataclasses import dataclass, replace
from math import isfinite

from .assets import FPS, Problem, require

DT = 1.0 / FPS
MANUAL = -1

# (parameter ID, normalized position); defaults for other parameters.
POSES = {
    "默认姿态": (),
    "双眼半闭": (("ParamEyeLOpen", .5), ("ParamEyeROpen", .5)),
    "双眼闭合": (("ParamEyeLOpen", 0), ("ParamEyeROpen", 0)),
    "左眼闭合": (("ParamEyeLOpen", 0),),
    "右眼闭合": (("ParamEyeROpen", 0),),
    "半张嘴": (("ParamMouthOpenY", .5),),
    "全张嘴": (("ParamMouthOpenY", 1),),
    "转头 X 最小": (("ParamAngleX", 0),),
    "转头 X 最大": (("ParamAngleX", 1),),
    "抬低头 Y 最小": (("ParamAngleY", 0),),
    "抬低头 Y 最大": (("ParamAngleY", 1),),
    "侧倾 Z 最小": (("ParamAngleZ", 0),),
    "侧倾 Z 最大": (("ParamAngleZ", 1),),
}


def available_poses(specs):
    return [name for name, targets in POSES.items()
            if all(key in specs and specs[key].low < specs[key].high for key, _ in targets)]


def pose_values(specs, name):
    require(name in available_poses(specs), "该模型不支持这个姿态")
    changes = {key: p.default for key, p in specs.items()}
    for key, ratio in POSES[name]:
        p = specs[key]
        changes[key] = p.low + (p.high - p.low) * ratio
    return changes


@dataclass(frozen=True)
class Parameter:
    low: float
    default: float
    high: float

    def __post_init__(self):
        require(all(map(isfinite, (self.low, self.default, self.high)))
                and self.low <= self.default <= self.high, "运行库返回了无效参数范围")

    def clamp(self, value):
        require(isfinite(value), "参数必须是有限数值")
        return min(self.high, max(self.low, float(value)))


@dataclass(frozen=True)
class View:
    width: int = 864
    height: int = 784
    zoom: float = 1.0
    x: float = 0.0  # pan as a fraction of the viewport, positive right/down
    y: float = 0.0

    def scale(self, factor, ax=0., ay=0.):
        zoom = min(8., max(.25, self.zoom * factor))
        ratio = zoom / self.zoom
        return replace(self, zoom=zoom, x=ax + (self.x - ax) * ratio,
                       y=ay + (self.y - ay) * ratio)

    def pan(self, dx, dy):
        return replace(self, x=self.x + dx, y=self.y + dy)

    def fit(self):
        return View(self.width, self.height)

    def viewport(self):
        w, h = self.width, self.height
        return (round(w * ((1 - self.zoom) / 2 + self.x)),
                round(h * ((1 - self.zoom) / 2 - self.y)),
                round(w * self.zoom), round(h * self.zoom))


class Session:
    """Frame zero is a new model before the first positive dt.

    Edits belong to the displayed frame, after any physics step. Replaying a
    manual frame re-applies those edits at that same boundary. Motion playback
    never consumes manual edits.
    """
    def __init__(self, info, backend):
        self.info, self.backend = info, backend
        self.mode = MANUAL
        self.physics = False
        self.edits = {}
        self.specs = None
        self.seek(0)

    @property
    def clip(self):
        return None if self.mode == MANUAL else self.info.motions[self.mode]

    @property
    def limit(self):
        return self.clip.end if self.clip else 2**31 - 1

    def select(self, mode):
        require(MANUAL <= mode < len(self.info.motions), "动作不存在")
        self.mode = mode
        self.seek(0)

    def _read(self):
        values = self.backend.read()
        require(values.keys() == self.specs.keys() and all(map(isfinite, values.values())),
                "运行库参数读回失败")
        return values

    def _finish_frame(self):
        if self.mode == MANUAL and self.frame in self.edits:
            edits = self.edits[self.frame]
            self.backend.write(edits)
            self.inputs.update(edits)
        self.outputs = self._read()

    def seek(self, target):
        require(0 <= target <= self.limit, "目标帧超出范围")
        specs = self.backend.restart(self.clip)
        require(self.specs is None or specs == self.specs, "复播时模型参数定义发生变化")
        self.specs = specs
        self.frame = 0
        self.inputs = self._read()
        self._finish_frame()
        for _ in range(target):
            self.step()

    def step(self):
        if self.frame == self.limit:
            return
        self.inputs = self.outputs.copy()
        self.backend.advance(self.mode != MANUAL, self.physics, DT)
        self.frame += 1
        self._finish_frame()

    def edit(self, changes):
        require(self.mode == MANUAL, "请先切换到手动模式")
        require(changes.keys() <= self.specs.keys(), "参数不存在")
        clipped = {key: self.specs[key].clamp(v) for key, v in changes.items()}
        self.edits.setdefault(self.frame, {}).update(clipped)
        self._finish_frame()

    def reset(self, key=None):
        require(self.mode == MANUAL, "仅手动模式可以复位")
        if key is None:
            self.edits.clear()
            self.seek(0)
        else:
            require(key in self.specs, "参数不存在")
            self.edit({key: self.specs[key].default})

    def set_physics(self, enabled):
        require(self.mode == MANUAL and self.backend.can_physics, "不支持手动物理")
        self.physics = enabled
        self.seek(self.frame)

    def snapshot(self):
        clip = self.clip
        return dict(frame=self.frame, seconds=self.frame / FPS, fps=FPS, mode=self.mode,
                    motion=None if not clip else dict(group=clip.group, index=clip.index),
                    physics="sdk" if clip else ("on" if self.physics else "off"),
                    inputs=self.inputs.copy(), outputs=self.outputs.copy())

    def trace(self, start, end):
        require(0 <= start <= end <= self.limit, "导出帧范围无效")
        here = self.frame
        try:
            self.seek(start)
            while True:
                yield self.snapshot()
                if self.frame == end:
                    break
                self.step()
        finally:
            self.seek(here)
