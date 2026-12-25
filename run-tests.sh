#!/bin/sh
# Run the tests of the shared module and of the three sites.
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
python=${PYTHON:-python3}
for part in . aim amw tcw; do
  echo "== $part"
  (cd "$root/$part" && "$python" -m unittest discover -s tests "$@")
done
