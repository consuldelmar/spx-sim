#!/bin/bash
# Sube torneo_estado/ a la rama "torneo-estado" (un solo commit que se sobrescribe: no engorda el historial).
set -e
[ -f torneo_estado/.cambiado ] || { echo "Torneo sin cambios"; exit 0; }
rm torneo_estado/.cambiado
cd torneo_estado
rm -rf .git
git init -q
git checkout -q -b torneo-estado
git add -A
git -c user.name="spx-sim-bot" -c user.email="41898282+github-actions[bot]@users.noreply.github.com" commit -qm "estado del torneo"
git push -qf "https://x-access-token:${GH_TOKEN}@github.com/${GITHUB_REPOSITORY}.git" torneo-estado
echo "Estado del torneo guardado"
