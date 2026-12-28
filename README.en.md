# Live2D Debugger

[汉文](README.md) ｜ **English**

**A local, read-only Live2D Cubism model debugger for Linux.**

> **AIGC disclosure / AI-generated project**
>
> This project was specified and directed by a human maintainer. Its source code and documentation were primarily generated and iterated by generative AI. Native rendering on Linux and automated tests have been performed; defects may remain. Feedback and contributions are welcome.

Inspect exported Live2D models rather than authoring or modifying them. Reproduce issues with eyelids, mouth shapes, head angles, hair seams, and physics using actual runtime parameters, frame-by-frame playback, image comparisons, and parameter traces.

**Quick navigation:** [Features](#features) · [Supported platforms](#supported-platforms) · [Installation](#installation-and-launch) · [Quick start](#quick-start) · [Diagnostics](#diagnostics-and-troubleshooting) · [Development and testing](#development-and-testing) · [Limitations](#current-limitations) · [License](#license-and-third-party-components)

## Features

- **Model preview:** Open or drag a `.model3.json` file. Validate its references, then render through the native live2d-py runtime. Zoom, pan, fit the canvas, and choose a transparent, checkerboard, dark, or light background.
- **Precise parameter control:** Read actual parameter IDs, ranges, defaults, and current values from the runtime. Search and filter by group, enter numerical values, reset individual parameters, and quickly inspect blinking, mouth opening, and head angles with presets.
- **Motions and timeline:** List motions, play, pause, step forward or backward, and seek to a time. Manual mode is separate; manual physics is available where supported by the runtime.
- **Visual comparison:** Capture a baseline frame and compare raw RGBA pixels and runtime parameter readbacks with a later frame.
- **Evidence export:** Save a screenshot with the matching parameters, capture time, and view. Export a range of frames to JSON and CSV. Open the output directory from the UI.
- **Read-only workflow:** Model files are read, not edited. No account, telemetry, or online generation service is required.

## Supported platforms

| Item | Details |
| --- | --- |
| Operating system | Linux (tested on Arch Linux x86_64 / KDE) |
| Python | CPython 3.12 recommended; the native dependency requires 3.11 or later; other versions have not been extensively tested |
| Models | Cubism 3-format `.model3.json` and compatible Cubism 3+ exports |
| Graphics | Desktop OpenGL; Pygame hidden window by default, with EGL available |
| Interface | PyQt6, Simplified Chinese |
| Other systems | No Windows, macOS, or mobile ports are maintained at present |

The repository does **not** include real Live2D models, character assets, the Cubism SDK, or Core binaries. Supply a model you are authorized to use and a compatible native runtime.

## Installation and launch

### 1. Prepare the environment

A working Python 3.12 environment, Linux graphics drivers, and desktop OpenGL are required. You may use an existing venv, Conda, or micromamba environment. If Python is unavailable, install it through your distribution or environment manager first.

From the root directory of the downloaded or cloned project:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

`requirements.txt` pins the tested GUI and graphics dependencies. It intentionally excludes the Live2D native runtime. Consult the [live2d-py project](https://github.com/EasyLive2D/live2d-py) for installation and licensing requirements applicable to your platform (API version 1.1.1 was tested).

If the published Linux wheel and its applicable licenses are suitable, install it into the same environment:

```bash
python -m pip install live2d-py==1.1.1
```

An independently configured runtime directory can also be used; see the environment variables below. Do not mix native extensions built for incompatible Python ABIs.

### 2. Bind the environment and check dependencies

```bash
chmod +x start.sh
./start.sh --use-venv .venv
./start.sh --doctor
```

If you already have a Python 3.12 virtual environment, replace `.venv` with its root directory. The local `.live2d-python` file stores only the interpreter path.

`--doctor` verifies imports and runtime discovery. It does not create an OpenGL context or render a model.

### 3. Open a model

```bash
./start.sh
# Or specify a model when launching:
./start.sh "/path/to/character.model3.json"
```

A fresh public checkout opens an empty model selection screen. Drag a model JSON into the window or click Open Model (打开模型). Keep the model's MOC, textures, physics, motions, and other assets in their original relative directories.

The launcher does not automatically install packages or download models. Without a native runtime, the application can still inspect model files, but will not display a fake model or editable simulated parameters.

## Quick start

1. **Head angles:** Open a model in manual mode. Choose the minimum or maximum X/Y/Z angle from the Quick Pose (快速姿态) menu. Only presets for existing standard parameter IDs are shown; the direction depends on the model.
2. **Eyes and mouth:** Choose half-closed, closed, half-open, or fully open presets, or adjust the left and right eyelid and mouth parameters individually. A quick pose restores other parameters at the current frame to their defaults without clearing edits recorded at other frames.
3. **Verify a change:** Return to the default pose, set it as the baseline, change a parameter, and compare. Keep window size, zoom, and pan unchanged for a precise comparison.
4. **Inspect motions:** Select a motion in the dropdown, play or pause, and seek to a specific time. Runtime parameters are read-only during motion playback to avoid overwriting SDK motion results.
5. **Capture evidence:** Click Screenshot Record (截图记录) or Export Trace (导出轨迹). Use Record Directory (记录目录) to locate the images and parameter files.

| Shortcut | Action |
| --- | --- |
| Ctrl + O | Open a model |
| Space | Play / pause |
| Ctrl + ← / → | Previous / next frame |
| Ctrl + S | Save the current frame and parameters |
| Mouse wheel / left drag / double-click canvas | Zoom / pan / fit |

### Records and reproducibility

Records are written into separate UTC-timestamped subdirectories under `outputs/`, not into the model directory.

| File | Contents |
| --- | --- |
| `frame.png` | Canvas screenshot; transparent background preserves alpha |
| `frame.json` | Frame, time, input and readback parameters, background, view, runtime, and MOC SHA256 |
| `trace.json`, `trace.csv`, `manifest.json` | Continuous frame samples and capture environment; the manifest is written only after a complete export |
| `before.*`, `after.*`, `difference.json` | Baseline and target raw pixel/parameter differences |

The model is updated with fixed 60 Hz simulation steps. Frame 0 is the loaded initial state. Seeking reloads and replays from the beginning instead of manipulating the runtime's internal clock. Range exports include both endpoints and restore the original frame afterward. Performance and internal runtime state can still affect repeatability.

If the model includes a first `Demo` motion lasting at least nine seconds, an optional 7 s / 9 s comparison shortcut is available. It is a convenience for inspecting specific times, not a requirement for normal models.

**Important:** A parameter's existence, a change in its value, a change in rendered pixels, and a correct mesh deformation are different levels of evidence. The debugger exposes and records actual output; it does not automatically judge model rigging quality.

## Diagnostics and troubleshooting

```bash
./start.sh --doctor
./start.sh --check "/path/to/character.model3.json"
```

The second command uses the same native rendering worker without opening the interactive UI. It captures visible frames, repeated poses after reloading, and supported standard facial and angle parameters. Missing standard IDs, Demo motions, or motions are skipped rather than assumed to exist. A successful exit means capture completed; screenshots still require visual review.

| Environment variable | Purpose |
| --- | --- |
| `LIVE2D_PYTHON` | Temporarily select an interpreter, taking precedence over the saved binding |
| `LIVE2D_RUNTIME` | Local native runtime directory matching the Python ABI; unset if installed in the environment |
| `LIVE2D_GL` | Select `pygame` or `egl` |
| `SDL_VIDEODRIVER` | Pygame/SDL video backend; try `x11` when using XWayland |

- **Missing dependencies:** Activate the correct environment, install missing packages, and run `--doctor`. Do not concatenate paths to different Python ABI environments.
- **OpenGL initialization fails:** Verify the graphics drivers and desktop session; compare `LIVE2D_GL=pygame ./start.sh` and `LIVE2D_GL=egl ./start.sh`. EGL requires support for headless desktop OpenGL.
- **Model validation fails:** Check that referenced files are inside the model directory, readable, complete, and that textures are valid PNGs. Remote references and symlinked files are not supported.
- **Native loading fails:** Check runtime/model compatibility. Rendering runs in an independent child process, and crashes or timeouts produce a reloadable error. This is not a security sandbox; open only trusted models.
- **A slider has no visible effect:** A runtime value change does not necessarily produce a valid mesh deformation. Inspect the model's parameter bindings, deformers, and layers.
- **FPS is 0:** While paused and unchanged, there may be no new frames to render. This is normal and does not indicate a GPU fault.

## Development and testing

```bash
source .venv/bin/activate
python -B -m unittest discover -v
QT_SCALE_FACTOR=1.5 python -B -m unittest discover -v
```

The standard tests use temporary directories, generated structural test data, and explicitly marked simulated backends, not real character assets. The EGL test creates a real OpenGL framebuffer and verifies readback using known color blocks; it is not native Cubism model rendering. An optional private native regression-fixture test is skipped in the public repository.

```text
Live2D-Debugger/
├── debugger/
│   ├── assets.py          # Model reference validation
│   ├── engine.py          # Fixed stepping, parameters and quick poses
│   ├── native.py          # live2d-py / OpenGL rendering
│   ├── worker.py          # Isolated rendering process
│   ├── gui.py             # Qt interface and interaction
│   ├── widgets.py         # Canvas and parameter widgets
│   ├── records.py         # Screenshots, comparisons and traces
│   └── probe.py           # Native diagnostic entry point
├── tests/                 # Structural, simulated, and GL tests
├── requirements.txt
├── start.sh
├── README.md
├── README.en.md
└── LICENSE
```

## Current limitations

- Not a replacement for Cubism Editor. It does not provide mesh editing, rigging, physics authoring, or face tracking.
- Expression files are validated, but standalone expression playback and motion-associated audio are not supported.
- No real-time mesh vertex or deformer probe. Pixel differences cannot establish correct mesh deformation.
- The interface is in Chinese. Compatibility with additional distributions and architectures needs further testing.

## License and third-party components

- [PyQt6](https://riverbankcomputing.com/software/pyqt): GNU GPL v3 or commercial license.
- [live2d-py](https://github.com/EasyLive2D/live2d-py): MIT-licensed project source; the native Cubism Core and SDK have separate license requirements.
- [Live2D Cubism Core](https://docs.live2d.com/en/cubism-sdk-manual/cubism-core/) and [SDK Release License](https://www.live2d.com/en/sdk/license/): verify applicable terms before distribution or commercial release. This repository does not bundle the SDK, Core, third-party models, or their binaries.

The project's original source code and documentation are available under the [MIT License](LICENSE), which permits use, modification, and redistribution subject to retention of the copyright and license notices. The license does not cover separately supplied models, assets, native runtimes, or other third-party material.

MIT is compatible with GPL v3, but does not remove PyQt6's GPL v3 or commercial licensing obligations. Distribution of a combined program with GPL-licensed PyQt6 must satisfy applicable GPL v3 requirements. Distribution outside those terms requires an appropriate commercial license or replacement dependency. The Cubism SDK remains subject to its own independent licensing terms.

Live2D and Cubism are marks of their respective rights holders. This independent third-party tool is not affiliated with Live2D.
