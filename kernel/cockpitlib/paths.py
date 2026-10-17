"""Workspace paths. Records live under the workspace hermes/ directory.

~/.hermes is the installation: seats, crons, the vault, and vault backups.
"""
import os
import shutil

PLUGIN_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def hermes_home() -> str:
    return os.path.realpath(os.environ.get("COCKPIT_HERMES_HOME") or os.path.expanduser("~/.hermes"))


def binding_file() -> str:
    return os.path.join(hermes_home(), "cockpit.yaml")


def load_binding():
    path = binding_file()
    if not os.path.isfile(path):
        return {}
    import yaml
    data = yaml.safe_load(open(path)) or {}
    if not isinstance(data, dict):
        return {}
    return data


def workspace() -> str:
    env = os.environ.get("COCKPIT_WORKSPACE")
    if env:
        return os.path.realpath(env)
    bound = load_binding().get("workspace")
    if bound:
        return os.path.realpath(bound)
    from .errors import NeedMigrate
    raise NeedMigrate()


def root() -> str:
    env = os.environ.get("COCKPIT_ROOT")
    if env:
        return os.path.realpath(env)
    return os.path.dirname(workspace())


def pack_path() -> str:
    env = os.environ.get("COCKPIT_PACK")
    if env:
        return os.path.realpath(env)
    bound = load_binding().get("pack")
    if bound:
        return os.path.realpath(bound)
    return os.path.join(workspace(), "cockpit-pack", "pack.yaml")


def wt() -> str:
    return os.environ.get("COCKPIT_WT") or os.path.join(root(), "wt")


def volumes() -> str:
    return os.environ.get("COCKPIT_VOLUMES") or os.path.join(root(), "volumes")


_RETIRED_WATCH = ("rc-watch.json", "state-commit.json")


def _move_tree(source: str, dest: str) -> None:
    if not os.path.exists(source):
        return
    if not os.path.exists(dest):
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.move(source, dest)
        return
    if os.path.isdir(source) and os.path.isdir(dest):
        for name in list(os.listdir(source)):
            _move_tree(os.path.join(source, name), os.path.join(dest, name))
        if os.path.isdir(source) and not os.listdir(source):
            os.rmdir(source)


def _drop_empty(path: str) -> None:
    if os.path.isdir(path) and not os.listdir(path):
        os.rmdir(path)


def relocate_records() -> None:
    """Move a legacy root qa/ and outbox/ under hermes/. Vault backups go to ~/.hermes."""
    root = workspace()
    base = os.path.join(root, "hermes")
    legacy_qa = os.path.join(root, "qa")
    legacy_out = os.path.join(root, "outbox")
    if os.path.isdir(legacy_qa):
        health = os.path.join(legacy_qa, "_health")
        if os.path.isdir(health):
            for name in list(os.listdir(health)):
                source = os.path.join(health, name)
                if name in _RETIRED_WATCH and os.path.isfile(source):
                    os.remove(source)
                    continue
                _move_tree(source, os.path.join(base, "watch", name))
            _drop_empty(health)
        platform = os.path.join(legacy_qa, "_platform")
        backups = os.path.join(platform, "backups")
        if os.path.isdir(backups):
            _move_tree(backups, os.path.join(hermes_home(), "backups"))
        if os.path.isdir(platform):
            for name in list(os.listdir(platform)):
                _move_tree(os.path.join(platform, name), os.path.join(base, "platform", name))
            _drop_empty(platform)
        chat = os.path.join(legacy_qa, "_chat")
        if os.path.isdir(chat):
            for name in list(os.listdir(chat)):
                _move_tree(os.path.join(chat, name), os.path.join(base, "chat", name))
            _drop_empty(chat)
        if os.path.isdir(legacy_qa):
            for name in list(os.listdir(legacy_qa)):
                _move_tree(os.path.join(legacy_qa, name), os.path.join(base, "qa", name))
            _drop_empty(legacy_qa)
    if os.path.isdir(legacy_out):
        for name in list(os.listdir(legacy_out)):
            _move_tree(os.path.join(legacy_out, name), os.path.join(base, "outbox", name))
        _drop_empty(legacy_out)


def records() -> str:
    relocate_records()
    return os.path.join(workspace(), "hermes")


def outbox() -> str:
    return os.path.join(records(), "outbox")


def qa() -> str:
    return os.path.join(records(), "qa")


def watch_dir() -> str:
    return os.path.join(records(), "watch")


def platform_dir() -> str:
    return os.path.join(records(), "platform")


def chat_dir() -> str:
    return os.path.join(records(), "chat")


def receipt_log() -> str:
    return os.path.join(outbox(), "_published.log")
