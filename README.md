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
- **Not a vendored copy of Graphify.** `graphify` is a third-party package you
  install yourself (`uv tool install graphifyy` or `pip install graphifyy`).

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
