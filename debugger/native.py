"""Native resources belong exclusively to the render process' main thread."""
from importlib import import_module, metadata, util
import os
import re
import sys

from .assets import Problem, require
from .dependencies import gl_driver
from .engine import Parameter


class Surface:
    """Desktop OpenGL, with an RGBA target independent of the desktop scale."""
    def __init__(self):
        self.pg = self.egl = self.gl = None
        self.fbo = self.color = self.depth = 0
        self.size = None

    def open(self, driver):
        if driver == "egl":
            os.environ["PYOPENGL_PLATFORM"] = "egl"
            os.environ["EGL_PLATFORM"] = "surfaceless"
            from OpenGL import EGL as e
            self.egl = e
            self.display = d = e.eglGetDisplay(e.EGL_DEFAULT_DISPLAY)
            e.eglInitialize(d, None, None)
            e.eglBindAPI(e.EGL_OPENGL_API)
            attrs = (e.EGLint * 5)(e.EGL_SURFACE_TYPE, e.EGL_PBUFFER_BIT,
                                  e.EGL_RENDERABLE_TYPE, e.EGL_OPENGL_BIT, e.EGL_NONE)
            configs, count = (e.EGLConfig * 1)(), e.EGLint()
            e.eglChooseConfig(d, attrs, configs, 1, count)
            require(count.value, "找不到桌面 OpenGL EGL 配置")
            size = (e.EGLint * 5)(e.EGL_WIDTH, 16, e.EGL_HEIGHT, 16, e.EGL_NONE)
            self.buffer = e.eglCreatePbufferSurface(d, configs[0], size)
            self.context = e.eglCreateContext(d, configs[0], e.EGL_NO_CONTEXT, None)
            e.eglMakeCurrent(d, self.buffer, self.buffer, self.context)
        elif driver == "pygame":
            os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
            import pygame as pg
            self.pg = pg
            pg.display.init()
            pg.display.set_mode((32, 32), pg.OPENGL | pg.DOUBLEBUF | pg.HIDDEN)
        else:
            raise Problem("LIVE2D_GL 只支持 pygame 或 egl")
        from OpenGL import GL
        self.gl = GL
        require(GL.glGetString(GL.GL_VERSION), "没有当前 OpenGL 上下文")

    def bind(self, view):
        g = self.gl
        w, h = view.width, view.height
        if not self.fbo:
            self.fbo = g.glGenFramebuffers(1)
            self.color, self.depth = g.glGenRenderbuffers(2)
        g.glBindFramebuffer(g.GL_FRAMEBUFFER, self.fbo)
        if (w, h) != self.size:
            for buffer, fmt, attachment in (
                (self.color, g.GL_RGBA8, g.GL_COLOR_ATTACHMENT0),
                (self.depth, g.GL_DEPTH24_STENCIL8, g.GL_DEPTH_STENCIL_ATTACHMENT)
            ):
                g.glBindRenderbuffer(g.GL_RENDERBUFFER, buffer)
                g.glRenderbufferStorage(g.GL_RENDERBUFFER, fmt, w, h)
                g.glFramebufferRenderbuffer(g.GL_FRAMEBUFFER, attachment, g.GL_RENDERBUFFER, buffer)
            require(g.glCheckFramebufferStatus(g.GL_FRAMEBUFFER) == g.GL_FRAMEBUFFER_COMPLETE,
                    "OpenGL 帧缓冲不完整")
            self.size = (w, h)
        g.glDisable(g.GL_SCISSOR_TEST)
        g.glColorMask(True, True, True, True)
        g.glViewport(*view.viewport())

    def pixels(self):
        g = self.gl
        g.glBindFramebuffer(g.GL_FRAMEBUFFER, self.fbo)
        g.glReadBuffer(g.GL_COLOR_ATTACHMENT0)
        g.glPixelStorei(g.GL_PACK_ALIGNMENT, 1)
        return g.glReadPixels(0, 0, *self.size, g.GL_RGBA, g.GL_UNSIGNED_BYTE)

    def close(self):
        try:
            if self.fbo:
                self.gl.glDeleteRenderbuffers(2, [self.color, self.depth])
                self.gl.glDeleteFramebuffers(1, [self.fbo])
                self.fbo = 0
        finally:
            if self.pg:
                self.pg.quit()
            if self.egl and hasattr(self, "display"):
                e, d = self.egl, self.display
                e.eglMakeCurrent(d, e.EGL_NO_SURFACE, e.EGL_NO_SURFACE, e.EGL_NO_CONTEXT)
                if hasattr(self, "context"):
                    e.eglDestroyContext(d, self.context)
                if hasattr(self, "buffer"):
                    e.eglDestroySurface(d, self.buffer)
                e.eglTerminate(d)


