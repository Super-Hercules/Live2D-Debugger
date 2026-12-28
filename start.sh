#!/usr/bin/env bash
set -eu

fail() {
    printf '%s\n' "$1" >&2
    exit 1
}

project=$(cd -- "$(dirname -- "$0")" && pwd -P)
config="$project/.live2d-python"

if [[ ${1:-} == --use-venv ]]; then
    [[ $# -le 2 ]] || fail '用法：./start.sh --use-venv [Python 3.12 虚拟环境目录]'
    venv=${2:-${VIRTUAL_ENV:-${CONDA_PREFIX:-}}}
    [[ -n $venv && -d $venv && $venv != *$'\n'* ]] ||
        fail '请激活 Live2D 的 Python 3.12 虚拟环境，或提供该环境根目录。'
    # Keep bin/python inside its virtual environment, even when it is a symlink.
    venv=$(cd -- "$venv" && pwd -P)
    python_bin="$venv/bin/python"
    [[ -x $python_bin && -f $python_bin ]] ||
        fail '该目录缺少可执行的 bin/python，未更改启动配置。'
    "$python_bin" -E -B -c 'import sys; from pathlib import Path; sys.exit(not (sys.version_info[:2] == (3, 12) and (sys.prefix != sys.base_prefix or (Path(sys.prefix) / "conda-meta").is_dir())))' \
        >/dev/null 2>&1 || fail '需要 Python 3.12 虚拟环境，未更改启动配置。'
    # Private, data-only configuration. Never source the path as shell code.
    umask 077
    tmp=$(mktemp "$config.XXXXXX" 2>/dev/null) || fail '无法在项目目录写入启动配置。'
    printf '%s\n' "$python_bin" > "$tmp"
    mv -fT -- "$tmp" "$config" 2>/dev/null || fail '无法更新启动配置。'
    echo '已绑定 Python 3.12 虚拟环境。运行 ./start.sh --doctor 检查依赖，./start.sh 启动。'
    if [[ -n ${LIVE2D_PYTHON:-} ]]; then
        echo '当前 LIVE2D_PYTHON 会覆盖绑定。使用绑定前请执行 unset LIVE2D_PYTHON。'
    fi
    exit 0
fi

if [[ -n ${LIVE2D_PYTHON:-} ]]; then
    python_bin=$LIVE2D_PYTHON
elif [[ -f $config ]]; then
    [[ ! -L $config && -r $config ]] || fail '本地启动配置不可用，请重新绑定。'
    IFS= read -r python_bin < "$config" || fail '启动配置为空，请重新绑定。'
    [[ $python_bin == /* ]] || fail '启动配置无效，请重新绑定。'
elif [[ -n ${VIRTUAL_ENV:-${CONDA_PREFIX:-}} ]]; then
    python_bin="${VIRTUAL_ENV:-${CONDA_PREFIX:-}}/bin/python"
else
    python_bin=python
fi
if [[ $python_bin != */* ]]; then
    python_bin=$(type -P -- "$python_bin") || fail '找不到 Python，请指定 LIVE2D_PYTHON。'
fi
[[ -f $python_bin && -x $python_bin ]] ||
    fail 'Python 不存在或不可执行，请重新绑定虚拟环境或检查 LIVE2D_PYTHON。'
[[ $python_bin == /* ]] || python_bin="$PWD/$python_bin"
if [[ $# == 1 && "$1" != /* && "$1" != -* ]]; then
    set -- "$PWD/$1"
elif [[ $# == 2 && "$1" == --check && "$2" != /* && "$2" != -* ]]; then
    set -- "$1" "$PWD/$2"
fi
cd -- "$project"
# Ignore inherited PYTHONPATH / PYTHONHOME to avoid mixing Python ABIs.
exec "$python_bin" -E -B -m debugger "$@"
