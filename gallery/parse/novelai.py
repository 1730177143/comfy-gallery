"""Read the generation data NovelAI writes into a PNG.

NovelAI stores a JSON blob in the ``Comment`` text chunk (``prompt``, ``uc``,
``steps``, ``scale``, ``seed``, ``sampler``, size and so on), plus a plain
``Description`` copy of the prompt. The older NAIDiffusion build used an
``sd-metadata`` chunk instead; both are accepted here.
"""

from __future__ import annotations

import json
from typing import Any

from ..parse.graph import as_number, as_text


def _maybe_json(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if not isinstance(value, str) or not value.strip():
        return {}
    text = value.strip()
    if not text.startswith("{"):
        index = text.find("{")
        if index < 0:
            return {}
        text = text[index:]
    try:
        decoded = json.loads(text)
    except ValueError:
        return {}
    return decoded if isinstance(decoded, dict) else {}


def _sampler_name(data: dict[str, Any]) -> str:
    sampler = as_text(data.get("sampler")) or "k_euler"
    schedule = as_text(data.get("noise_schedule"))
    # NovelAI keeps sampler and schedule apart; the panel shows one field.
    return f"{sampler} · {schedule}" if schedule else sampler


def _char_lines(value: Any) -> str:
    """Character prompts of a V4 caption object, one per line."""
    if not isinstance(value, dict):
        return ""
    caption = value.get("caption") if isinstance(value.get("caption"), dict) else value
    lines: list[str] = []
    for entry in caption.get("char_captions") or []:
        if not isinstance(entry, dict):
            continue
        text = str(entry.get("char_caption") or "").strip()
        if not text:
            continue
        label = "char"
        centers = entry.get("centers")
        if isinstance(centers, list) and centers and isinstance(centers[0], dict):
            try:
                label = "char@{:.2f},{:.2f}".format(
                    float(centers[0].get("x", 0.0)), float(centers[0].get("y", 0.0)))
            except (TypeError, ValueError):
                label = "char"
        lines.append(f"[{label}] {text}")
    return "\n".join(lines)


def _caption_text(value: Any) -> str:
    """A prompt value: a plain string, or a V4 caption object."""
    if isinstance(value, str):
        return value.strip()
    if not isinstance(value, dict):
        return ""
    caption = value.get("caption") if isinstance(value.get("caption"), dict) else value
    base = caption.get("base_caption")
    text = base.strip() if isinstance(base, str) else ""
    chars = _char_lines(value)
    if chars and chars not in text:
        text = f"{text}\n{chars}".strip() if text else chars
    return text


def build_from_novelai(payload: dict[str, Any]) -> dict[str, Any]:
    data = _maybe_json(payload.get("comment")) or _maybe_json(payload.get("sd_metadata"))

    prompt = _caption_text(data.get("prompt")) or _caption_text(data.get("v4_prompt"))
    if not prompt:
        prompt = as_text(payload.get("description"))
    else:
        chars = _char_lines(data.get("v4_prompt"))
        if chars and chars not in prompt:
            prompt = f"{prompt}\n{chars}"
    negative = (_caption_text(data.get("uc"))
                or _caption_text(data.get("v4_negative_prompt"))
                or _caption_text(data.get("negative_prompt")))

    software = (as_text(data.get("Software")) or as_text(data.get("Source"))
                or as_text(payload.get("software")) or as_text(payload.get("source")))
    checkpoints = ([{"name": software, "path": software, "node": None,
                     "node_class": "novelai", "title": "Model"}] if software else [])

    extras: list[dict[str, Any]] = []
    for key, label in (
        ("request_type", "Request type"),
        ("uncond_scale", "Uncond scale"),
        ("add_original_image", "Original image"),
        ("legacy_v3_extend", "Legacy v3 extend"),
        ("noise_schedule", "Noise schedule"),
        ("sm", "SMEA"),
        ("sm_dyn", "SMEA DYN"),
        ("dynamic_thresholding", "Dynamic thresholding"),
        ("cfg_rescale", "CFG rescale"),
        ("controlnet_strength", "ControlNet strength"),
        ("n_samples", "Batch"),
    ):
        value = data.get(key)
        if value in (None, "", 0, False):
            continue
        extras.append({
            "kind": key,
            "label": label,
            "value": ("yes" if value is True else "no" if value is False else as_text(value)),
            "node": None,
            "node_class": "novelai",
        })

    width = as_number(data.get("width"))
    height = as_number(data.get("height"))
    batch = as_number(data.get("n_samples"))

    sampler_pass = {
        "node": None,
        "title": "NovelAI",
        "node_class": "novelai",
        "steps": as_number(data.get("steps")),
        "cfg": as_number(data.get("scale")),
        "sampler": _sampler_name(data),
        "scheduler": as_text(data.get("noise_schedule")) or None,
        "seed": as_number(data.get("seed")),
        "denoise": None,
        "start_at_step": None,
        "end_at_step": None,
        "skipped": False,
    }

    return {
        "source": "novelai",
        "positive": prompt,
        "negative": negative,
        "models": {"checkpoints": checkpoints, "unet": [], "vae": [], "clip": [],
                   "clip_skip": None},
        "loras": [],
        "samplers": [sampler_pass],
        "latent": {
            "width": int(width) if width else None,
            "height": int(height) if height else None,
            "batch": batch,
            "node": None,
            "estimated": False,
        },
        "extras": extras,
        "node_types": {},
        "node_count": 0,
        "warnings": [] if prompt else ["no_prompt"],
    }


def looks_like_novelai(payload: dict[str, Any]) -> bool:
    """True when the file carries a NovelAI comment or an NAIDiffusion blob."""
    if payload.get("sd_metadata"):
        return True
    comment = payload.get("comment")
    if not comment:
        return False
    data = _maybe_json(comment)
    if not data:
        return False
    # A Comment chunk that carries a prompt and sampler parameters is NovelAI's;
    # other tools also use Comment, but not with this shape. V4 may keep the
    # text only in the caption objects, so prompt alone is not required.
    has_prompt = bool(data.get("prompt") or data.get("v4_prompt") or data.get("Description"))
    has_params = bool(data.get("steps") or data.get("sampler") or data.get("seed")
                      or data.get("scale") or data.get("noise_schedule"))
    return bool(has_prompt and has_params)
