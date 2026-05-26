import asyncio
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit
import json

import httpx

ROOT = Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class Source:
    id: str
    watershed: str
    facet: str
    title: str
    date: str
    publisher: str
    text: str
    url: str = ""
    replaces: str = ""

    @property
    def fingerprint(self):
        return sha256(" ".join(self.text.casefold().split()).encode()).hexdigest()


def packets():
    data = ROOT / "backend/eval/fixtures/packets.json"
    return [Source(*row) for row in json.loads(data.read_text())]


def fixtures(rows, delay=.02, failure=None):
    async def lookup(watershed, facet, round_number, limit):
        await asyncio.sleep(delay)
        if facet == failure:
            raise TimeoutError("fixture worker timeout")
        return [row for row in rows if row.watershed == watershed
                and row.facet == (facet if round_number == 1 else facet + "-followup")][:limit]
    return lookup


def approved(manifest, hosts):
    items = json.loads(manifest.read_text())
    allowed = {host.lower() for host in hosts}
    async def fetch(watershed, facet, round_number, limit):
        output = []
        for item in items:
            if (item["watershed"], item["facet"]) != (watershed, facet) or item.get("round", 1) != round_number:
                continue
            url = urlsplit(item["url"])
            if (url.scheme != "https" or url.hostname not in allowed or url.username is not None
                    or url.password is not None or url.port not in (None, 443)):
                continue
            async with httpx.AsyncClient(timeout=5, follow_redirects=False) as client:
                async with client.stream("GET", item["url"]) as response:
                    response.raise_for_status()
                    data = bytearray()
                    async for chunk in response.aiter_bytes():
                        data.extend(chunk)
                        if len(data) > 64 * 1024:
                            raise ValueError("Report exceeds 64 KiB.")
            if "text/plain" not in response.headers.get("content-type", ""):
                continue
            text = data.decode("utf-8")[:4000]
            output.append(Source(item["id"], watershed, facet, item["title"], item["date"],
                                 item["publisher"], text, item["url"]))
            if len(output) == limit:
                break
        return output
    return fetch
