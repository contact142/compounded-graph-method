#!/usr/bin/env python3
"""Close the loop: record each answer's outcome, then distil lessons.

This is the piece most setups omit. Graphify ships the primitives --
`save-result` writes a Q&A plus an outcome signal into graphify-out/memory/,
and `reflect` aggregates those signals into a deterministic lessons document.
Without this, every run starts cold and the graph never learns which paths were
dead ends.

Usage after a real piece of work, not before:

    tools/memory.py record --config config.json \\
        --question "what owns the desk service" \\
        --answer-file /tmp/answer.txt \\
        --outcome useful

    tools/memory.py reflect --config config.json

Outcomes are `useful`, `dead_end`, or `corrected`. Recording everything as
`useful` destroys the signal: a dead end recorded honestly is what stops the
next run walking the same path.

The lessons document is DERIVED. Never hand-edit it; record a corrected outcome
and re-reflect, so the record of having been wrong survives.
"""
import argparse, json, subprocess, sys
from pathlib import Path

DEFAULTS = {
    "graphify_bin": "graphify",
    "query_budget": 1500,
}


def mem_dir(cfg):
    return Path(cfg["work_root"]).expanduser() / "corpus/graphify-out/memory"


def record(cfg, a):
    text = Path(a.answer_file).read_text() if a.answer_file else (a.answer or "")
    if not text.strip():
        print("FAILED: refusing to record an empty answer")
        return 1
    d = mem_dir(cfg)
    d.mkdir(parents=True, exist_ok=True)
    cmd = [cfg["graphify_bin"], "save-result",
           "--question", a.question, "--answer", text,
           "--type", a.type, "--outcome", a.outcome, "--memory-dir", str(d)]
    if a.nodes:
        cmd += ["--nodes", *a.nodes]
    if a.correction:
        cmd += ["--correction", a.correction]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if r.returncode != 0:
        print(f"FAILED: save-result rc={r.returncode}\n{(r.stderr or r.stdout)[-400:]}")
        return r.returncode
    print(f"recorded outcome={a.outcome} type={a.type} -> {d}")
    return 0


def reflect(cfg, a):
    d = mem_dir(cfg)
    if not d.is_dir():
        print(f"DATA_UNAVAILABLE: no memory directory at {d}; nothing recorded yet")
        return 0                      # not an error: an empty loop is not a broken loop
    r = subprocess.run([cfg["graphify_bin"], "reflect", "--memory-dir", str(d)],
                       capture_output=True, text=True, timeout=600)
    print(r.stdout.strip() or "(reflect produced no output)")
    if r.returncode != 0:
        print(f"FAILED: reflect rc={r.returncode}\n{(r.stderr or '')[-400:]}")
    return r.returncode


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    rec = sub.add_parser("record", help="save one Q&A plus an honest outcome")
    rec.add_argument("--config", required=True)
    rec.add_argument("--question", required=True)
    rec.add_argument("--answer")
    rec.add_argument("--answer-file")
    rec.add_argument("--outcome", required=True,
                     choices=["useful", "dead_end", "corrected"])
    rec.add_argument("--type", default="query",
                     choices=["query", "path_query", "explain"])
    rec.add_argument("--nodes", nargs="*", default=[],
                     help="graph nodes the answer actually came from")
    rec.add_argument("--correction",
                     help="what the right answer was; use with --outcome corrected")

    ref = sub.add_parser("reflect", help="aggregate recorded outcomes into lessons")
    ref.add_argument("--config", required=True)

    a = ap.parse_args()
    cfg = {**DEFAULTS, **json.loads(Path(a.config).read_text())}
    return record(cfg, a) if a.cmd == "record" else reflect(cfg, a)


if __name__ == "__main__":
    raise SystemExit(main())
