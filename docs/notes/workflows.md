# 워크플로 운영 — 주기·충돌·이어달리기·푸시

> `CLAUDE.md` 에서 옮겨 온 기록이다(2026-11-24, 문장은 그대로). 이 주제의 코드를 건드리기 전에 읽는다.

**수집 워크플로는 main 에서만 돈다.** 기능 브랜치에서도 돌게 두었더니 두 브랜치가
각자 자료를 받아 서로 다른 `data/` 를 커밋했고, 그게 매번 충돌로 돌아왔다.

**두 워크플로를 한 concurrency 그룹에 묶지 않는다.** 같은 파일에 동시에 쓰지 않으려고
`collect.yml`(한 시간, 30분 걸림)과 `numbers.yml`(20분)을 한 그룹으로 묶었더니
20분짜리가 늘 뒤에 줄을 섰고, 20분 뒤 다음 것이 오면 기다리던 놈이 취소됐다.
`cancel-in-progress: false` 여도 **대기줄에는 하나만 설 수 있다.** 그래서 실적 수치
갱신이 한 번도 끝까지 못 갔고 `data/segments.json` 이 영영 안 생겼다. 지금은 그룹을
나누는 대신 **건드리는 파일을 갈라놨다.**

| 워크플로 | 주기 | 쓰는 파일 |
|---|---|---|
| `fresh.yml` | **3분 루프** | `data/earnings_jp_past.json` · `data/monthly_jp.json` · `data/financials_jp.json` · `data/segments_jp.json` · `data/briefs_jp.json` · `data/briefs_us.json` · `data/adpq_us.json` · `data/live_us.json` · `data/earnings_us_fpi.json`(scrape_live_us 끝에서 남은 시간만큼) |
| `gp_us.yml` · `gp_jp.yml` | 하루 1번 · 4번 | `data/gp_us.json` · `data/gp_jp.json`(GPM) |
| `collect.yml` | **5분**(크론 하한) | `data/earnings.json` · `data/earnings_jp_sched.json` · `data/earnings_us.json` · `data/earnings_hk.json` · `data/caps.json` · `data/fx_q.json`(하루 한 번) |
| `numbers.yml` | **5분**(크론 하한) | `data/financials.json` · `data/financials_intl.json`(하루 한 번) · `data/financials_intl_new.json` · `data/gp_q.json`(비교 탭 GP) · `data/segments.json` · `data/segments_hk.json` · `data/desc.json` |
| `backfill_us.yml` | 손으로만 | `data/financials_backfill.json` — financials.json 에 직접 쓰면 numbers.yml 이 옛 판으로 덮는다(12/21 2,043곳 날아감). scrape_fin.py 가 시작할 때 같은 판(FIN_VER)·더 새것만 받아들인다. |
| `fcst.yml` | 25분 루프 | `data/forecast.json` (연간 표 컨센서스) |
| `cons.yml` | 하루 세 번(06:23·18:23·00:53 KST) 20분 | `data/nq_cons_auto.json` (다음 분기 매출 컨센서스 — 야후) |
| `segments.yml` | 30분 | `data/segments_sec.json` · `data/segments_edgar.json` · `data/segments_fpi.json` · `data/financials_fpi.json` · `data/rpo_us.json` · `data/acq_us.json` · `data/geo_year.json` |
| `monthly.yml` | 10분 | `data/monthly_nums_jp.json` (월매출 수치 — 첨부 PDF) · `data/monthly_web_jp.json` (월매출 — 流通ニュース) · `data/monthly_ir_jp.json` (월매출 — 회사 IR) |
| `segments_edinet.yml` | 하루 1번 | `data/segments_jp_hist.json` (EDINETDB_KEY 있을 때만 · 12/11 전엔 돌리는 워크플로가 없어 10월에 멈춰 있었다) |
| `holders.yml` | 주 2회(월·목 19:47 UTC) | `data/holders.json` · `data/holders_watch.json` (주요 주주 표 — `scrape_holders_watch.py` 가 새 공시 난 회사를 찾고 `ai_holders.py` 가 그 회사만 Claude 로 다시 정리. **미국·한국만** — 일본은 주간 예약 세션이 `tools/ai/HOLDERS_JP_WEEK.md` 대로 같은 파일을 고친다(키 없이 InvestingWiki EDINET 목록 한 번으로 한 주치 5% 보고). holders.json 은 이 둘이 같이 쓰는 예외 — 시장이 달라 줄이 안 겹친다. 12/14) |
| `geo_jp.yml` | 30분 + 이어달리기 | `data/geo_jp.json` (일본 지역별 매출·수주 — 최근 TDnet + 옛 JPX 보관소 거슬러 받기 + 수주·지역 둘째 규칙 다시 읽기, 세 갈래 · poppler 를 깐다. 12/24 의 `data/ord_txt_jp.json`·`ord_jp_hist.json`·`ord_mcp_jp.json` 은 읽기만 한다 — 어느 워크플로도 안 쓴다) |
| `ai_seg.yml` | 30분 | `data/segments_aipr.json` (AI 사업부 판독 — 최근 분기 보도자료) |
| `seg_hand_ai.yml` | 하루 세 번(10:17·18:17·22:17 KST) | `data/seg_hand_ai.json` (손값 홍콩 사업부의 새 반기 — `ai_seg_hand.py` 가 공고 PDF 를 AI 로 읽어 우리 이름으로. 12/17) |
| `hand_next.yml` | 두 시간마다(19분) | `data/geo_year_asia.json`(일본·홍콩 연간 지역, `scrape_geo_asia.py`) · `data/hand_next.json` (손값 `data/seg_hand` 뒤의 새 기간 — 사업부·지역·수주·사업부별 이익을 새 공시에서 저절로 잇는다. AI 없음, `hand_next.py`·`handread.py`. 12/24) |
| `qa_jp.yml` | 하루 두 번(10:23·18:23 KST) + 이어달리기 · 12조각 동시 → `save` 가 합쳐 한 번 푸시 | `data/qa_jp.json` · `data/qa_ai_jp.json` · `data/qa/jp_*.json` (일본 결산설명회 질의응답 — 상세창 컨콜 탭) |
| `qa_us.yml` | 하루 두 번(09:41·21:41 KST) + 이어달리기 | `data/qa_us.json` · `data/qa_us_ir.json`(회사 IR 대본) · `data/qa_ai_us.json` · `data/qa/us_*.json` (미국 컨콜 — 모틀리풀 원문, GPT 정리) |
| `conf_us.yml` | 하루 두 번(12:23·00:23 KST) | `data/conf_us.txt` · `data/conf/us_*.txt` (미국 콘퍼런스 발언 — Equibles 무료 API, 클로드 정리, 잠김) |
| `codex_refresh.yml` | 하루 한 번(06:17 KST) | Actions 캐시 `codex-auth-*` (코덱스 로그인 — 잠가 둔 auth.json, 공개 저장소라 커밋하지 않는다. 매일 일부러 갱신해 새 토큰 저장, 다른 코덱스 워크플로는 `.github/scripts/codex_auth.sh` 로 읽기만) |
| `ai_fpi.yml` | **손으로만**(자동 꺼 둠) | `data/fpi_pr.json` (외국 기업 6-K 보도자료 — 분기 총매출·사업부) |
| `cf.yml` | 두 시간마다 + 이어달리기(처음 한 번) | `data/cashflow.json` (미국 현금흐름 — 조정 EBITDA·FCF·FCF−SBC 마진 차트 재료, SEC companyfacts. 12/17) |
| `ai_fill.yml` | 이어달리기 + 30분 | `data/ai_fill_s{0..3}.json` (AI 빈칸 메우기 1Q18~ — **네 갈래 동시**, 갈래마다 제 파일. 옛 `ai_fill.json` 은 읽기만) |
| **(워크플로 없음 — 손으로)** | 세션에서 | `data/earnings_kr.json` · `data/financials_kr.json` · `data/kr_raw/` (한국 — 세션에서 MCP 로 받아 `kr_pack.py` 로 묶는다. 워크플로가 쓰지 않는다. 12/9) |
| `eu.yml`(유럽 실적, 하루 두 번 05:41·17:41 UTC) | stockanalysis | `data/financials_eu.json` · `data/earnings_eu.json` (유럽 피어 26곳 — `scrape_eu.py`, 목록은 `companies_eu.py`. 12/9) |