def check_api(obj, names):
    for name in names.split():
        require(callable(getattr(obj, name, None)), f"运行库缺少 {name}，请检查 live2d-py 版本")


class Native:
    name = "live2d-py"

    def __init__(self, info):
        self.info = info
        self.surface = Surface()
        self.model = self.lib = None
        self.stage = "运行库初始化"
        self.size = None

    def open(self):
        directory = os.getenv("LIVE2D_RUNTIME")
        if directory:
            sys.path.insert(0, directory)
        require(util.find_spec("live2d") is not None,
                "未找到 live2d-py。请设置 LIVE2D_RUNTIME 或选择已安装运行库的 Python。")
        self.driver = gl_driver()
        lib = import_module("live2d")
        check_api(lib, "init glInit Model clearBuffer dispose")
        lib.init()
        self.lib = lib
        self.stage = "OpenGL 上下文初始化"
        self.surface.open(self.driver)
        self.stage = "运行库 glInit"
        require(lib.glInit() is not False, "运行库 glInit 失败，请检查图形驱动")
        try:
            version = metadata.version("live2d-py")
        except metadata.PackageNotFoundError:
            version = str(getattr(lib, "__version__", ""))
        self.version = version if re.fullmatch(r"\d+(?:\.\d+){1,3}", version) else "未知"

    def restart(self, clip):
        self.stage = "原生模型加载"
        self.model = None  # release previous model while its GL context is current
        self.model = m = self.lib.Model()
        check_api(m, "LoadModelJson Resize GetParamIds GetParamMinById GetParamMaxById "
                  "GetParamDefaultById GetParamValueById SetParamById StopAllMotions Draw")
        require(m.LoadModelJson(str(self.info.path)) is not False, "运行库拒绝加载模型")
        if self.size is not None:
            m.Resize(*self.size)
        self.can_physics = self.info.physics and callable(getattr(m, "UpdatePhysics", None))
        self.auto_disabled = []
        for name in ("SetAutoBlink", "SetAutoBreath"):
            setter = getattr(m, name, None)
            if callable(setter) and setter(False) is not False:
                self.auto_disabled.append(name)
        self.stage = "读取真实参数"
        m.StopAllMotions()
        self.ids = tuple(m.GetParamIds())
        require(all(isinstance(k, str) and k for k in self.ids)
                and len(set(self.ids)) == len(self.ids), "运行库参数 ID 无效")
        specs = {key: Parameter(float(m.GetParamMinById(key)),
                                float(m.GetParamDefaultById(key)),
                                float(m.GetParamMaxById(key))) for key in self.ids}
        self.write({key: s.default for key, s in specs.items()})
        if clip:
            self.stage = "启动动作"
            check_api(m, "StartMotion Update")
            require(m.StartMotion(clip.group, clip.index, 3) is not False, "运行库拒绝启动动作")
        return specs

    def read(self):
        self.stage = "读回参数"
        return {k: float(self.model.GetParamValueById(k)) for k in self.ids}

    def write(self, changes):
        self.stage = "写入参数"
        for key, value in changes.items():
            self.model.SetParamById(key, value)

    def advance(self, automatic, physics, dt):
        self.stage = "固定步长更新"
        if automatic:
            self.model.Update(dt)
        elif physics:
            self.model.UpdatePhysics(dt)

    def render(self, view):
        self.stage = "绘制模型与读回像素"
        if self.size != (view.width, view.height):
            self.size = (view.width, view.height)
            self.model.Resize(*self.size)
        self.surface.bind(view)
        self.lib.clearBuffer(0., 0., 0., 0.)
        self.model.Draw()
        return self.surface.pixels()

    def close(self):
        self.model = None
        try:
            if self.lib is not None:
                self.lib.dispose()
                self.lib = None
        finally:
            self.surface.close()
