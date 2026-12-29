"""Small async OpenRouter client for data generation: JSON output, retries, cost tracking."""

import asyncio
import json
import os
import random
import re
from dataclasses import dataclass, field
from pathlib import Path

import httpx

URL = "https://openrouter.ai/api/v1/chat/completions"
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


def api_key() -> str:
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not key and ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf8").splitlines():
            if line.startswith("OPENROUTER_API_KEY="):
                key = line.split("=", 1)[1].split("#", 1)[0].strip()
    if not key:
        raise SystemExit("OPENROUTER_API_KEY is not set (env or repo .env)")
    return key


class LLMError(RuntimeError):
    pass


@dataclass
class Usage:
    calls: int = 0
    failures: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost: float = 0.0
    by_model: dict[str, float] = field(default_factory=dict)


def parse_json(content: str) -> dict:
    content = content.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", content, re.S)
    if fence:
        content = fence.group(1).strip()
    start, end = content.find("{"), content.rfind("}")
    if start < 0 or end < 0:
        raise LLMError("no JSON object in response")
    return json.loads(content[start : end + 1])


class Client:
    def __init__(self, concurrency: int = 16, timeout: float = 120):
        self.sem = asyncio.Semaphore(concurrency)
        self.http = httpx.AsyncClient(
            timeout=timeout,
            headers={"Authorization": f"Bearer {api_key()}", "X-Title": "AwaazBench data generation"},
        )
        self.usage = Usage()
        self.unsupported: dict[str, set[str]] = {}

    async def close(self) -> None:
        await self.http.aclose()

    async def json(self, model: str, system: str, user: str, temperature: float = 0.9,
                   max_tokens: int = 2000, retries: int = 4) -> dict:
        body = {
            "model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": temperature,
            "max_tokens": max_tokens,
            "response_format": {"type": "json_object"},
            "reasoning": {"enabled": False},
            "usage": {"include": True},
        }
        last: Exception | None = None
        # Optional parameters some providers reject; dropped one by one on a 400/404.
        optional = [k for k in ("reasoning", "response_format") if k not in self.unsupported.get(model, set())]
        for k in self.unsupported.get(model, set()):
            body.pop(k, None)
        async with self.sem:
            for attempt in range(retries + 1):
                try:
                    resp = await self.http.post(URL, json=body)
                    if resp.status_code in (400, 404) and optional:
                        dropped = optional.pop(0)
                        body.pop(dropped, None)
                        self.unsupported.setdefault(model, set()).add(dropped)
                        continue
                    if resp.status_code == 429 and attempt >= 1:
                        # provider rate limit: give up early so the caller can switch models
                        self.usage.failures += 1
                        raise LLMError(f"{model}: HTTP 429 (rate limited)")
                    if resp.status_code in (408, 429) or resp.status_code >= 500:
                        raise LLMError(f"HTTP {resp.status_code}")
                    if resp.status_code >= 400:
                        self.usage.failures += 1
                        raise LLMError(f"{model}: HTTP {resp.status_code}: {resp.text[:200]}")
                    data = resp.json()
                    if "error" in data:
                        raise LLMError(str(data["error"])[:200])
                    self._account(model, data.get("usage") or {})
                    return parse_json(data["choices"][0]["message"]["content"] or "")
                except LLMError as e:
                    if "rate limited" in str(e) or ("HTTP 4" in str(e) and "HTTP 408" not in str(e)
                                                    and "HTTP 429" not in str(e)):
                        raise  # a client error (or a persistent rate limit) will not succeed on retry
                    last = e
                    if attempt < retries:
                        await asyncio.sleep(min(30, 2**attempt) + random.random())
                except (httpx.HTTPError, json.JSONDecodeError, KeyError, IndexError) as e:
                    last = e
                    if attempt < retries:
                        await asyncio.sleep(min(30, 2**attempt) + random.random())
            self.usage.failures += 1
            raise LLMError(f"{model}: {last}")

    def _account(self, model: str, usage: dict) -> None:
        self.usage.calls += 1
        self.usage.prompt_tokens += usage.get("prompt_tokens", 0)
        self.usage.completion_tokens += usage.get("completion_tokens", 0)
        cost = float(usage.get("cost") or 0)
        self.usage.cost += cost
        self.usage.by_model[model] = self.usage.by_model.get(model, 0) + cost