**주인이 없는 자료 파일(12/24)** — 옛 기간만 담아 더 자라지 않는다. 어느 워크플로도 안 쓰고 build.py 가 읽기만 한다: `data/seg_hand/*.json`(공시를 읽은 손값) · `fix_cells.json`(틀린 칸 고침) ·
`financials_jp_nc.json`(일본 옛 결산단신) · `financials_intl_old.json`(소스에서 밀려난 분기) · `op_old_us.json`(미국 옛 영업이익) · `ord_txt_jp.json`·`ord_jp_hist.json`·`ord_mcp_jp.json`(일본 수주) ·
`segop_us.json`·`segop_jp.json`(사업부별 이익의 바탕 — 새 분기는 `segments.yml`(→ `segments_edgar.json`)과 `fresh.yml`(→ `segments_jp.json`)이 제 파일의 `op` 칸에 쌓고 `segop_*.py` 가 잇는다) · `segop_cn.json` 은 `numbers.yml` 이 쓴다 · `rev_tag.json` · `jp_fin_fix.json` · `gp_cells.json`.

**작업 제한은 단계 제한의 합보다 커야 한다**(11/02). `numbers.yml` 은 단계 합이 35분인데 작업 제한이 29분이라 마지막 「저장소에
반영」 이 늘 잘렸다 — 11/01 16:39 부터 여덟 시간 넘게 실적 수치(미국 SEC·일본·홍콩)가 한 번도 저장되지 않았고 홍콩 3Q26 이 통째로
빠졌다. 겉으로는 '취소'라 실패처럼 안 보였다. 단계를 더하면 작업 제한도 같이 올릴 것.
**빌드가 쓰는 data/ 파일은 충돌해도 우리 것을 택한다**(11/02). `data/audit_gaps.json` 은 빌드 생성물인데 `numbers.yml`·`collect.yml`
의 반영 단계가 그것을 '원본 데이터 충돌'로 보고 멈춰 수집분을 버렸다. 새 생성물을 data/ 에 두면 두 워크플로의 예외 목록에 같이 넣는다.

