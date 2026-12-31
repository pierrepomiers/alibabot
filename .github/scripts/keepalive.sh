#!/usr/bin/env bash
# GitHub désactive les crons d'un dépôt public après 60 jours sans activité.
# Si le dernier commit de main a plus de 40 jours, pousse un petit fichier daté.
set -euo pipefail

MAX_AGE_DAYS=40
base=$(git rev-parse HEAD)
age_seconds=$(( $(date +%s) - $(git log -1 --format=%ct) ))

if (( age_seconds <= MAX_AGE_DAYS * 86400 )); then
  echo "Dernier commit : $(( age_seconds / 86400 )) jour(s). Rien à faire."
  exit 0
fi

date -u +%Y-%m-%dT%H:%M:%SZ > .github/keepalive
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git add .github/keepalive
git commit -q -m "chore: keep-alive du scrape hebdo [skip render]"

if git push -q origin HEAD:main; then
  echo "Commit keep-alive poussé sur main."
  exit 0
fi

# main a avancé entre-temps : cette activité suffit. Sinon, échec visible.
git fetch -q origin main
if [[ "$(git rev-parse FETCH_HEAD)" != "$base" ]]; then
  echo "main a avancé entre-temps. Rien à faire."
  exit 0
fi
echo "::error::Le commit keep-alive n'a pas pu être poussé sur main."
exit 1
