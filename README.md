# compounded-graph-method

Make an AI agent fast on a large, cluttered multi-machine codebase by giving it a
small **organized architecture graph** to query instead of one giant graph built
from everything.

Measured on a 5-machine, 201-repository portfolio (2026-12-18):

| | Broad graph | Organized graph | Change |
|---|---|---|---|
| Graph size | 245,992,924 B | 1,303,858 B | **189x smaller** |
| Median query wall | 24.33 s | 0.31 s | **~79x faster** |
| Median peak RSS | 877,696 KB | 42,924 KB | **~20x smaller** |

Same questions, comparable answer sizes. Full method and the honest limits are in
[`docs/METHOD.md`](docs/METHOD.md); the numbers and how to reproduce them are in
[`docs/EVIDENCE.md`](docs/EVIDENCE.md).

## What this is not

- **Not a token-reduction tool.** Retrieval wall-time and memory drop a lot;
  per-answer output size is comparable at the same budget. Measured on two real
  queries: organized 2,295 / 4,707 bytes vs broad 4,742 / 4,627 bytes. If you
  want a token claim, measure your own end-to-end agent runs. We have not.
- **Not a replacement for reading the repo.** The organized graph is a *pointer*
  layer: canonical docs plus one metadata card per repository identity. Agents
  follow the pointer to the owning repo before acting.
