"""Thin Vertex AI Gemini wrapper: structured output, retries, cost meter, response cache.

The cache exists so `python run_all.py` reproduces the reported LLM numbers
without re-billing. Pass fresh=True (or RUN_ALL --fresh) to call the model again.
Each cached entry stores the measured latency and token counts from the original call.
"""
from __future__ import annotations

import hashlib
import json
import time
from dataclasses import dataclass, field
from typing import TypeVar

from pydantic import BaseModel

from .config import settings

T = TypeVar("T", bound=BaseModel)


class LLMUnavailable(RuntimeError):
    pass


@dataclass
class Call:
    purpose: str
    latency_s: float
    tokens_in: int
    tokens_out: int
    cost_usd: float
    cached: bool


@dataclass
class Meter:
    calls: list[Call] = field(default_factory=list)

    def summary(self, purpose: str | None = None) -> dict:
        cs = [c for c in self.calls if purpose is None or c.purpose == purpose]
        if not cs:
            return {"calls": 0}
        lat = sorted(c.latency_s for c in cs)
        return {
            "calls": len(cs),
            "latency_p50_s": round(lat[len(lat) // 2], 2),
            "latency_p95_s": round(lat[min(len(lat) - 1, int(len(lat) * 0.95))], 2),
            "avg_tokens_in": round(sum(c.tokens_in for c in cs) / len(cs)),
            "avg_tokens_out": round(sum(c.tokens_out for c in cs) / len(cs)),
            "cost_per_1000_usd": round(1000 * sum(c.cost_usd for c in cs) / len(cs), 4),
        }


METER = Meter()
_client = None


def _get_client():
    global _client
    if _client is None:
        s = settings()
        if not s.project:
            raise LLMUnavailable("Set GOOGLE_CLOUD_PROJECT (and run `gcloud auth application-default login`).")
        from google import genai

        _client = genai.Client(vertexai=True, project=s.project, location=s.location)
    return _client


def _cost(tin: int, tout: int) -> float:
    s = settings()
    return tin / 1e6 * s.price_in_per_m + tout / 1e6 * s.price_out_per_m


def generate(
    prompt: str,
    *,
    purpose: str,
    system: str,
    schema: type[T] | None = None,
    temperature: float = 0.0,
    thinking_budget: int | None = None,
    sample: int = 0,
    fresh: bool = False,
    max_output_tokens: int | None = None,
) -> tuple[T | str, Call]:
    """Call Gemini. `sample` distinguishes repeated calls with the same prompt (determinism runs)."""
    s = settings()
    key_src = json.dumps([s.model, system, prompt, schema.__name__ if schema else None, temperature, thinking_budget, sample] + ([max_output_tokens] if max_output_tokens else []))
    key = hashlib.sha256(key_src.encode()).hexdigest()[:32]
    path = s.cache_dir / purpose / f"{key}.json"

    if path.exists() and not fresh:
        rec = json.loads(path.read_text(encoding="utf-8"))
        call = Call(purpose, rec["latency_s"], rec["tokens_in"], rec["tokens_out"], _cost(rec["tokens_in"], rec["tokens_out"]), True)
        METER.calls.append(call)
        text = rec["text"]
        return (schema.model_validate_json(text) if schema else text), call

    from google.genai import types

    cfg = types.GenerateContentConfig(system_instruction=system, temperature=temperature, max_output_tokens=max_output_tokens)
    if schema is not None:
        cfg.response_mime_type = "application/json"
        cfg.response_schema = schema
    if thinking_budget is not None:
        cfg.thinking_config = types.ThinkingConfig(thinking_budget=thinking_budget)

    client = _get_client()
    delay = 2.0
    for attempt in range(6):
        t0 = time.perf_counter()
        try:
            resp = client.models.generate_content(model=s.model, contents=prompt, config=cfg)
            break
        except Exception as e:  # 429 / 5xx -> back off; anything else -> raise
            msg = str(e)
            if attempt < 5 and any(code in msg for code in ("429", "500", "503", "RESOURCE_EXHAUSTED", "UNAVAILABLE")):
                time.sleep(delay)
                delay *= 2
                continue
            raise
    latency = time.perf_counter() - t0
    um = resp.usage_metadata
    tin = um.prompt_token_count or 0
    tout = (um.candidates_token_count or 0) + (getattr(um, "thoughts_token_count", 0) or 0)
    text = resp.text or ""

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"latency_s": latency, "tokens_in": tin, "tokens_out": tout, "text": text}), encoding="utf-8")
    call = Call(purpose, latency, tin, tout, _cost(tin, tout), False)
    METER.calls.append(call)
    return (schema.model_validate_json(text) if schema else text), call
