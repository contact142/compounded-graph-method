#!/usr/bin/env python3
"""Measure the CONTEXT COST of answering questions on a large chaotic estate.

Why this exists
---------------
An earlier attempt measured answer sizes at a fixed retrieval budget and found
them comparable, concluding "no token saving". That measured the wrong thing: a
fixed budget pins output size by construction, so the comparison could only ever
come out flat.

What a cold agent actually spends tokens on is **what it must read before it can
answer**. Three arms, same questions, token-count everything each arm loads:

  A  unstructured : read the raw source tree until a budget is exhausted
                    (no graph, no router -- the honest "big and chaotic" floor)
  B  broad-graph  : query one graph built over the whole estate
  C  router+graph    : read the context router (L0 then L1), follow ONE pointer, then
                    query the organized graph -- stop when sufficient

Tokens are counted with the same tokenizer for every arm. If no tokenizer is
installed the run reports DATA_UNAVAILABLE for token counts and still reports
bytes, rather than silently substituting a chars/4 guess as if it were measured.

This script proves nothing on its own: it prints YOUR three numbers. A gain on
our estate is not a gain on yours.
"""
import argparse, json, os, subprocess, sys, time
from pathlib import Path

SKIP = {".git", "node_modules", ".venv", "venv", "vendor", "dist", "build",
        "__pycache__", ".next", "target", "graphify-out"}
TEXT = {".md", ".py", ".ts", ".tsx", ".js", ".json", ".yaml", ".yml", ".toml",
        ".sh", ".txt", ".rs", ".go"}


def tokenizer():
    """Return (count_fn, name) or (None, reason). Never guess."""
    try:
        import tiktoken
        enc = tiktoken.get_encoding("cl100k_base")
        return (lambda s: len(enc.encode(s, disallowed_special=())), "tiktoken/cl100k_base")
    except Exception:
        pass
    try:
        from transformers import AutoTokenizer
        tk = AutoTokenizer.from_pretrained("gpt2")
        return (lambda s: len(tk.encode(s)), "transformers/gpt2")
    except Exception:
        pass
    return (None, "no tokenizer installed (pip install tiktoken) -- DATA_UNAVAILABLE")


def walk_text(root, cap_bytes):
    """Arm A: what an agent reads with no index. Deterministic order."""
    out, total = [], 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP and not d.startswith("."))
        for fn in sorted(filenames):
            if Path(fn).suffix.lower() not in TEXT:
                continue
            p = Path(dirpath) / fn
            try:
                t = p.read_text(errors="ignore")
            except Exception:
                continue
            out.append(t)
            total += len(t.encode())
            if total >= cap_bytes:
                return "\n".join(out), total, True
    return "\n".join(out), total, False


def graph_query(gbin, graph, q, budget):
    t0 = time.time()
    r = subprocess.run([gbin, "query", q, "--graph", str(graph), "--budget", str(budget)],
                       capture_output=True, text=True, timeout=900)
    return r.stdout or "", time.time() - t0


