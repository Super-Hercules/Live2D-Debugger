import sys

from .assets import SAMPLE, Problem


HELP = """./start.sh [模型.model3.json]   启动桌面调试器
./start.sh --use-venv [目录]    绑定 Python 3.12 虚拟环境，默认使用已激活的环境
./start.sh --doctor            检查当前解释器与依赖
./start.sh --check [模型.model3.json]  原生渲染诊断（无本地样例时必须提供模型）"""


def main():
    args = sys.argv[1:]
    if args in (["--help"], ["-h"]):
        print(HELP)
        return 0
    checking = bool(args and args[0] == "--check")
    if (len(args) > (2 if checking else 1)
            or (args and args[0].startswith("-") and args[0] not in ("--doctor", "--check"))
            or (checking and len(args) == 2 and args[1].startswith("-"))):
        raise Problem("参数无效。\n" + HELP)
    from .dependencies import preflight
    if args == ["--doctor"]:
        preflight(verbose=True)
        return 0
    if checking:
        preflight()
        from .probe import check
        if len(args) == 1 and not SAMPLE.is_file():
            raise Problem("请指定本地模型：./start.sh --check /路径/角色.model3.json")
        check(args[1] if len(args) == 2 else SAMPLE)
        return 0
    preflight(gui=True)
    from .gui import launch
    return launch(args[0] if args else (SAMPLE if SAMPLE.is_file() else None))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Problem as error:
        sys.stdout.flush()
        print(str(error), file=sys.stderr)
    except ImportError:
        print("导入失败，请运行 ./start.sh --doctor 检查当前环境。", file=sys.stderr)
    except Exception:
        print("启动或采集失败。请检查模型、图形环境和 outputs 目录权限。", file=sys.stderr)
    sys.exit(1)
