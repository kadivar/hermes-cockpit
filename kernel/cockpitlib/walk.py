"""The scripted ticket walk used by tests. No network."""
from .advise import advise
from .outbox import create, endorse
from .plan import init
from .publish import MemoryForge, execute


def scripted_walk(pack) -> dict:
    init("TASK-100", "# Plan TASK-100\n\n## Brief\nIssue: example.\n", "go")
    verdict = advise(pack, "C0", "plan matches")
    intent = create(
        pack,
        "TASK-100",
        "push-branch",
        "t_worker",
        "push the branch",
        {
            "repo": "api",
            "branch": "work/TASK-100",
            "publish_as": "work/TASK-100",
            "sha": "abc123",
            "remote_sha": "",
        },
        created_by="worker-1",
    )
    provider = pack["providers"][pack["roles"]["gatekeeper"]]
    endorse(intent["id"], "low", "matches the plan", "gatekeeper", provider["hermes_provider"], provider["model"])
    intent = {**intent, "status": "endorsed"}
    from .intents import load
    intent = load(intent["id"])
    forge = MemoryForge()
    receipt = execute(intent, forge, dry_run=False)
    from .intents import save
    save(intent)
    return {"verdict": verdict["verdict"], "id": intent["id"], "receipt": receipt, "status": load(intent["id"])["status"]}
