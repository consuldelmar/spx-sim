#!/usr/bin/env bash
# Guarda el estado y los datos de la web en el repositorio (reintenta si hay cambios remotos).
set -e
git config user.name "spx-sim-bot"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git add state docs/data
if git diff --cached --quiet; then echo "Sin cambios"; exit 0; fi
git commit -q -m "$1"
for i in 1 2 3 4 5; do
  if git pull -q --rebase -X theirs origin main; then
    git push -q origin HEAD:main && exit 0
  else
    git rebase --abort 2>/dev/null || true
  fi
  sleep $((i * 5))
done
exit 1
