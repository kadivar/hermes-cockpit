"""One command line. Every subcommand calls the kernel and prints a line."""
import json
import os
import sys

from .doctor import run as doctor_run
from .errors import CockpitError, NeedMigrate
from .pack import check_repos, load
from .paths import pack_path, workspace
from .setup import gateway_down, gateway_status, gateway_up, setup as do_setup


EXAMPLES = {
    "pack": "cockpit pack check",
    "setup": "cockpit setup",
    "apply": "cockpit apply",
    "doctor": "cockpit doctor",
    "up": "cockpit up",
    "down": "cockpit down",
    "status": "cockpit status",
    "outbox": "cockpit outbox list",
    "publish": "cockpit publish --id TASK-100/001-push-branch --dry-run",
    "plan": "cockpit plan show TASK-100",
    "migrate": "cockpit migrate discover",
    "slot": "cockpit slot status",
    "advise": "cockpit advise C0 note",
    "ticket": "cockpit ticket list",
    "watch-pr": "cockpit watch-pr",
    "watch-ci": "cockpit watch-ci",
    "watch-base": "cockpit watch-base",
    "bumps": "cockpit bumps scan",
    "standup": "cockpit standup draft",
    "vault": "cockpit vault init --key <fingerprint>",
    "session": "cockpit session open 1 TASK-100",
    "worktree": "cockpit worktree add TASK-100",
    "ide": "cockpit ide open TASK-100",
    "map": "cockpit map build",
    "gate": "cockpit gate",
    "workspace-watch": "cockpit workspace-watch",
    "export": "cockpit export --keep 4",
    "resume-context": "cockpit resume-context",
    "digest": "cockpit digest",
    "perf": "cockpit perf",
}
FLAGS = {
    "publish": {"--dry-run", "--approve", "--id"},
    "export": {"--keep"},
    "vault": {"--key"},
    "ticket": {"--force"},
}
ZERO_ARGS = {
    "doctor", "up", "down", "status", "setup", "apply",
    "watch-pr", "watch-ci", "watch-base", "workspace-watch",
    "digest", "perf", "resume-context",
}


def parse_command(argv) -> str:
    """The command name only. Examples are parsed and not run."""
    if not argv or argv[0] not in COMMANDS:
        raise CockpitError(f"unknown {argv[0] if argv else ''}")
    return argv[0]


def _unknown_flag(name, argv) -> str:
    allowed = FLAGS.get(name, set())
    for token in argv:
        if token.startswith("-") and token not in allowed:
            return token
    return ""


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print("cockpit <pack|setup|apply|doctor|outbox|publish|plan|migrate|slot|advise|up|down|status|ticket|watch-pr|watch-ci|watch-base|bumps|standup|vault|session|worktree|ide|map|gate|workspace-watch|export|resume-context|digest|perf>")
        for example in EXAMPLES.values():
            print(f"  {example}")
        return 0 if argv else 2
    try:
        if argv[0] == "watch-rc":
            argv[0] = "watch-base"
        if argv[0] == "state-commit":
            argv[0] = "workspace-watch"
        handler = COMMANDS.get(argv[0])
        if handler is None:
            _header("unknown command " + argv[0], "cockpit doctor")
            return 2
        flag = _unknown_flag(argv[0], argv[1:])
        if flag:
            _header("unknown option " + flag, EXAMPLES.get(argv[0], "cockpit " + argv[0]))
            return 2
        if argv[0] in ZERO_ARGS and argv[1:]:
            _header("stray argument", EXAMPLES.get(argv[0], "cockpit " + argv[0]))
            return 2
        return handler(argv[1:])
    except NeedMigrate as exc:
        print(f"cockpit: {exc}", file=sys.stderr)
        return exc.exit_code
    except CockpitError as exc:
        print(f"cockpit: {exc}", file=sys.stderr)
        return exc.exit_code


def _pack():
    return load(pack_path())


def cmd_pack(argv) -> int:
    if not argv or argv[0] != "check":
        _header("missing argument", "cockpit pack check")
        return 2
    data = _pack()
    if os.environ.get("COCKPIT_ROOT") or os.environ.get("COCKPIT_WORKSPACE"):
        from .paths import root
        check_repos(data, root())
    print(f"pack ok {data['name']}")
    return 0


def cmd_setup(_argv) -> int:
    data = _pack()
    do_setup(data)
    gateway_up()
    from .vault import init_vault
    sealed = init_vault()
    problems = doctor_run(data)
    if problems:
        print("\n".join(problems), file=sys.stderr)
        return 1
    from .mapbuild import map_yaml_path, MISSING
    if not os.path.isfile(map_yaml_path(data)):
        print(MISSING)
    print(sealed)
    print("setup ok")
    return 0


