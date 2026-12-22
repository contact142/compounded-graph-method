#!/usr/bin/env python3
"""Add the code layer: one CodeGraph index per repository, kept provably current.

The organized graph answers "what owns this and where is it". It deliberately does
not answer "what breaks if I change this function". CodeGraph does, per repository:

    npm install -g @colbymchenry/codegraph          # third-party, MIT, not vendored here
    tools/codeindex.py --config config.json         # run after census + manifest, on the same timer

Then, inside a repository:  codegraph impact <symbol>  /  codegraph callers <symbol>

Rules this tool enforces:
  * A repo is "current" only when CodeGraph itself reports a complete index with no
    pending changes AFTER the sync. A finished command is not proof.
  * Repos are taken from the manifest, one checkout per identity, on THIS machine only.
    Run it on each machine. Anything else is reported as not covered, never as clean.
  * No coverage means unknown. It never means "nothing depends on this".
"""
import argparse, json, os, shutil, subprocess, sys, time
from pathlib import Path

ENV = {**os.environ, "CODEGRAPH_TELEMETRY": "0", "CODEGRAPH_NO_DAEMON": "1"}
# With the watcher disabled, `codegraph init` installs git hooks in your repository. We refresh on a timer instead.
ENV.pop("CODEGRAPH_NO_WATCH", None)


def run(cmd, timeout=1800):
    try:
        p = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, errors="replace", timeout=timeout, env=ENV)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except (OSError, subprocess.TimeoutExpired) as e:
        return 1, type(e).__name__


def state(cg, path):
    try:
        s = json.loads(run([cg, "status", "--json", path], 120)[1])
    except ValueError:
        return None
    s["current"] = (s.get("index") or {}).get("state") == "complete" and not sum((s.get("pendingChanges") or {}).values())
    return s


def index(cg, path):
    path = Path(path)
    if (path / ".codegraph/codegraph.db").is_file():
        s = state(cg, path)
        if s and s["current"]:
            did = "fresh"
        else:
            run([cg, "sync", "-q", path])
            did = "synced"
    else:
        run([cg, "init", "-y", "--local-only", path])
        did = "built"
    s = state(cg, path)
    if not (s and s["current"]):
        run([cg, "index", path])
        did, s = "rebuilt", state(cg, path)
    if not (s and s["current"]):
        return {"result": "FAILED"}
    return {"result": did if s.get("fileCount") else "no-code", "files": s.get("fileCount", 0),
            "symbols": s.get("nodeCount", 0), "edges": s.get("edgeCount", 0)}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True)
    ap.add_argument("--machine", default="local", help="name of THIS machine in config.machines")
    a = ap.parse_args()
    cfg = json.loads(Path(a.config).read_text())
    cg = shutil.which(cfg.get("codegraph_bin", "codegraph"))
    if not cg:
        print("DATA_UNAVAILABLE: codegraph is not installed; no code layer")
        return 1
    root = Path(cfg.get("work_root", "./.cgm")).expanduser()
    try:
        census = json.loads((root / f"census-{a.machine}.json").read_text())
    except (OSError, ValueError):
        print(f"DATA_UNAVAILABLE: no census for {a.machine!r}; run census.py first")
        return 1
    skip = cfg.get("codeindex_skip", []) + cfg.get("archive_markers", [])
    seen, repos = set(), {}
    for r in sorted(census["repos"], key=lambda r: (r.get("branch") not in ("main", "master"), len(r["path"]))):
        ident = (r.get("origin") or [r["path"]])[0]
        if ident in seen or any(k in r["path"] or k in ident for k in skip):
            continue
        seen.add(ident)
        repos[r["path"]] = {"identity": ident, **index(cg, r["path"])}
        print(f"{repos[r['path']]['result']:8} {r['path']}", flush=True)
    failed = [p for p, r in repos.items() if r["result"] == "FAILED"]
    out = {"checked": time.time(), "machine": a.machine, "failed": failed, "repos": repos,
           "not_covered": [m for m in cfg.get("machines", {}) if m != a.machine]}
    tmp = root / f"codeindex-{a.machine}.tmp"
    tmp.write_text(json.dumps(out, indent=1))
    os.replace(tmp, root / f"codeindex-{a.machine}.json")
    print(f"{len(repos) - len(failed)} current, {len(failed)} failed; machines not covered here: {out['not_covered'] or 'none'}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
