"""저장소 루트에서 워크플로의 최소 환경으로 실행. 읽기 전용이며 네트워크를 호출하지 않는다."""
from pathlib import Path
from datetime import UTC, datetime
from unittest.mock import Mock, patch
import os
import sys

sys.path.insert(0, str(Path.cwd()))
os.environ["DATA_MODE"] = "real"
from src.alerts import __main__, monitor, ranking, telegram, sources
from src.alerts.settings import Settings, KST
from src.analysis.reactions import reaction_for, reaction_text, coverage

assert not any(m in sys.modules for m in ("streamlit", "langchain", "langgraph", "openai"))
print(sys.version.split()[0], coverage())
case = dict(title="연준 기준금리 25bp 인하 결정", published_at_utc="2026-12-15T16:00:00Z")
report = reaction_for(case, "TSLA", as_of=datetime(2026,12,15,17,tzinfo=UTC))
print(reaction_text(report))
period = report["horizons"][5]
assert (period["n"], period["up"], round(period["median"], 2)) == (7,3,-3.54)
for r in report["rows"][-3:]:
    print(*(r[k] for k in ("announced_date","base_date","end5","base_price","close5","raw5","reason5")))
settings = Settings(tickers=("TSLA",), holdings=(), minimum=80, morning=True)
ts = datetime(2025,10,29,18,tzinfo=UTC)
url = "https://www.federalreserve.gov/newsevents/pressreleases/monetary20251029a.htm"
item = sources._row("fed", "Federal Reserve issues FOMC statement", url, ts.isoformat(),
                    "the Committee decided to lower the target range for the federal funds rate by 1/4 percentage point")
start = int(ts.timestamp()) - 3600
history = monitor.History(started=start, checked=start)
fake = Mock(return_value=True)
with patch.object(telegram, "send", side_effect=AssertionError("no network")):
    for hour in (3,8):
        now = datetime(2025,10,30,hour,5,tzinfo=KST)
        result = monitor.process([item],settings,history,now,fake)
        assert result.sent == 1 if hour == 3 else result.digest_sent
        payload = fake.call_args.args[0]
        assert "5일 -1.67%(6건)" in payload["text"]
        print("mock", hour, len(payload["text"]), "characters")
assert fake.call_count == 2
print("PASS")
