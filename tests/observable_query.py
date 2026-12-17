"""Check the example, early completion, and external factory diagnostics."""

import json
import subprocess
import sys
from pathlib import Path

compiler, simulator, output = map(Path, sys.argv[1:])
example = Path(__file__).resolve().parents[1] / "examples/observable-query/run.py"
subprocess.run(
    [sys.executable, example, "--compiler", compiler, "--sim", simulator, "--output", output],
    check=True,
)
run = json.loads((output / "mock.json").read_text())
run["decoding"]["external"]["options"]["branch_latency"] = 1
run["trace"] = "early.trace.jsonl"
run["summary"] = "early.summary.json"
run["memory_dump"] = "early.memory.bin"
config = output / "early.json"
config.write_text(json.dumps(run))
subprocess.run([simulator, "--config", config], check=True)
events = [json.loads(line) for line in (output / run["trace"]).read_text().splitlines()]
query, response, consumed = [e for e in events if e.get("decoder", {}).get("observable") == 7]
assert query["kind"] == "DecoderQuerySubmitted"
assert response["kind"] == "DecoderResultReturned"
assert query["tick"] == response["tick"] < consumed["tick"]

# A missing factory must produce a diagnostic before the Python interpreter exits.
run["decoding"]["external"]["factory"] = "example_decoder:Missing"
invalid = output / "invalid.json"
invalid.write_text(json.dumps(run))
failed = subprocess.run([simulator, "--config", invalid], text=True, capture_output=True)
assert failed.returncode == 2 and "Missing" in failed.stderr, failed.stderr
