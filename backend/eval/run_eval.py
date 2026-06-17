import argparse
import asyncio
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.main import research
from app.research.search import fixtures, packets
from app.research.workflow import WATERSHEDS

WORDING = (
    "What supports culvert work at", "Which field reports cover", "What observations exist at",
    "What has been checked at", "Where are the monitoring gaps in", "What needs follow-up at",
)


async def run(workers, serial):
    sources = packets()
    comparisons = []
    for basin in WATERSHEDS:
        for phrase in WORDING:
            question = f"{phrase} {basin}?"
            reference = {source.id for source in sources if source.watershed == basin and "mirror" not in source.id}
            for count in dict.fromkeys([1, workers] if serial else [workers]):
                result = await research(question, fixtures(sources, .008), count)
                actual = set(result["citations"])
                comparisons.append({"workers": count, "question": question,
                                    "elapsed_ms": result["elapsed_ms"], "coverage": len(actual & reference) / len(reference),
                                    "unread_citations": sorted(actual - reference), "findings": result["findings"]})
    return comparisons


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--parallel", choices=[1, 2, 3], type=int, default=3)
    parser.add_argument("--compare-serial", action="store_true")
    parser.add_argument("--fixture", action="store_true")
    args = parser.parse_args()
    rows = asyncio.run(run(args.parallel, args.compare_serial))
    target = Path("output/research-eval.json")
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(rows, indent=2))
    print(f"{len(rows)} runs written to {target}")


if __name__ == "__main__":
    main()
