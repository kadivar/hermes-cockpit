"""Hermes's own plugin bookkeeping, from inside Hermes's environment (see cockpitlib.hermesrt): the install record's
revision after cockpit updated itself, so `hermes plugins check-updates` and the Plugins page agree with the checkout;
and the live activation nudge after an update.
stdin: {"ops": [{"op": name, ...}]}. stdout: {"results": [...]}, one result per op, in order.
"""
import json
import sys


def _record_revision(op):
    from hermes_cli.plugins_cmd_git import _update_install_record
    revision = str(op.get("revision") or "")
    if len(revision) != 40:
        raise ValueError("revision must be a 40-character commit")

    def update(record):
        if record is None:
            return None   # a plugin Hermes never installed keeps no record: nothing to say
        return {**record, "revision": revision}
    _update_install_record(str(op["name"]), update)
    return True


def _activate(op):
    from hermes_cli.plugins_activation import activate_plugin_now
    return activate_plugin_now(str(op["name"]), in_process=False)


OPS = {
    "record_revision": _record_revision,
    "activate": _activate,
}


def main() -> int:
    request = json.load(sys.stdin)
    results = []
    for op in request.get("ops") or []:
        try:
            results.append(OPS[op["op"]](op))
        except Exception as exc:  # the op answers, the batch goes on
            results.append({"error": str(exc)})
    print(json.dumps({"results": results}, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
