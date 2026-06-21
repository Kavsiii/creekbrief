import asyncio

from app.main import research
from app.research.events import Finding
from app.research.search import fixtures, packets
from app.research.workflow import accepts


def test_round_ids_guard_the_join():
    row = Finding(key="1:access", round_number=1, facet="access", outcome="missing",
                  sources=[], started=0, stopped=0)
    assert accepts(["1:access"], {}, 1, row)
    assert not accepts(["1:access"], {row.key: {}}, 1, row)
    assert not accepts(["1:access"], {}, 2, row)


def test_followup_and_deduplication():
    async def sample():
        kite = await research("Find the monitoring gaps at Kite Brook.", fixtures(packets()), 3)
        assert "kite-03" in kite["citations"] and not kite["gaps"]
        mill = await research("Review Mill Reach.", fixtures(packets()), 3)
        assert mill["duplicate_sources"] == 1
        assert "mill-mirror" not in mill["citations"]
        assert "revises mill-02" in mill["brief"]
    asyncio.run(sample())


def test_timeout_does_not_deadlock():
    result = asyncio.run(research("Review Mill Reach.", fixtures(packets(), failure="habitat"), 3, budget=2))
    assert result["gaps"] == ["habitat"]
    assert any(r["outcome"] == "timeout" for r in result["findings"])
    assert "mill-01" in result["citations"]