**워크플로는 저를 부른 커밋을 꺼내 온다 — 줄을 서면 그게 벌써 낡은 것이다.**
`actions/checkout` 은 그 실행을 부른 SHA 를 체크아웃한다. 실행이 concurrency
대기줄에 서 있는 동안 앞 실행이 수집분을 커밋해도 **뒤 실행은 그것을 못 보고**
자기 기준(낡은 SHA)에서 같은 일을 처음부터 다시 한다. 실제로 09:22 와 09:32
두 실행이 流通ニュース 기사 **250건을 똑같이** 받아 왔고, 결과가 글자까지 같아
커밋 diff 에도 안 보였다 — 7분 동안 아무 일도 안 일어난 것처럼 보이고 남의
서버만 두 배로 두드렸다. 한동안 사이트가 우리를 막은 줄 알고 수집기를 낮췄는데
두드려 보니 1초에 200 이었다(81차). **막힌 것처럼 보이면 먼저 우리 쪽을 의심할
것.** 지금은 다섯 수집 워크플로가 모두 들머리에서 `git fetch origin main &&
git reset --hard origin/main` 으로 맞추고 시작한다(fresh.yml 의 `sync_code()`
와 같은 이치다).

**공개 저장소라 GitHub Actions 시간이 무제한 무료다.** 그래서 주기를 늦출 이유가
없다 — 이미 받아둔 것은 캐시로 몇 초 만에 건너뛰므로, 자주 도는 값은 새로 생긴
것이 있을 때만 비싸다. 처음에는 지금보다 늦게(1시간·30분·3시간) 잡았다가
"업데이트가 느리다"는 지적을 받고 당겼고, 그다음엔 "홍콩도" 라는 지적을 받고
`collect.yml`·`numbers.yml` 을 **GitHub 크론의 실질 하한(5분)까지** 밀었다.
`concurrency`(`cancel-in-progress: false`)가 앞 실행이 안 끝났을 때 다음 것을
취소가 아니라 대기시키므로, 주기를 실행 시간보다 짧게 잡아도 깨지지 않고
그냥 대기줄이 늘 뿐이다 — 5분보다 더 당길 이유는 없다(GitHub 이 그 밑은
거절한다).

