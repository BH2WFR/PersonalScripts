#!/bin/bash
launcher_dir="$(cd -- "$(dirname -- "$0")" && pwd)" || exit 1
if (( $# )); then
    exec /bin/bash "$launcher_dir/run-script-gui.sh" "$@"
fi
nohup /bin/bash "$launcher_dir/run-script-gui.sh" </dev/null >/dev/null 2>&1 &
