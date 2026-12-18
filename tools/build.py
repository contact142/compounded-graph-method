#!/usr/bin/env python3
"""Assemble the declared corpus and build the organized graph.

The corpus is deliberately small: your canonical architecture documents plus one
metadata card per repository identity. That is what keeps the graph tracking
your architecture instead of your disk.

Build order matters and is enforced: census -> manifest -> graph. We shipped a
20-minute rebuild timer that still served a 20-hour-stale graph, because the
rebuild compared timestamps against a manifest that nothing regenerated.

The staged graph is validated BEFORE it replaces the live one, and the previous
graph is kept. A failed build leaves the last good graph in place.
"""
import argparse, hashlib, json, shutil, subprocess, sys, time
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


def sh(cmd, timeout=900):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True)
    a = ap.parse_args()
    cfg = json.loads(Path(a.config).read_text())
    cfg = {**DEFAULTS, **cfg}
    work = Path(cfg["work_root"]).expanduser()
    gbin = cfg.get("graphify_bin", "graphify")
    src_root = Path(cfg.get("corpus_source_root", ".")).expanduser()

    manifest_p = work / "repository-manifest.json"
    if not manifest_p.is_file():
        print("FAILED: no repository-manifest.json; run tools/manifest.py first")
        return 1
    manifest = json.loads(manifest_p.read_text())

    stage = work / "corpus.new"
    if stage.exists():
        shutil.rmtree(stage)
    (stage / "repos").mkdir(parents=True)

    rows, missing = [], []
    for rel in cfg.get("corpus_docs", []):
        p = src_root / rel
        if not p.is_file():
            missing.append(rel)
            continue
        q = stage / rel
        q.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, q)
        rows.append({"path": rel, "bytes": q.stat().st_size,
                     "sha256": hashlib.sha256(q.read_bytes()).hexdigest()})
    if missing:
        print("  WARNING: declared corpus_docs not found (skipped, never invented):")
        for m in missing:
            print("    -", m)
    if not rows:
        print("FAILED: no corpus documents found; check corpus_source_root/corpus_docs")
        return 1

    # one small card per repository identity: a pointer, not the source
    for r in manifest["repositories"]:
        card = {
            "id": r["id"], "identity": r["identity"], "status": r["status"],
            "canonical_path": r["canonical_path_candidate"],
            "canonical_machine": r.get("canonical_machine", ""),
            "instance_count": r["instance_count"],
            "instance_classes": r["instance_classes"],
            "dirty_instances": r["dirty_instances"],
            "documented": r["documented"],
            "authority": r["authority"],
        }
        if r.get("bounded_by"):
            card["bounded_by"] = r["bounded_by"]
            card["boundary_reason"] = r["boundary_reason"]
        q = stage / "repos" / f"{r['id']}.json"
        q.write_text(json.dumps(card, indent=2) + "\n")
        rows.append({"path": str(q.relative_to(stage)), "bytes": q.stat().st_size,
                     "sha256": hashlib.sha256(q.read_bytes()).hexdigest()})

    (stage / "CORPUS_MANIFEST.json").write_text(json.dumps({
        "schema_version": "graph-corpus.v1", "generated_at": time.time(),
        "file_count": len(rows), "files": sorted(rows, key=lambda x: x["path"]),
        "declared_docs_missing": missing,
        "exclusions": ["non-canonical instance content", "credentials and secrets",
                       "customer or financial PII", "generated and vendored trees"],
    }, indent=2) + "\n")

    r = sh([gbin, "update", str(stage), "--force", "--no-cluster"])
    if r.returncode != 0:
        print("FAILED: graphify update ->", (r.stderr or r.stdout)[-400:])
        return 1

    staged_graph = stage / "graphify-out" / "graph.json"
    if not staged_graph.is_file():
        print("FAILED: graphify produced no graph.json")
        return 1

    v = sh([gbin, "diagnose", "multigraph", "--graph", str(staged_graph), "--json"])
    if v.returncode != 0:
        print("FAILED: validation of STAGED graph ->", (v.stderr or v.stdout)[-400:])
        print("        live graph left untouched")
        return 1

    live = work / "corpus"
    if live.exists():
        old = work / "corpus.old"
        if old.exists():
            shutil.rmtree(old)
            shutil.move(str(live), str(old))
        else:
            shutil.move(str(live), str(old))
    shutil.move(str(stage), str(live))

    g = live / "graphify-out" / "graph.json"
    d = json.loads(g.read_text())
    (work / "build_status.json").write_text(json.dumps({
        "status": "updated", "at": time.time(), "graph_bytes": g.stat().st_size,
        "nodes": len(d.get("nodes", [])), "links": len(d.get("links", [])),
        "corpus_files": len(rows), "declared_docs_missing": missing,
    }, indent=2) + "\n")
    print(f"graph: {g} | {g.stat().st_size:,} bytes | "
          f"{len(d.get('nodes', [])):,} nodes | {len(d.get('links', [])):,} links")
    print(f"query it: {gbin} query \"<question>\" --graph {g} --budget 1500")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
