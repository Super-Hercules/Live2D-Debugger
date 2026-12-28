"""Check the selected interpreter without importing the SDK in the GUI process."""
from importlib import import_module, metadata, util
from importlib.machinery import PathFinder
from pathlib import Path
import os
import re
import sys

from .assets import Problem

PACKAGES = (
    ("PyQt6", "PyQt6.QtWidgets"),
    ("PyOpenGL", "OpenGL"),
    ("Pillow", "PIL.Image"),
    ("NumPy", "numpy"),
)


def version(package):
    try:
        value = metadata.version(package)
    except (OSError, ValueError, metadata.PackageNotFoundError):
        return ""
    # Ignore arbitrary local build suffixes and other non-version strings.
    return value if re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,3}", value) else ""


def has_local_module(name):
    directory = os.getenv("LIVE2D_RUNTIME")
    if directory and PathFinder.find_spec(name, [directory]) is not None:
        return True
    return util.find_spec(name) is not None


def gl_driver():
    return os.getenv("LIVE2D_GL") or ("pygame" if has_local_module("pygame") else "egl")


def has_runtime():
    return has_local_module("live2d")


def preflight(*, verbose=False, gui=False):
    """Collect all missing packages. The GUI can still inspect files without live2d."""
    python = ".".join(map(str, sys.version_info[:3]))
    environment = ("虚拟环境" if sys.prefix != sys.base_prefix else
                   "Conda/micromamba 环境" if (Path(sys.prefix) / "conda-meta").is_dir()
                   else "非虚拟环境")
    header = f"Python {python} · {environment} · 界面与渲染进程共用解释器"
    if verbose:
        print(header)
    missing = []
    for name, module in PACKAGES:
        try:
            import_module(module)
        except Exception:
            missing.append(name)
        else:
            if verbose:
                print(f"{name} {version(name)}  导入成功")
    if sys.version_info < (3, 11):
        missing.append("Python 3.11+")

    driver = gl_driver()
    if driver not in ("pygame", "egl"):
        missing.append("LIVE2D_GL（只支持 pygame 或 egl）")
    elif driver == "pygame" and not has_local_module("pygame"):
        missing.append("pygame-ce（已指定 pygame）")
    elif verbose:
        print("OpenGL 后端", driver, version("pygame-ce") if driver == "pygame" else "")
    runtime = has_runtime()
    if not runtime and not gui:
        missing.append("live2d-py")
    if verbose and runtime:
        print("live2d-py 模块可发现，实际加载请运行 ./start.sh --check 模型.model3.json")

    if missing:
        message = "缺失或无法导入：" + "、".join(missing)
        if not verbose:
            message = header + "\n" + message
        raise Problem(message + "\n请在同一个 Python 环境补齐依赖，或用 ./start.sh --use-venv 绑定已有的 3.12 虚拟环境。")
    if verbose:
        print("依赖检查通过。尚未创建图形上下文或渲染模型。")