def cmd_apply(argv) -> int:
    return cmd_setup(argv)


def cmd_doctor(_argv) -> int:
    problems = doctor_run(_pack())
    if problems:
        print("\n".join(problems))
        return 1
    print("doctor: OK")
    return 0


def cmd_up(_argv) -> int:
    print(gateway_up())
    return 0


def cmd_down(_argv) -> int:
    print(gateway_down())
    return 0


def cmd_status(_argv) -> int:
    print(gateway_status())
    return 0


def cmd_outbox(argv) -> int:
    from .outbox import ack, create, drop, endorse, hold, verify
    if not argv:
        _header("missing argument", EXAMPLES["outbox"])
        return 2
    data = _pack()
    action = argv[0]
    if action == "new":
        intent = create(data, argv[1], argv[2], argv[3], argv[4], {})
        print(intent["id"])
        return 0
    if action == "list":
        from .intents import all_intents
        print(json.dumps([item["id"] for item in all_intents(argv[1] if len(argv) > 1 else None)]))
        return 0
    if action == "endorse":
        provider = data["providers"][data["roles"]["gatekeeper"]]
        endorse(argv[1], argv[2], argv[3] if len(argv) > 3 else "", "gatekeeper", provider["hermes_provider"], provider["model"])
        print("endorsed")
        return 0
    if action == "hold":
        hold(argv[1], argv[2])
        print("held")
        return 0
    if action == "drop":
        drop(argv[1], argv[2] if len(argv) > 2 else "")
        print("dropped")
        return 0
    if action == "verify":
        problems = verify(argv[1])
        print("\n".join(problems) if problems else "ok")
        return 1 if problems else 0
    if action == "ack":
        ack(argv[1])
        print("acknowledged")
        return 0
    _header("invalid value", EXAMPLES["outbox"])
    return 2


def cmd_publish(argv) -> int:
    from .intents import load, save
    from .publish import MemoryForge, execute
    dry = "--dry-run" in argv
    approve = "--approve" in argv
    ident = ""
    for index, token in enumerate(argv):
        if token == "--id" and index + 1 < len(argv):
            ident = argv[index + 1]
    intent = load(ident)
    try:
        receipt = execute(intent, MemoryForge(), dry_run=dry, explicit_approve=approve, pack=_pack())
    except Exception as exc:
        from .errors import CockpitError
        if not isinstance(exc, CockpitError):
            raise
        print(str(exc))
        return 1
    if not dry:
        save(intent)
    print(json.dumps(receipt))
    return 0 if receipt.get("ok") or receipt.get("dry_run") else 1


def cmd_plan(argv) -> int:
    from .plan import append, init, sections, show
    if not argv or argv[0] not in ("init", "append", "show", "sections"):
        _header("invalid value", EXAMPLES["plan"])
        return 2
    if argv[0] == "init":
        if not _need(argv, 3, EXAMPLES["plan"]):
            return 2
        print(init(argv[1], argv[2], argv[3] if len(argv) > 3 else "go"))
        return 0
    if argv[0] == "append":
        if not _need(argv, 4, EXAMPLES["plan"]):
            return 2
        print(append(argv[1], argv[2], argv[3]))
        return 0
    if argv[0] == "show":
        if not _need(argv, 2, EXAMPLES["plan"]):
            return 2
        print(show(argv[1]))
        return 0
    if argv[0] == "sections":
        if not _need(argv, 2, EXAMPLES["plan"]):
            return 2
        print("\n".join(sections(argv[1])))
        return 0


def cmd_migrate(argv) -> int:
    from .migrate import discover, draft, rollback
    if not argv or argv[0] not in ("discover", "draft", "rollback"):
        _header("invalid value", EXAMPLES["migrate"])
        return 2
    if argv[0] == "discover":
        print(json.dumps(discover(workspace())))
        return 0
    if argv[0] == "draft":
        dest = os.path.join(workspace(), "cockpit-pack")
        written = draft(discover(workspace()), dest)
        print("\n".join(written))
        return 0
    if argv[0] == "rollback":
        if not _need(argv, 2, EXAMPLES["migrate"]):
            return 2
        print("\n".join(rollback(argv[1])))
        return 0


def cmd_slot(argv) -> int:
    from .ops import slot_gc
    from .slots import free_slots, provider_for
    data = _pack()
    provider = provider_for(data.get("slot_provider"))
    if argv and argv[0] == "gc":
        print(slot_gc(data))
        return 0
    if not argv:
        _header("missing argument", EXAMPLES["slot"])
        return 2
    if argv[0] == "free":
        print(" ".join(str(slot) for slot in free_slots(data["seats"]["slots"])))
        return 0
    if argv[0] == "status":
        print(json.dumps(provider.status(count=max(1, data["seats"]["slots"]))))
        return 0
    if argv[0] == "up":
        if len(argv) < 3 or not str(argv[1]).isdigit():
            _header("invalid value", EXAMPLES["slot"])
            return 2
        provider.up(int(argv[1]), argv[2])
        print("up")
        return 0
    _header("invalid value", EXAMPLES["slot"])
    return 2


