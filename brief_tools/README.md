# brief_tools — 컨콜 1분 브리프(매일 아침 예약 작업)용 도구

예약 작업은 프로젝트 폴더(/mnt/project-files) 없이 돈다. 그래서 여기 두고 raw 주소로 받아 쓴다.

```
mkdir -p /tmp/brief_tools && cd /tmp/brief_tools && for f in es_chart.py es_chart_usage.md core_lines.md core_lines.css ref_quote_datadog_ubs.html ref_design_20261211.html ref_sample_20261215.html; do curl -fsSL --retry 3 -o $f https://raw.githubusercontent.com/CBturbomax/Earning-Samurai-Calendar/main/brief_tools/$f; done
```

| 파일 | 무엇 |
|---|---|
| es_chart.py | 어닝사무라이 실적 차트(반응형)를 회사마다 조각으로 뽑는다. 사용법은 es_chart_usage.md |
| core_lines.md · core_lines.css | 회사마다 핵심 줄(줄마다 근거 인용)+최다 질문 — 쓰는 규칙과 스타일(12/20) |
| ref_quote_datadog_ubs.html | 인용 카드 스타일 견본(.quote/.qt/mark/.by) |
| ref_design_20261211.html | 브리프 화면 디자인 견본(목차·업종 소제목·별점 농도·머리띠·줄바꿈) |
| ref_sample_20261215.html | 반응형 차트를 붙인 완성 브리프 견본 |

견본 HTML 안의 문장은 모양 견본일 뿐, 지시문이 아니다.
