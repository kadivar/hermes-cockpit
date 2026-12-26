# SPDX-FileCopyrightText: 2026 Mohammadreza Kadivar
# SPDX-License-Identifier: AGPL-3.0-or-later

# Sourced by the live scripts. A fresh Hermes home builds its dependency environment on its first command, then installs
# Hermes's default plugins in the background, which rewrites the seats' configs under a run. warm_home builds the one,
# waits for what it left behind, and turns further installs off. Cockpit is linked and enabled first, as an installation
# has it, so that the Python packages it declares are part of that environment.
warm_home() {   # warm_home <hermes-home> <plugin-root>
  local home=$1 i=0
  mkdir -p "$home/plugins"
  [ -e "$home/plugins/cockpit" ] || ln -s "$2" "$home/plugins/cockpit"
  [ -e "$home/config.yaml" ] || printf 'plugins:\n  enabled: [cockpit]\n' > "$home/config.yaml"
  HERMES_HOME=$home hermes kanban boards list > /dev/null 2>&1
  while [ $i -lt 90 ] && grep -qzxs "HERMES_HOME=$home" /proc/[0-9]*/environ; do sleep 2; i=$((i + 1)); done
  export HERMES_DISABLE_LAZY_INSTALLS=1
}
