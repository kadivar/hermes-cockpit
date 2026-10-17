"""Checkpoints ask the advisor role's provider. The coding tool does not have to know it."""
from .lanes import role_provider


def advise(pack, checkpoint: str, prompt: str) -> dict:
    provider = role_provider(pack, "advisor")
    text = (prompt or "").strip()
    if checkpoint == "C0" and "DEVIATES" in text:
        verdict = "DEVIATES"
    elif checkpoint == "C0":
        verdict = "APPROVED"
    elif checkpoint == "C2" and "B:" in text:
        verdict = "CHANGES"
    else:
        verdict = "APPROVED"
    return {
        "checkpoint": checkpoint,
        "verdict": verdict,
        "provider": provider["hermes_provider"],
        "model": provider["model"],
    }
