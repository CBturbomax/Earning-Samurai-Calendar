# 실시간 서버(Railway)·텔레그램 — 지연 원인·제외 규칙·가이던스

> `CLAUDE.md` 에서 옮겨 온 기록이다(2026-11-24, 문장은 그대로). 이 주제의 코드를 건드리기 전에 읽는다.

**「77분 늦게 잡음」의 진짜 원인은 8-K 첨부 목록(index.json)이 안 온 것이다(11/24).** 실시간 서버는 CENT 8-K 를 1분 만에 봤지만
보도자료를 못 받아 「원문 0」→「숫자 대기」로 보류했고, Zacks 확인 기사가 뜬 87분 뒤에야 보냈다. 11/23 장 마감 뒤 8-K 가 **전부** 그랬고
(서버 13건 원문 0 · 3분 루프도 17건 숫자 없음), 다섯 시간 지난 공시도 여전히 못 받았다 — '접수 직후라 아직 없다'가 아니었다(다시 받기만
넣었을 때 11건 전부 「끝내 못 받음」). 11/20 까지는 같은 코드로 1분 안에 읽었다. 지금 `scrape_live_us.ex99_html` 은 목록이 비거나 막히면
**통짜 제출 파일**(`<접수번호 대시>.txt`, 요청 한 번)에서 EX-99 를 꺼낸다(`ex99_from_txt` — CENT 실제 공시로 매출 537,466천 달러 확인).
서버 `us_process` 는 그래도 없으면 10·15·20·30·45초 뒤 다시 받는다(`EX99_WAITS`, 타이머 · 429 면 중단 · 보도자료로 먼저 나가면 접음).
위 푸시 거절은 따로 있던 문제이고 이 지연의 원인은 아니었다 — 늦게 잡혔으면 서버 `/api/log` 의 「원문 0」·「숫자 대기」부터 본다.

**홍콩 알림이 몇 시간씩 늦던 까닭 — AI 가 읽은 숫자를 '3개월 값'만 받았다(11/24).** 홍콩은 PDF 라 이번 기간 숫자를 AI 판독(`_point_from_ai`,
전년 같은 기간이 이력과 2% 안일 때만)에 기대는데, 반기 회사의 중간결산(6개월)을 '3개월이 아니다'라고 버려 사이트 이력에 그 반기가
생길 때까지 보류했다(11월 홍콩 발송 38건: 감지는 1분, 발송 중앙값 175분 — 왕왕·네임슨·비타소이). 지금은 숫자가 이력 몇 칸치인지 보고
(`_ai_span`: 분기 회사 3개월 1·반기 2·9개월 3·연간 4 / 반기 회사 반기 1·연간 2) 누계·연간이면 앞 칸을 빼 이번 칸을 만든다 — 전년 같은
칸 수의 합이 2% 안일 때만. 못 쓰면 로그에 「AI 숫자 못 씀 … 까닭」을 적는다(전에는 조용히 보류해 까닭을 알 수 없었다).
**남은 것**: 반기 이력 회사가 분기만 따로 내는 공시(립모터 3분기 — 이력이 반기라 얹을 칸이 없어 영영 보류), 분기 회사인데도 늦은 것
(텐센트·알리바바 40~110분 — 까닭 미확인, 위 로그로 볼 것). **일본은 15:30 에 수백 건이 한꺼번에 떠 8줄(POOL)에 밀린다**(11/13 15:30
발송 131건 중앙값 13분 · 일본 전체 중앙값은 2.7분). `jp_watch` 가 한 묶음을 시총 큰 순으로 줄 세운다 — 차례만 바꿨고 줄 수는 그대로다
(사건마다 크로미움 그림·AI 를 기다려서 줄을 늘리면 메모리·한도가 먼저 닿는다).

