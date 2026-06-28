def test_followup_stops_after_the_declared_round_limit():
    import asyncio
    from app.main import research
    from app.research.search import fixtures

    result = asyncio.run(research("Where are the gaps on Alder Bend?", fixtures([]), 2, rounds=2))
    assert len(result["findings"]) == 5
    assert {row["round_number"] for row in result["findings"]} == {1, 2}
    assert result["gaps"] == ["access", "habitat", "maintenance"]
