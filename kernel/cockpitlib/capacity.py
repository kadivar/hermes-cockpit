"""How many of each workflow can start. Zero refuses kickoff and names why."""


def compute(free_slots, open_cards, seats, budget_over=False, budget_why="") -> dict:
    """open_cards maps lane name to a count. seats is the pack seats mapping."""
    if budget_over:
        return {"dev": 0, "test": 0, "review": 0, "question": 0, "why": budget_why or "over budget"}
    intake_left = _kind_free("intake", seats["intake"], open_cards)
    review_left = _kind_free("reviewer", seats["reviewer"], open_cards)
    analyst_left = _kind_free("analyst", seats["analyst"], open_cards)
    if seats["slots"] == 0:
        dev = intake_left
        test = 0
    else:
        dev = min(free_slots, intake_left)
        test = min(free_slots, _kind_free("tester", seats["slots"], open_cards))
    return {
        "dev": dev,
        "test": test,
        "review": review_left,
        "question": analyst_left,
        "why": "",
    }


def _kind_free(kind, count, open_cards) -> int:
    used = 0
    names = [kind] + [f"{kind}-{index}" for index in range(2, count + 1)] if kind != "tester" else [f"tester-{index}" for index in range(1, count + 1)]
    if kind == "worker":
        names = [f"worker-{index}" for index in range(1, count + 1)]
    for name in names:
        if open_cards.get(name, 0) > 0:
            used += 1
    return max(0, count - used)


def refusal(mode: str, caps: dict) -> str:
    """Why this kickoff mode cannot start now, or ''."""
    from .registry import kickoff_modes
    return refusal_for((kickoff_modes().get(mode) or {}).get("capacity_bucket") or "dev", caps)


def refusal_for(needed: str, caps: dict) -> str:
    """Why a card of this capacity bucket (dev, test, review, question) cannot start now, or ''."""
    if caps.get("why") and caps.get("dev") == 0 and caps.get("review") == 0:
        return caps["why"]
    if caps.get(needed, 0) > 0:
        return ""
    return f"no free {needed} seat"
