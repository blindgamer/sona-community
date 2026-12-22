#!/usr/bin/env bash
# push-index.sh: writes index.json for the newest main and pushes it, in
# GitHub's checks (merge.yml and index.yml). It tries again if someone
# pushed in between.
set -euo pipefail
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
for _ in 1 2 3 4 5; do
  git fetch -q origin main
  git reset -q --hard origin/main
  python3 tools/make-index.py "$(git rev-parse HEAD)"
  if git diff --quiet -- index.json; then
    echo "index.json is up to date."
    exit 0
  fi
  git add index.json
  git commit -q -m "index.json for $(git rev-parse --short HEAD)"
  if git push -q origin HEAD:main; then
    exit 0
  fi
  sleep 5
done
echo "Couldn't push index.json." >&2
exit 1
