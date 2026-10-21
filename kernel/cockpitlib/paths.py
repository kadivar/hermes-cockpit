"""Workspace paths. Records live under the workspace hermes/ directory.

~/.hermes is the installation: seats, crons, the vault, and vault backups.
"""
import os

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


def records() -> str:
    """Records live here. Moving an older layout in is a migration step, not something a lookup does."""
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
