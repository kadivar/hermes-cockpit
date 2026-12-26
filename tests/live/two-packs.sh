#!/usr/bin/env bash
# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later

# Outside pytest: both fixture packs bound in one throwaway installation of a real Hermes, driven by a stand-in model
# (two-packs.py). It proves what one pack's lane is refused of the other, what the two share, and what a failure of one
# does to the other. TWO_PACKS_BARRIER=1 turns the barrier on and needs bubblewrap; without it nothing may use bwrap.
# Exits non-zero on any failed or unrun check. Linux.
# Usage: two-packs.sh [out-dir]   HERMES_AGENT names Hermes's checkout. TWO_PACKS_ONLY names the parts to run.
set -u
here=$(cd "$(dirname "$0")" && pwd)
agent=${HERMES_AGENT:-$HOME/.hermes/hermes-agent}
[ -x "$agent/.hermes/bin/hermes" ] || { echo "two-packs: no Hermes at $agent (set HERMES_AGENT)"; exit 1; }
python="$here/../../.venv/bin/python"
[ -x "$python" ] || python=$(command -v python3)
"$python" -c 'import yaml' || { echo "two-packs: $python has no PyYAML (make the plugin's .venv)"; exit 1; }
# -s -P: this folder's files are not modules of the driver's, and the person's own site packages are left out
HERMES_AGENT="$agent" exec "$python" -s -P "$here/two-packs.py" "$@"