**다섯 시간짜리 루프는 코드를 스스로 따라잡아야 한다.** `fresh.yml` 은 한 실행이
5시간 동안 3분마다 도는데, 머지가 `push_changes` 안에만 있었다. 그 함수는 **바뀐
게 없으면 곧장 돌아간다** — 그래서 발표가 없는 날에는 `origin/main` 을 한 번도 안
당겨왔고, 새로 올린 코드가 그 실행이 끝날 때까지(최대 다섯 시간) 안 먹었다.
일본 공휴일(9/21 경로의 날)에 월매출 가려내는 규칙을 고쳐 올렸더니 한 시간이
지나도록 옛 규칙 그대로였다 — **조용한 날일수록 고친 것이 늦게 닿는 셈이라 정확히
거꾸로다.** 지금은 바퀴 들머리에서 `sync_code()` 가 먼저 당겨온다. 아직 커밋 안 된
수집분이 있으면 그 바퀴는 건너뛴다(바퀴 끝의 `push_changes` 가 커밋·머지·푸시를 한
묶음으로 하므로, 여기서 커밋만 해두면 푸시 안 된 커밋이 남는다). 코드가 부딪히면
`merge --abort` 하고 다음 바퀴에서 다시 — 여기서 죽으면 속보가 통째로 멈춘다.

**루프 안에서는 오류가 안 보인다 — 비싼 일은 제 워크플로로 뗀다.**
월매출 수치(첨부 PDF)를 3분 루프에 끼웠더니 수집기가 시간을 넘겨 죽고 있는데도
`|| true` 가 오류를 삼켜 겉으로는 멀쩡해 보였다. 한 시간 넘게 아무것도 안
들어오고 나서야 알았다. `monthly.yml` 로 떼니 로그가 그대로 보인다.

**3분 루프는 스스로 다음 실행을 예약한다(이어달리기).** 30분 크론을 '루프가
죽으면 되살리는 안전망'으로 믿었는데, GitHub 크론은 몇 시간씩 밀리거나 빠진다.
10/28 에 5시간짜리 실행이 12:48 쯤 끝난 뒤 다음 실행이 15:16 에야 서서 **두 시간
반 동안 속보가 멈췄다.** 지금은 들머리에서 `gh workflow run fresh.yml` 로 다음
실행을 대기줄에 세워 두어, 끝나는 즉시 이어받는다. 크론은 그대로 안전망이다.

**3분 루프는 합치자마자 민다 — 페이지는 그 뒤에 만든다(11/24).** `push_changes` 가 합친 뒤 build.py(40초쯤)를 돌리고 나서
밀었는데, 다른 워크플로가 main 에 몇 초마다 커밋하므로 그 사이 늘 누가 먼저 올려 네 번 다 거절당했다. 11/23 한 실행(5시간)에
성공 2번·거절 130번 — 미국 장 마감 뒤 8-K 17건(HPE·ZM·CENT…)을 찾아 놓고도 `data/live_us.json` 을 못 올려 텔레그램이
32~100분 늦었다(「77분 늦게 잡음」). 지금은 합친 직후 수집분을 먼저 밀고, 페이지는 다시 만들어 한 번 더 민다(밀리면 다음 바퀴).
**푸시 앞에 오래 걸리는 일을 두지 말 것.** 늦게 잡혔으면 종목 수보다 먼저 Actions 로그의 `rejected` 횟수를 본다.

