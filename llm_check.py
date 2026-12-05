"""Checks that your AI key works. Usage: python llm_check.py
Prints the rewritten sentence, or the exact error if the call fails."""
from payout_guard import config as C
from payout_guard.explain import _ask_llm, llm_polish

print("provider:", C.LLM_PROVIDER, "| model:", C.LLM_MODEL, "| key set:", bool(C.LLM_API_KEY))
facts = "Wallet FUc4...PJbA holds $12.26 (about N16,630 at N1,357 per USDC, an estimate). Overall: SAFE."
try:
    print("raw reply:", _ask_llm(facts))
except Exception as e:
    print("FAILED:", e)
print("final headline:", llm_polish(facts))
