#!/usr/bin/env bash
# 코덱스 로그인 정보(auth.json)를 표준출력으로 — 잠근 파일(Actions 캐시 codex-auth-*, ~/.codex-store/auth.enc)이 먼저, 안 되면 Secrets 의 CODEX_AUTH_JSON(12/12).
# 잠근 파일의 주인은 codex_refresh.yml 하나다. 갱신 토큰은 한 번만 쓰이므로(두 곳이 같은 걸 쓰면 둘 다 죽는다)
# 다른 워크플로는 읽기만 한다. 열쇠 = sha256("codex-auth:" + EDINETDB_KEY). 사용: bash codex_auth.sh > ~/.codex/auth.json
f="$HOME/.codex-store/auth.enc"
if [ -s "$f" ] && [ -n "${EDINETDB_KEY:-}" ]; then
  K=$(printf 'codex-auth:%s' "$EDINETDB_KEY" | sha256sum | cut -c1-64)
  j=$(K="$K" openssl enc -d -aes-256-cbc -pbkdf2 -pass env:K -in "$f" 2>/dev/null)
  if printf '%s' "$j" | python3 -c 'import json,sys; json.load(sys.stdin)' 2>/dev/null; then printf '%s' "$j"; exit 0; fi
  echo "잠근 코덱스 로그인 파일을 못 열었다 — Secrets 로" >&2
fi
printf '%s' "${CODEX_AUTH_JSON:-}"