**`collect.yml`(일정)도 이어달리기를 한다(11/19)** — 5분 크론인데 실제로는 6~9시간에 한 번이라 미국·일본 발표일·시각 변경이 그만큼 늦었다. 미국 일정은 오늘±1일 10분 · 2주 안 1시간 · 그 뒤 6시간마다 다시 받는다(`scrape_us.py` 의 `NEAR_MINUTES`/`SOON_HOURS`/`FRESH_HOURS`).

**`numbers.yml`·`monthly.yml` 도 이어달리기를 한다.** 둘 다 5·10분 크론이라
적혀 있었는데 실제로는 3~6시간에 한 번 돌았다(10/28 실측) — 연간 표·월매출이
그만큼 늦었다. 끝날 때 다음 실행을 걸고(`if: always()`), 금방 끝난 실행이 쉬지
않고 연달아 돌지 않게 시작부터 5·10분은 채운다. 그리고 **월매출의 IR 단계가 10분
제한에 걸려 죽으면 '저장소에 반영'까지 건너뛰어 앞 단계 수집분이 통째로 버려졌다**
(10/27~28 전부 실패). 지금은 `continue-on-error` 에 예산 360초다.

**`bash -e` 가 루프를 죽인다.** GitHub 은 `run` 블록을 `bash -e` 로 돌린다.
`git merge-base --is-ancestor … && return 0` 처럼 **거짓일 수 있는 것을 `&&` 의
왼쪽에 두면** 그 순간 스크립트가 통째로 끝난다 — 루프가 한 시간 넘게 커밋을
못 낸 것이 이것이었다. 루프 들머리에서 `set +e` 로 끄고 오류는 `if` 로 받는다.

**수집기는 스스로 시간을 재야 한다.** 워크플로의 `timeout` 이 먼저 닿으면
프로세스가 통째로 죽어 그 실행에서 받은 것을 저장도 못 한다. 그러면 다음
실행이 같은 자리에서 같은 일을 하다 또 죽는 **덫**이 된다(암호 PDF 를 파이썬
AES 로 풀다 실제로 그랬다). `MON_SECS` 처럼 스스로 끊고 저장하면 한 바퀴에
조금씩이라도 반드시 앞으로 간다.

**크론만 당겨서는 안 된다 — 코드 안의 재시도 간격도 같이 당겨야 한다.**
`scrape_fin_intl.py`(홍콩·일본 실적수치)의 `retry`(세 시간 -> 20분)와
`scrape_seg_fpi.py`(미국 상장 외국기업)의 `POKE_HOURS`(2시간 -> 20분)가 그
예다. 이 값들은 '발표는 났는데 소스가 아직 안 올렸다' 싶은 종목을 다시
두드리기까지의 간격이라, 크론 주기보다 훨씬 길게 잡혀 있으면 크론을 아무리
당겨도 그 종목만은 안 빨라진다 — 실행할 때마다 매번 이 값부터 확인할 것.

겹치는 건 만들어진 `index.html`·`data/co/`(회사별 조각, 12/24) 뿐이고, 그건 합친 자료로 다시 만들면 그만이다.
새 수집기를 붙일 때도 **어느 쪽이 그 파일의 주인인지 먼저 정하고** 한쪽에만 넣는다.

`segments.yml` 을 따로 뗀 것도 같은 이유다. SEC 벌크를 훑으면 4분이 걸리는데
20분짜리 `numbers.yml` 에 끼우면 그날 하루 되커밋까지 못 간다. 대신 **평소에는
아무 일도 안 한다** — SEC 는 이 zip 을 분기에 한 번 내므로 "다음 분기가 나왔나"만
요청 한 번으로 보고 곧장 끝낸다. 넉 달에 한 번만 진짜로 일한다.

