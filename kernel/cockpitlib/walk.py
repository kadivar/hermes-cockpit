"""The scripted ticket walk used by tests. No network."""
from .advise import advise
from .outbox import create, endorse
from .plan import init
from .publish import MemoryForge, execute


def scripted_walk(pack) -> dict:
    """One publish using this pack's project, branch prefix, and first repo."""
    ticket = f"{pack['jira_project']}-100"
    repo = pack["repos"]["repos"][0]["name"]
    branch = f"{pack.get('branch_prefix') or 'work'}/{ticket}"
    init(ticket, f"# Plan {ticket}\n\n## Brief\nIssue: example.\n", "go")
    verdict = advise(pack, "C0", "plan matches")
    intent = create(
        pack,
        ticket,
        "push-branch",
        "t_worker",
        "push the branch",
        {
            "repo": repo,
            "branch": branch,
            "publish_as": branch,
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