**코인 관련 회사는 텔레그램으로 안 보낸다 — 세 시장 공통(회원님 11/24: "비트코인이나 코인 관련 회사들도 다 빼버려").** 채굴·거래소·코인을
사 모으는 회사·스테이블코인·웹3. `realtime/app.py` 의 `CRYPTO`(이름 + 사업 설명) — 가이던스를 올려도 안 보낸다. 업종 칸으로는 못 가른다
(스트래티지는 소프트웨어, 메타플래닛은 업종 없음). 전 종목에 돌려 72곳이 걸렸고 47곳은 이미 금융 업종으로 빠지던 회사, 새로 빠지는 것이 25곳
(MSTR·SBET·NAKA·메타플래닛 3350 …). 'digital asset' 만으로는 안 건다(그레이 미디어·아레나그룹이 제 매체를 그렇게 부른다) · 'BTC' 도 안 건다
(리버티 라틴아메리카의 통신 브랜드). 어플라이드디지털(APLD)은 desc.json 에 남의 설명이 붙어 있어 `CRYPTO_KEEP` 으로 살렸다. 사이트에는 그대로 뜬다.

**실시간 서버(Railway) — `realtime/`.** 회원님: "실적 뜨자마자 텔레로, 사이트도 바로."
GitHub Actions 는 예약이 밀리고 사이트를 다시 만들어 배포해야 해서 늦다. `realtime/app.py` 가 24시간 돌며
SEC 최신 공시 피드(8-K Item 2.02, 2초)·TDnet 오늘 목록(3초)·HKEXnews(10초)를 보고, 새 실적이면 **기존
수집기 함수**(pr_table · scrape_fin_jp.read_summary/quarter_from · scrape_live_us.sec_prior)로 숫자를 뽑아
`realtime/charts.py` 로 차트(매출·성장률 / 영업이익률 / 사업부별)를 그린다. 텔레그램 앨범(`/start` 한 대화방이
구독자)과 사이트(`/stream` SSE, 처음 열 때 `/api/live`)에 같이 보낸다. 이력은 사이트 payload·data/*.json 을
20분마다 다시 받는다. 텔레그램은 **거른다**(사이트는 전부) — 은행·증권·보험·화학·철강·리츠 제외, 시총 1조 원
이상 무조건, 그 밑은 매출 +15%↑·영업이익 +15%↑/흑자 전환·분기 매출 최고일 때만(`tg_pick`). 시각 넷
(공개·감지·텔레그램·사이트)을 남기고 `/api/stats` 가 지연을 보여준다. 배포는 루트 `railway.json`
(Dockerfile = realtime/Dockerfile, `watchPatterns` 로 수집 봇의 잦은 커밋에는 재배포 안 함). 서버 주소는
`realtime/URL` 한 줄 — 있으면 build.py 가 `D.rt` 로 싣고 화면이 붙는다(`rtApply`/`rtRepaint`).
**Railway 는 `railway` 가지를 본다 — main 이 아니다.** 수집 봇이 main 에 3~5분마다 커밋하는데, Railway 는
빌드 중에 새 커밋이 오면 빌드를 버리고 다시 시작한다. 크로미움이 든 이미지는 10분 넘게 걸려 **영영 BUILDING**
이었다(10/29). 서버 코드를 고치면 main 에 올린 뒤 `git push origin origin/main:railway` 로 그 가지도 밀어 준다.
데이터(raw main)·`replay.txt`(main)는 그대로 main 에서 읽는다. 진단은 `/api/log`(최근 로그)·`/health`(볼륨·LLM 시험).
**그림은 사이트 화면 그대로 찍는다** — `realtime/shot.py` 가 사이트 index.html 을 헤드리스 크로미움에 띄워
fcstTable·finChart·segChart 를 불러 찍는다(가이던스 변천만 같은 class 로 새로). 실패하면 matplotlib(charts.py).
**텔레그램 모양(회원님 10/29): 숫자는 차트, 글은 '왜'만.** 앨범 차례는 ① 연간 표(억 원 환산·PER/PBR/PSR —
`charts.ann_cols` 가 사이트 `fcstTable` 과 같은 셈) ② 분기 매출 막대+영업이익률 선 / 매출 YoY ③ 가이던스 변천
(일본 — 옛 이력은 `data/guidance_hist_jp.json` 스냅샷, 그 뒤는 서버가 결산단신마다 `/data/guide_jp.json` 에
쌓는다, 단계는 결산기 끝까지 남은 달 수로 가른다 `stage_of`) ④ 매출 breakdown(부문마다 선) ⑤ 수주(자료 생기면).
글은 `realtime/brief.py` — 회사 설명 원문(미국 EX-99 · 일본 経営成績に関する説明 · 홍콩 PDF)을 LLM 이 쉬운
한국어 '왜' 3줄 + 주의 2줄로. 키는 Railway 변수 `OPENROUTER_API_KEY`(기존 봇 것) 또는 `ANTHROPIC_API_KEY`,
없거나 실패하면 설명 없이 그대로 보낸다(늦추지 않는다). 기존 텔레봇(@EarningSamuraibot, 회원님 PC 의
`earning-samurai/src/bot.js`)과 같은 토큰을 쓴다 — 그쪽은 보내기만 해서 getUpdates 가 안 부딪힌다.

**결산단신 XBRL 의 빈 사실은 스스로 닫힌다 — 먼저 지우고 읽는다(10/31).** 증감률 「－」 칸이
`<ix:nonFraction … xsi:nil="true"/>` 로 오는데, `<ix:nonFraction…>(.*?)</ix:nonFraction>` 정규식이 그것을
연 태그로 보고 **다음 진짜 숫자(연간·누계 예상 매출)까지 삼켰다.** 최근 45일 일본 발표 1,137곳 중 342곳(30%)의
가이던스가 그래서 비었고(키옥시아·디스코·미쓰비시전기…), 회원님이 짚고서야 알았다. `IX_EMPTY` 로 지운 뒤 읽는다.
**가이던스는 모양이 넷이다** — 연간 / 반기 누계 / 다음 분기 누계(키옥시아·디스코: 연간을 안 낸다) / 범위(Upper·Lower).
`forecasts_from` 이 전부 담고, 연간은 `GD`, 나머지는 `GQ`(누계 − 같은 공시의 실적 누계 = 다음 분기 단독 예상)에
적는다. 결산단신에 아예 없고 설명자료에만 있는 회사(르네사스)는 `brief.next_q_from_text` 가 IR 덱을 읽는다.
정말 없는 회사(키엔스)는 `NOG` 에 적어 「연간 실적 전망을 내지 않는 회사」라고 보여준다. **빠졌는지는 숫자로 센다** —
`guide_audit` 가 매일 최근 45일 발표를 전수 점검해 메우고 `/api/audit`·텔레그램으로 보고한다(`/api/sent?day=` 는
그날 알림 발송 기록). 원문을 못 읽겠으면 **먼저 우리 정규식을 의심할 것** — 소스에는 숫자가 있었다.

**결산단신 사이의 업적예상 수정도 쌓는다(11/01).** 「業績予想の修正」 XBRL 은 새 값이 `…_CurrentMember_ForecastMember`,
옛 값이 `…_PreviousMember_ForecastMember` 다 — `forecasts_from` 은 Previous 를 버린다. 서버 `GD.add_rev` 가
`/data/guide_rev_jp.json` 에 {결산기: [[공시일, 값]]} 로 쌓고(2017년치부터 `jphist(only_rev=True)`, 재배포 뒤 `want_rev` 로 이어감),
사이트는 `guide_site.json` 의 `_r`·`/api/co` 의 `gr` 로 받아 가이던스 변천에 주황 「수정」 막대를 **낸 날짜 차례대로** 끼운다
(결산단신은 결산기 끝 10·7·4·1달 전에 나온다). 설명자료에만 다음 분기 전망을 싣는 회사(르네사스)는 `irhist` 가 옛 덱과
「業績予想に関するお知らせ」를 읽어 `GQ`(src ir)에 쌓는다 — 대상은 NOG 중 시총 1조 원 이상, 본 덱은 `JH["done_ir"]`.

**서버를 바꿔 올려도 알림·수집이 끊기지 않게 한다(회원님 10/30: "교란 없게").** 끄라는 신호(SIGTERM)를 받으면
처리 중인 알림을 다 보내고 끈다(`on_term`, railway.json `drainingSeconds` 45). 새 서버는 지난 20분 공시를 다시 보고,
'봤지만 보낼지 정하기 전에 끊긴' 공시는 다시 보낸다(`finish` 의 `S.get`). 몇 시간짜리 일(옛 결산단신 `jphist`)과
이번 분기 부문 메우기는 `fill_loop` 가 켜질 때·두 시간마다 저절로 잇는다. 고친 것은 **모아서 한 번에** 올린다.

**홍콩 PDF 는 목록에 뜬 직후 한동안 404 다 — 다시 받는다(11/24 저녁).** 반기 수정 뒤 첫 실전(홍콩 13건): 보낼 8건 중 넷은 1~2분에
나갔고(샤오미 0.9분 · 로터스 호라이즌 반기 2.1분), 넷(저우다푸·즈후·빌리빌리·바오쭌)은 「홍콩 PDF 실패 404」 → 「AI 답 없음」 →
숫자 대기로 40~47분 걸렸다. **같은 주소가 두 시간 뒤에는 200** 이었다(이 세션에서 직접 받음) — 주소 형식 문제가 아니라 때 이른 요청이다.
`hk_process` 가 15·30·45·60·90·120초 뒤 다시 받는다(`HK_PDF_WAITS`, 타이머). 로그에 「다시 받기 N번」이 찍힌다.
미국 장전 실전(11/24 20:30~22:30 KST): 8-K 로 잡힌 달러트리·벌링턴·베스트바이·콜스·JM스머커·아베크롬비가 1.3~2.4분에 나갔고
「원문 0」·「끝내 못 받음」 0건. 남은 것: 뉴스와이어 글에서 AI 가 답을 못 낸 엠벡타(43분) · 전년 분기가 이력에 없는 새 상장사(미니메드 — 영영 보류).

**신약 바이오만 뺀다 — 의료기기·진단·분석장비·대형 제약은 보낸다(회원님 11/24 밤: "의료기기나 대형제약은 그래도 봐야지").** 업종에
'biotechnology' 가 들면 통째로 빼던 것(`TG_OUT_IND`)이 메드트로닉을 「업종 제외」로 막았다 — 나스닥은 의료기기(Electromedical Apparatus)·
분석장비(Laboratory Analytical Instruments)·진단·CRO 까지 'Biotechnology: …' 로 묶는다(미국 800곳). 지금은 `TG_BIO_IND`(제약 · 바이오의약품 ·
홍콩 야후의 'Biotechnology')와 사업 설명이 신약 개발(`BIO_DESC`)인 회사만, **시총 10조 원(`BIG_BIO_KRW`) 밑일 때만** 뺀다.
전 종목 대조(미국 'Biotechnology' 800곳): 새로 보내는 것 — 의료기기·진단·장비 62곳(MDT·IDXX·A·WAT·IQV·MTD…) · 대형 제약 66곳(LLY·JNJ·ABBV·
MRK·PFE…) · 홍콩 대형 6곳. 그대로 빼는 것 — 미국 413곳 · 홍콩 68곳. 새로 빠지게 된 회사는 없다(규칙을 좁히기만 했다).


**Railway 요금이 갑자기 늘던 것(11/27).** 사이트가 2~3분마다 다시 빌드되는데(index.html 36MB) 서버는 version.txt 가 바뀔 때마다
`H.refresh` — 36MB 받아 JSON 풀기 + data 파일 8개(~70MB) + 크로미움이 그 페이지를 새로 띄움(`shot.reload`)을 한 시간에 20번 넘게 했다.
지금은 바뀌어도 최소 `HIST_GAP`(기본 600초) 쉰다(늦어도 20분). 더 줄이려면 Railway 변수 `HIST_GAP` 를 늘린다.
더 줄인 것(11/28): ① **그림은 그 회사만 담은 작은 페이지(약 560KB)를 알림마다 띄워 찍고 닫는다**(`shot.slim` — 회사별 묶음은
그 회사 칸만, rows 도 그 회사 줄만). 사이트 전체 탭은 메모리 750MB · 띄우기 8초였고 작은 페이지는 1초, 7종목×3종 그림 HTML 이
전체 페이지와 똑같았다(PNG 는 같은 페이지를 두 번 찍어도 나는 미세한 차이뿐). 서버는 화면 틀(약 400KB)만 들고 36MB 통째는 안 든다.
② data 파일 8개는 ETag 로 물어 안 바뀌었으면(304) 받지도 풀지도 않는다. ③ 헛도는 일: 부문 이름 번역이 AI 답에 JSON 이
둘이면 통째로 실패해 10분마다 AI 를 다시 불렀다(`brief._objs` 로 다 읽고, 세 번 못 옮긴 이름은 안 묻는다) · 가이던스 빈칸 점검이
같은 78곳을 2시간마다 다시 받아 0곳 메웠다(못 채운 곳은 20시간 쉼, 손으로 건 `guideaudit` 은 다 본다) · `segfill_jp` 빈 pts 에 죽던 것.
④ 부문 메우기(`segfill`·`segfill_jp`)는 빈 pts 에 바로 죽어 11/28 전엔 사실상 안 돌았다. 고치자 300곳을 AI 로 읽어 대부분 '누계라 못 씀' —
같은 문서라 다시 읽어도 같다. 한 번 본 (종목, 분기)는 사흘 쉰다(`/data/segfill_tried.json`, 손으로 건 segfill only= 는 상관없음).

**Railway 요금의 절반은 밖으로 나가는 양(Egress)이었다(11/28 Usage: 109달러 중 Egress 55 · RAM 37 · CPU 17, 1,096GB/월).**
빌드가 몇 분마다 `/api/jpfinraw`·`/api/guide`(각 10.6MB)·`segs`·`segko`를, fresh 루프의 scrape_fin_jp 가 `/api/jpsegraw`(11.8MB)를
**압축 없이** 받아 갔다. 지금 서버는 받는 쪽이 gzip 을 말하면 압축해 보낸다(같은 몸통은 압축본을 재사용, `gz_cached`).
받는 쪽은 `rtget.get_json`(빌드·scrape_fin_jp) · `curl --compressed`(fresh.yml). 실측 압축률 3~7배.
**서버에서 받아 가는 새 주소를 만들면 반드시 rtget 을 쓴다.** 크기는 rt_probe.yml 의 '응답 크기' 단계가 잰다.
더 줄인 것(11/28 저녁): ① 큰 옛 이력(`jpfinraw`·`guide`·`jpsegraw`)은 빌드 여덟 번에 한 번꼴로만 받는다(`rtget.due`, 나머지는 저장소의
지난 사본 · `RT_FULL=1` 이면 늘). ② 밤·주말(현지 평일 us 6–22 · jp 7–22 · hk 6–24시 밖)은 피드를 `OFF_EVERY`(30초)마다 본다(`pace`).
③ `/health` 의 `memMB` 가 프로세스 이름별 메모리를 보여 준다 — RAM 이 왜 평균 3.7GB 인지 여기서 본다.
④ 그림 브라우저는 알림 올 때만 띄우고 끈다(빈 크로미움도 늘 360MB · 띄워서 찍고 끄는 데 2.3초). 11/28 실측 memMB: python 850 · claude(AI) 613(일본 부문
메우기 300곳 한 번) · chrome 356. Railway 단가(그 달 Usage 로 역산): RAM 10달러/GB·월 · CPU 20달러/vCPU·월 · Egress 0.05달러/GB.
⑤ **사이트 payload 를 회사별 JSON 조각으로 든다(`realtime/pack.py` · `PACK_D`, 11/28).** 회사별 묶음(fin·seg·ann·geo… 14개)은 `Packed`
(읽기 전용, 꺼낼 때 그 회사만 푼다), 풀기는 자식 프로세스에서(파이썬이 잘게 푼 메모리를 OS 에 잘 안 돌려줘서). 시험: 값 전부·그림 페이지
글자까지 같음, 메모리 271→135MB. **되돌리기: Railway 변수 `PACK_D=0`**(코드 그대로 예전 방식). H.D 는 받을 때마다 통째로 바뀌고
고쳐지지 않는다 — 복사(dict(...)) 없이 읽기만 한다.
   옛 결산단신 누계(JH fin·seg, `/data/jphist.json`)도 같은 스위치로 조각(`pack.PackedRW`: 회사 하나씩 덧붙이기 `jh_merge`, 저장·`/api/jpfinraw`·`jpsegraw` 는
   풀지 않고 이어 붙이기 `pack.dump_json`). 시험: 읽기·API·덧붙이기·저장 모두 예전과 같음.
⑥ 가이던스 장부(`guide_jp`·`guide_us`·`guide_q`·`guide_rev_jp`)도 `PACK_D` 면 회사별 조각(`load_map`/`dump_map`, 꺼내 고쳐 다시 넣기).
   옛 스냅샷 `guidance_hist_jp.json`(1MB)은 `Guide.get` 이 부를 때마다 통째로 읽던 것을 한 번만. 예비 그림 `charts`(matplotlib 47MB)는 쓸 때만 import.
   Dockerfile `MALLOC_ARENA_MAX=2`(스레드 스무 개 넘게 — glibc 메모리 구역이 부풀지 않게). 시험: 장부 읽기·쓰기·API·파일이 예전과 같음.
⑦ **2시간마다 과거 메우기(`fill_loop`)는 기본 꺼짐**(회원님 11/28: 발표 때 업데이트만, 원하는 회사만 그때). 켜기 `FILL_LOOP=1`. 회사 지정 명령은 그대로.
⑧ 메모리가 하루 새 308→577MB(Railway 그래프 0.5→1GB)로 늘던 것(11/30): 진짜 새는 것은 아니다 — 10번 다시 받아도 살아 있는 python 객체는 65MB 그대로,
옛 payload 를 붙잡는 곳도 없음(gc.get_referrers 로 확인). 10분마다 수십 MB 를 풀고 버리는 사이 파이썬·glibc 가 빈자리를 OS 에 안 돌려준 것.
받을 때마다 `gc.collect()` + `malloc_trim(0)`. `/health` memMB 에 cgroup `cg_anon`(프로그램)·`cg_file`(파일 캐시)를 같이 싣는다 — 그래프와 python 의 차이를 본다.
⑨ /api/memx 로 본 정체(11/30): 살아 있는 객체 1등이 `scrape_live_us._FIN`(financials.json 을 푼 것) 75MB — 10분마다 비워 알림 때마다 다시 풀었다.
   PACK_D 면 종목별 조각(`pack.py stocks`, 16MB)으로, financials.json 이 실제로 바뀌었을 때만 다시 만든다(sec_prior 답 같음 확인).
   파일 캐시(cgroup file 157~260MB)는 10분마다 데이터 폴더 파일에 `posix_fadvise(DONTNEED)`(`drop_file_cache`).
   다른 큰 것: H 65 · S(알림 기록 5천 건) 24 · JH 22 · GD 13MB. 켤 때 지난 공시 다시 훑기로 잠깐 anon 1.2GB 까지 튄다.
   (같은 날 이어서) file 240MB 중 203MB 는 데이터 폴더가 아니라 크로미움·AI 요약(node) 프로그램 파일 캐시로 보여 `drop_file_cache` 에 ~/.cache/ms-playwright ·
   /usr/local/lib/node_modules · /usr/lib/node_modules 의 1MB 넘는 파일도 넣었다. 다시 잰 값: python 392→343MB, _FIN 75→16MB.
⑩ 파일 캐시의 정체(11/30 /api/memx cachedMB): **Claude Code 실행 파일 280MB**(단일 실행 파일) — AI 요약 때마다 통째로 페이지 캐시에 올라갔다.
   이제 AI(claude·codex)가 끝날 때마다, 그림 크로미움이 끝날 때마다 그 폴더의 큰 파일을 `posix_fadvise(DONTNEED)`(`brief.drop_bin_cache`). 다음 호출은 디스크에서 다시 읽는다.
   알림 기록(events.json, 5천 건·약 10MB)은 한 건마다 통째로 다시 쓰던 것을 20초 묶음으로(`Store.flush`, 꺼질 때 on_term 이 바로 쓴다).
⑪ (12/02) Railway 메모리 = cgroup anon + file + slab(같은 시각 539+146+52=737MB ↔ Railway 0.733GB). python 이 하루 반 새 314→482MB 로
   다시 불었다 — 10분마다 payload 를 통째로 새로 풀어 빈자리가 쌓인 것. 이제 `pack.py diff`: 부모가 종목별 지문(md5 8바이트)을 넘기면
   자식은 **바뀐 종목만** 돌려주고(`pack_diff`), 부모는 안 바뀐 조각·열쇠·묶음을 예전 객체 그대로 쓴다(`apply_diff`). 지문은 self.D 와 같이 바꾼다.
   시험: 바뀜·빠짐·새로·차례 바뀜·rows 바뀜 5단계가 처음부터 푼 것과 같음, 보내는 조각 61,551→21, 8번 받아도 RSS 117MB 그대로.
   그림 조종 프로그램(site-packages/playwright/driver, node 63MB)도 그림 뒤 캐시에서 내린다. `/api/memx` 의 `netMBperDay`·`reqPerDay` 가
   호스트별 요청·받은 양·내보낸 양(텔레그램 업로드 포함)과 주소별 응답 양을 하루치로 환산해 보여 준다.
⑫ (12/02) **트래픽 세기가 자기를 불렀다** — `_urlopen0` 이름을 아래 SEC 조절이 다시 써서 `_urlopen_counted` 가 자기 자신을 불렀고,
   13:17~15:21 UTC 바깥 요청(텔레그램·SEC·…)이 전부 RecursionError. 원본은 `_urlopen_raw` 로 따로 쥔다. **urlopen 을 감쌀 땐 이름을 겹치지 말 것.**
   같은 날 **볼륨(5GB)이 알림 그림(charts/*.png 4.5GB)으로 가득 차** 12/01 11:06 부터 finish 가 그림 저장에서 죽었다(알림 40건 안 감, 재배포 뒤 늦게 나감).
   이제 `disk_loop` 가 6시간마다 10일 넘은 그림·남은 .tmp 를 지우고 「디스크」 줄(남은 양·큰 파일)을 남긴다. 그림 저장이 실패해도 알림은 간다.
   전송량: 빌드가 몇 분마다 받던 /api/segko·segs(하루 630MB)는 ETag — 저장소 사본(data/seg_ko_extra.json·segments_ai.json, 서버 바이트 그대로)
   의 md5 를 If-None-Match 로 보내 같으면 304(`rtget.get_json(have=)`, fresh.yml curl 도). 텔레그램 사진은 첫 방에만 올리고 다음 방은 file_id.

**영원히 빼는 회사 — `markets.BLOCKED`(12/3).** 회원님: "알람이든 어닝사무라이에서든 영원히 없앨 회사도 좀 하자 — 얘네 다 없애 버려."
랜즈엔드 LE · 제네스코 GCO · DSC 홀딩스 DSC · 캘러리스 CAL, 같은 날 둘째 묶음 10곳(C3 AI·틸리스·빈패스트·크래커배럴·홍콩 교육주 등 — 목록은 markets.py). 한 목록이 세 곳을 막는다: 빌드(`drop_banks_reits` — 캘린더·검색·상세창) ·
화면의 실시간 줄(`D.out` → `OUTSET`) · 서버(`H.skip` 과 `tg_pick` 첫머리 — 가이던스 급상향이어도 안 보낸다). 더할 때는 `'시장:코드'` 를
넣고 main 에 올린 뒤 `railway` 가지에도 민다(서버가 markets.py 를 읽는다).
