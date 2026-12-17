"""
Gemini API Client — Lightweight REST client for Google AI Studio (Gemini API).
Uses GEMINI_API_KEY (free tier supported) via x-goog-api-key header with zero
third-party SDK dependencies, and falls back cleanly when offline or unconfigured.
"""
from __future__ import annotations

import os
import re
import sys
from typing import Any

import requests

DEFAULT_GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")


def _strip_code_fences(text: str) -> str:
    cleaned = text.strip()
    cleaned = re.sub(r"^```[a-zA-Z0-9_-]*\s*\n", "", cleaned)
    cleaned = re.sub(r"\n```\s*$", "", cleaned)
    return cleaned.strip()


def generate_code_with_gemini(
    system_instruction: str,
    user_prompt: str,
    model: str | None = None,
) -> str | None:
    """
    Calls the Gemini generateContent REST endpoint and returns raw code text,
    or None if GEMINI_API_KEY is unset or the request fails.
    """
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        print("[llm_client] GEMINI_API_KEY is not set; using deterministic fallback.", file=sys.stderr)
        return None

    target_model = (model or DEFAULT_GEMINI_MODEL).strip()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{target_model}:generateContent"

    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }

    payload: dict[str, Any] = {
        "systemInstruction": {
            "parts": [{"text": system_instruction}],
        },
        "contents": [
            {
                "role": "user",
                "parts": [{"text": user_prompt}],
            }
        ],
        "generationConfig": {
            "temperature": 0.2,
            "maxOutputTokens": 2048,
        },
    }

    try:
        resp = requests.post(
            url,
            headers=headers,
            json=payload,
            timeout=30,
        )
        if resp.status_code != 200:
            print(
                f"[llm_client] Gemini API ({target_model}) returned HTTP {resp.status_code}: {resp.text[:300]}",
                file=sys.stderr,
            )
            return None
        data = resp.json()
        candidates = data.get("candidates", [])
        if not candidates:
            return None
        parts = candidates[0].get("content", {}).get("parts", [])
        raw_text = "".join(p.get("text", "") for p in parts)
        return _strip_code_fences(raw_text) or None
    except Exception as exc:
        print(f"[llm_client] Gemini API request failed: {exc}", file=sys.stderr)
        return None