"""Host-only acceptance run, using exactly the application's native worker."""
from .assets import FPS, SAMPLE, inspect_model, require
from .engine import MANUAL, View
from .records import compare, new_record, save_pair, save_shot, save_trace, write_json
from .worker import Worker


def check(filename=SAMPLE):
    info = inspect_model(filename)
    worker = Worker(info)
    try:
        view = View()
        first = worker.call("load", view)
        meta, specs = first["meta"], first["specs"]
        require(first["shot"].visible, "初始帧完全透明，无法验收")
        folder = new_record("native")
        print(f"{meta['backend']} {meta['version']} · {meta['gl']} · {len(specs)} 个参数")
        print("outputs/" + folder.name)
        report = {}

        def run(command, value=None):
            shot = worker.call(command, view, value)["shot"]
            require(shot.visible, "读回了完全透明的帧，原生检查未完成")
            return shot

        def save(name, shot):
            save_shot(folder, name, shot, meta, "clear")
            return shot

        initial = save("initial", first["shot"])
        report["repeat_initial"] = compare(initial, save("repeat_initial", run("seek", 0)))
        if info.demo is not None:
            pair = worker.call("pair", view)
            shots = pair["first"], pair["shot"]
            require(all(s.visible for s in shots), "Demo 帧完全透明")
            report["demo_7_to_9"] = save_pair(folder, shots, meta, "clear")
            for second, original in zip((7, 9), shots):
                repeat = save(f"repeat_{second}", run("seek", second * FPS))
                report[f"repeat_{second}"] = compare(original, repeat)
            save_trace(folder, [s.state for s in shots], meta)
        else:
            save_trace(folder, [initial.state], meta)
        if info.motions:
            idle = next((i for i, clip in enumerate(info.motions) if clip.group == "Idle"), 0)
            idle_start = save("idle_start", run("select", idle))
            target = min(FPS, info.motions[idle].end)
            report["idle"] = compare(idle_start, save("idle_1", run("seek", target)))
        base = save("manual", run("select", MANUAL))
        for name, key, bound in (
            ("left_eye", "ParamEyeLOpen", "low"), ("right_eye", "ParamEyeROpen", "low"),
            ("mouth_open", "ParamMouthOpenY", "high"), ("mouth_form", "ParamMouthForm", "low"),
            ("gaze", "ParamEyeBallX", "high"), ("tilt", "ParamAngleZ", "high"),
            ("angle_x", "ParamAngleX", "high"), ("angle_y", "ParamAngleY", "high")
        ):
            if key not in specs:
                print(f"跳过 {key}：模型未提供此参数")
                continue
            changed = save(name, run("edit", {key: getattr(specs[key], bound)}))
            report[name] = compare(base, changed)
            run("reset", key)
        if meta["manual_physics"]:
            run("physics", True)
            if "ParamAngleZ" in specs:
                run("edit", {"ParamAngleZ": specs["ParamAngleZ"].high})
            save("physics", run("seek", FPS))
        write_json(folder / "report.json", report)
        for case, diff in report.items():
            print(f"{case}: {len(diff['output_delta'])} 项参数差异，{diff['changed_pixels']} 个像素不同")
        print("原生采集完成。请检查截图与同帧差异；像素变化不代表网格验收通过。")
    finally:
        worker.close()
