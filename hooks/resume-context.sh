#!/bin/sh
# First turn of a respawned card. Fail open. Tool output never enters the note.
root=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
input=$(cat || true)
printf '%s' "$input" | "$root/bin/cockpit" resume-context || true
exit 0
