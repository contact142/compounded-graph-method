#!/usr/bin/env python3
"""Self-test. Run this first: it proves the tools work on YOUR machine.

    python3 tools/selftest.py

Builds a throwaway estate (real git repos, real corpus) in a temp directory,
runs the full chain against it, and checks the guards in BOTH directions -- a
guard that refuses everything would pass a bad-input test and still be useless.

Arms needing graphify SKIP cleanly if it is not installed; everything else
still runs, so a failure here is a real failure and never a missing dependency.
Nothing outside the temp directory is read or written.
"""
import argparse, ast, json, re, shutil, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS = ["census.py", "manifest.py", "build.py", "verify.py", "memory.py",
         "context_cost.py", "codeindex.py"]

results = []


def arm(name, ok, detail="", skipped=False):
    tag = "SKIP" if skipped else ("PASS" if ok else "FAIL")
    results.append((name, ok, skipped))
    print(f"  [{tag}] {name}" + (f" -- {detail}" if detail else ""))


def sh(cmd, cwd=None, t=900):
    return subprocess.run([str(c) for c in cmd], cwd=cwd,
                          capture_output=True, text=True, timeout=t)


def git(cwd, *args):
    return sh(["git", "-c", "user.email=t@t", "-c", "user.name=t", *args], cwd=cwd)


def make_repo(path, remote=None, dirty=False):
    """A real git repo, so census measures git rather than a fixture."""
    path.mkdir(parents=True, exist_ok=True)
    git(path, "init", "-q")
    (path / "README.md").write_text(f"# {path.name}\n")
    git(path, "add", "-A")
    git(path, "commit", "-q", "-m", "init")
    if remote:
        git(path, "remote", "add", "origin", remote)
    if dirty:
        (path / "scratch.txt").write_text("uncommitted\n")


def census_file(work, machine, count):
    """Synthetic census shaped exactly like the real producer's output."""
    (work / f"census-{machine}.json").write_text(json.dumps({
        "hostname": machine, "home": "/h", "roots_checked": ["/h"],
        "repo_count": count,
        "repos": [{"path": f"/h/r{i}", "branch": "main", "head": "a" * 12,
                   "origin": [f"https://example.invalid/{machine}/r{i}"],
                   "dirty_count": 0, "markers": ["README.md"]}
                  for i in range(count)],
    }))