def icm_read(router_root, pointer_rel):
    """Arm C: L0 router + L1 context + exactly ONE followed pointer."""
    parts, read = [], []
    for rel in ["AGENTS.md", "CONTEXT.md", pointer_rel]:
        p = Path(router_root) / rel
        if p.is_file():
            parts.append(p.read_text(errors="ignore"))
            read.append(rel)
    return "\n".join(parts), read


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True)
    ap.add_argument("--source-root", required=True,
                    help="the large, chaotic tree an unstructured agent would read")
    ap.add_argument("--broad-graph", required=True)
    ap.add_argument("--router-root", required=True)
    ap.add_argument("--pointer", default="contracts/graph-retrieval-interface.md",
                    help="the ONE card arm C follows per question")
    ap.add_argument("--unstructured-cap-mb", type=float, default=8.0,
                    help="byte cap for arm A; a real agent's window is far smaller")
    a = ap.parse_args()

    cfg = json.loads(Path(a.config).read_text())
    gbin = cfg.get("graphify_bin", "graphify")
    budget = cfg.get("query_budget", 1500)
    organized = Path(cfg["work_root"]).expanduser() / "corpus/graphify-out/graph.json"
    if not organized.is_file():
        print(f"FAILED: organized graph missing at {organized}; run tools/build.py first")
        return 1

    count, tname = tokenizer()
    print(f"tokenizer: {tname}\n")

    questions = cfg.get("verify_queries") or []
    if not questions:
        print("FAILED: config declares no verify_queries")
        return 1

    cap = int(a.unstructured_cap_mb * 1024 * 1024)
    rows = []

    # Arm A is question-independent: an agent with no index reads the same tree
    # every time. Measured once, charged to every question -- stated plainly.
    t0 = time.time()
    raw, raw_bytes, truncated = walk_text(a.source_root, cap)
    raw_wall = time.time() - t0
    raw_tok = count(raw) if count else None
    print(f"arm A unstructured: {raw_bytes:,} B read in {raw_wall:.2f}s"
          + (f" | {raw_tok:,} tokens" if raw_tok is not None else " | tokens DATA_UNAVAILABLE")
          + (f"  (TRUNCATED at {a.unstructured_cap_mb} MB cap -- real cost is HIGHER)"
             if truncated else ""))
    print("  note: charged identically to every question; it is not per-question work.\n")

    for q in questions:
        b_out, b_wall = graph_query(gbin, a.broad_graph, q, budget)
        icm_text, icm_files = icm_read(a.router_root, a.pointer)
        c_out, c_wall = graph_query(gbin, organized, q, budget)
        c_text = icm_text + "\n" + c_out

        row = {
            "question": q,
            "A_unstructured": {"bytes": raw_bytes, "tokens": raw_tok,
                               "wall_s": round(raw_wall, 3), "truncated": truncated},
            "B_broad_graph": {"bytes": len(b_out.encode()),
                              "tokens": count(b_out) if count else None,
                              "wall_s": round(b_wall, 3)},
            "C_router_organized": {"bytes": len(c_text.encode()),
                                "tokens": count(c_text) if count else None,
                                "wall_s": round(c_wall, 3),
                                "router_files_read": icm_files},
        }
        rows.append(row)
        print(f"  {q}")
        for k in ("A_unstructured", "B_broad_graph", "C_router_organized"):
            d = row[k]
            tok = f"{d['tokens']:,} tok" if d["tokens"] is not None else "tok n/a"
            print(f"    {k:<18} {d['bytes']:>10,} B  {tok:>12}  {d['wall_s']:>7.2f}s")
        print()

    if count:
        aT = raw_tok
        bT = sum(r["B_broad_graph"]["tokens"] for r in rows) / len(rows)
        cT = sum(r["C_router_organized"]["tokens"] for r in rows) / len(rows)
        print(f"mean context tokens per question:")
        print(f"  A unstructured   {aT:>10,.0f}" + ("  (floor: truncated)" if truncated else ""))
        print(f"  B broad graph    {bT:>10,.0f}   vs A: {aT / bT:>6.1f}x less")
        print(f"  C router+organized  {cT:>10,.0f}   vs A: {aT / cT:>6.1f}x less"
              f" | vs B: {bT / cT:>5.2f}x")
        print("\nRead B vs C honestly: both are indexed retrieval at the SAME budget, so a")
        print("large B/C gap is not expected and its absence is not a failure. The big")
        print("term is A vs indexed retrieval. C additionally bounds WHICH cards get")
        print("read, which a fixed-budget query cannot show.")
    else:
        print("token counts DATA_UNAVAILABLE -- byte columns above are still measured.")

    out = Path(cfg["work_root"]).expanduser() / "context_cost.json"
    out.write_text(json.dumps({"tokenizer": tname, "rows": rows}, indent=2))
    print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
