"""Parancssori futtató (áruházi változat motorja, bővítmény nélkül) – próbákhoz.

  python3 verify_cli.py --chatgpt-login            # Sign in with ChatGPT a böngészőben
  python3 verify_cli.py --task both "Ellenőrizendő szöveg"
  python3 verify_cli.py --ping
"""

import argparse
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fonat_verify import chatgpt_plan, engine  # noqa: E402
from fonat_verify.providers import registry  # noqa: E402

parser = argparse.ArgumentParser()
parser.add_argument("text", nargs="?")
parser.add_argument("--file")
parser.add_argument("--provider", default="chatgpt")
parser.add_argument("--model", default="")
parser.add_argument("--mode", default="quick", choices=["quick", "deep"])
parser.add_argument("--task", default="verify", choices=["verify", "analyze", "both"])
parser.add_argument("--lang", default="hu")
parser.add_argument("--ping", action="store_true")
parser.add_argument("--chatgpt-login", action="store_true")
parser.add_argument("--chatgpt-status", action="store_true")
args = parser.parse_args()

providers = registry()
if args.ping:
    print(json.dumps({name: p.available() for name, p in providers.items()}, ensure_ascii=False, indent=1))
    sys.exit(0)
if args.chatgpt_login:
    def _open(url):
        print(f"Böngészőben nyílik a ChatGPT-belépés (5 perc van rá):\n{url}", file=sys.stderr)
        subprocess.run(["/usr/bin/open", url], check=False)
    print(json.dumps(chatgpt_plan.login(_open), ensure_ascii=False))
    sys.exit(0)
if args.chatgpt_status:
    print(json.dumps(chatgpt_plan.status(), ensure_ascii=False))
    sys.exit(0)
text = open(args.file, encoding="utf-8").read() if args.file else args.text
result = engine.verify(providers, {"text": text, "provider": args.provider, "model": args.model, "mode": args.mode,
                                   "lang": args.lang, "task": args.task}, lambda stage, msg: print(f"[{stage}] {msg}", file=sys.stderr))
print(json.dumps({"result": result}, ensure_ascii=False, indent=1))
