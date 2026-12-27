#!/usr/bin/env bash
# japan-exports/data 만 최신 main 위에 얹어 올린다. usage: save.sh "커밋 제목"
# pull --rebase 는 얕은 복제에서 기록 전체를 받아 30분 넘게 멈춘다(2026-12-27) — 최신 한 장만 받아 다시 얹는다.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
git config user.name "github-actions[bot]"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
keep=$(mktemp -d)
cp -a japan-exports/data/. "$keep/"
for attempt in 1 2 3 4 5 6; do
  timeout 180 git fetch -q --depth=1 origin main && git reset -q --hard FETCH_HEAD
  cp -a "$keep/." japan-exports/data/
  git add japan-exports/data
  if git diff --cached --quiet; then echo "바뀐 자료 없음"; exit 0; fi
  git commit -qm "$1"
  if timeout 180 git push -q origin HEAD:main; then echo "저장함"; exit 0; fi
  sleep $((attempt * 3))
done
echo "저장 실패"; exit 1
