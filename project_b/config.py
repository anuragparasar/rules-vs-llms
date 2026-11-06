"""Runtime settings. Override with environment variables (see .env.example)."""
from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(__file__).resolve().parent / "data"
RESULTS = ROOT / "results"


def _gcloud_project() -> str | None:
    exe = shutil.which("gcloud") or shutil.which("gcloud.cmd")
    if not exe:
        return None
    try:
        out = subprocess.run([exe, "config", "get-value", "project"], capture_output=True, text=True, timeout=20)
        return out.stdout.strip() or None
    except Exception:  # noqa: BLE001
        return None


@dataclass(frozen=True)
class Settings:
    project: str | None
    location: str = "global"
    model: str = "gemini-2.5-flash"
    # USD per 1M tokens, Vertex AI Gemini 2.5 Flash (thinking tokens bill as output). Verify before quoting.
    price_in_per_m: float = 0.30
    price_out_per_m: float = 2.50
    cache_dir: Path = field(default_factory=lambda: ROOT / ".llm_cache")


@lru_cache(maxsize=1)
def settings() -> Settings:
    return Settings(
        project=os.getenv("GOOGLE_CLOUD_PROJECT") or _gcloud_project(),
        location=os.getenv("GOOGLE_CLOUD_LOCATION", "global"),
        model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
    )