- **Not a replacement for Graphify, and not a fork of it.** If you already use
  `graphify`, keep using it exactly as you do. This repo adds the *other half*:
  what you point it at, and how to keep that current. See
  [Already using Graphify?](#already-using-graphify) below.

## Already using Graphify?

Then you already have the engine, and **the broad-graph column above is probably
close to what you have now.** That 246 MB / 24 s arm is not a strawman or a
different tool — it is Graphify pointed at a whole cluttered estate, which is the
obvious way to use it. Nothing is wrong with that graph; it answers file and
symbol questions the organized graph cannot.

The gain does not come from a better graph engine. It comes from **what you point
the engine at**:

1. **Graphify** — the engine. Unchanged, third-party, yours already.
2. **A declared corpus** — architecture documents plus one metadata card per
   repository identity, instead of a crawl of everything.
3. **A multi-machine census** — so the cards describe every checkout on every
   machine, not just the one you happen to be sitting at.
4. **A refresh chain on a timer** — census, then manifest, then rebuild, in that
   order, so the graph never serves a stale estate.
5. **A context router** — a tiny always-loaded file pointing at layered cards
   (L0 router, L1 authority/navigation, L2 task context, L3 stable references,
   L4 per-run products), so a worker reads *one card*, follows the pointer, and
   **stops when the current stage has enough evidence**.
6. **A memory loop** — record each answer with an honest outcome
   (`useful` / `dead_end` / `corrected`), then distil lessons, so the next run
   does not re-walk a dead end. Graphify already ships `save-result` and
   `reflect`; `tools/memory.py` wraps them.

Run any one of those alone and you get little. Run **1 on 2** and queries get
fast. Add **3** and the answers stop being machine-local. Add **4** and they stay
true next week. Add **5** and a cold worker stops loading your whole estate to
orient. Add **6** and it stops repeating yesterday's dead ends. That ordering is
the whole point of this repo: these pieces compound.

### Where the token saving actually is

Measured with one tokenizer across three arms (`tools/context_cost.py`):

| Arm | Context tokens per question | Query wall |
|---|---|---|
| No index — read the tree | **2,248,390** (a floor; capped) | 0.13 s |
| Broad graph | **1,328** | 20.8–27.4 s |
| Router + organized graph | **1,540** | 0.18–0.43 s |

**Going from no index to indexed retrieval is ~1,500–1,700x fewer context
tokens.** That is where the money is.

Going from a broad graph to a router + organized graph is **~70x faster** with
**comparable tokens (0.86x — slightly more, not less)**. We report that plainly:
if you already run a graph, expect speed and bounded reads, not a token cut.
Measure your own estate before believing either number.

What you can reuse immediately if you already have Graphify installed:

```bash
python3 tools/selftest.py          # confirm the chain works here
python3 tools/census.py   --config config.json
python3 tools/manifest.py --config config.json
python3 tools/build.py    --config config.json
python3 tools/verify.py   --config config.json \
    --broad-graph /path/to/your/existing/graphify-out/graph.json
```

That last command measures **your** estate against **your** existing graph. Do
not take our ratio on faith; your clutter is not our clutter.

### Version trap worth knowing

`graphify --version` can report a package and a skill version that disagree, and
it will warn that running `graphify install` would **downgrade** the skill:

```
warning: skill is from graphify 0.9.129, but the package is 0.9.6 (older).
```

Upgrade the package (`uv tool upgrade graphifyy`) rather than reinstalling the
skill, or you silently move backwards. These tools pin nothing and call whatever
`graphify_bin` you configure, so your version choice stays yours.

### Cross-repo graphs

Graphify ships `merge-graphs` and `clone`. If you prefer per-repository graphs
merged into one, that is a valid alternative to a declared corpus — it trades a
curation step for a merge step. This repo takes the corpus route because a merged
graph still grows with total clutter, while a declared corpus grows with
architecture. Both beat one giant crawl.

## Why it works

A graph built by crawling everything grows with your clutter: generated files,
vendored dependencies, build output, archived branches. Query cost scales with
that, not with how much of it matters. The organized graph is built from a
**declared corpus** — the documents that define your architecture, plus one small
card per repository — so its size tracks your *architecture*, not your disk.

The effect grows with clutter, so a larger and messier estate should see a bigger
gain than the 79x above, not a smaller one.

## Verify it works on your machine first

```bash
python3 tools/selftest.py
```

Builds a throwaway estate in a temp directory, runs the whole chain against it,
and checks the collapse guard in **both** directions -- a guard that refuses
everything would pass a bad-input test and still be useless. Arms needing
`graphify` skip cleanly if it is not installed, so a failure is always a real
failure and never a missing dependency. Add `--broad-graph /path/to/graph.json`
to include the A/B arm. Nothing outside the temp directory is touched.

Ten arms, covering the pieces that are easy to get wrong: the collapse guard in
**both** directions, an unreachable machine reporting `DATA_UNAVAILABLE` rather
than zero repositories, an absent corpus document being warned about rather than
invented, the memory loop refusing an empty answer, and `context_cost.py`
refusing to fake a token count when no tokenizer is installed.

## Quick start

```bash
pip install graphifyy                 # third-party, not vendored here
cp config.example.json config.json    # declare YOUR roots, machines, docs
python3 tools/census.py   --config config.json   # inventory repos per machine
python3 tools/manifest.py --config config.json   # identity + status per repo
python3 tools/build.py    --config config.json   # assemble corpus, build graph
python3 tools/verify.py   --config config.json   # prove the gain on your own data
```

`tools/verify.py` runs the A/B on *your* estate and prints your own numbers. Do
not trust ours; produce yours.

## Keeping it fresh (the part most setups miss)

A graph is only as current as its inputs. We shipped this with a 20-minute
rebuild timer and still served a **20-hour-stale** graph, because the rebuild
compared timestamps against a repository manifest that nothing regenerated. The
refresh chain here always runs census -> manifest -> graph, in that order.

Two guards worth copying, both learned the hard way:

- **Per-machine collapse guard.** A wrong scan root silently dropped one machine
  from 21 repositories to 0 while the total *rose* 106 -> 180. A totals-only check
  passes that. `tools/manifest.py` refuses to publish when any machine with >=5
  previous repositories drops below half.
- **Resolve `$HOME`, never hardcode it.** That collapse was caused by assuming a
  username from a machine's name.

## License

MIT. See `LICENSE`.
