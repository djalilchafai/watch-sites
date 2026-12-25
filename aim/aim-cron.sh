#!/bin/sh
# Usage: aim-cron.sh /absolute/path/to/aim-private [aim.py options]
# Reads aim-private/settings.json and publishes to its output_dir.
set -eu
app=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
private=${1:?usage: aim-cron.sh PRIVATE_DIR [aim.py options]}
shift
printf 'AIM refresh %s\n' "$(date '+%Y-%m-%dT%H:%M:%S%z')"
exec "${PYTHON:-/usr/bin/python3}" "$app/aim.py" --private-dir "$private" "$@"
