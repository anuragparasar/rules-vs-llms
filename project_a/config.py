"""Runtime settings. Override with environment variables (see .env.example)."""
from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _gcloud_project() -> str | None:
    exe = shutil.which("gcloud") or shutil.which("gcloud.cmd")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "config", "get-value", "project"], capture_output=True, text=True, timeout=20)
        return out.stdout.strip() or None
    except Exception:
        return None


@dataclass(frozen=True)
class Settings:
    project: str | None
    location: str = "global"
    model: str = "gemini-2.5-flash"
    # USD per 1M tokens, Vertex AI Gemini 2.5 Flash standard pricing (thinking tokens bill as output).
    # Verify at https://cloud.google.com/vertex-ai/generative-ai/pricing before quoting.
    price_in_per_m: float = 0.30
    price_out_per_m: float = 2.50
    usd_to_inr: float = 88.0
    cache_dir: Path = field(default_factory=lambda: ROOT / ".llm_cache")
    max_input_chars: int = 2000
    max_clarify_rounds: int = 3


@lru_cache(maxsize=1)
def settings() -> Settings:
    return Settings(
        project=os.getenv("GOOGLE_CLOUD_PROJECT") or _gcloud_project(),
        location=os.getenv("GOOGLE_CLOUD_LOCATION", "global"),
        model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
    )
