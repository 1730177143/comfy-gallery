"""A hidden payload that is only a prompt.

Not every steganographic writer stores parameters: some hide nothing but the
prompt text. That is still worth showing, so it becomes a recipe with the prompt
and no sampler, under its own source so it is not mistaken for a NAI render.
"""

from __future__ import annotations

from typing import Any

from .graph import as_text


def build_from_stealth_prompt(payload: dict[str, Any]) -> dict[str, Any]:
    prompt = as_text(payload.get("stealth_text")) or as_text(payload.get("comment"))
    return {
        "source": "stealth",
        "positive": prompt,
        "negative": "",
        "models": {"checkpoints": [], "unet": [], "vae": [], "clip": [], "clip_skip": None},
        "loras": [],
        "samplers": [],
        "latent": {"width": None, "height": None, "batch": None,
                   "node": None, "estimated": False},
        "extras": [],
        "node_types": {},
        "node_count": 0,
        "warnings": [] if prompt else ["no_prompt"],
    }
