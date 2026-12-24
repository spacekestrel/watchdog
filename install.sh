#!/bin/sh
set -eu
umask 077
if ! command -v python3 >/dev/null 2>&1 || ! python3 -I -c 'import sys; sys.exit(sys.version_info < (3,11))'; then
    echo "Watchdog needs Python 3.11 or newer. Install python3 using your Linux package manager." >&2
    exit 1
fi
base=$(dirname "$0")
# Releases are flat. A source checkout keeps the program under src/.
if [ -f "$base/manage.py" ]; then
    exec python3 -IB "$base/manage.py" install "$@"
fi
exec python3 -IB "$base/src/manage.py" install "$@"
