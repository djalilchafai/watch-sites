#!/bin/sh
# Usage: amw-cron.sh /absolute/path/to/amw-private [amw.py options]
# Reads amw-private/settings.json and publishes to its output_dir.
set -eu
app=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
private=${1:?usage: amw-cron.sh PRIVATE_DIR [amw.py options]}
shift
umask 022
printf 'AMW refresh %s\n' "$(date '+%Y-%m-%dT%H:%M:%S%z')"
exec "${PYTHON:-/usr/bin/python3}" "$app/amw.py" --config "$private/settings.json" "$@"
