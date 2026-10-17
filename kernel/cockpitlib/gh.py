"""Read-only forge helper. Writes live in publish."""
import json
import subprocess


class ForgeError(Exception):
    pass


def run_json(argv, runner=None):
    if runner is not None:
        result = runner(argv)
    else:
        result = subprocess.run(argv, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        raise ForgeError(detail or f"exit {result.returncode}")
    if not result.stdout:
        return None
    return json.loads(result.stdout)
