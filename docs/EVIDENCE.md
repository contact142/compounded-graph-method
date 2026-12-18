# Evidence

Every number here was produced by running the arms as real subprocesses, not
estimated. Where a claim was withdrawn, the withdrawal is kept rather than the
claim deleted.

## Production estate (5 machines, 201 repository identities)

Three real architecture questions, `graphify query ... --budget 1500`, timed with
`/usr/bin/time -v`, measured 2026-12-18.

**Both arms are the same binary.** The broad arm is Graphify pointed at a whole
cluttered estate; the organized arm is the identical Graphify pointed at a
declared corpus. No engine, version, flag or budget differs between them. If you
already run Graphify across everything, **you already own the broad arm** — it is
your current setup, not a strawman.

| Arm | Graph bytes | Walls (s) | Peak RSS (KB) |
|---|---|---|---|
| Broad crawl | 245,992,924 | 27.58 / 24.33 / 24.27 | 877,696 / 899,228 / 869,836 |
| Organized | 830,543 | 7.76 / 0.27 / 0.31 | 42,960 / 42,924 / 42,356 |

**Medians: 24.33 s -> 0.31 s (79.6x faster); 877,696 KB -> 42,924 KB (20.4x less
memory); graph 296x smaller.** Answer sizes were comparable (4,657-4,817 vs
4,662-4,919 bytes).

The 7.76 s first organized run is a **cold-start outlier and is kept in the
record**, not discarded. The median is reported.

This independently brackets an earlier reviewer-reproduced measurement of
25.71 s -> 0.29 s and 889,580 KB -> 43,032 KB, taken on a different day under
different host load.

## Clean-config reproduction (this repo's own tools)

To check the tools work from a fresh config rather than only in their original
home, the full chain was run against a different, deliberately tiny corpus
(4 declared documents, one of which was intentionally absent) over 42
repositories:

```
census:   42 repositories
manifest: 42 identities from 42 instances (9 local-only, 13 dirty, 11 undocumented)
build:    WARNING: declared corpus_docs not found (skipped, never invented):
            - docs/nonexistent-on-purpose.md
          graph: 19,402 bytes | 36 nodes | 33 links
```

`tools/verify.py` against the same 246 MB broad graph:

```
=== organized: 19,402 bytes ===
     0.302s     37,676KB       25B  which repositories have no origin remote
     0.214s         60KB    4,921B  what are the main components of this system
=== broad: 246,020,410 bytes ===
    23.750s    838,332KB    4,665B  which repositories have no origin remote
    26.244s      4,180KB    4,584B  what are the main components of this system

  speedup 96.9x | memory 22.3x smaller | graph 12680.2x smaller
  answer size organized/broad = 0.53x
```

**Read the 25-byte answer as the most useful line in this file.** The tiny test
corpus did not contain the documents that answer that question, so the organized
graph returned almost nothing — fast. Speed is portable; **coverage is not.** It
comes from corpus selection, which is your work, not the tool's.

The 12,680x graph-size ratio is an artefact of the deliberately tiny test corpus.
The honest production figure is **296x**.

## Token usage: measured properly, and the answer is nuanced

An earlier attempt compared answer sizes at a fixed retrieval budget and found
them comparable. **That measured the wrong thing** -- a fixed budget pins output
size by construction, so the comparison could only come out flat.

The right question is what a cold agent must **read before it can answer**.
`tools/context_cost.py` measures exactly that across three arms with one
tokenizer (`tiktoken/cl100k_base`), on the same questions. Measured 2026-12-18:

| Arm | Context bytes | Context tokens | Wall |
|---|---|---|---|
| A unstructured (read the tree) | 8,389,807 (capped) | **2,248,390** | 0.13 s |
| B broad graph | ~4,720 | **1,328** | 20.8-27.4 s |
| C router + organized graph | 3,881-8,735 | **1,540** | 0.18-0.43 s |

**A vs indexed retrieval is ~1,500-1,700x fewer tokens.** That is the real
saving, and it is enormous. Arm A is also a **floor**, not a ceiling: it was
truncated at an 8 MB cap, so the true unstructured cost is higher.

**C is not cheaper than B in tokens -- it is 0.86x, slightly MORE.** This is
reported rather than buried. Both are indexed retrieval at the same budget, so a
large gap was never expected. What C buys over B is **~70x less wall-time**
(0.18-0.43 s vs 20.8-27.4 s) and a bounded, auditable set of documents read.
Anyone claiming router layering cuts tokens relative to an existing graph should
measure it; on our estate it did not.

So the honest summary is:

- **No index -> indexed retrieval: ~1,500x fewer context tokens.** Huge.
- **Broad graph -> organized graph: ~70-80x faster, comparable tokens.**
- **Per-answer output at a fixed budget: comparable.** No claim.

Run `tools/context_cost.py` on your own estate before repeating any of this.

## Token usage: no per-answer claim

Measured at equal budget on two production questions:

| Question | Organized | Broad |
|---|---|---|
| which repositories have no origin remote | 2,295 B | 4,742 B |
| what owns the desk service | 4,707 B | 4,627 B |

One lower, one level. **There is no measured token saving here and this repo does
not claim one.** A separate controlled benchmark on our estate scored a
generated-context compiler *worse* than control on tokens (30.000 vs 33.571;
13,603 vs 5,343 input tokens) — that was a different component tested alone, and
it is recorded here so the token question is not quietly assumed in either
direction.

End-to-end agent token spend with the organized graph has **not** been
instrumented. If you need that claim, measure it on your own runs.

## Withdrawn claims

- An early coverage figure of **90-100%** was invalid: post-freeze tuning put
  expected-answer strings into the graph nodes. The honest figure after removing
  the echoed question line was **70%**, and that grader was permanently retired
  for having appeared in version-control history.
- A fleet-wide prompt-cache ratio (47.8% warm) was initially cited as evidence
  for this method. It was **flat at 45.9-47.7% for three months before** the work
  landed, so it is real but **not attributable**. Withdrawn.

## Reproducing on your estate

```bash
python3 tools/census.py   --config config.json
python3 tools/manifest.py --config config.json
python3 tools/build.py    --config config.json
python3 tools/verify.py   --config config.json --broad-graph /path/to/broad/graph.json
```

Without `--broad-graph`, `verify.py` states plainly that it is measuring one arm
and proves no comparative gain.