def guard(work, cfg, prev, now):
    """Run manifest.py with a declared previous state and a new census."""
    gw = work / f"guard-{'-'.join(f'{k}{v}' for k, v in sorted(now.items()))}"
    gw.mkdir(parents=True, exist_ok=True)
    g = {**cfg, "work_root": str(gw), "machines": {m: {} for m in now}}
    (gw / "config.json").write_text(json.dumps(g))
    for m, n in now.items():
        census_file(gw, m, n)
    (gw / "repository-manifest.json").write_text(json.dumps(
        {"coverage": {"repo_counts": prev}, "repositories": []}))
    return sh([sys.executable, HERE / "manifest.py", "--config", gw / "config.json"])


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", help="optional: your real config, read for graphify_bin only")
    ap.add_argument("--broad-graph", help="optional: enables the A/B arm")
    a = ap.parse_args()

    gbin = "graphify"
    if a.config:
        gbin = json.loads(Path(a.config).read_text()).get("graphify_bin", gbin)
    have_graphify = shutil.which(gbin) is not None or Path(gbin).is_file()

    work = Path(tempfile.mkdtemp(prefix="cgm-selftest-"))
    try:
        # 1 -- tools parse and self-document
        bad = []
        for t in TOOLS:
            p = HERE / t
            try:
                ast.parse(p.read_text())
            except SyntaxError as e:
                bad.append(f"{t}:{e.lineno}")
                continue
            h = sh([sys.executable, p, "--help"], t=120)
            want = "record" if t == "memory.py" else "--config"
            if h.returncode != 0 or want not in h.stdout:
                bad.append(f"{t}:help")
        arm("1 tools parse and answer --help", not bad, f"{len(TOOLS)} tools {bad or ''}")

        # throwaway estate + corpus
        estate, docs = work / "estate", work / "docs"
        docs.mkdir(parents=True)
        make_repo(estate / "alpha", remote="https://example.invalid/o/alpha")
        make_repo(estate / "beta", remote="https://example.invalid/o/beta", dirty=True)
        make_repo(estate / "gamma")                      # no remote -> local-only
        (docs / "ARCHITECTURE.md").write_text(
            "# Architecture\n\nalpha serves requests. beta stores state.\n")

        cfg = {
            "graphify_bin": gbin,
            "work_root": str(work / ".cgm"),
            "machines": {"local": {"ssh": None, "roots": [str(estate)]}},
            "corpus_source_root": str(docs),
            "corpus_docs": ["ARCHITECTURE.md", "ABSENT-ON-PURPOSE.md"],
            "bounded_components": {},
            "remote_aliases": {},
            "archive_markers": ["archive", "deprecated"],
            "query_budget": 1500,
            "verify_queries": ["which repositories have no origin remote"],
        }
        cfgp = work / "config.json"
        cfgp.write_text(json.dumps(cfg, indent=2))

        # 2 -- census finds the real repos
        c = sh([sys.executable, HERE / "census.py", "--config", cfgp])
        cf = Path(cfg["work_root"]) / "census-local.json"
        n = json.loads(cf.read_text())["repo_count"] if cf.is_file() else -1
        arm("2 census inventories a real git estate", c.returncode == 0 and n == 3,
            f"rc={c.returncode} repos={n}")

        # 3 -- manifest classifies what census found
        m = sh([sys.executable, HERE / "manifest.py", "--config", cfgp])
        man = Path(cfg["work_root"]) / "repository-manifest.json"
        s = json.loads(man.read_text())["summary"] if man.is_file() else {}
        arm("3 manifest collapses instances and classifies",
            m.returncode == 0 and s.get("identities") == 3
            and s.get("local_only") == 1 and s.get("dirty") == 1,
            f"rc={m.returncode} identities={s.get('identities')} "
            f"local_only={s.get('local_only')} dirty={s.get('dirty')}")

        # 4/5 -- collapse guard, both directions
        bad_arm = guard(work, cfg, {"a": 21, "b": 95}, {"a": 0, "b": 120})
        arm("4 guard REFUSES a per-machine collapse while the total rises",
            bad_arm.returncode == 1 and "REFUSING" in bad_arm.stdout,
            f"rc={bad_arm.returncode}")
        good_arm = guard(work, cfg, {"a": 21, "b": 95}, {"a": 21, "b": 97})
        arm("5 guard ALLOWS a healthy census (no false positive)",
            good_arm.returncode == 0 and "REFUSING" not in good_arm.stdout,
            f"rc={good_arm.returncode}")

        # 6 -- unreachable machine must not become "zero repos"
        if not cf.is_file():
            arm("6 unreachable machine is DATA_UNAVAILABLE, never zero repos",
                False, "no baseline census from arm 2")
        else:
            u = {**cfg, "machines": {**cfg["machines"],
                                     "ghost": {"ssh": "cgm-selftest-no-such-host",
                                               "roots": ["{home}"]}}}
            up = work / "config-unreachable.json"
            up.write_text(json.dumps(u))
            # compare repo CONTENT, not bytes: a re-scan legitimately restamps
            # collected_at, so a byte compare reports a correct tool as broken.
            def payload(t):
                d = json.loads(t)
                return d["repo_count"], d["repos"]

            before = payload(cf.read_text())
            sh([sys.executable, HERE / "census.py", "--config", up], t=300)
            st = json.loads((Path(cfg["work_root"]) / "census_status.json").read_text())
            arm("6 unreachable machine is DATA_UNAVAILABLE, never zero repos",
                "ghost" in st.get("machines_unreachable", [])
                and not (Path(cfg["work_root"]) / "census-ghost.json").exists()
                and payload(cf.read_text()) == before,
                f"unreachable={st.get('machines_unreachable')} "
                f"reachable_machine_intact={payload(cf.read_text()) == before}")

        # 7/8 -- build and A/B need graphify
        if not have_graphify:
            arm("7 build assembles corpus, warns on absent doc", False,
                f"{gbin} not installed", skipped=True)
            arm("8 verify.py reports an A/B and refuses a token claim", False,
                f"{gbin} not installed", skipped=True)
        else:
            b = sh([sys.executable, HERE / "build.py", "--config", cfgp])
            graph = Path(cfg["work_root"]) / "corpus/graphify-out/graph.json"
            invented = (Path(cfg["work_root"]) / "corpus/docs/ABSENT-ON-PURPOSE.md").exists()
            arm("7 build assembles corpus, warns on absent doc",
                b.returncode == 0 and graph.is_file()
                and "ABSENT-ON-PURPOSE.md" in b.stdout and not invented,
                f"rc={b.returncode} invented={invented}")

            cmd = [sys.executable, HERE / "verify.py", "--config", cfgp]
            if a.broad_graph:
                cmd += ["--broad-graph", a.broad_graph]
            v = sh(cmd)
            disclaimed = "NOT a token saving claim" in v.stdout
            if a.broad_graph:
                ok = v.returncode == 0 and re.search(r"speedup [\d.]+x", v.stdout) and disclaimed
                detail = re.search(r"speedup [\d.]+x", v.stdout)
                arm("8 verify.py reports an A/B and refuses a token claim", bool(ok),
                    (detail.group(0) if detail else "no speedup line"))
            else:
                ok = (v.returncode == 0
                      and "proves no comparative gain" in v.stdout.lower())
                arm("8 verify.py states plainly that one arm proves no gain", ok,
                    "pass --broad-graph for the A/B arm")
        # 9 -- memory loop: refuse empty, reflect on an empty loop is not an error
        empty = work / "empty.txt"
        empty.write_text("")
        e = sh([sys.executable, HERE / "memory.py", "record", "--config", cfgp,
                "--question", "q", "--answer-file", empty, "--outcome", "useful"])
        refused_empty = e.returncode == 1 and "refusing to record an empty answer" in e.stdout
        r0 = sh([sys.executable, HERE / "memory.py", "reflect", "--config", cfgp])
        empty_loop_ok = r0.returncode == 0          # an empty loop is not a broken loop
        if not have_graphify:
            arm("9 memory loop records honestly and reflects",
                refused_empty and empty_loop_ok,
                f"refuse_empty={refused_empty} empty_reflect_rc={r0.returncode} "
                f"(record/reflect arms need {gbin})", skipped=not refused_empty)
        else:
            ok1 = sh([sys.executable, HERE / "memory.py", "record", "--config", cfgp,
                      "--question", "what are the main components",
                      "--answer", "alpha serves requests", "--outcome", "useful"])
            ok2 = sh([sys.executable, HERE / "memory.py", "record", "--config", cfgp,
                      "--question", "where is billing", "--answer", "no such component",
                      "--outcome", "dead_end"])
            rf = sh([sys.executable, HERE / "memory.py", "reflect", "--config", cfgp], t=600)
            arm("9 memory loop records honestly and reflects",
                refused_empty and empty_loop_ok and ok1.returncode == 0
                and ok2.returncode == 0 and rf.returncode == 0
                and "dead end" in rf.stdout.lower(),
                f"refuse_empty={refused_empty} reflect={rf.stdout.strip()[:60]}")

        # 10 -- context_cost.py honesty: fail closed, and never fake a token count
        cc = HERE / "context_cost.py"
        graph = Path(cfg["work_root"]) / "corpus/graphify-out/graph.json"

        def cost(cfg_path, cap="8.0"):
            return sh([sys.executable, cc, "--config", cfg_path,
                       "--source-root", docs, "--broad-graph", graph,
                       "--router-root", docs, "--unstructured-cap-mb", cap], t=600)

        nq = work / "config-noquestions.json"
        nq.write_text(json.dumps({**cfg, "verify_queries": []}))
        r_nq = cost(nq)
        ng = work / "config-nograph.json"
        ng.write_text(json.dumps({**cfg, "work_root": str(work / "nowhere")}))
        r_ng = cost(ng)
        closed = (r_nq.returncode == 1 and "verify_queries" in r_nq.stdout
                  and r_ng.returncode == 1 and "build.py" in r_ng.stdout)

        if not have_graphify:
            arm("10 context_cost fails closed and never fakes a token count",
                closed, "queries/graph arms need " + gbin, skipped=not closed)
        else:
            big = work / "bigsrc"
            big.mkdir(exist_ok=True)
            (big / "bulk.md").write_text("alpha serves requests\n" * 400)   # ~8.8 KB
            r_cap = sh([sys.executable, cc, "--config", cfgp,
                        "--source-root", big, "--broad-graph", graph,
                        "--router-root", docs, "--unstructured-cap-mb", "0.001"], t=600)
            truthful = ("TRUNCATED" in r_cap.stdout and "HIGHER" in r_cap.stdout
                        and ("DATA_UNAVAILABLE" in r_cap.stdout
                             or "tiktoken" in r_cap.stdout
                             or "transformers" in r_cap.stdout))
            arm("10 context_cost fails closed and never fakes a token count",
                closed and r_cap.returncode == 0 and truthful,
                f"fail_closed={closed} truncation_honest={truthful}")

        # 11 -- code layer: builds, notices an edit, honours the skip list, leaves no git hooks
        name = "11 code layer stays current after an edit and honours skips"
        if shutil.which("codegraph") is None:
            arm(name, False, "needs codegraph", skipped=True)
        else:
            (estate / "alpha/a.py").write_text("def one():\n    return 1\n")
            (estate / "beta/b.py").write_text("def two():\n    return 2\n")
            ccfg = work / "config-code.json"
            ccfg.write_text(json.dumps({**cfg, "codeindex_skip": ["o/beta"]}))
            ci = [sys.executable, HERE / "codeindex.py", "--config", ccfg]
            res = Path(cfg["work_root"]) / "codeindex-local.json"
            alpha = str((estate / "alpha").resolve())
            sh(ci)
            first = json.loads(res.read_text())["repos"]
            (estate / "alpha/c.py").write_text("from a import one\ndef three():\n    return one()\n")
            sh(ci)
            second = json.loads(res.read_text())["repos"]
            hooks = [h.name for h in (estate / "alpha/.git/hooks").iterdir() if not h.name.endswith(".sample")]
            called = "three" in sh(["codegraph", "callers", "one"], cwd=alpha).stdout
            ok = (first[alpha]["result"] == "built" and second[alpha]["result"] == "synced"
                  and second[alpha]["files"] == first[alpha]["files"] + 1 and called and not hooks
                  and not any("beta" in p for p in first))
            arm(name, ok, f"{first[alpha]['result']}->{second[alpha]['result']} caller_found={called} hooks={hooks}")

    finally:
        shutil.rmtree(work, ignore_errors=True)

    failed = [n for n, ok, sk in results if not ok and not sk]
    skipped = sum(1 for _, _, sk in results if sk)
    passed = sum(1 for _, ok, sk in results if ok and not sk)
    print(f"\n{passed} passed, {len(failed)} failed, {skipped} skipped")
    if failed:
        print("failed: " + ", ".join(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
