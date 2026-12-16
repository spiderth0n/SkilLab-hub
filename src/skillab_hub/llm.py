"""Optional LLM fallback for chat intent parsing (OpenAI-compatible or Anthropic).

Off by default. Enable with SKILLAB_HUB_LLM=openai|anthropic plus the provider key
(OPENAI_API_KEY / ANTHROPIC_API_KEY). OPENAI_BASE_URL points at any
OpenAI-compatible server (Ollama, LM Studio, vLLM...); SKILLAB_HUB_MODEL picks the model.
Only the user's chat line and the list of skill names are sent.
"""

from __future__ import annotations

import json
import os
import re
import urllib.request
from collections.abc import Callable, Mapping
from typing import Any

Transport = Callable[[str, dict[str, str], dict[str, Any]], dict[str, Any]]

ACTIONS = ["search", "show", "list", "convert", "diff", "lint", "versions", "install", "bump", "formats", "help"]

SYSTEM = (
    "You map a user's request about AI agent skills to ONE JSON object and nothing else: "
    '{"action": <one of %s>, "args": {...}}. Arg keys: query (search), skill (a skill name), '
    "to (format: claude, grokbot, cursor, windsurf, cline, continue, codex, gemini, agents_md, openai, mcp), "
    "versions (list of version strings), target (folder), part (major|minor|patch)."
) % ", ".join(ACTIONS)


def _http_transport(url: str, headers: dict[str, str], body: dict[str, Any]) -> dict[str, Any]:
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"content-type": "application/json", **headers})
    with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310 - user-configured endpoint
        return json.loads(resp.read().decode("utf-8"))


class LLMClient:
    def __init__(self, provider: str, api_key: str, model: str, base_url: str,
                 transport: Transport | None = None) -> None:
        self.provider = provider
        self.api_key = api_key
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.transport = transport or _http_transport

    def complete(self, system: str, user: str) -> str:
        if self.provider == "anthropic":
            data = self.transport(
                self.base_url + "/messages",
                {"x-api-key": self.api_key, "anthropic-version": "2023-06-01"},
                {"model": self.model, "max_tokens": 300, "system": system,
                 "messages": [{"role": "user", "content": user}]},
            )
            return "".join(part.get("text", "") for part in data.get("content", []))
        headers = {"authorization": "Bearer " + self.api_key} if self.api_key else {}
        data = self.transport(
            self.base_url + "/chat/completions", headers,
            {"model": self.model, "temperature": 0,
             "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]},
        )
        return data["choices"][0]["message"]["content"]

    def intent(self, text: str, names: list[str]) -> dict[str, Any] | None:
        try:
            raw = self.complete(SYSTEM, "Skills in the library: %s\nRequest: %s" % (", ".join(names) or "none", text))
        except Exception:  # network or provider errors fall back to the rule parser
            return None
        match = re.search(r"\{.*\}", raw, re.S)
        if not match:
            return None
        try:
            data = json.loads(match.group(0))
        except ValueError:
            return None
        if not isinstance(data, dict) or data.get("action") not in ACTIONS:
            return None
        args = data.get("args") if isinstance(data.get("args"), dict) else {}
        return {"action": data["action"], "args": args}


def llm_from_env(env: Mapping[str, str] | None = None, transport: Transport | None = None) -> LLMClient | None:
    env = os.environ if env is None else env
    provider = env.get("SKILLAB_HUB_LLM", "").strip().lower()
    if provider in ("", "0", "off", "none", "false"):
        return None
    if provider == "anthropic":
        key = env.get("ANTHROPIC_API_KEY", "")
        if not key:
            return None
        return LLMClient("anthropic", key, env.get("SKILLAB_HUB_MODEL", "claude-3-5-haiku-latest"),
                         env.get("ANTHROPIC_BASE_URL", "https://api.anthropic.com/v1"), transport)
    if provider in ("openai", "openai-compatible", "compatible", "ollama"):
        key = env.get("OPENAI_API_KEY", "")
        base = env.get("OPENAI_BASE_URL", "")
        if not key and not base:
            return None
        return LLMClient("openai", key, env.get("SKILLAB_HUB_MODEL", "gpt-4o-mini"),
                         base or "https://api.openai.com/v1", transport)
    return None
