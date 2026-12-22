"""AI-szolgáltató (áruházi változat): csak a felhasználó saját ChatGPT-előfizetése a „Sign in with ChatGPT” folyamattal."""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from typing import Optional

class ProviderError(RuntimeError):
    def __init__(self, message: str, code: str = "provider_error"):
        super().__init__(message)
        self.code = code


@dataclass
class ProviderResult:
    data: dict
    model_used: str
    duration_ms: int
    raw: str
    usage: dict = field(default_factory=dict)


class Provider:
    name = "base"
    label = "Base"
    default_models = {"quick": "", "deep": ""}

    def available(self) -> dict:
        raise NotImplementedError

    def run(self, system: str, user: str, schema: dict, model: str, tools: bool, timeout: int) -> ProviderResult:
        raise NotImplementedError


class ChatGPTPlanProvider(Provider):
    """ChatGPT-előfizetés a „Sign in with ChatGPT” folyamattal (API-kulcs nélkül), az OpenAI Responses API-n át."""

    name = "chatgpt"
    label = "ChatGPT (előfizetés)"
    default_models = {"quick": "", "deep": ""}

    def available(self) -> dict:
        from . import chatgpt_plan
        st = chatgpt_plan.status()
        if not st["logged_in"]:
            return {"available": False, "reason": "nincs bejelentkezve (⚙ → Continue with ChatGPT)"}
        return {"available": True, "version": st.get("email") or "bejelentkezve"}

    def run(self, system, user, schema, model, tools, timeout):
        from . import chatgpt_plan
        started = time.monotonic()
        try:
            out = chatgpt_plan.run(system, user, schema, model, tools, timeout)
        except chatgpt_plan.PlanError as exc:
            raise ProviderError(str(exc), code=exc.code) from None
        try:
            data = json.loads(out["text"])
        except ValueError:
            raise ProviderError(f"A ChatGPT kimenete nem JSON: {out['text'][:300]}", code="bad_model_output") from None
        usage = dict(out.get("usage") or {})
        usage["web_searches"] = out.get("web_searches")
        return ProviderResult(data=data, model_used=out.get("model") or model or "default",
                              duration_ms=int((time.monotonic() - started) * 1000), raw=out["text"], usage=usage)


class FakeProvider(Provider):
    """Csak tesztekhez (FONAT_VERIFY_FAKE_PROVIDER=1 mellett érhető el): előre megadott választ ad vissza."""

    name = "fake"
    label = "Fake (tests)"

    def __init__(self, response: Optional[dict] = None, analysis: Optional[dict] = None):
        self.response = response
        self.analysis = analysis
        self.calls = []

    def available(self) -> dict:
        return {"available": True, "version": "fake"}

    def run(self, system, user, schema, model, tools, timeout):
        self.calls.append({"system": system, "user": user, "model": model, "tools": tools})
        if "techniques" in (schema.get("properties") or {}):
            env = os.environ.get("FONAT_VERIFY_FAKE_ANALYSIS")
            data = self.analysis or (json.loads(env) if env else {
                "summary": "s", "content_type": "other", "purpose": "p", "risk": "low", "assessment": "a", "techniques": [],
                "missing_context": [], "interests": [], "strengths": [], "to_check": [], "limitations": []})
            return ProviderResult(data=data, model_used=model or "fake-model", duration_ms=1, raw=json.dumps(data))
        data = self.response
        if data is None:
            env = os.environ.get("FONAT_VERIFY_FAKE_RESPONSE")
            data = json.loads(env) if env else {"claims": []}
        return ProviderResult(data=data, model_used=model or "fake-model", duration_ms=1, raw=json.dumps(data))


def registry() -> dict:
    providers = {p.name: p for p in (ChatGPTPlanProvider(),)}
    if os.environ.get("FONAT_VERIFY_FAKE_PROVIDER") == "1":  # csak tesztekhez: a ChatGPT helyett előre megadott válasz
        providers["chatgpt"] = FakeProvider()
    return providers