def _header(reason: str, usage: str) -> None:
    print(f"{reason}\n{usage}\nExamples:\n  {usage}", file=sys.stderr)


def _need(argv, count, usage):
    if len(argv) < count:
        _header("missing argument", usage)
        return False
    return True


def cmd_ticket(argv) -> int:
    from .halt import halted
    from .intents import all_intents
    if not _need(argv, 1, "cockpit ticket <list|status|halt|resume>"):
        return 2
    if argv[0] == "list":
        print(json.dumps([{"ticket": row.get("ticket"), "id": row.get("id"), "status": row.get("status")} for row in all_intents()]))
        return 0
    if not _need(argv, 2, "cockpit ticket <status|halt|resume> <ticket>"):
        return 2
    ticket = argv[1]
    if argv[0] == "halt":
        from .acts import halt_ticket
        print("\n".join(halt_ticket(_pack(), ticket, " ".join(argv[2:]))))
        return 0
    if argv[0] == "resume":
        from .acts import resume_ticket
        print(resume_ticket(ticket))
        return 0
    if argv[0] == "archive":
        from .acts import archive_ticket
        print(json.dumps(archive_ticket(_pack(), ticket)))
        return 0
    if argv[0] == "delete":
        from .acts import delete_ticket
        print(json.dumps(delete_ticket(_pack(), ticket, force="--force" in argv)))
        return 0
    rows = [row for row in all_intents() if row.get("ticket") == ticket]
    print(json.dumps({"ticket": ticket, "halted": bool(halted(ticket)), "intents": [row.get("id") for row in rows]}))
    return 0


def cmd_watch_pr(_argv) -> int:
    from .ops import watch_pr
    print(watch_pr(_pack()))
    return 0


def cmd_watch_ci(_argv) -> int:
    from .ops import watch_ci
    print(watch_ci(_pack()))
    return 0


def cmd_watch_base(_argv) -> int:
    from .ops import watch_base
    print(watch_base(_pack()))
    return 0


def cmd_bumps(argv) -> int:
    from .ops import bumps_scan
    if argv and argv[0] not in ("scan",):
        _header("invalid value", EXAMPLES["bumps"])
        return 2
    print(bumps_scan(_pack()))
    return 0


def cmd_standup(argv) -> int:
    from .ops import standup_draft
    if argv and argv[0] not in ("draft",):
        _header("invalid value", EXAMPLES["standup"])
        return 2
    print(standup_draft(_pack()))
    return 0


def cmd_resume(_argv) -> int:
    """Print progress for a respawned card. Empty or unreadable stdin prints nothing."""
    import json
    from .resume import progress_note
    raw = sys.stdin.read()
    if not raw.strip():
        from .resume import latest_transcript, note_from_transcript, write_resume_log
        path = latest_transcript()
        if not path:
            return 0
        from .resume import mark_resume, shown_resume
        if shown_resume(path):
            return 0
        note = note_from_transcript(path)
        if not note:
            return 0
        mark_resume(path)
        write_resume_log(note)
        try:
            from .housekeeping import stamp_from_transcript
            stamp_from_transcript(_pack(), path)
        except Exception:
            pass
        print(note)
        return 0
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return 0
    if isinstance(data, dict) and data.get("transcript"):
        from .resume import mark_resume, note_from_transcript, shown_resume
        source = str(data.get("transcript"))
        if shown_resume(source):
            return 0
        note = note_from_transcript(source)
        if not note:
            return 0
        mark_resume(source)
        print(note)
        return 0
    events = data if isinstance(data, list) else (data.get("events") if isinstance(data, dict) else [])
    note = progress_note(events or [])
    if not note:
        return 0
    from .resume import mark_resume, shown_resume
    if shown_resume(raw):
        return 0
    mark_resume(raw)
    print(note)
    return 0


def cmd_vault(argv) -> int:
    from .ops import vault_put
    from .vault import init_vault, login_metadata
    if not argv:
        _header("missing argument", EXAMPLES["vault"])
        return 2
    if argv[0] == "restore":
        from .vault import restore_vault
        print(restore_vault(argv[1] if len(argv) > 1 else ""))
        return 0
    if argv[0] == "init":
        fingerprint = ""
        if "--key" in argv:
            fingerprint = argv[argv.index("--key") + 1]
        message = init_vault(fingerprint)
        print(message)
        return 1 if message.startswith("vault init pending") else 0
    if argv[0] == "list":
        for item in login_metadata():
            print(f"{item['origin']} {item['email']}")
        return 0
    if argv[0] != "put":
        _header("invalid value", EXAMPLES["vault"])
        return 2
    if not _need(argv, 3, "cockpit vault put <origin> <email>"):
        return 2
    print(vault_put(_pack(), argv[1], argv[2]))
    return 0


