#!/usr/bin/env python3
"""Builds reference_timeline.json from the steps.log of a finished single-image run.

The inference runs the same operations in the same order for every image, so the n-th
bootstrap/ReLU/convolution/downsample event of a live run corresponds to the n-th line of the
reference run. The page uses this to turn "events seen so far" into a progress percentage.

Usage: make_reference.py <steps.log> [output.json]
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "FHEBatchTest"))
import scenario_tools as st                                                    # noqa: E402

COUNTED = {"convolution", "bootstrap", "activation", "downsample"}


def main():
    steps = Path(sys.argv[1])
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).with_name("reference_timeline.json")
    events = [e for e in map(st.parse_trace, steps.read_text().splitlines()) if e]
    total = max(e["elapsed"] for e in events if e["name"] == "total_infer_command")
    counted = [round(e["elapsed"], 1) for e in events if e["kind"] in COUNTED]
    layers = {e["name"]: e["seconds"] for e in events if e["kind"] == "layer"}
    out.write_text(json.dumps({"source": steps.parent.name, "total_seconds": total, "counted_end_seconds": counted,
                               "layer_seconds": layers}, indent=1))
    print(f"{len(counted)} counted events, total {total} s -> {out}")


if __name__ == "__main__":
    main()
