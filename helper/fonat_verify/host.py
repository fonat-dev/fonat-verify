"""Native Messaging host (áruházi változat): a bővítmény üzeneteit szolgálja ki (stdin/stdout, 4 bájtos keretezés).

Csak a szöveges ellenőrzés és a „Sign in with ChatGPT” él.

Üzenetek:
  {"id", "type": "ping"}                                   → {"type": "pong", "version", "providers": {...}}
  {"id", "type": "verify", "text", "task", "mode", "provider", "model", "lang", "send_page", "page"}
                                                           → {"type": "progress", ...}* + {"type": "result", "result"}
  {"id", "type": "chatgpt_status" | "chatgpt_login" | "chatgpt_logout" | "chatgpt_models"}
  {"id", "type": "runlog_info" | "runlog_clear"}          → {"type": "runlog", "entries", "files", "bytes", "retention_days"}
  hiba esetén                                              → {"id", "type": "error", "code", "message"}
  (a `code` állandó, nyelvfüggetlen hibakód; a panel ebből fordít, a `message` magyar részlet)
"""

from __future__ import annotations

import os
import sys
import threading

from . import __version__, chatgpt_plan, engine, nm
from .providers import ProviderError, registry


def serve(stdin=None, stdout=None) -> None:
    if stdin is None and sys.platform == "win32":  # Windowson a keretezett bájtfolyam ne kapjon sorvége-fordítást
        import msvcrt
        msvcrt.setmode(sys.stdin.fileno(), os.O_BINARY)
        msvcrt.setmode(sys.stdout.fileno(), os.O_BINARY)
    stdin = stdin or sys.stdin.buffer
    stdout = stdout or sys.stdout.buffer
    providers = registry()
    lock = threading.Lock()
    allow_private = os.environ.get("FONAT_VERIFY_ALLOW_PRIVATE") == "1"  # csak tesztekhez
    try:
        engine.prune_runs()  # a 30 napnál régebbi futásnapló minden indításkor törlődik (a panel minden megnyitáskor indít)
    except OSError:
        pass

    def send(msg):
        with lock:
            try:
                nm.write_message(stdout, msg)
            except (BrokenPipeError, OSError):
                pass  # a panel már bezárta a kapcsolatot

    def handle(msg):
        mid, kind = msg.get("id"), msg.get("type")
        try:
            if kind == "ping":
                send({"id": mid, "type": "pong", "version": __version__,
                      "providers": {name: {"label": p.label, "defaults": p.default_models, **p.available()}
                                    for name, p in providers.items()}})
            elif kind == "verify":
                result = engine.verify(providers, msg, lambda stage, m: send({"id": mid, "type": "progress", "stage": stage, "message": m}),
                                       allow_private=allow_private)
                send({"id": mid, "type": "result", "result": result})
            elif kind == "chatgpt_status":
                if os.environ.get("FONAT_VERIFY_FAKE_PROVIDER") == "1":  # csak tesztekhez
                    send({"id": mid, "type": "chatgpt", "logged_in": True, "email": "teszt@example.com", "usage_url": chatgpt_plan.USAGE_URL})
                else:
                    send({"id": mid, "type": "chatgpt", **chatgpt_plan.status()})
            elif kind == "chatgpt_login":
                # a bővítmény nyitja meg a belépési lapot; a híd közben a helyi visszahívásra vár
                res = chatgpt_plan.login(lambda url: send({"id": mid, "type": "progress", "stage": "login_url", "message": url}))
                send({"id": mid, "type": "chatgpt", **chatgpt_plan.status(), **res})
            elif kind == "chatgpt_logout":
                send({"id": mid, "type": "chatgpt", **chatgpt_plan.logout()})
            elif kind == "chatgpt_models":
                send({"id": mid, "type": "chatgpt_models", "models": chatgpt_plan.list_models()})
            elif kind == "runlog_info":
                send({"id": mid, "type": "runlog", **engine.runlog_info()})
            elif kind == "runlog_clear":
                send({"id": mid, "type": "runlog", **engine.runlog_clear()})
            else:
                send({"id": mid, "type": "error", "code": "unknown_message", "message": f"Ismeretlen üzenettípus: {kind}"})
        except (ProviderError, ValueError, chatgpt_plan.PlanError) as exc:
            send({"id": mid, "type": "error", "code": getattr(exc, "code", None) or "invalid_request", "message": str(exc)})
        except Exception as exc:  # a host ne haljon meg egy hibás kéréstől; a részlet csak a helyi naplóba megy
            print(f"FONAT Verify host: {type(exc).__name__}: {exc}", file=sys.stderr)
            send({"id": mid, "type": "error", "code": "internal", "message": f"Váratlan hiba ({type(exc).__name__})."})

    threads = []
    while True:
        try:
            msg = nm.read_message(stdin)
        except (EOFError, ValueError):
            break
        if msg is None:
            break
        t = threading.Thread(target=handle, args=(msg,), daemon=True)
        t.start()
        threads.append(t)
    for t in threads:
        t.join()


if __name__ == "__main__":
    serve()
