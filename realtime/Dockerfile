# 어닝사무라이 실시간 서버 (Railway). 저장소 전체를 넣는다 — 기존 수집기 함수를 그대로 부른다.
# 크로미움 설치(playwright --with-deps)가 데비안 trixie 를 못 받는다 — bookworm 으로 못박는다.
# 켤 때 한 번 읽고 안 쓰는 실행 파일 조각을 메모리에서 내리는 작은 조각(lean.c, 12/29). 돌아가는 이미지와 같은 데비안에서 만든다
FROM debian:bookworm-slim AS lean
RUN apt-get update && apt-get install -y --no-install-recommends gcc libc6-dev
COPY realtime/lean.c /
RUN gcc -O2 -shared -fPIC -o /lean.so /lean.c -lpthread

FROM python:3.12-slim-bookworm
COPY --from=lean /lean.so /usr/local/lib/lean.so
RUN apt-get update && apt-get install -y --no-install-recommends fonts-noto-cjk tzdata nodejs npm poppler-utils \
    && rm -rf /var/lib/apt/lists/*
# '왜' 요약을 회원님 Claude Max 로 돌린다 — Claude Code 를 CLAUDE_CODE_OAUTH_TOKEN 으로 부른다(brief.py).
RUN npm install -g @anthropic-ai/claude-code @openai/codex && npm cache clean --force   # 요약: Claude 계정 여럿 → 한도면 Codex(ChatGPT) · 12/22 새로 받음(opus 별명은 이 프로그램 판이 정한다)
RUN pip install --no-cache-dir matplotlib==3.9.2 playwright==1.48.0 \
    && playwright install --with-deps chromium && rm -rf /var/lib/apt/lists/*
# pdftotext 가 글꼴 정보를 안 담은 일본어 PDF(210건 중 2건 — 3166·3444)를 읽는 데 쓰는 자료. 위 층을 다시 짓지 않게 따로 둔다(12/24).
RUN apt-get update && apt-get install -y --no-install-recommends poppler-data && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY . /app
# 작업 줄(스레드)이 스무 개 넘게 돌아 glibc 가 줄마다 메모리 구역을 따로 잡으며 부풀었다 — 둘로 묶는다(11/28 요금 줄이기).
# 큰 덩어리(이력 20MB·사이트 5MB)를 풀고 버린 자리를 glibc 가 쥐고 있지 않게 — 두 값을 적으면 기준이 저절로 32MB 까지 커지는 것이 꺼진다(12/29).
ENV PYTHONUNBUFFERED=1 DATA_DIR=/data MALLOC_ARENA_MAX=2 MALLOC_MMAP_THRESHOLD_=131072 MALLOC_TRIM_THRESHOLD_=131072
CMD ["env", "LEAN_EVERY=600", "LD_PRELOAD=/usr/local/lib/lean.so", "python", "-u", "realtime/app.py"]
