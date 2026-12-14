"""화면 스타일. 벤치마킹(Perplexity 다크 레이아웃, Yahoo 히트맵 표, Finviz 배지, TradingView 타임라인)을 반영."""
from __future__ import annotations

PALETTES = {
    # 미국식: 상승 초록 / 하락 빨강 (Finviz·Yahoo)
    "us": {"up": "16,185,129", "down": "239,68,68"},
    # 한국식: 상승 빨강 / 하락 파랑 (토스증권)
    "kr": {"up": "240,68,82", "down": "49,130,246"},
}


def css(palette: str = "us", light: bool = False) -> str:
    p = PALETTES[palette]
    bg, panel, panel2, text, muted, line = (
        ("#ffffff", "#f7f8fa", "#eef0f4", "#111827", "#6b7280", "#e5e7eb") if light else
        ("#0f1115", "#171a21", "#1e222b", "#e6e8ec", "#9aa3b2", "#2a2f3a"))
    return f"""
<style>
:root {{ --positive: {"#ff838e" if palette == "kr" else "#52dfae"}; --negative: {"#78adff" if palette == "kr" else "#ff8792"}; --up: rgb({p['up']}); --down: rgb({p['down']}); --upbg: rgba({p['up']},.16); --downbg: rgba({p['down']},.16);
  --bg:{bg}; --panel:{panel}; --panel2:{panel2}; --text:{text}; --muted:{muted}; --line:{line}; --accent:#2dd4bf; --warn:#f59e0b; }}
.ml-card {{ background:var(--panel); border:1px solid var(--line); border-radius:12px; padding:14px 16px; margin-bottom:12px; }}
.ml-h {{ font-size:13px; color:var(--muted); letter-spacing:.02em; margin:0 0 8px 0; font-weight:600; text-transform:none; }}
.ml-title {{ font-size:26px; font-weight:700; margin:0; color:var(--text); }}
.ml-sub {{ color:var(--muted); font-size:13px; }}
.ml-up {{ color:var(--up); }} .ml-down {{ color:var(--down); }}
/* 상단 3칸 카드 (Investing Actual/Forecast/Previous 스타일) */
.ml-kpis {{ display:grid; grid-template-columns:repeat(3,1fr); gap:0; background:var(--panel); border:1px solid var(--line); border-radius:12px; margin-bottom:12px; }}
.ml-kpi {{ padding:14px 18px; border-right:1px solid var(--line); }}
.ml-kpi:last-child {{ border-right:none; }}
.ml-kpi .k {{ color:var(--muted); font-size:12px; }}
.ml-kpi .v {{ font-size:24px; font-weight:700; margin-top:4px; color:var(--text); }}
.ml-kpi .s {{ color:var(--muted); font-size:12px; margin-top:2px; }}
/* 표 */
table.ml-t {{ width:100%; border-collapse:collapse; font-size:13px; color:var(--text); }}
table.ml-t th {{ white-space:nowrap; text-align:right; color:var(--muted); font-weight:600; padding:7px 8px; border-bottom:1px solid var(--line); background:var(--panel2); }}
table.ml-t th:first-child, table.ml-t td:first-child {{ text-align:left; }}
table.ml-t td {{ white-space:nowrap; text-align:right; padding:7px 8px; border-bottom:1px solid var(--line); font-variant-numeric:tabular-nums; }}
table.ml-t td.l {{ text-align:left; }}
table.ml-t td.w {{ white-space:normal; min-width:260px; }}
table.ml-t tr.main td, table.ml-t th.main {{ font-weight:700; }}
table.ml-t a {{ color:var(--text); text-decoration:none; border-bottom:1px dotted var(--muted); }}
/* 배지 (Finviz Upgrade/Downgrade 스타일) */
.b {{ display:inline-block; white-space:nowrap; padding:2px 7px; border-radius:5px; font-size:11px; font-weight:700; line-height:1.4; }}
.b-tighten, .b-miss, .b-hike {{ background:var(--downbg); color:var(--down); }}
.b-ease, .b-beat, .b-cut {{ background:var(--upbg); color:var(--up); }}
.b-inline, .b-unknown, .b-hold {{ background:var(--panel2); color:var(--muted); }}
.b-warn {{ background:rgba(245,158,11,.15); color:var(--warn); }}
.b-gray {{ background:var(--panel2); color:var(--muted); }}
.b-acc {{ background:rgba(45,212,191,.14); color:var(--accent); }}
/* Fact/출처 칩 (Perplexity·TradingView 인라인 출처) */
.fv {{ font-weight:700; }}
a.chip, span.chip {{ display:inline-block; font-size:10px; font-weight:700; padding:0 5px; margin-left:3px; border-radius:4px;
  background:var(--panel2); color:var(--muted); text-decoration:none; vertical-align:1px; border:1px solid var(--line); }}
a.chip.s {{ color:var(--accent); }}
span.chip.bad {{ color:var(--down); }}
/* 타임라인 (TradingView Key facts 스타일) */
.tl {{ position:relative; padding-left:18px; }}
.tl:before {{ content:""; position:absolute; left:5px; top:4px; bottom:4px; width:2px; background:var(--line); }}
.tl-i {{ position:relative; margin-bottom:12px; }}
.tl-i:before {{ content:""; position:absolute; left:-17px; top:4px; width:10px; height:10px; border-radius:50%; background:var(--accent); }}
.tl-i.retry:before {{ background:var(--warn); }} .tl-i.error:before {{ background:var(--down); }} .tl-i.stop:before {{ background:var(--muted); }}
.tl-i.run:before {{ background:transparent; border:2px solid var(--accent); }}
.tl-n {{ font-weight:700; font-size:13px; color:var(--text); }}
.tl-m {{ color:var(--muted); font-size:12px; margin-top:2px; line-height:1.45; }}
/* 출처 패널 (Perplexity 출처) */
.src {{ padding:8px 0; border-bottom:1px solid var(--line); }}
.src:last-child {{ border-bottom:none; }}
.src .d {{ color:var(--muted); font-size:11px; }}
.src a {{ color:var(--text); font-weight:600; font-size:13px; text-decoration:none; }}
.src .x {{ color:var(--muted); font-size:12px; display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden; }}
/* 시나리오 카드 (Perplexity 예측 카드) */
.sc-grid {{ display:grid; grid-template-columns:repeat(auto-fill,minmax(240px,1fr)); gap:10px; }}
.sc {{ background:var(--panel2); border:1px solid var(--line); border-radius:10px; padding:12px; }}
.sc .c {{ font-weight:700; font-size:13px; margin-bottom:6px; }}
.sc .t {{ font-size:13px; color:var(--text); }}
.sc .f {{ color:var(--muted); font-size:11px; margin-top:8px; }}
/* 목차 내비 (토스증권 좌측 서브메뉴) */
.nav a {{ display:inline-block; margin:0 6px 6px 0; padding:4px 10px; border-radius:999px; background:var(--panel2); color:var(--muted);
  font-size:12px; text-decoration:none; border:1px solid var(--line); }}
.banner {{ padding:10px 14px; border-radius:10px; margin-bottom:10px; font-size:13px; font-weight:600; }}
.banner.red {{ background:rgba(239,68,68,.12); color:#f87171; border:1px solid rgba(239,68,68,.35); }}
.banner.amber {{ background:rgba(245,158,11,.12); color:#fbbf24; border:1px solid rgba(245,158,11,.35); }}
.ml-li {{ margin:4px 0 8px 0; font-size:14px; line-height:1.6; color:var(--text); }}
.ml-disc {{ color:var(--muted); font-size:12px; margin-top:16px; border-top:1px solid var(--line); padding-top:10px; }}
.news-g {{ color:var(--muted); font-size:11px; font-weight:700; margin:10px 0 4px 0; }}
.news-i {{ font-size:13px; padding:3px 0; color:var(--text); }}
.news-i .tm {{ color:var(--muted); font-variant-numeric:tabular-nums; margin-right:6px; }}
.news-i .so {{ color:var(--muted); font-size:11px; }}
</style>
"""
