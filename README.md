# compounded-graph-method

Give an AI agent a small **organized architecture graph** to query instead of
your whole estate. On a cluttered multi-machine codebase, that is the difference
between an agent that reads two million tokens to orient and one that reads
fifteen hundred.

Measured on a 5-machine, 201-repository portfolio, one tokenizer, same questions
(2026-12-18):

| Approach | Context tokens per question | Query wall |
|---|---|---|
| No index — read the tree | **2,248,390** (a floor; capped) | 0.13 s |
| Broad graph over everything | 1,328 | 20.8–27.4 s |
| **This method** | 1,540 | **0.18–0.43 s** |

Two separate wins, and they are worth stating separately:

- **No index → indexed retrieval: ~1,500–1,700x fewer context tokens.** This is
  the one that costs real money, and most estates are still in the first row.
- **Broad graph → this method: ~70x faster queries** at comparable token cost
  (0.86x — slightly *more*, not less). If you already run a graph, expect speed
  and bounded reads, not a token cut.

The graph itself also shrinks from **245,992,924 B to 1,303,858 B (189x)** and
peak memory from **877,696 KB to 42,924 KB (20x)**, because its size tracks your
*architecture* rather than your disk.

## Quick start

```bash
pip install graphifyy                 # third-party engine, not vendored here
cp config.example.json config.json    # declare YOUR roots, machines, docs
python3 tools/selftest.py             # prove the chain works before trusting it

python3 tools/census.py       --config config.json   # repos per machine
python3 tools/manifest.py     --config config.json   # identity + status per repo
python3 tools/build.py        --config config.json   # assemble corpus, build graph
python3 tools/codeindex.py    --config config.json   # optional code layer (needs CodeGraph)
python3 tools/verify.py       --config config.json \
    --broad-graph /path/to/your/existing/graphify-out/graph.json
python3 tools/context_cost.py --config config.json   # your own token numbers
```

The last two commands measure **your** estate against **your** existing graph.
Do not take our ratios on faith; your clutter is not our clutter.

## Do this in order (the part that actually saves tokens)

Pointing a graph at scattered, unstructured knowledge is the expensive case.
Organize first, then index:

1. **Dissect** — understand what each component is, how it works, and why, before
   moving anything. You cannot organize what you have not read.
