# 일본 주요 주주 — 주간 갱신 (예약 세션이 매주 이것대로 한다)

키 없이 한다: InvestingWiki `jp_disclosures`(EDINET 공식 서류 목록)로 **한 주치 5% 보고를 한 번에** 받고,
우리 표가 있는 회사만 고친다. GitHub 쪽 holders.yml 은 미국·한국만 본다(일본은 여기 몫).
규칙의 까닭은 `docs/intent/shareholders.md`. 지어 넣지 않는다 — 모르면 그대로 둔다.

## 순서
1. `python tools/ai/holders_jp_week.py since` → 시작일. 끝날짜 = 오늘(KST). 둘 사이 일수 = days(최대 14, 넘으면 두 번에).
2. `jp_disclosures(doc_type="350", date=끝날짜, days=N, limit=300)` → 결과를 그대로 파일로 저장(scratchpad).
   묶음(groups)만 오면 그 파일을 `python tools/ai/holders_jp_week.py pick 파일` → 우리 표가 있는 회사와 제출자.
3. 그 제출자들을 `filer="A|B|…"`(같은 date·days)로 다시 받으면 행마다 ratio_pct·prev_ratio_pct 가 온다.
   비율은 **최신 30건에만** 붙는다 — 빈 행은 date 를 그 날짜로, days=1 로 옮겨 다시 받는다.
4. 회사마다 `data/holders.json` 의 지금 rows 와 맞춰 고친다(아래 규칙). 조각 꼴:
   `{"jp:6976": {"rows": [...고친 전체 rows...]}, ...}` → `python tools/ai/holders_jp_week.py merge 조각.json 끝날짜`
   (검사에 걸리면 그 회사는 안 바뀐다. 바뀐 게 없어도 merge 를 돌려 끝날짜를 남긴다 — 빈 조각 `{}` 이면 된다.)
5. `python build.py` → 커밋(`data/holders.json data/holders_jp_week.json index.html version.txt`) → main 에 push
   (rebase 재시도, index.html·version.txt 충돌은 --ours 후 build 다시). 그 밖의 data 파일은 `git checkout --` 로 되돌린다.

## 고치는 규칙 (12/14 첫 실행에서 실제로 걸린 것)
- **제출자 = 우리 줄**이면 그 줄의 p 를 최신 ratio_pct 로(d 는 지운다). 같은 그룹 여러 법인이 공동보유로 낸 보고(holders≥2)는 합계다.
- **0% 또는 5% 미만**으로 떨어진 제출자 줄은 뺀다(예: 단기대량양도 「短期大量譲渡」 0%).
- **새로 5% 넘은 제출자**는 한국어 이름으로 줄을 더하고 `"new": 1`(화면에 「신규」). 8줄 넘으면 가장 작은 줄을 뺀다.
- **기준 차이는 고치지 않는다**: 5% 보고는 발행주식 전체(자사주 포함) 기준, 우리 표는 有報(자사주 뺀) 기준일 수 있다.
  우리 값 ≈ 보고 값 ÷ (1 − 자사주%) 면 그대로 둔다(예: 中電工 37.66 vs 41.35, 자사주 8.93%).
- **창업주 일가 줄(f:1)은 건드리지 않는다** — 보고의 공동보유 묶음이 우리 일가 구성과 다르다(예: 孫正義 34.73 = 본인+회사들, 우리 32.73 = 본인).
  일가가 크게(3%p 넘게) 줄거나 0 이 되면 고치지 말고 끝 보고에 회사·서류번호만 적는다.
- 지분이 다른 제출자로 넘어간 경우(예: ガンホー — SON Financial 22.58 → 0, ソニー・ミュージック 22.58 신규)는 넘겨받은 쪽 줄로.
- 우리 줄 이름과 제출자 이름이 같은 곳인지 애매하면 고치지 않는다.

## 6~7월 (有報 시즌 — 경영진 합계)
같은 방법으로 `doc_type="120"` 목록을 받아, 우리 표가 있는 회사 코드를 `data/holders_jp_week.json` 의 `mg_todo` 에 더한다.
한 실행에 많아야 40곳: `jp_disclosure_text(company=코드, query="役員の状況", max_chars=60000)` 로 임원별 所有株式数 ÷ (발행 − 자기주식)
→ 조각에 `"mg"` 를 넣어 merge, 끝낸 코드는 mg_todo 에서 뺀다. 꼴·빼는 것·세는 것은 docs/intent/shareholders.md.

## 한도
InvestingWiki EDINET 은 하루 4,000 요청(공유, 자정 KST 리셋). 저장된 날은 0 이라 목록 조회는 거의 안 든다.
`target=` 로 몇 해를 훑는 조회는 비싸다(한 번 ~100) — 꼭 필요할 때만. 한도 오류가 나면 받은 데까지만 merge 하고 끝낸다.

## 끝 보고(한국어, 몇 줄)
고친 회사 수 · 새로 들어간 주주 · 손대지 않고 남긴 것(창업주 일가 큰 변화 등).
