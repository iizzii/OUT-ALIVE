#!/usr/bin/env python3
"""Zero-SDK Resilient Free Multi-Provider LLM Failover Router for OUT-ALIVE Studio.
Auto-loads OUT-ALIVE/.env and falls back to ~/.fiblets/.env so existing free keys work immediately.
Chain: Groq -> Gemini -> OpenRouter (free) -> NVIDIA NIM -> Mistral -> DeepSeek -> Ollama (local).
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ORDER = "gemini,groq,openrouter,nvidia,mistral,deepseek,ollama"

LIVE_DEFAULTS: dict[str, list[str]] = {
    "groq": ["openai/gpt-oss-120b", "qwen/qwen3.8-27b", "openai/gpt-oss-20b"],
    "gemini": ["gemini-3-flash-preview", "gemini-3.1-flash-lite", "gemini-flash-latest"],
    "openrouter": [
        "openrouter/free",
        "google/gemma-4-31b-it:free",
        "google/gemma-4-26b-a4b-it:free",
        "nvidia/nemotron-3-ultra-550b-a55b:free",
    ],
    "nvidia": ["qwen/qwen4-35b-a3b", "google/gemma-3-12b-it"],
    "mistral": ["mistral-small-latest", "mistral-large-latest"],
    "deepseek": ["deepseek-chat"],
}

DEAD_MODELS = {
    "llama-3.3-70b-versatile",
    "meta/llama-3.3-70b-instruct",
    "meta-llama/llama-3.3-70b-instruct:free",
    "gemini-2.0-flash",
    "gemini-2.5-flash",
    "deepseek-ai/deepseek-v3.2",
}


def load_studio_env() -> None:
    for p in (ROOT / ".env", Path.home() / ".fiblets" / ".env"):
        if p.exists():
            load_dotenv(p, override=False)


@dataclass
class ProviderSpec:
    name: str
    url: str
    api_key: str
    models: list[str]
    headers: dict[str, str]
    timeout_s: float = 90.0


def _split_csv(val: str) -> list[str]:
    return [x.strip() for x in val.split(",") if x.strip()]


def _merge_models(env_name: str, provider: str) -> list[str]:
    raw = _split_csv(os.getenv(env_name, ""))
    live = [m for m in raw if m not in DEAD_MODELS]
    for fallback in LIVE_DEFAULTS.get(provider, []):
        if fallback not in live:
            live.append(fallback)
    return live


def _ollama_has_model(base_url: str, model: str) -> bool:
    root_url = base_url.rstrip("/").removesuffix("/v1")
    try:
        with urllib.request.urlopen(f"{root_url}/api/tags", timeout=1.0) as resp:
            if resp.status != 200:
                return False
            data = json.loads(resp.read().decode("utf-8"))
            names = [m.get("name", "") for m in data.get("models", [])]
            return any(n == model or n.startswith(f"{model}:") for n in names)
    except Exception:
        return False


def get_configured_providers() -> list[ProviderSpec]:
    load_studio_env()
    # Prefer OUT-ALIVE's order (Gemini 3 Flash -> Groq -> OpenRouter -> NVIDIA) unless OUT-ALIVE/.env overrides
    raw_order = os.getenv("OUTALIVE_LLM_ORDER") or DEFAULT_ORDER
    order = _split_csv(raw_order.lower())
    available: dict[str, ProviderSpec] = {}

    if os.getenv("GROQ_API_KEY", "").strip():
        available["groq"] = ProviderSpec(
            name="groq",
            url="https://api.groq.com/openai/v1/chat/completions",
            api_key=os.getenv("GROQ_API_KEY", "").strip(),
            models=_merge_models("GROQ_MODELS", "groq"),
            headers={},
        )

    gemini_key = (
        os.getenv("GEMINI_API_KEY", "").strip()
        or os.getenv("GOOGLE_API_KEY", "").strip()
        or os.getenv("G_API_KEY", "").strip()
    )
    if gemini_key:
        available["gemini"] = ProviderSpec(
            name="gemini",
            url="https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
            api_key=gemini_key,
            models=_merge_models("GEMINI_MODELS", "gemini"),
            headers={},
        )

    if os.getenv("OPENROUTER_API_KEY", "").strip():
        available["openrouter"] = ProviderSpec(
            name="openrouter",
            url="https://openrouter.ai/api/v1/chat/completions",
            api_key=os.getenv("OPENROUTER_API_KEY", "").strip(),
            models=_merge_models("OPENROUTER_MODELS", "openrouter"),
            headers={"HTTP-Referer": "https://github.com/iizzii/OUT-ALIVE", "X-Title": "OUT-ALIVE Studio"},
        )

    if os.getenv("NVIDIA_API_KEY", "").strip():
        available["nvidia"] = ProviderSpec(
            name="nvidia",
            url="https://integrate.api.nvidia.com/v1/chat/completions",
            api_key=os.getenv("NVIDIA_API_KEY", "").strip(),
            models=_merge_models("NVIDIA_MODELS", "nvidia"),
            headers={},
        )

    if os.getenv("MISTRAL_API_KEY", "").strip():
        available["mistral"] = ProviderSpec(
            name="mistral",
            url="https://api.mistral.ai/v1/chat/completions",
            api_key=os.getenv("MISTRAL_API_KEY", "").strip(),
            models=_merge_models("MISTRAL_MODELS", "mistral"),
            headers={},
        )

    if os.getenv("DEEPSEEK_API_KEY", "").strip():
        available["deepseek"] = ProviderSpec(
            name="deepseek",
            url="https://api.deepseek.com/chat/completions",
            api_key=os.getenv("DEEPSEEK_API_KEY", "").strip(),
            models=_merge_models("DEEPSEEK_MODELS", "deepseek"),
            headers={},
        )

    ollama_model = os.getenv("OLLAMA_MODEL", "").strip()
    ollama_base = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/v1").strip()
    if ollama_model and _ollama_has_model(ollama_base, ollama_model):
        available["ollama"] = ProviderSpec(
            name="ollama",
            url=f"{ollama_base.rstrip('/')}/chat/completions",
            api_key="ollama",
            models=[ollama_model],
            headers={},
            timeout_s=120.0,
        )

    ordered: list[ProviderSpec] = []
    for name in order:
        if name in available:
            ordered.append(available[name])
    for name, spec in available.items():
        if name not in order:
            ordered.append(spec)
    return ordered


def extract_json_object(raw_text: str) -> Any:
    """Strip <think> blocks and markdown fences, repair common trailing commas, and parse JSON."""
    txt = re.sub(r"<think>[\s\S]*?</think>", "", raw_text or "", flags=re.IGNORECASE).strip()
    fence = re.search(r"```(?:json)?\s*([\s\S]*?)```", txt, flags=re.IGNORECASE)
    if fence:
        txt = fence.group(1).strip()

    candidates = [txt]
    start = txt.find("{")
    end = txt.rfind("}")
    if start >= 0 and end > start:
        sub = txt[start : end + 1]
        candidates.append(sub)
        candidates.append(re.sub(r",\s*([}\]])", r"\1", sub))

    last_err: Exception | None = None
    for cand in candidates:
        try:
            return json.loads(cand)
        except Exception as exc:
            last_err = exc
    raise ValueError(f"Model response did not contain valid JSON: {last_err}")


def chat_json(
    system_prompt: str,
    user_prompt: str,
    temperature: float = 0.82,
    max_tokens: int = 7000,
) -> tuple[Any, str]:
    """Call configured free LLM providers in failover order and return (parsed_json, provider_model_label)."""
    providers = get_configured_providers()
    if not providers:
        raise RuntimeError(
            "No LLM API keys configured. Add GROQ_API_KEY, GEMINI_API_KEY, or OPENROUTER_API_KEY in .env (or use One-Shot Bundle tab)."
        )

    errors: list[str] = []
    for spec in providers:
        for model in spec.models:
            headers = {
                "Authorization": f"Bearer {spec.api_key}",
                "Content-Type": "application/json",
                **spec.headers,
            }
            payload: dict[str, Any] = {
                "model": model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": temperature,
                "max_tokens": max_tokens,
            }
            if spec.name in {"groq", "mistral", "deepseek", "gemini"}:
                payload["response_format"] = {"type": "json_object"}

            try:
                resp = requests.post(spec.url, headers=headers, json=payload, timeout=spec.timeout_s)
                if resp.status_code == 400 and "response_format" in payload:
                    payload.pop("response_format", None)
                    resp = requests.post(spec.url, headers=headers, json=payload, timeout=spec.timeout_s)
                if resp.status_code != 200:
                    errors.append(f"{spec.name}/{model}: HTTP {resp.status_code} {resp.text[:140]}")
                    continue
                data = resp.json()
                content = data["choices"][0]["message"]["content"]
                parsed = extract_json_object(content)
                return parsed, f"{spec.name}/{model}"
            except Exception as exc:
                errors.append(f"{spec.name}/{model}: {str(exc)[:140]}")
                continue

    raise RuntimeError("All configured LLM providers failed:\n" + "\n".join(errors[-6:]))


def test_providers() -> list[dict[str, Any]]:
    providers = get_configured_providers()
    results: list[dict[str, Any]] = []
    for spec in providers:
        model = spec.models[0]
        t0 = time.time()
        try:
            resp = requests.post(
                spec.url,
                headers={"Authorization": f"Bearer {spec.api_key}", "Content-Type": "application/json", **spec.headers},
                json={
                    "model": model,
                    "messages": [{"role": "user", "content": 'Reply with JSON {"ok":true}'}],
                    "max_tokens": 30,
                },
                timeout=18,
            )
            ms = int((time.time() - t0) * 1000)
            results.append({
                "provider": spec.name,
                "model": model,
                "ok": resp.status_code == 200,
                "status": resp.status_code,
                "latency_ms": ms,
                "error": "" if resp.status_code == 200 else resp.text[:120],
            })
        except Exception as exc:
            results.append({
                "provider": spec.name,
                "model": model,
                "ok": False,
                "status": 0,
                "latency_ms": int((time.time() - t0) * 1000),
                "error": str(exc)[:120],
            })
    return results


if __name__ == "__main__":
    print(json.dumps(test_providers(), indent=2))
