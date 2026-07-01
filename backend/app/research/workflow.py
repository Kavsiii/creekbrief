import asyncio
from dataclasses import asdict
from time import monotonic

import httpx
from workflows import Context, Workflow, step
from workflows.events import StartEvent, StopEvent

from app.brief import markdown
from app.research.events import Finding, Review, Task

FACETS = ("access", "habitat", "maintenance")
WATERSHEDS = ("Mill Reach", "Kite Brook", "Alder Bend")


def accepts(expected, outcomes, round_number, finding):
    return finding.round_number == round_number and finding.key in expected and finding.key not in outcomes


class Research(Workflow):
    def __init__(self, search, workers=3, rounds=2, reads=3, budget=30, planner=None):
        super().__init__(timeout=budget + 3)
        self.search = search
        self.slots = asyncio.Semaphore(workers)
        self.rounds = rounds
        self.reads = reads
        self.budget = budget
        self.planner = planner

    async def queue(self, ctx, facets, round_number, district, deadline):
        keys = [f"{round_number}:{facet}" for facet in facets]
        await ctx.store.set("expected", keys)
        await ctx.store.set("round", round_number)
        for key, facet in zip(keys, facets, strict=True):
            ctx.send_event(Task(key=key, round_number=round_number, watershed=district, facet=facet, deadline=deadline))

    @step
    async def plan(self, ctx: Context, ev: StartEvent) -> Task | None:
        question = ev.question
        candidates = [name for name in WATERSHEDS if name.casefold() in question.casefold()]
        if len(candidates) != 1:
            raise ValueError("Name one watershed: Mill Reach, Kite Brook or Alder Bend.")
        await ctx.store.set("question", question)
        await ctx.store.set("district", candidates[0])
        await ctx.store.set("outcomes", {})
        deadline = monotonic() + self.budget
        await ctx.store.set("deadline", deadline)
        facets = FACETS
        if self.planner:
            try:
                async with asyncio.timeout(min(6, self.budget / 2)):
                    facets = await self.planner(question, FACETS)
            except TimeoutError:
                pass
        await self.queue(ctx, facets, 1, candidates[0], deadline)

    @step(num_workers=3)
    async def read(self, ev: Task) -> Finding:
        start = monotonic()
        records, result = [], "timeout"
        try:
            async with asyncio.timeout(max(0, ev.deadline - monotonic())):
                async with self.slots:
                    start = monotonic()
                    records = await self.search(ev.watershed, ev.facet, ev.round_number, self.reads)
                result = "read" if records else "missing"
        except TimeoutError:
            pass
        except (httpx.HTTPError, OSError, ValueError, KeyError):
            result = "error"
        return Finding(key=ev.key, round_number=ev.round_number, facet=ev.facet, outcome=result,
                       started=start, stopped=monotonic(),
                       sources=[asdict(r) | {"fingerprint": r.fingerprint} for r in records])

    @step(num_workers=1)
    async def join(self, ctx: Context, ev: Finding) -> Review | None:
        expected = await ctx.store.get("expected")
        current = await ctx.store.get("round")
        outcomes = await ctx.store.get("outcomes")
        if not accepts(expected, outcomes, current, ev):
            return None
        outcomes[ev.key] = ev.model_dump()
        await ctx.store.set("outcomes", outcomes)
        if set(expected).issubset(outcomes):
            return Review(round_number=current)
        return None

    @step(num_workers=1)
    async def reflect(self, ctx: Context, ev: Review) -> StopEvent | Task | None:
        outcomes = await ctx.store.get("outcomes")
        expected = await ctx.store.get("expected")
        deadline = await ctx.store.get("deadline")
        gaps = [outcomes[key]["facet"] for key in expected if outcomes[key]["outcome"] != "read"]
        if ev.round_number < self.rounds and gaps and monotonic() < deadline:
            await self.queue(ctx, gaps[:2], ev.round_number + 1, await ctx.store.get("district"), deadline)
            return None
        findings = list(outcomes.values())
        text, citations, duplicated, unresolved = markdown(await ctx.store.get("question"), findings)
        return StopEvent(result={"brief": text, "citations": citations, "duplicate_sources": duplicated,
                                 "gaps": unresolved, "findings": findings})