**되커밋에 `git pull --rebase` 를 쓰지 않는다.** 부딪히는 파일은 늘 `data/` 와
`index.html` — 우리가 방금 만든 것들이다. 리베이스는 충돌 상태로 멈추고, 재시도
반복문이 그 위에서 또 pull 을 불러 네 번 다 실패한다(실제로 20분치 수집을 버렸다).
지금은 merge 로 합치고 부딪히면 우리 것을 택한 뒤 **합친 코드로 페이지를 다시
만든다**. 코드가 부딪히면 조용히 덮지 않고 실패시킨다.

**러너는 UTC 로 돈다 — 화면에 적는 시각은 손으로 옮긴다.** `datetime.now()` 에
"KST" 만 붙여 놨더니 오후 5시에 본 페이지에 "갱신 07:49 KST" 라고 찍혔다. 아홉
시간 뒤처진 시각이라 하루 종일 안 돌아간 것처럼 보인다. `build.py` 의 `stamp` 는
UTC 에 아홉 시간을 더한다.

## 코드 검증 `validate.yml` (12/24)
- PR 에만 걸려 있었는데 우리는 main 에 바로 올린다 → 10/13 뒤로 한 번도 안 돌았고, 그 사이 검사 셋이 옛 방식에 멈춰 있었다
  (저장이 merge → `save_owned.sh` 로 바뀐 것 · 최근 PDF 다시 읽기 · 일자별 차트 높이). 지금은 **main 푸시마다** 돈다.
- 수집 봇 커밋에는 안 돈다(GITHUB_TOKEN 푸시와 `[skip ci]` 는 워크플로를 안 부른다). 연달아 올리면 마지막 것만 본다.
- 결과: `gh run list --workflow=validate.yml -L 3`. 실패하면 코드가 틀렸는지, 일부러 바꾼 것을 검사가 모르는지부터 가른다 — 검사를 지우거나 약하게 하지 않는다.

## 코덱스 로그인 (12/12)
- 죽던 까닭: 코덱스는 로그인이 8일 넘으면 스스로 갱신하는데 갱신 토큰은 **한 번만** 쓰인다. 여러 워크플로가 Secrets 의 같은
  `CODEX_AUTH_JSON` 을 들고 각자 갱신하고 새 토큰은 아무도 저장하지 않아 며칠 만에 "refresh token was already used" 로 죽었다.
- 지금: 회원님이 웹에서 기기 코드로 새로 로그인(코드는 공개키로 잠가 공개 로그에 안 남김) → Actions 캐시 `codex-auth-*`(~/.codex-store/auth.enc)에 잠가 둠 — 공개 저장소라 파일로 커밋하지 않는다
  (열쇠 = sha256("codex-auth:"+EDINETDB_KEY), aes-256-cbc pbkdf2). 주인은 `codex_refresh.yml` 하나 — 매일 갱신·재저장.
  코덱스 쓰는 워크플로 아홉(ai_desc·ai_fill·ai_fpi·ai_mon·ai_names·ai_seg·qa_jp·qa_us·seg_hand_ai)은 `codex_auth.sh` 로 읽기만(못 열면 Secrets).
- 다시 로그인하는 법(12/17 실제로 한 것): `probe-codexlogin` 가지의 probe.yml 을 `gh workflow run probe.yml --ref probe-codexlogin` 으로 돌린다 →
  주소·코드가 세션이 만든 공개키로 잠겨 `probe-login` 가지에 올라온다(세션의 개인키로 풀어 회원님께 드림, 15분 안) → 회원님이
  https://auth.openai.com/codex/device 에 코드 입력 → 로그인이 `probe-out/codex_auth.enc` 로 → main 에서 codex_refresh.yml 을 돌리면
  그 파일을 캐시보다 먼저 쓰고 저장한 뒤 probe-out 에서 지운다. 세션이 바뀌면 키를 새로 만들어 `.github/login_pub.pem` 을 바꾼다.