2. **Organize the folders** — [`icm-architect`](https://github.com/RinDig/icm-architect)
   (MIT, Agent Skills format) does exactly this. Its **Restructure** mode audits
   an existing folder, classifies every file as catalog / contract / factory /
   product / dead, finds what points at each one, proposes a migration map for
   approval, then migrates and validates. The method is ICM: folder structure as
   agent architecture — numbered folders carry sequencing, hierarchy carries
   context scoping, plain markdown carries state.
   Paper: [arXiv 2603.16021](https://arxiv.org/abs/2603.16021).
3. **Then index with Graphify** — now the engine is pointed at architecture
   rather than at clutter.
4. **Then add the layers below** — census, refresh chain, router, memory loop.

Steps 1–2 are why the token numbers above are achievable at all. A graph over an
organized estate and a graph over a scattered one are the same engine doing very
different amounts of work. Skipping to step 3 gets you the broad-graph row.

Every ICM workspace validates with the **walk test**: an agent with no memory
must orient, act, and report status from the files alone. That is the same
property the context router below depends on.

## Already using Graphify?

Then you own the engine, and **the broad-graph row above is probably close to
what you have now.** That 246 MB / 24 s arm is not a strawman or a different
tool — it is Graphify pointed at a whole cluttered estate, which is the obvious
way to use it. Nothing is wrong with that graph; it answers file and symbol
questions this one cannot.

The gain does not come from a better engine. It comes from **what you point the
engine at**, and from the layers most setups never add:

| # | Layer | Alone it gives you | Compounded it gives you |
|---|---|---|---|
| 0 | **Dissect + organize** ([`icm-architect`](https://github.com/RinDig/icm-architect)) | a tidy folder tree | an estate worth indexing |
| 1 | **Graphify** | file and symbol answers | the retrieval engine |
| 2 | **Declared corpus** | a folder of documents | queries that are fast |
| 3 | **Multi-machine census** | a list of repositories | answers that are not machine-local |
| 4 | **Refresh chain on a timer** | a cron entry | answers still true next week |
| 5 | **Context router** | a few markdown cards | a cold worker that stops reading early |
| 6 | **Memory loop** | a log of answers | a worker that stops re-walking dead ends |
| 7 | **Code layer** ([CodeGraph](https://github.com/colbymchenry/codegraph)) | callers and impact inside one repository | "who owns it" and "what breaks if I change it" in two lookups |

Run any one alone and you get little. The order matters: **1 on 2** makes
queries fast, **3** makes them portable across machines, **4** keeps them true,
**5** stops a cold worker loading the estate just to orient, **6** stops it
repeating yesterday's dead end, and **7** picks up where the organized graph
deliberately stops: inside the code. That compounding is the whole point of this repo.

**The context router** is a tiny always-loaded file pointing at layered cards —
L0 router, L1 authority and navigation, L2 task context, L3 stable references,
L4 per-run products. A worker reads *one card*, follows the pointer, and **stops
when the current stage has enough evidence**. That stopping rule is where the
token floor comes from.

**The memory loop** records each answer with an honest outcome — `useful`,
`dead_end`, or `corrected` — then distils lessons. Graphify already ships
`save-result` and `reflect`; `tools/memory.py` wraps them and refuses to record
an empty answer. Marking everything `useful` destroys the signal, so the tool
makes you choose.

**The code layer** answers what the organized graph refuses to. Ask the graph which
repository owns something, then ask that repository's CodeGraph index what a change
would touch: `codegraph impact <symbol>`. `tools/codeindex.py` indexes one checkout
per repository on this machine and calls it current only when CodeGraph reports a
complete index with nothing pending. Three things we learned turning it on:

- **Exclude clutter here too.** One repository full of archived code snapshots
  produced a 1.1 GB index. Excluding that folder in `codegraph.json` made it 3.8 MB.
- **No index means unknown**, never "nothing depends on this".
- **Impact is a lead, not a guarantee.** In one of our repositories, `impact` found
  three test files that use a function; `affected` listed one. Still run the full suite.

We have not measured a token or defect saving from this layer yet, so we claim none.

## Why it works

A graph built by crawling everything grows with your clutter: generated files,
vendored dependencies, build output, archived branches. Query cost scales with
that, not with how much of it matters.

The organized graph is built from a **declared corpus** — the documents that
define your architecture, plus one small metadata card per repository identity.
Its size tracks architecture, not disk. So the effect *grows* with clutter: a
larger, messier estate should see a bigger gain than the numbers above, not a
smaller one.

It is a **pointer layer**, not a mirror. Agents follow the card to the owning
repository before acting; it does not replace reading the code.

## Verify before you trust

```bash
python3 tools/selftest.py
```

Builds a throwaway estate in a temp directory, runs the whole chain against it,
and touches nothing outside that directory. Arms needing `graphify` or `codegraph` skip
cleanly when it is absent, so a failure is always a real failure and never a missing
dependency. Add `--broad-graph /path/to/graph.json` for the A/B arm.

Eleven arms, aimed at the things that are easy to get wrong rather than the happy
path: the collapse guard in **both** directions (a guard that refuses everything
would pass a bad-input test and still be useless), an unreachable machine
reporting `DATA_UNAVAILABLE` rather than zero repositories, an absent corpus
document being warned about rather than invented, the memory loop refusing an
empty answer, and `context_cost.py` refusing to fake a token count when no
tokenizer is installed.

## Keeping it fresh — the part most setups miss

A graph is only as current as its inputs. We shipped this with a 20-minute
rebuild timer and still served a **20-hour-stale** graph, because the rebuild
compared timestamps against a repository manifest that nothing regenerated. The
chain here always runs census → manifest → graph, in that order.

Two guards worth copying, both learned the hard way:

- **Per-machine collapse guard.** A wrong scan root silently dropped one machine
  from 21 repositories to 0 while the total *rose*, 106 → 180. A totals-only
  check passes that happily. `tools/manifest.py` refuses to publish when any
  machine with ≥5 previous repositories drops below half.
- **Resolve `$HOME`, never hardcode it.** That collapse was caused by inferring
  a username from a machine's name.

## Two things worth knowing about Graphify

**Version trap.** `graphify --version` can report a package and a skill version
that disagree, and it will warn that `graphify install` would **downgrade** the
skill:

```
warning: skill is from graphify 0.9.129, but the package is 0.9.6 (older).
```

Upgrade the package (`uv tool upgrade graphifyy`) rather than reinstalling the
skill, or you silently move backwards. These tools pin nothing and call whatever
`graphify_bin` you configure, so the version choice stays yours.

**Cross-repo graphs.** Graphify ships `merge-graphs` and `clone`. Per-repository
graphs merged into one is a valid alternative to a declared corpus — it trades a
curation step for a merge step. This repo takes the corpus route because a merged
graph still grows with total clutter while a declared corpus grows with
architecture. Both beat one giant crawl.

## Honest limits

- **Against an existing graph, this is not a token cut.** Measured at 0.86x —
  slightly more. The token win is against *no index*, not against a graph you
  already run. Two real queries at equal budget: 2,295 / 4,707 bytes organized
  vs 4,742 / 4,627 broad.
- **Coverage is your work, not ours.** A thin corpus answers thin. Speed is
  portable; deciding which documents define your architecture is not.
- **The numbers are ours.** Run `tools/verify.py` and `tools/context_cost.py` and
  produce yours.

Full method in [`docs/METHOD.md`](docs/METHOD.md); numbers and reproduction in
[`docs/EVIDENCE.md`](docs/EVIDENCE.md).

## License

MIT. See `LICENSE`.
