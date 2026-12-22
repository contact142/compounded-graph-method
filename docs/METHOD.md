# Method

## The problem

A knowledge graph built by crawling an entire estate grows with the estate's
**clutter**, not its architecture: generated output, vendored dependencies, build
artifacts, archived branches, duplicate checkouts of the same repository on
different machines. Query cost scales with all of it.

On our estate the broad graph reached **246 MB**. Architecture questions against
it took ~24 s and ~860 MB of resident memory, so agents stopped asking and went
back to grepping — which is slower still and misses cross-machine facts entirely.

## The method

Build a second, small graph from a **declared corpus** instead of a crawl:

1. **Census** every machine for git repositories (`tools/census.py`).
2. **Collapse** instances into identities — the same repo on five machines is one
   identity with five instances, not five projects (`tools/manifest.py`).
3. **Assemble** a corpus of your canonical architecture documents plus one small
   metadata card per identity, and build the graph over just that
   (`tools/build.py`).
4. **Verify** the A/B on your own estate (`tools/verify.py`).

The graph then tracks your architecture, so its size is roughly
`(canonical docs) + (repositories x ~400 bytes)` — independent of how much junk
is on disk. **The dirtier the estate, the larger the gain.**

## The layers only pay off compounded

Each piece is individually unremarkable, and that is why the method gets
dismissed when a layer is tried alone. What each one actually buys:

| Layer | Alone | Compounded |
|---|---|---|
| Graph engine (Graphify) | answers file/symbol questions; on a whole estate the graph grows with clutter | the retrieval engine for a small corpus |
| Declared corpus | a folder of documents | graph size tracks architecture, not disk -- the speed win |
| Multi-machine census | a list of repositories | answers stop being machine-local |
| Refresh chain on a timer | a cron entry | answers stay true next week |
| Code layer (CodeGraph) | callers and impact inside one repository | follows the graph's pointer into the code |

**The engine is not the variable.** If you already run Graphify on everything,
you already own the slow arm of the benchmark — the same binary, pointed at a
cluttered estate. Swapping engines changes little; changing *what it indexes*
changed query wall-time by ~79x on our estate.

Order matters as much as membership. Census must run **before** the manifest,
which must run **before** the rebuild, or the graph faithfully publishes a stale
estate. We ran a 20-minute rebuild timer that served a 20-hour-stale graph for
exactly this reason: the rebuild was healthy and its input was never regenerated.
A dependency that nothing schedules is indistinguishable from one that does not
exist.

### An honest counterexample

One component we tested *alone* — a generated-context compiler — scored **worse**
than control on tokens (13,603 vs 5,343 input tokens) and was not adopted. A
layer that loses in isolation can still be wrong to ship, and a layer that loses
in isolation is not automatically redeemed by composition. Test alone, pairwise,
and composed; a solo result cannot by itself falsify a composed claim, and a
composed win cannot retroactively justify a solo loss.

## Why identity collapse matters most on a cluttered system

Clutter is mostly *duplication*: the same project checked out on a laptop, a
build box and two worktrees. A crawl treats those as four unrelated subgraphs. The
manifest treats them as one identity with four instances and records which is
canonical, which are dirty, and which are archived. Agents stop asking "which copy
is real?" because the graph already answers it.

## Pointer layer, not a source mirror

Each repository card carries identity, status, canonical path and machine,
instance classes, dirty count, documentation flag, and an explicit
`authority: metadata pointer only; follow the owning repository before acting`.

This is a deliberate limit. The graph answers *where things are, what owns them,
and what state they are in*. It does not answer *what line 40 of that file does* —
follow the pointer for that. A graph that tried to carry source content would be
back to 246 MB.

### The code layer: following the pointer

`tools/codeindex.py` keeps one CodeGraph index per repository, taken from the census,
one checkout per identity. Put it after `manifest.py` on the same timer; do not add a
second scheduler. It verifies each index after syncing, rebuilds once if that fails,
and otherwise reports `FAILED`. It covers the machine it runs on and names the
machines it did not cover. List repositories to leave alone in `codeindex_skip`.

### Bounded components

`bounded_components` in config marks repositories agents must not restructure,
migrate or deploy — a production system, a client-owned repo, something
mid-decommission. The reason string is written into the graph, so an agent reads
the boundary **in the same breath as the pointer**, instead of discovering it in
a policy document it never loaded.

## Freshness: the failure we actually hit

We ran a 20-minute rebuild timer and still served a **20-hour-stale graph**. The
timer compared the graph's timestamp against its sources, and one source — the
repository manifest — was never regenerated by anything. The rebuild was healthy
and faithfully rebuilding from a hand-collected snapshot.

A repository created after that snapshot was **structurally invisible** to every
agent querying the graph.

Two consequences built into this repo:

- The refresh chain always runs **census -> manifest -> graph**, so the freshness
  comparison is meaningful.
- Freshness status is written to disk per stage. A failed or stale status is
  `DATA_UNAVAILABLE`, explicitly **not** "an estate with no repositories".

## Guards worth keeping

**Per-machine collapse guard.** A wrong scan root dropped one machine from 21
repositories to 0 while the manifest total *rose* 106 -> 180. It looked like a
clear win. Any totals-only check passes it. `tools/manifest.py` refuses to publish
when a machine with >=5 previous repositories falls below half, and writes the
drop detail instead.

**Resolve `$HOME`, never hardcode it.** That collapse came from assuming a
username from a machine's name. `tools/census.py` asks each machine for its own
`$HOME` and treats an unresolvable one as unreachable.

**Unreachable means unreachable.** A machine that cannot be reached keeps its
previous census file. It is never rewritten as a machine with zero repositories.

**Validate the staged graph, then swap.** `tools/build.py` builds into
`corpus.new`, validates *that*, and only then replaces the live graph, keeping
`corpus.old`. A failed build leaves the last good graph serving.

## What this method does not do

- **It does not reduce tokens.** Retrieval wall-time and memory drop sharply;
  answer size at the same budget is comparable. `tools/verify.py` prints the
  answer-size ratio next to the speedup and labels it explicitly, so the claim
  cannot drift.
- **It does not improve answers it has no evidence for.** In our own clean-config
  test one question returned a 25-byte answer because the four-document test
  corpus did not cover it. That is the correct behaviour — a small graph that
  returns nothing is better than a large one that returns plausible noise — but it
  means **corpus selection is the real work.** A fast graph over the wrong
  documents is just fast at being unhelpful.
- **It does not replace per-repository CI, review or ownership.** It is an index
  over a federated estate, not a monorepo.

## Sizing your corpus

Start with the documents a new senior engineer would need to understand the
system: top-level architecture, component boundaries, ownership, operating rules.
Our production corpus is **16 canonical documents plus one card per repository**.

If a question your agents actually ask is not answerable from the graph, add the
document that answers it — do not widen the crawl. Widening the crawl is how you
get back to 246 MB.