def cmd_session(argv) -> int:
    from .acts import session_close, session_handoff, session_open
    if not argv:
        _header("missing argument", EXAMPLES["session"])
        return 2
    data = _pack()
    if argv[0] == "open":
        if not _need(argv, 3, "cockpit session open <slot> <ticket>"):
            return 2
        print(session_open(data, argv[1], argv[2]))
        return 0
    if argv[0] == "close":
        if not _need(argv, 2, "cockpit session close <slot>"):
            return 2
        print(session_close(data, argv[1]))
        return 0
    if argv[0] == "handoff":
        if not _need(argv, 3, "cockpit session handoff <slot> <lane>"):
            return 2
        print(session_handoff(data, argv[1], argv[2]))
        return 0
    _header("invalid value", EXAMPLES["session"])
    return 2


def cmd_worktree(argv) -> int:
    from .ops import worktree_add
    if not _need(argv, 2, "cockpit worktree add <ticket> [repo]"):
        return 2
    if argv[0] != "add":
        _header("invalid value", EXAMPLES["worktree"])
        return 2
    repo = argv[2] if len(argv) > 2 else ""
    print("\n".join(worktree_add(_pack(), argv[1], repo)))
    return 0


def cmd_ide(argv) -> int:
    from .ops import ide_open
    if not _need(argv, 2, "cockpit ide open <ticket>"):
        return 2
    if argv[0] != "open":
        _header("invalid value", EXAMPLES["ide"])
        return 2
    print(ide_open(_pack(), argv[1]))
    return 0


def cmd_map(argv) -> int:
    from .mapbuild import map_check, map_nodes_text
    from .ops import map_build
    pack = _pack()
    if not argv or argv[0] == "build":
        print(map_build(pack))
        return 0
    if argv[0] == "check":
        misses = map_check(pack)
        if not misses:
            print("ok")
            return 0
        print("\n".join(misses))
        return 1
    if argv[0] == "nodes":
        print(map_nodes_text(pack))
        return 0
    _header("invalid value", EXAMPLES["map"])
    return 2


def cmd_gate(argv) -> int:
    from .gates import run_gates
    code, lines = run_gates(_pack(), argv[0] if argv else "")
    print("\n".join(lines))
    return code


def cmd_workspace_watch(_argv) -> int:
    from .ops import workspace_watch
    print(workspace_watch(_pack()))
    return 0


def cmd_export(argv) -> int:
    from .ops import export_keep
    keep = 4
    if "--keep" in argv:
        raw = argv[argv.index("--keep") + 1] if argv.index("--keep") + 1 < len(argv) else ""
        if not str(raw).isdigit():
            _header("invalid value", EXAMPLES["export"])
            return 2
        keep = int(raw)
    print(export_keep(_pack(), keep))
    return 0


def cmd_digest(_argv) -> int:
    from .ops import morning_digest
    print(morning_digest(_pack()))
    return 0


def cmd_perf(_argv) -> int:
    from .ops import perf_sync
    print(perf_sync(_pack()))
    return 0


def cmd_advise(argv) -> int:
    from .advise import advise
    result = advise(_pack(), argv[0], argv[1] if len(argv) > 1 else "")
    print(json.dumps(result))
    return 0


COMMANDS = {
    "pack": cmd_pack,
    "setup": cmd_setup,
    "apply": cmd_apply,
    "doctor": cmd_doctor,
    "up": cmd_up,
    "down": cmd_down,
    "status": cmd_status,
    "outbox": cmd_outbox,
    "publish": cmd_publish,
    "plan": cmd_plan,
    "migrate": cmd_migrate,
    "slot": cmd_slot,
    "advise": cmd_advise,
    "ticket": cmd_ticket,
    "watch-pr": cmd_watch_pr,
    "watch-ci": cmd_watch_ci,
    "watch-base": cmd_watch_base,
    "bumps": cmd_bumps,
    "standup": cmd_standup,
    "vault": cmd_vault,
    "session": cmd_session,
    "worktree": cmd_worktree,
    "ide": cmd_ide,
    "map": cmd_map,
    "gate": cmd_gate,
    "workspace-watch": cmd_workspace_watch,
    "export": cmd_export,
    "resume-context": cmd_resume,
    "digest": cmd_digest,
    "perf": cmd_perf,
}
