"""Compile a feedback branch and check the dependency metadata, output and response timing."""

import argparse
import json
import struct
import subprocess
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True)
    parser.add_argument("--sim", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    source = Path(__file__).resolve().parent
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    elf = output / "feedback.elf"
    subprocess.run(
        [args.compiler, source / "feedback.ll", "--target", source / "target.json", "-o", elf],
        check=True,
    )
    manifest = json.loads(elf.with_suffix(".manifest.json").read_text())
    run = json.loads(elf.with_suffix(".run.json").read_text())
    assert manifest["decoding"] == run["decoding"]
    packet, first, last = run["decoding"]["external"]["sites"]
    assert packet["packet"] == 11 and first["observable"] == 7 and last["observable"] == 8
    assert any(c["kind"] == "branch" and len(c["successors"]) == 2 for c in first["consumers"])
    assert [c["kind"] for c in last["consumers"]] == ["__quantum__rt__bool_record_output"]
    run.update(python_path=str(source), outcomes=[True, False])
    config = output / "mock.json"
    config.write_text(json.dumps(run, indent=2))
    subprocess.run([args.sim, "--config", config], check=True)
    memory = (output / run["memory_dump"]).read_bytes()
    buffer = manifest["output_buffer"]
    assert struct.unpack_from("<I", memory, buffer["count_address"])[0] == 2
    assert struct.unpack_from("<II", memory, buffer["data_address"]) == (1, 0)
    trace = [json.loads(line) for line in (output / run["trace"]).read_text().splitlines()]
    queries = [e for e in trace if e["kind"] == "DecoderQuerySubmitted"]
    results = [e for e in trace if e["kind"] == "DecoderResultReturned"]
    (sent,) = [e for e in trace if e["kind"] == "DecoderRequestSubmitted"]
    assert [q["decoder"]["observable"] for q in queries] == [7, 8]
    assert all(e["decoder"]["instance"] == 4294967297 for e in [sent, *queries, *results])
    assert [r["id"] for r in results] == [q["id"] for q in queries]
    for result, query, delay in zip(results, queries, (2000, 60000), strict=True):
        assert result["tick"] == max(sent["tick"] + delay, query["tick"])
    assert results[0]["tick"] < queries[1]["tick"] < results[1]["tick"]
    (gate,) = [e for e in trace if e["kind"] == "OperationStart" and e["operation"] == "x"]
    assert results[0]["tick"] < gate["tick"] < results[1]["tick"]
    print("Verified observable feedback and independent response times.")


if __name__ == "__main__":
    main()
