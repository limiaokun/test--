"""Read the local Codex model catalog (`codex debug models`)."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class CodexModel:
    slug: str
    display_name: str
    visibility: str
    supported_in_api: bool
    priority: int


def list_codex_models(
    executable: str,
    *,
    env: dict[str, str] | None = None,
    timeout: int = 20,
) -> list[CodexModel]:
    try:
        completed = subprocess.run(
            [executable, "debug", "models"],
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            env=env,
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"codex model catalog unavailable: {exc}") from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "").strip()[:300]
        raise RuntimeError(f"codex debug models failed: {detail or completed.returncode}")
    try:
        payload: Any = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError("codex debug models returned invalid JSON") from exc
    rows = payload.get("models") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise RuntimeError("codex debug models returned no models")
    models: list[CodexModel] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        slug = str(row.get("slug") or "").strip()
        if not slug:
            continue
        models.append(
            CodexModel(
                slug=slug,
                display_name=str(row.get("display_name") or slug),
                visibility=str(row.get("visibility") or ""),
                supported_in_api=bool(row.get("supported_in_api", True)),
                priority=int(row.get("priority") or 1000),
            )
        )
    return models


def pick_codex_model(
    executable: str,
    *,
    env: dict[str, str] | None = None,
) -> str | None:
    """Pick the first API-visible catalog model by Codex priority."""
    models = list_codex_models(executable, env=env)
    candidates = [
        model for model in models if model.visibility == "list" and model.supported_in_api
    ]
    if not candidates:
        candidates = [model for model in models if model.supported_in_api]
    if not candidates:
        return None
    candidates.sort(key=lambda model: (model.priority, model.slug))
    return candidates[0].slug
