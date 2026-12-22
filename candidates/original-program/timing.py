"""Host and device attribution for separate, instrumented builds."""

import json


def profile_builds(program, root, report):
    profiles = report["timing"] = {}
    diagnostic = dict(report, config=dict(report["config"], artifact_clock=True))
    for name, spec in program.VARIANTS.items():
        if not spec[2]:
            continue
        tag = "clock-" + name
        with program.session(root, diagnostic, tag, [spec]) as state:
            sample = program.attempt(root, diagnostic, tag, spec, state)
        d = root / "attempts" / tag
        times = program.read(d / "arrivals.json")
        events = map(json.loads, (d / "cargo.out").read_bytes().splitlines())
        artifacts = {
            event["target"]["name"].replace("-", "_"): t
            for t, event in zip(times, events, strict=True)
            if event["reason"] == "compiler-artifact" and not event["fresh"]
        }
        begin = sample["start_ns"]
        end = begin + sample["elapsed_ns"]
        dispatch = sample["dispatch"]
        program.require(
            artifacts.keys() == dispatch.keys() == program.cargo.UNITS, artifacts
        )
        program.require(
            all(begin <= dispatch[k] <= t <= end for k, t in artifacts.items()),
            artifacts,
        )
        passes = [
            json.loads(line[6:])
            for line in (d / "program.err").read_text().splitlines()
            if line.startswith("time: {")
        ]
        (link,) = [p["time"] * 1e6 for p in passes if p["pass"] == "run_linker"]
        call = sample["program"]
        row = profiles[name] = dict(
            tag=tag,
            dispatch_ns=dispatch,
            artifact_observed_ns=artifacts,
            passes=passes,
            consumer_us=(call["end_ns"] - call["start_ns"]) / 1000,
            linker_us=link,
            through_exit_us=(end - dispatch["compiler"]) / 1000,
        )
        if spec[2] == "native":
            request = sample["physical"]
            row.update(
                before_send_us=request["sent"] - call["start_ns"] / 1000,
                request_us=request["complete"] - request["sent"],
                after_compute_including_reply_and_link_us=call["end_ns"] / 1000
                - request["complete"],
            )
            program.require(
                0 < link <= row["after_compute_including_reply_and_link_us"], row
            )
        program.write(d / "timing.json", row)
