"""One outstanding request at a time. SDK faults cannot take down Qt."""
from contextlib import closing
from dataclasses import asdict
import multiprocessing
import os
import time

from .assets import FPS, Problem, require
from .engine import Session
from .records import Shot, new_record, save_trace, utc


class Renderer:
    def __init__(self, info, backend):
        self.session = s = Session(info, backend)
        self.meta = dict(backend=backend.name, version=backend.version, gl=backend.driver,
                         moc_sha256=info.moc_hash, auto_disabled=backend.auto_disabled,
                         manual_physics=backend.can_physics,
                         parameters={key: asdict(p) for key, p in s.specs.items()})

    def capture(self, view):
        s = self.session
        pixels = s.backend.render(view)
        return Shot(s.snapshot(), view, pixels, utc())

    def request(self, action, view, value=None):
        s = self.session
        result = {}
        if action == "load":
            result.update(meta=self.meta, specs=s.specs)
        elif action == "select":
            s.select(value)
        elif action == "step":
            s.step()
        elif action == "seek":
            s.seek(value)
        elif action == "edit":
            s.edit(value)
        elif action == "reset":
            s.reset(value)
        elif action == "physics":
            s.set_physics(value)
        elif action == "range":
            try:
                folder = new_record("range")
                with closing(s.trace(*value)) as states:
                    save_trace(folder, states, self.meta)
                result["folder"] = folder.name
            except OSError:
                result["warning"] = "轨迹写入失败，请检查 outputs 可用空间和权限"
        elif action == "pair":
            require(s.info.demo is not None, "没有长度足够的 Demo 动作")
            s.select(s.info.demo)
            s.seek(7 * FPS)
            result["first"] = self.capture(view)
            s.seek(9 * FPS)
        elif action != "view":
            raise Problem("未知渲染请求")
        result["shot"] = self.capture(view)
        return result


def _serve(pipe, info):
    # Native extensions may print absolute paths or abort. Never forward their logs.
    with open(os.devnull, "wb") as sink:
        for fd in (1, 2):
            os.dup2(sink.fileno(), fd)
    from .native import Native
    backend = Native(info)
    try:
        backend.open()
        renderer = Renderer(info, backend)
        while True:
            request = pipe.recv()
            if request is None:
                break
            pipe.send(renderer.request(*request))
    except (EOFError, BrokenPipeError):
        pass
    except Problem as error:
        pipe.send({"error": str(error)})
    except Exception:
        pipe.send({"error": backend.stage + "失败，请核对 Python 版本、原生依赖及 OpenGL 支持。"})
    finally:
        backend.close()
        pipe.close()


class Worker:
    def __init__(self, info):
        ctx = multiprocessing.get_context("spawn")
        self.pipe, child = ctx.Pipe()
        self.process = ctx.Process(target=_serve, args=(child, info), daemon=True)
        self.process.start()
        child.close()
        self.pending = False

    def send(self, action, view, value=None):
        require(not self.pending, "请等待上一个操作完成")
        try:
            self.pipe.send((action, view, value))
        except (OSError, EOFError):
            raise Problem("渲染进程已退出，请重新加载") from None
        self.pending = True
        self.deadline = time.monotonic() + 120

    def poll(self, wait=0):
        if not self.pending:
            return None
        try:
            if not self.pipe.poll(wait):
                require(time.monotonic() < self.deadline, "渲染等待超时，请重新加载")
                return None
            result = self.pipe.recv()
        except (OSError, EOFError):
            raise Problem("原生渲染进程异常退出，请检查模型、驱动及运行库版本") from None
        self.pending = False
        if "error" in result:
            raise Problem(result["error"])
        return result

    def call(self, *request):
        self.send(*request)
        while (result := self.poll(.2)) is None:
            pass
        return result

    def close(self):
        if self.pipe.closed:
            return
        try:
            self.pipe.send(None)
            if self.pending and self.pipe.poll(.2):
                self.pipe.recv()
        except (OSError, EOFError):
            pass
        self.pipe.close()
        self.process.join(.6)
        if self.process.is_alive():
            self.process.terminate()
            self.process.join(1)
        if self.process.is_alive():
            self.process.kill()
            self.process.join()
        self.process.close()
