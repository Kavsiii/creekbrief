import json
import re

import httpx


def planner(key, model):
    if not key or not re.fullmatch(r"gemini-[a-z0-9][a-z0-9.-]*", model):
        raise ValueError("Set GEMINI_API_KEY and ANSWER_MODEL for the optional planner.")

    async def order(question, topics):
        prompt = {"instruction": "Order the three approved evidence topics by relevance to the question. "
                  "Return a JSON object with facets, containing each input topic exactly once.",
                  "question": question, "topics": list(topics)}
        try:
            async with httpx.AsyncClient(timeout=6) as client:
                response = await client.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    headers={"x-goog-api-key": key}, json={
                        "contents": [{"parts": [{"text": json.dumps(prompt)}]}],
                        "generationConfig": {"responseMimeType": "application/json"},
                    })
                response.raise_for_status()
            parts = response.json()["candidates"][0]["content"]["parts"]
            requested = json.loads("".join(p.get("text", "") for p in parts if not p.get("thought")))["facets"]
            if isinstance(requested, list) and len(requested) == len(topics) and set(requested) == set(topics):
                return requested
        except (ValueError, TypeError, KeyError, IndexError, httpx.HTTPError):
            pass
        return list(topics)
    return order
