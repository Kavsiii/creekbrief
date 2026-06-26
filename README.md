# CreekBrief

A watershed coordinator often has to check several reports before writing a project brief. A mirror can look like a second source, and an updated count can conflict with the field notes.

CreekBrief reads evidence in parallel, checks which topics are still open, and writes a brief with a source list and worker trace. Its sample packets cover three fictional watersheds.

## Architecture

~~~text
question -> LlamaIndex task events -> bounded source workers -> round join
                                   -> follow up on open topics -> Markdown brief
~~~

Python 3.12 and LlamaIndex Workflows run the plan. HTTPX reads approved public text reports in live source mode. The join waits for unique task IDs in the current round, including timeout results. The writer uses the source records directly so every published link points to a report the run read.

## Setup

~~~sh
cd backend
uv venv --python 3.12
uv pip install -r requirements.txt -r requirements-dev.txt
~~~

Fixture mode requires no credentials. A live source manifest is a JSON array containing `id`, `watershed`, `facet`, `title`, `date`, `publisher`, and `url`. Optional `round: 2` marks a follow-up source. Use `--manifest` and repeat `--allow-host` for each approved HTTPS host. The reader accepts bounded plain-text reports.

## Usage

~~~sh
uv run python -m app.main "What evidence supports work at Mill Reach?" --fixture
uv run python -m app.main "What is missing at Kite Brook?" --fixture --fail-facet habitat
uv run python eval/run_eval.py --parallel 3 --compare-serial --fixture
uv run python -m pytest -q
~~~

Open `brief.md` and `trace.json` in the printed output directory. On Mill Reach, the duplicate memo counts once and the later logger correction keeps its link to the original count. The serial comparison measures the same fixture work with one and three workers.
