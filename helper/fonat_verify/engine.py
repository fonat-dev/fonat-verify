"""Ellenőrzés és válaszírás: szolgáltató → szerkezeti ellenőrzés → FONAT forrásellenőrzés → futásnapló."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
import time
import uuid
from datetime import datetime, timezone
from typing import Callable, Optional

from . import prompts, validator
from .paths import app_dir
from .providers import Provider, ProviderError
from .schema import ANALYSIS_SCHEMA, TASKS, VERIFY_SCHEMA, check_analysis_result, check_verify_result

MAX_TEXT = 8000
RETENTION_DAYS = int(os.environ.get("FONAT_VERIFY_LOG_DAYS", "30"))
_LOG_NAME = re.compile(r"^\d{4}-\d{2}(-\d{2})?\.jsonl$")


class InputError(ValueError):
    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code
TIMEOUTS = {"quick": 240, "deep": 600, "analyze_quick": 240, "analyze_deep": 420}


def runs_dir() -> Path:
    return Path(os.environ.get("FONAT_VERIFY_RUNS", app_dir() / "runs"))


def _log_files(folder: Path) -> list:
    return [p for p in folder.iterdir() if p.is_file() and _LOG_NAME.match(p.name)] if folder.is_dir() else []


def prune_runs(now: Optional[float] = None) -> int:
    """A megőrzési időnél (alapból 30 nap) régebbi naplófájlok törlése. Visszaadja a törölt fájlok számát."""
    limit = (now or time.time()) - RETENTION_DAYS * 86400
    gone = 0
    for p in _log_files(runs_dir()):
        if p.stat().st_mtime < limit:
            p.unlink(missing_ok=True)
            gone += 1
    return gone


def runlog_info() -> dict:
    files = _log_files(runs_dir())
    entries = 0
    for p in files:
        with open(p, "rb") as fh:
            entries += sum(1 for _ in fh)
    return {"entries": entries, "files": len(files), "bytes": sum(p.stat().st_size for p in files),
            "retention_days": RETENTION_DAYS, "folder": str(runs_dir())}


def runlog_clear() -> dict:
    files = _log_files(runs_dir())
    for p in files:
        p.unlink(missing_ok=True)
    return {"deleted_files": len(files), **runlog_info()}


def log_run(entry: dict, keep: bool = True) -> None:
    """Helyi futásnapló (ARO-nyersanyag), napi fájlokban, RETENTION_DAYS után automatikusan törlődik.
    Nem tölt fel semmit; a mappa csak a felhasználóé (0700). keep=False: nem ír (a felhasználó kikapcsolta)."""
    prune_runs()
    if not keep:
        return
    folder = runs_dir()
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(folder, 0o700)
    path = folder / f"{datetime.now().strftime('%Y-%m-%d')}.jsonl"
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    os.chmod(path, 0o600)


def verify(providers: dict, request: dict, progress: Callable[[str, str], None] = lambda s, m: None,
           allow_private: bool = False) -> dict:
    text = (request.get("text") or "").strip()
    if not text:
        raise InputError("Nincs ellenőrizendő szöveg.", "no_text")
    if len(text) > MAX_TEXT:
        raise InputError(f"A kijelölt szöveg túl hosszú ({len(text)} karakter; legfeljebb {MAX_TEXT}).", "text_too_long")
    provider: Optional[Provider] = providers.get(request.get("provider") or "chatgpt")
    if provider is None:
        raise InputError(f"Ismeretlen szolgáltató: {request.get('provider')}", "unknown_provider")
    mode = request.get("mode") if request.get("mode") in prompts.MODES else "quick"
    lang = (request.get("lang") or "en").split("-")[0].lower()
    model = (request.get("model") or "").strip() or provider.default_models.get(mode, "")
    page = request.get("page") if request.get("send_page") else None
    task = _task(request)

    run_id = uuid.uuid4().hex[:12]
    entry = {"run_id": run_id, "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "provider": provider.name,
             "model_requested": model or "default", "mode": mode, "task": task, "lang": lang,
             "prompt_version": prompts.PROMPT_VERSION, "text": text, "page": page}
    started = time.monotonic()
    try:
        claims, used, usage = [], [], {}
        if task != "analyze":
            progress("model", f"{provider.label}{' · ' + model if model else ''}")
            res = provider.run(prompts.verify_system_prompt(lang, mode), prompts.verify_user_prompt(text, page), VERIFY_SCHEMA,
                               model, tools=True, timeout=TIMEOUTS[mode])
            entry.update(model_used=res.model_used, model_duration_ms=res.duration_ms, usage=res.usage, raw_output=res.raw)
            data = check_verify_result(res.data)
            progress("validate", str(sum(len(c["evidence"]) for c in data["claims"])))
            claims = validator.validate_result(data, allow_private=allow_private)["claims"]
            used.append(res.model_used)
            usage = res.usage
        analysis = None
        if task != "verify":
            analysis = _analyze(provider, model, lang, mode, text, text, {"page": page} if page else {}, claims, entry, progress)
            used.append(entry["analysis_model_used"])
        meta = {"run_id": run_id, "provider": provider.name, "provider_label": provider.label, "model_used": _join(used),
                "mode": mode, "task": task, "lang": lang, "prompt_version": prompts.PROMPT_VERSION,
                "duration_ms": int((time.monotonic() - started) * 1000), "usage": usage}
        result = {"claims": claims, "analysis": analysis, "meta": meta}
        entry.update(result=result, duration_ms=meta["duration_ms"])
        return result
    except (ProviderError, ValueError) as exc:
        entry.update(error=str(exc), duration_ms=int((time.monotonic() - started) * 1000))
        raise
    finally:
        try:
            log_run(entry, keep=request.get("keep_log", True) is not False)
        except OSError:
            pass


def _task(request: dict) -> str:
    return request.get("task") if request.get("task") in TASKS else "verify"


def _join(models: list) -> str:
    out = []
    for m in models:
        for part in str(m or "").split(","):
            if part and part not in out:
                out.append(part)
    return ",".join(out)


def _analyze(provider: Provider, model: str, lang: str, mode: str, model_input: str, source_text: str, context: dict,
             claims: list, entry: dict, progress) -> dict:
    """Tartalomelemzés (webes eszközök nélkül). A FONAT minden idézetről megnézi, hogy tényleg benne van-e a bemenetben."""
    progress("analyze", f"{provider.label}{' · ' + model if model else ''}")
    res = provider.run(prompts.analysis_system_prompt(lang, mode),
                       prompts.analysis_user_prompt(model_input, context, claims), ANALYSIS_SCHEMA, model, tools=False,
                       timeout=TIMEOUTS["analyze_" + mode])
    entry.update(analysis_model_used=res.model_used, analysis_duration_ms=res.duration_ms, analysis_usage=res.usage,
                 analysis_raw_output=res.raw)
    data = check_analysis_result(res.data)
    for tech in data["techniques"]:
        tech["fonat_quote_match"] = validator.match_quote(tech.get("quote") or "", source_text)
    return data
