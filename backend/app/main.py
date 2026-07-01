import argparse
import asyncio
import json
from os import getenv
from pathlib import Path
from time import monotonic
from uuid import uuid4

from dotenv import load_dotenv

from app.research.search import ROOT, approved, fixtures, packets
from app.research.workflow import Research


async def research(question, lookup, workers, rounds=2, reads=3, budget=30, planner=None):
    started = monotonic()
    result = await Research(lookup, workers=workers, rounds=rounds, reads=reads, budget=budget, planner=planner).run(question=question)
    return {"question": question, "workers": workers, "elapsed_ms": round((monotonic() - started) * 1000, 2),
            **result}


def write(result, path):
    path.mkdir(parents=True, exist_ok=False)
    (path / "brief.md").write_text(result["brief"], encoding="utf-8")
    (path / "trace.json").write_text(json.dumps(result, indent=2), encoding="utf-8")


def main():
    load_dotenv(ROOT / ".env")
    parser = argparse.ArgumentParser()
    parser.add_argument("question")
    parser.add_argument("--fixture", action="store_true")
    parser.add_argument("--workers", type=int, default=int(getenv("RESEARCH_WORKERS", "3")))
    parser.add_argument("--fail-facet", choices=["access", "habitat", "maintenance"])
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--model-plan", action="store_true")
    parser.add_argument("--allow-host", action="append", default=[])
    args = parser.parse_args()
    if not 1 <= args.workers <= 3 or (args.fixture and args.manifest):
        parser.error("Use one to three workers and one source mode.")
    if args.manifest and not args.allow_host:
        parser.error("Provide the approved host for every live source.")
    lookup = approved(args.manifest, args.allow_host) if args.manifest else fixtures(packets(), failure=args.fail_facet)
    rounds = int(getenv("MAX_ROUNDS", "2"))
    reads = int(getenv("READS_PER_TASK", "3"))
    budget = float(getenv("RUN_TIMEOUT_SECONDS", "30"))
    if not 1 <= rounds <= 2 or not 1 <= reads <= 3 or not 0 < budget <= 120:
        parser.error("Check the round, read and time limits.")
    try:
        from shared.llm import planner

        model = planner(getenv("GEMINI_API_KEY", ""), getenv("ANSWER_MODEL", "")) if args.model_plan else None
        result = asyncio.run(research(args.question, lookup, args.workers, rounds, reads, budget, model))
    except (ValueError, RuntimeError) as exc:
        parser.error(str(exc))
    target = ROOT / (getenv("OUTPUT_DIR") or "output/runs") / uuid4().hex[:12]
    write(result, target)
    for step in result["findings"]:
        print(step["key"], step["outcome"], len(step["sources"]))
    print(target)


if __name__ == "__main__":
    main()
