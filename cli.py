"""Run a check in the terminal, no Telegram needed:  python cli.py <address> [plain|detail|pidgin]"""
import sys

from payout_guard.cg import CG
from payout_guard.explain import build_brief
from payout_guard.service import build_report

if len(sys.argv) < 2:
    raise SystemExit("Usage: python cli.py <solana_address> [plain|detail|pidgin]")
mode = sys.argv[2] if len(sys.argv) > 2 else "plain"
print(build_brief(build_report(CG(), sys.argv[1]), mode))
