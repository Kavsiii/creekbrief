def test_followup_stops_after_the_declared_round_limit():
    import asyncio
    from app.main import research
    from app.research.search import fixtures

    result = asyncio.run(research("Where are the gaps on Alder Bend?", fixtures([]), 2, rounds=2))
    assert len(result["findings"]) == 5
    assert {row["round_number"] for row in result["findings"]} == {1, 2}
    assert result["gaps"] == ["access", "habitat", "maintenance"]


def test_serial_and_parallel_have_the_same_sources():
    import asyncio
    from app.main import research
    from app.research.search import fixtures, packets

    async def run():
        search = fixtures(packets())
        serial = await research("Review Mill Reach", search, 1)
        parallel = await research("Review Mill Reach", search, 3)
        def keys(result):
            return {(row["key"], row["outcome"]) for row in result["findings"]}
        assert set(serial["citations"]) == set(parallel["citations"])
        assert keys(serial) == keys(parallel)
    asyncio.run(run())


def test_live_source_filter_is_exact_and_https(tmp_path):
    import asyncio
    import json
    from app.research.search import approved

    manifest = tmp_path / "live.json"
    manifest.write_text(json.dumps([{"watershed":"Mill Reach", "facet":"access", "url": url}
                                   for url in ("http://reports.test/source", "https://reports.test.other.test/source")]))
    search = approved(manifest, ["reports.test"])
    assert asyncio.run(search("Mill Reach", "access", 1, 2)) == []
