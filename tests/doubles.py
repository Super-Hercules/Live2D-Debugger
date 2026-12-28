"""No production module imports this deterministic test double."""
from debugger.engine import Parameter
from debugger.worker import Renderer


class Simulated:
    name = "SIMULATED"
    driver = "none"
    version = "test"
    auto_disabled = []
    can_physics = True

    def __init__(self):
        self.steps = []
        self.starts = []
        self.closed = False

    def restart(self, clip):
        self.starts.append(clip)
        self.params = {"ParamEyeLOpen": 1., "ParamEyeROpen": 1., "Custom": 0.25}
        return {"ParamEyeLOpen": Parameter(0, 1, 1), "ParamEyeROpen": Parameter(0, 1, 1),
                "Custom": Parameter(-2, .25, 3)}

    def read(self):
        return self.params.copy()

    def write(self, changes):
        self.params.update(changes)

    def advance(self, automatic, physics, dt):
        self.steps.append(dt)
        if automatic:
            self.params["ParamEyeLOpen"] = (self.params["ParamEyeLOpen"] + dt) % 1.
        elif physics:
            self.params["Custom"] = (self.params["Custom"] + self.params["ParamEyeLOpen"] * dt) * .99

    def render(self, view):
        c = round(250 * self.params["ParamEyeLOpen"])
        return bytes([c, 17, 5, 255]) * view.width * view.height

    def close(self):
        self.closed = True


class Loopback:
    def __init__(self, info):
        self.backend = Simulated()
        self.renderer = Renderer(info, self.backend)
        self.pending = False

    def send(self, *request):
        assert not self.pending
        self.request = request
        self.pending = True

    def poll(self):
        self.pending = False
        return self.renderer.request(*self.request)

    def close(self):
        self.backend.close()