- 12/17: 로그인은 됐는데 코덱스 호출이 "Your workspace is out of credits" — 로그인한 챗GPT 작업공간에 코덱스 사용량이 없음.
- Railway 는 따로(Railway 변수의 CODEX_AUTH_JSON). 같은 로그인을 나눠 쓰면 서로 갱신 토큰을 죽이니 섞지 않는다.
- 다시 죽으면: probe.yml 의 기기 코드 로그인을 가지에서 돌려 회원님께 주소·코드를 드리고, codex_refresh.yml 의 「처음 한 번」 단계처럼 캐시에 넣는다(캐시가 비면 probe-out 의 codex_auth.enc 를 받는다 — 넣은 뒤엔 probe-out 에서 지운다).

## 전체 점검에서 고친 것 (12/24)

- **`cons.yml` — 추정 없는 종목만 되풀이해 물었다.** 「아직 안 받은 종목이 먼저」 규칙인데, 추정이 없는 약 5,800곳은 끝내 받을 수가 없으니
  실행마다 맨 앞에 다시 섰다. 한 번에 2,900곳을 물어 4~5건을 받았고(0건이면 '실패'), 애플·엔비디아·도요타까지 12/21 값에 멈췄다.
  21일 지나면 지우는 규칙(KEEP_DAYS)이 있어 1월 11일쯤이면 통째로 사라질 뻔했다. 지금은 받아 둔 종목 셋에 없던 종목 하나씩 섞어
  각각 오래 안 물은 것부터 묻고, 없던 종목도 물은 시각(`none`)을 적는다. **차례를 정할 때 「못 받은 것」을 기록 없이 맨 앞에 세우지 말 것.**
- **`build-page.yml` — 밀릴 때마다 화면을 처음부터 다시 만들었다.** 만드는 데 2~3분, 봇 커밋은 몇십 초마다 → 늘 또 밀려 최근 40번 중 21번이
  15분 시간 초과. 지금은 한 번 만들고 `save_owned.sh` 로 얹는다.
- **`ai_mon.yml` — 읽을 것이 0건이어도 1분 40초마다 다시 떴다**(4만 번 넘게). 읽은 것이 있으면 바로, 없거나 한도에 걸렸으면 10분 뒤에 잇는다.
- **`collect.yml` — 막힌 소스 둘을 매 바퀴 33분 기다렸다.** 나스닥 25분(까닭은 `us.md` 끝) · 닛케이 8분(러너에선 늘 막혀 있는데 15+45+120+300초를
  다 채웠다 → `EARNINGS_BACKOFF: '0,15'`).
- **휴장일 표에 2027년을 넣었다**(미국·일본, 거래소 공식 표와 맞춤). 홍콩·한국은 1/1 만 — 나머지는 HKEX·KRX 표로 확인한 뒤 넣을 것.
- **`build.py` 가 두 배 빨라졌다.** 시간의 절반이 `drop_part_totals`(소계 찾기) 하나였다. 떨어질 게 정해진 조합을 일찍 버리게 했고 결과는 그대로다.
- **`segments.yml` — 공시 600건을 읽고도 하나도 못 남겼다.** 내려받다 끊긴 것(`http.client.IncompleteRead`)은 `OSError` 가 아니라 그대로 죽었고, `| tee` 가 실패를 가렸다. 지금은 `HTTPException` 도 잡고(수집기 열한 개),
  `scrape_seg_edgar.py` 는 18분(`SEG_EDGAR_SECS`)이 되면 읽은 만큼 저장하고 끝낸다. **오래 읽는 수집기는 시간을 재고 중간에 저장할 것.** 잘못 읽힌 공시 하나는 건너뛰고 다음에 다시 읽는다.
- **`caps.json` 환율 이름**: 야후가 `JPY=X` 를 `USDJPY=X` 로 돌려준 날 엔 환율이 빠져 일본 연간 표가 비었다. 두 이름을 다 받는다(`test_caps.py`).

