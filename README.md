# CreekBrief

CreekBrief is a small research team for watershed project briefs. Given a question about one creek site, it sends parallel workers to read field reports on access, habitat and maintenance, collects their findings round by round, runs one follow-up round for topics that came back empty, and writes a Markdown brief with a source list, open questions and a full worker trace.

## Purpose

A watershed coordinator preparing a brief for culvert or bank work has to pull together reports from several organisations: a works department memo on footpath access, a water board temperature survey, a parks crew maintenance log, a volunteer count. Two problems come up every time. A copied memo in a town bulletin looks like a second, independent source when it is the same text. And a later report can correct an earlier one, for example a logger correction that reduces a 16-day overlap to 12 days, so citing the original without the correction gives the wrong number.

I built CreekBrief for that coordinator. The use case is one question about one of three fictional sites (Mill Reach, Kite Brook and Alder Bend), answered from checked-in report packets or from an approved list of HTTPS reports. The brief lists every source read with its publisher and date, counts a copied report once, keeps a correction next to the report it revises, and ends with the topics that still have no evidence and any worker that did not finish. The trace records what each worker did and how long it took, so the coordinator can see why a topic is empty.

## Prerequisites

- Python 3.12 and [uv](https://docs.astral.sh/uv/).
- [`llama-index-workflows`](https://pypi.org/project/llama-index-workflows/) and `httpx`, installed from [`requirements.txt`](backend/requirements.txt).
- Nothing else for `--fixture`, which reads the twelve report packets in [`packets.json`](backend/eval/fixtures/packets.json) through a source adapter with a fixed delay.
- Optional, for live reports: a JSON manifest of HTTPS plain-text reports, and the hostnames you approve.
- Optional, for the model planner: a Gemini API key and a `gemini-*` model name.

Settings come from a `.env` file at the repository root (copy [`.env.example`](.env.example)):

| Variable | Default | Meaning |
|---|---|---|
| `RESEARCH_WORKERS` | `3` | Concurrent source reads, 1 to 3. `--workers` overrides it. |
| `MAX_ROUNDS` | `2` | Research rounds, 1 or 2. The second round only runs for missing topics. |
| `READS_PER_TASK` | `3` | Reports a worker may read for one topic, 1 to 3. |
| `RUN_TIMEOUT_SECONDS` | `30` | Deadline for the whole run, above 0 and at most 120. |
| `OUTPUT_DIR` | `output/runs` | Where each run's folder is created. |
| `GEMINI_API_KEY`, `ANSWER_MODEL` | empty | Used only with `--model-plan`. |

## Architecture

Project type: Multi-agent deep research team. Parallel research workers, built as LlamaIndex Workflow steps, each read sources for one topic; a join step collects their findings, and a review step sends at most one follow-up round for topics still missing before writing a sourced brief. The workers read sources directly, and the only model call is an optional Gemini planner that orders the topics.

```
question naming one site
   │
   ▼
plan ── optional Gemini planner reorders [access, habitat, maintenance] (must be a permutation)
   │    sets run deadline, records the expected task keys for round 1
   ▼
Task 1:access   Task 1:habitat   Task 1:maintenance          (LlamaIndex Workflow events)
   │                │                  │
   ▼                ▼                  ▼
read workers ── semaphore(RESEARCH_WORKERS) ── timeout = time left before the run deadline
   │            every outcome is a Finding: read │ missing │ timeout │ error
   ▼
join (single worker)
   accepts a Finding only if its key is expected in the current round and not seen yet
   when every expected key has a Finding ─▶ Review
   ▼
reflect
   topics without sources, round < MAX_ROUNDS, time left?
      yes ─▶ queue round-2 Tasks for at most two of them ─▶ read ─▶ join ─▶ reflect
      no  ─▶ brief
   ▼
brief writer
   merge sources by ID and normalized-text hash (copies counted, not cited)
   note "This report revises <id>" for corrections
   open questions: topics with no source, workers that timed out or failed
   ▼
output/runs/<id>/brief.md   +   trace.json (question, workers, elapsed, citations, findings)
```

### The workflow

[`workflow.py`](backend/app/research/workflow.py) is a LlamaIndex `Workflow` with four steps that communicate through typed events defined in [`events.py`](backend/app/research/events.py):

- `plan` checks that the question names exactly one of the three sites, sets the run deadline, optionally asks the planner for a topic order, and emits one `Task` per topic. The planner gets at most six seconds or half the budget, whichever is less, and falls back to the default order.
- `read` runs with up to three step workers, but each read also has to take a slot from an `asyncio.Semaphore` sized by `RESEARCH_WORKERS`, which is what actually limits concurrency. Each read is wrapped in a timeout equal to the time left before the run deadline. Success, an empty result, a timeout and a fetch error all return a `Finding` with an outcome, the sources read, and start and stop timestamps.
- `join` runs as a single worker so its bookkeeping is never interleaved. It keeps the list of task keys expected in the current round (`1:access`, `2:habitat` and so on) and ignores any finding that belongs to another round or has already been recorded. When every expected key has a finding, it emits a `Review`.
- `reflect` lists the topics that did not come back with sources. If another round is allowed and time remains, it queues follow-up tasks for at most two of them. Otherwise it writes the brief and stops.

### Sources

[`search.py`](backend/app/research/search.py) provides two source adapters with the same signature. The fixture adapter waits a fixed delay, can be told to fail one topic with a timeout, and returns the packets for the site and topic (round-two reads look for `<topic>-followup` packets). The live adapter reads a manifest of report entries and, for each entry matching the site, topic and round, fetches it only if the URL is HTTPS, its host is on the allowlist exactly, it has no user info and uses the default port. It does not follow redirects, times out after 5 seconds, stops after 64 KiB, skips anything that is not `text/plain`, and keeps the first 4,000 characters.

### The brief

[`brief.py`](backend/app/brief.py) merges the sources from every finding in round and key order. A source is skipped if its ID was already seen or if its fingerprint (SHA-256 of the lowercased, whitespace-normalized text) matches one already kept; skipped copies are counted in `duplicate_sources`. Each kept source is listed with its ID, publisher, date, text and link, and a correction carries a line saying which report it revises. The open-questions section names every requested topic without a source and every task that ended in a timeout or error.

## The hard parts and how I solved them

| Hard part | How I solved it |
|---|---|
| A fan-out join waits for all workers. If one worker hangs or raises, the join never fires and the whole run stalls until the outer timeout kills it, losing the evidence the other workers already found. | Every read ends in a `Finding`, including timeouts and fetch errors, so the join always receives one event per task. Each read's timeout is the time left before the run deadline. A test fails the habitat topic in both rounds under a 2-second budget and checks that the run finishes, cites the access report, records the timeout and names habitat as the open topic. |
| Late or repeated events can confuse the join. A round-one finding that arrives after round two has started would otherwise count toward the wrong round. | The join stores the exact keys expected in the current round, keyed by round number, and accepts a finding only if its key is expected, its round is current, and it has not been recorded. A test checks all three rejections. |
| A copied memo looks like corroboration. Mill Reach's footpath memo was republished in the town bulletin under a different ID and date with identical text. | Sources are deduplicated by ID and by a hash of their normalized text, so the copy is counted in `duplicate_sources` and left out of the citations. The fixture evaluation excludes the mirror from the expected source set, so citing it would count as an unread citation. A test checks the Mill Reach brief has one duplicate and no `mill-mirror` citation. |
| Deduplication must not throw away corrections. The logger correction is a different text from the same publisher about the same survey. | Corrections have different text and their own ID, so they survive deduplication, and each source carries a `replaces` field. The brief prints "This report revises mill-02." under the correction so both numbers are visible together. A test checks that line is present. |
| Follow-up research can keep searching until the deadline without finding anything new. | There is at most one follow-up round, it covers at most two missing topics, and it only starts if time remains. Topics still missing after that are listed in the brief. A test with an empty source set checks that the run stops after exactly five findings (three in round one, two in round two) and reports all three topics as gaps. |
| A model planner could drop or invent research topics. | The planner may only reorder the three approved topics. Its reply must be a list containing each topic exactly once; anything else, or a timeout, falls back to the default order. |
| Live report URLs come from a file and could point anywhere. | The live adapter only fetches HTTPS URLs whose host exactly matches an `--allow-host` value, with no credentials and no custom port, and the CLI refuses a manifest without at least one approved host. A test checks that an `http://` URL and a look-alike subdomain are both skipped. |
| Parallelism should change timing only. If three workers read different sources than one worker, the comparison is meaningless. | Workers share the same adapter and the brief merges findings in a fixed round-and-key order. A test runs Mill Reach with one and three workers and checks the citations and per-task outcomes are identical. |

## Evals & results

### Serial against parallel

[`run_eval.py`](backend/eval/run_eval.py) asks six differently worded questions about each of the three sites (18 questions) with one worker and with three, using the fixture adapter with an 8 ms delay per read. Coverage is the share of a site's report IDs (excluding the mirror) that the brief cites, and an unread citation is a cited ID outside that set. Results from a real run:

| Workers | Briefs with complete coverage | Unread citations | Runs that needed a follow-up round | Median elapsed |
|---:|---:|---:|---:|---:|
| 1 | 18/18 | 0 | 6/18 | 32.3 ms |
| 3 | 18/18 | 0 | 6/18 | 13.4 ms |

Both modes cited exactly the same sources. The six follow-up runs are the Kite Brook questions: the habitat topic has no round-one report, and the follow-up round finds the late reed count. Three workers cut the median by about 59%, which is the overlap of three 8 ms reads that run one at a time in serial mode. The timing describes the fixture workload; live fetch times depend on the report hosts. An earlier run of the same command gave 34.3 ms and 15.6 ms.

### Example briefs

Mill Reach, three workers, all topics found in round one:

```
## Evidence

- **mill-01** · Northbank Works · 2025-09-13. The mill footpath has a six-metre bypass along the eastern bank.
- **mill-02** · Water Board · 2025-05-07. Temperature loggers above and below the culvert overlapped for 16 days.
- **mill-03** · Water Board · 2025-06-01. A logger swap reduced the valid overlap to 12 days.
  This report revises mill-02.
- **mill-04** · Parks Crew · 2025-07-19. The downstream grate needed clearing twice in June.

## Open questions

Each requested topic has at least one source.
```

The copied footpath memo was read and counted as one duplicate. Kite Brook with the habitat worker forced to time out:

```
## Open questions

- No usable evidence for habitat.
- Worker did not finish 1:habitat.
- Worker did not finish 2:habitat.
```

Access and maintenance evidence is kept, the follow-up round retried habitat once, and both timeouts are named.

I have not recorded a run against a live manifest or with the Gemini planner, so all numbers here come from the fixture adapter.

### Tests

Six tests cover the round-key guard on the join, the Kite Brook follow-up and Mill Reach deduplication and revision note, a timed-out topic that does not stall the run, the follow-up round limit, identical sources in serial and parallel runs, and the live URL filter.

```sh
cd backend
uv run python -m pytest -q          # 6 passed
```

## Usage

Set up from `backend/`:

```sh
cd backend
uv venv --python 3.12
uv pip install -r requirements.txt -r requirements-dev.txt
```

Research one site. The question must name exactly one of Mill Reach, Kite Brook or Alder Bend:

```sh
uv run python -m app.main "What evidence supports work at Mill Reach?" --fixture
```

The command prints one line per finding (task key, outcome, number of sources) and the run folder:

```
1:habitat read 2
1:maintenance read 1
1:access read 2
output/runs/6a2699e1ec8c
```

Open `brief.md` and `trace.json` in that folder. The trace holds the question, worker count, elapsed time, citations, duplicate count, gaps, and every finding with its sources and timestamps.

Force a worker failure to see the timeout path:

```sh
uv run python -m app.main "What is missing at Kite Brook?" --fixture --fail-facet habitat
```

Other options: `--workers 1` to run serially, `--model-plan` to let Gemini order the topics, and a live source list with `--manifest`:

```sh
uv run python -m app.main "What has been checked at Alder Bend?" \
  --manifest reports.json --allow-host reports.example.org --allow-host data.example.org
```

The manifest is a JSON array of objects with `id`, `watershed`, `facet` (`access`, `habitat` or `maintenance`), `title`, `date`, `publisher` and `url`, plus an optional `round: 2` for follow-up reports. Each approved host needs its own `--allow-host`, and `--fixture` and `--manifest` cannot be combined.

Run the serial and parallel comparison:

```sh
uv run python eval/run_eval.py --parallel 3 --compare-serial --fixture
```

It writes every run with its coverage, unread citations, timing and findings to `output/research-eval.json` under the current directory.
