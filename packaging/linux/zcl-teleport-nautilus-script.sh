#!/usr/bin/env bash
# Nautilus script dự phòng khi máy không cài python3-nautilus (GPL-3.0-or-later).
set -euo pipefail

EXEC_BIN="${ZCL_TELEPORT_BIN:-teleport-gui}"
if [ -z "${NAUTILUS_SCRIPT_SELECTED_FILE_PATHS:-}" ]; then
    exit 0
fi

mapfile -t PATHS <<< "${NAUTILUS_SCRIPT_SELECTED_FILE_PATHS}"
NON_EMPTY=()
for p in "${PATHS[@]}"; do
    [ -n "$p" ] && NON_EMPTY+=("$p")
done

if [ "${#NON_EMPTY[@]}" -gt 0 ]; then
    nohup "${EXEC_BIN}" --send "${NON_EMPTY[@]}" >/dev/null 2>&1 &
fi
