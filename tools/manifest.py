#!/usr/bin/env python3
"""Collapse per-machine census files into one repository manifest.

The same repository checked out on several machines becomes ONE identity with
several instances, so a cluttered estate stops looking like hundreds of
unrelated projects.

Carries the collapse guard: a wrong scan root reduces one machine to zero
repositories while the TOTAL still rises, so a totals-only check passes it. We
hit exactly that (one machine 21 -> 0 while the manifest grew 106 -> 180).
"""
import argparse, hashlib, json, time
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


def norm_remote(url, aliases):
    u = (url or "").strip()
    if not u:
        return ""
    for k, v in aliases.items():
        if u == k or u.rstrip("/") == k.rstrip("/"):
            return v
    if u.startswith("git@") and ":" in u:
        host, path = u[4:].split(":", 1)
        u = f"https://{host}/{path}"
    if u.endswith(".git"):
        u = u[:-4]
    return u.rstrip("/")


def identity(repo, machine, aliases):
    rem = repo.get("origin") or []
    canon = norm_remote(rem[0], aliases) if rem else ""
    if canon:
        return canon, "remote"
    return f"local:{machine}:{repo['path']}", "local-only"


def classify(repo, path, cfg):
    if any(m in path for m in cfg.get("archive_markers", [])):
        return "archive"
    if not (repo.get("origin") or []):
        return "local-only"
    if repo.get("dirty_count", 0) > 0:
        return "dirty"
    return "canonical-candidate"


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True)
    a = ap.parse_args()
    cfg = json.loads(Path(a.config).read_text())
    cfg = {**DEFAULTS, **cfg}
    work = Path(cfg["work_root"]).expanduser()
    aliases = cfg.get("remote_aliases", {})
    guard = cfg["collapse_guard"]          # always present via DEFAULTS merge

    census_files = sorted(work.glob("census-*.json"))
    if not census_files:
        print(f"FAILED: no census files in {work}; run tools/census.py first")
        return 1

    # --- collapse guard, before anything is published -------------------
    prev_path = work / "repository-manifest.json"
    prev_counts = {}
    if prev_path.is_file():
        try:
            prev = json.loads(prev_path.read_text())
            prev_counts = prev.get("coverage", {}).get("repo_counts", {}) or {}
        except Exception:
            prev_counts = {}
    now_counts, docs = {}, []
    for f in census_files:
        d = json.loads(f.read_text())
        docs.append(d)
        now_counts[d["hostname"]] = int(d.get("repo_count", 0))
    drops = [{"machine": m, "previous": prev_counts[m], "now": now_counts.get(m, 0)}
             for m in prev_counts
             if prev_counts[m] >= guard["min_previous"]
             and now_counts.get(m, 0) < prev_counts[m] * guard["max_drop_ratio"]]
    if drops:
        (work / "manifest_status.json").write_text(json.dumps({
            "status": "refused", "at": time.time(), "drops": drops,
            "reason": "per-machine repository count collapsed; manifest NOT published",
            "hint": "usually a wrong scan root or unresolved $HOME, not a machine that lost repositories",
        }, indent=2) + "\n")
        print("REFUSING to publish - per-machine collapse:", drops)
        return 1

    # --- group instances into identities --------------------------------
    groups = {}
    for d in docs:
        machine = d["hostname"]
        for r in d.get("repos", []):
            ident, kind = identity(r, machine, aliases)
            g = groups.setdefault(ident, {"identity": ident, "instances": []})
            g["instances"].append({
                "machine": machine, "path": r["path"], "branch": r.get("branch", ""),
                "head": r.get("head", ""), "dirty_count": r.get("dirty_count", 0),
                "markers": r.get("markers", []),
                "classification": classify(r, r["path"], cfg),
            })

    repositories = []
    for ident, g in sorted(groups.items()):
        insts = g["instances"]
        clean = [i for i in insts if i["classification"] == "canonical-candidate"]
        canonical = (clean or insts)[0]
        rid = "repo-" + hashlib.sha256(ident.encode()).hexdigest()[:16]
        entry = {
            "id": rid, "identity": ident,
            "status": "current" if clean else ("archive" if all(
                i["classification"] == "archive" for i in insts) else "needs-review"),
            "canonical_path_candidate": canonical["path"],
            "canonical_machine": canonical["machine"],
            "instance_count": len(insts),
            "instance_classes": sorted({i["classification"] for i in insts}),
            "dirty_instances": sum(1 for i in insts if i["dirty_count"] > 0),
            "documented": bool(canonical.get("markers")),
            "instances": insts,
            "authority": "metadata pointer only; follow the owning repository before acting",
        }
        for b in cfg.get("bounded_components", []):
            if b["match"].lower() in ident.lower() or b["match"].lower() in canonical["path"].lower():
                entry["bounded_by"] = b["id"]
                entry["boundary_reason"] = b["reason"]
        repositories.append(entry)

    out = {
        "schema_version": "repository-manifest.v1",
        "generated_at": time.time(),
        "coverage": {
            "machines_expected": sorted(cfg["machines"]),
            "machines_observed": sorted(now_counts),
            "repo_counts": now_counts,
        },
        "summary": {
            "identities": len(repositories),
            "instances": sum(r["instance_count"] for r in repositories),
            "local_only": sum(1 for r in repositories if r["identity"].startswith("local:")),
            "dirty": sum(1 for r in repositories if r["dirty_instances"] > 0),
            "undocumented": sum(1 for r in repositories if not r["documented"]),
        },
        "repositories": repositories,
    }
    tmp = prev_path.with_suffix(".json.new")
    tmp.write_text(json.dumps(out, indent=2) + "\n")
    tmp.replace(prev_path)
    (work / "manifest_status.json").write_text(json.dumps({
        "status": "updated", "at": time.time(), "repo_counts": now_counts,
        "identities": len(repositories)}, indent=2) + "\n")
    s = out["summary"]
    print(f"manifest: {s['identities']} identities from {s['instances']} instances "
          f"({s['local_only']} local-only, {s['dirty']} dirty, {s['undocumented']} undocumented)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
