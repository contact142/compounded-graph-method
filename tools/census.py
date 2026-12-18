#!/usr/bin/env python3
"""Inventory git repositories across every declared machine.

Writes one census file per machine into <work_root>/census-<machine>.json.

Design notes worth keeping if you fork this:
  * Each machine's $HOME is resolved from the machine itself. Guessing a
    username from a hostname silently under-scans: a home path that was wrong
    by a few characters dropped one machine from 21 repositories to 0 while the
    manifest total still ROSE, so a totals-only check passed it.
  * A machine that cannot be reached keeps its PREVIOUS census file and is
    reported as unreachable. It is never rewritten as a machine with zero
    repositories - absent evidence is not evidence of absence.
  * Deterministic. No model call, no network beyond ssh to your own machines.
"""
import argparse, json, os, shlex, subprocess, sys, time
from pathlib import Path

# Runs on each target host; prints exactly one JSON object on its own line.
PROBE = r'''
import json, os, subprocess, sys
roots = sys.argv[1].split("\x1f")
markers = sys.argv[2].split("\x1f")
skip = set(sys.argv[3].split("\x1f"))
max_depth = int(sys.argv[4])
skip.add(".git")
out, seen = [], set()
for root in roots:
    if not os.path.isdir(root):
        continue
    for dp, dn, fn in os.walk(root):
        if dp[len(root):].count(os.sep) > max_depth:
            dn[:] = []
            continue
        dn[:] = [d for d in dn if d not in skip]
        if not os.path.isdir(os.path.join(dp, ".git")):
            continue
        rp = os.path.realpath(dp)
        if rp in seen:
            continue
        seen.add(rp)
        def g(*a):
            try:
                r = subprocess.run(["git", "-C", rp] + list(a),
                                   capture_output=True, text=True, timeout=20)
                return (r.stdout or "").strip() if r.returncode == 0 else ""
            except Exception:
                return ""
        out.append({
            "path": rp,
            "branch": g("rev-parse", "--abbrev-ref", "HEAD"),
            "head": g("rev-parse", "HEAD")[:12],
            "origin": [u for u in g("remote", "get-url", "origin").splitlines() if u.strip()],
            "dirty_count": len([l for l in g("status", "--porcelain").splitlines() if l.strip()]),
            "markers": [m for m in markers if os.path.exists(os.path.join(rp, m))],
        })
print(json.dumps({"repos": out}))
'''


def real_home(ssh_target):
    """Resolve $HOME on the target. None if unreachable - never guessed."""
    if ssh_target is None:
        return str(Path.home())
    try:
        r = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15",
                            ssh_target, 'printf %s "$HOME"'],
                           capture_output=True, text=True, timeout=60)
    except Exception:
        return None
    if r.returncode != 0 or not (r.stdout or "").strip():
        return None
    h = r.stdout.strip().splitlines()[-1].strip()
    return h if h.startswith("/") else None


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


def probe(ssh_target, roots, cfg):
    us = "\x1f"
    args = [us.join(roots), us.join(cfg["markers"]), us.join(cfg["skip_dirs"]),
            str(cfg.get("max_depth", 3))]
    if ssh_target is None:
        cmd = [sys.executable, "-c", PROBE] + args
    else:
        inner = "python3 -c " + shlex.quote(PROBE) + " " + " ".join(shlex.quote(a) for a in args)
        cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", ssh_target, inner]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    except Exception as e:
        return None, f"probe exception: {e}"
    if r.returncode != 0:
        return None, f"rc={r.returncode} {(r.stderr or '')[-200:]}"
    line = next((l for l in reversed((r.stdout or "").strip().splitlines())
                 if l.strip().startswith("{")), "")
    if not line:
        return None, "no json line in output"
    try:
        return json.loads(line), None
    except Exception as e:
        return None, f"json parse: {e}"


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", required=True)
    a = ap.parse_args()
    cfg = json.loads(Path(a.config).read_text())
    cfg = {**DEFAULTS, **cfg}
    work = Path(cfg["work_root"]).expanduser()
    work.mkdir(parents=True, exist_ok=True)

    wrote, errors = [], {}
    for name, spec in cfg["machines"].items():
        home = real_home(spec.get("ssh"))
        if not home:
            errors[name] = "could not resolve $HOME (unreachable)"
            print(f"  UNREACHABLE {name}: keeping previous census (DATA_UNAVAILABLE)")
            continue
        roots, seen = [], set()
        for t in spec["roots"]:
            r = t.format(home=home)
            if r not in seen:
                seen.add(r)
                roots.append(r)
        doc, err = probe(spec.get("ssh"), roots, cfg)
        if doc is None:
            errors[name] = err
            print(f"  UNREACHABLE {name}: {err} (keeping previous census)")
            continue
        repos = doc.get("repos", [])
        payload = {"hostname": name, "home": home, "roots_checked": roots,
                   "repo_count": len(repos), "repos": repos,
                   "collected_at": time.time()}
        p = work / f"census-{name}.json"
        tmp = p.with_suffix(".json.new")
        tmp.write_text(json.dumps(payload, indent=2) + "\n")
        os.replace(tmp, p)
        wrote.append(name)
        print(f"  {name}: {len(repos)} repositories")

    (work / "census_status.json").write_text(json.dumps({
        "at": time.time(), "machines_written": sorted(wrote),
        "machines_unreachable": sorted(errors), "unreachable_detail": errors,
        "note": "unreachable machines keep their previous census file; that is DATA_UNAVAILABLE, not zero repositories",
    }, indent=2) + "\n")

    if not wrote:
        print("FAILED: no machine could be reached; nothing published")
        return 1
    print(f"census: {len(wrote)} machine(s) written, {len(errors)} unreachable")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
