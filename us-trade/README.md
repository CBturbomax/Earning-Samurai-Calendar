# US exports / imports

Census **seasonally adjusted**, nominal USD, goods, End-use classification. World totals only. This is deliberately not presented as HS, NSA, country-specific, quantity, or company trade data.

Source: https://www.census.gov/foreign-trade/statistics/historical/seas.html
Public exports_enduse.xlsx and imports_enduse.xlsx supply monthly DATE/ENDUSE/DESCRIPTION/VALUE rows. Values are USD (not USD millions). 72 months retained; 60 displayed with preceding-year comparison. Codes are flow-specific, not interchangeable HS codes. Categories are individually displayed, no aggregate total inferred.

`python us-trade/scripts/collect.py` refreshes both flows atomically after validation. `--source-dir DIR` reads downloaded official workbooks for reproducible offline ingestion. Failures keep trade.json and set status.json. Daily Actions at 01:47 UTC.

`python -m unittest discover -s us-trade/tests -v`
`node us-trade/tests/metrics.mjs`

Company sources are linked per catalog entry; impact notes are conditional analysis, not established statistical correlation or recommendations. Company trade shares are null until the numerator, denominator, scope and period can be supported. Headquarters location does not establish manufacturing origin.

Current limitations: no partner-country breakdown; LNG-only, AI-server-only, transformer-only, semiconductor-equipment-only and Korea-cosmetics-only values cannot be isolated in these public End-use files. Detailed HS expansion requires Census API access. Do not substitute broad categories under narrow labels.

## 화면
일본 수출과 같은 틀(`../trade-shared/`)을 쓴다. 파일별 하는 일과 꼬리표(`?v=`) 규칙은 `../japan-exports/README.md` 의 「화면」을 본다.
이 페이지만의 것: 방향은 주소(`#export` · `#import`)로 고른다, 세계 전체 금액만 있어 나라·수량·단가 단추가 없다, 단위는 mil USD.
같은 코드라도 수출과 수입은 다른 품목이라 언제나 방향과 코드를 같이 본다.

한글 품목 이름은 `enduse-ko.json`(영문 원이름 → 한글)이고, 수집(`scripts/discover.py`)이 이름을 붙인다. 코드로 붙이지 않는다 — 수출과 수입이 같은 번호를 다른 뜻으로 쓴다.

`node us-trade/tests/japan-layout.mjs` 는 두 페이지의 뼈대·그림·표를, `node us-trade/tests/app.mjs` 는 두 페이지를 실제로 돌려 본다.
