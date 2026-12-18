#!/usr/bin/env python3
"""Measure the A/B on YOUR estate. Do not trust anyone else's numbers.

Runs each configured question against the broad graph and the organized graph as
real subprocesses, recording wall time, peak RSS and answer size per arm.

Honesty rules baked in:
  * Reports the MEDIAN, and shows every individual run including outliers. The
    first query against a graph is usually a cold-start outlier; it stays in the
    record rather than being discarded.
  * Reports answer SIZE per arm, because retrieval speed and answer size are
    different questions. This method speeds up retrieval; it does not by itself
    reduce tokens, and this tool will not let you claim it does.
  * If either graph is missing it says so and exits, rather than reporting a
    one-sided win.
"""
import argparse, json, resource, statistics, subprocess, sys, time
from pathlib import Path


DEFAULTS = {
    "markers": ["README.md", "AGENTS.md", "package.json", "pyproject.toml", "Cargo.toml"],
    "skip_dirs": ["node_modules", ".venv", "venv", "vendor", "dist", "build",
                  ".next", "target", "__pycache__", ".git"],
    "max_depth": 4,
    "archive_markers": ["archive", "deprecated", "old", "backup"],
    "bounded_components": {},
    "remote_aliases": {},
    "collapse_guard": {"min_previous": 5, "max_drop_ratio": 0.5},
    "query_budget": 1500,
    "verify_queries": [],
}


def run_query(gbin, question, graph, budget):
    before = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    t0 = time.time()
    p = subprocess.run([gbin, "query", question, "--graph", str(graph),
                        "--budget", str(budget)],
                       capture_output=True, text=True, timeout=900)
    wall = time.time() - t0
    after = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    return {"wall_s": round(wall, 3),
            "peak_rss_kb": max(0, after - before) or after,
            "answer_bytes": len(p.stdout or ""),
            "rc": p.returncode}


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True)
    ap.add_argument("--broad-graph", help="Graph built by crawling everything (the baseline).")
    a = ap.parse_args()
    cfg = json.loads(Path(a.config).read_text())
    cfg = {**DEFAULTS, **cfg}
    work = Path(cfg["work_root"]).expanduser()
    gbin = cfg.get("graphify_bin", "graphify")
    budget = cfg.get("verify_budget", 1500)

    organized = work / "corpus" / "graphify-out" / "graph.json"
    if not organized.is_file():
        print(f"FAILED: organized graph missing at {organized}; run tools/build.py")
        return 1
    broad = Path(a.broad_graph).expanduser() if a.broad_graph else None
    if broad and not broad.is_file():
        print(f"FAILED: --broad-graph {broad} not found")
        return 1
    if not broad:
        print("NOTE: no --broad-graph given, so this run measures the organized")
        print("      graph ONLY and proves no comparative gain. Point --broad-graph")
        print("      at a graph built over your whole tree for a real A/B.\n")

    arms = {"organized": organized}
    if broad:
        arms["broad"] = broad
    results = {k: [] for k in arms}
    for name, graph in arms.items():
        size = graph.stat().st_size
        print(f"=== {name}: {size:,} bytes ===")
        for q in cfg["verify_queries"]:
            r = run_query(gbin, q, graph, budget)
            r["question"] = q
            results[name].append(r)
            flag = "  [rc!=0]" if r["rc"] else ""
            print(f"  {r['wall_s']:>8.3f}s  {r['peak_rss_kb']:>9,}KB  "
                  f"{r['answer_bytes']:>7,}B  {q[:48]}{flag}")

    print("\n=== medians ===")
    summary = {}
    for name, rows in results.items():
        ok = [r for r in rows if r["rc"] == 0] or rows
        summary[name] = {
            "graph_bytes": arms[name].stat().st_size,
            "median_wall_s": round(statistics.median(r["wall_s"] for r in ok), 3),
            "median_peak_rss_kb": int(statistics.median(r["peak_rss_kb"] for r in ok)),
            "median_answer_bytes": int(statistics.median(r["answer_bytes"] for r in ok)),
            "runs": rows,
        }
        s = summary[name]
        print(f"  {name:<10} wall {s['median_wall_s']:>8.3f}s  "
              f"rss {s['median_peak_rss_kb']:>9,}KB  answer {s['median_answer_bytes']:>7,}B")

    if "broad" in summary:
        b, o = summary["broad"], summary["organized"]
        sp = b["median_wall_s"] / o["median_wall_s"] if o["median_wall_s"] else 0
        mem = b["median_peak_rss_kb"] / o["median_peak_rss_kb"] if o["median_peak_rss_kb"] else 0
        sz = b["graph_bytes"] / o["graph_bytes"] if o["graph_bytes"] else 0
        print(f"\n  speedup {sp:.1f}x | memory {mem:.1f}x smaller | graph {sz:.1f}x smaller")
        ar = o["median_answer_bytes"] / b["median_answer_bytes"] if b["median_answer_bytes"] else 0
        print(f"  answer size organized/broad = {ar:.2f}x "
              f"-- NOT a token saving claim; measure your own agent runs for that")
        summary["ratios"] = {"speedup": round(sp, 2), "memory": round(mem, 2),
                             "graph_size": round(sz, 2), "answer_size": round(ar, 2)}

    out = work / "verify_result.json"
    out.write_text(json.dumps({"at": time.time(), "budget": budget,
                               "summary": summary}, indent=2) + "\n")
    print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
