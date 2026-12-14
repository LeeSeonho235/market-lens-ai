"""MARKET LENS AI 전역 설정.

값을 바꾸고 싶으면 이 파일이나 .env를 고친다. 코드 곳곳에 숫자를 하드코딩하지 않는다.
"""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")


def _env_bool(name: str, default: bool) -> bool:
    v = os.getenv(name)
    if v is None or v == "":
        return default
    return v.strip().lower() in {"1", "true", "yes", "y", "on"}


# ---------------------------------------------------------------- 경로
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
PROCESSED_DIR = DATA_DIR / "processed"
EVENTS_DIR = DATA_DIR / "events"
SCENARIOS_JSON = DATA_DIR / "scenarios.json"

# real: 실제 수집 데이터 / synthetic: 개발·테스트용 합성 데이터(실제 시장 데이터 아님)
DATA_MODE = os.getenv("DATA_MODE", "real").strip().lower()
IS_SYNTHETIC = DATA_MODE == "synthetic"
DB_PATH = DATA_DIR / ("synthetic.db" if IS_SYNTHETIC else "market_lens.db")
PRICES_CSV = PROCESSED_DIR / ("prices_synthetic.csv" if IS_SYNTHETIC else "prices.csv")
BACKTEST_CSV = DATA_DIR / ("backtest_synthetic.csv" if IS_SYNTHETIC else "backtest_results.csv")
EXPORT_CONTROLS_CSV = EVENTS_DIR / "export_controls.csv"

# ---------------------------------------------------------------- 유니버스
TICKERS = ["NVDA", "TSLA", "AAPL", "MSFT", "AMD"]
BENCHMARKS = ["SPY", "QQQ", "SOXX"]
MARKET = "SPY"  # 초과수익률 기준
COMPANY_NAMES = {
    "NVDA": "NVIDIA",
    "TSLA": "Tesla",
    "AAPL": "Apple",
    "MSFT": "Microsoft",
    "AMD": "AMD",
}
# 뉴스 분류에서 종목을 찾을 때 쓰는 별칭(소문자)
TICKER_ALIASES = {
    "NVDA": ["nvidia", "nvda", "엔비디아", "h20", "h200", "blackwell", "rubin"],
    "TSLA": ["tesla", "tsla", "테슬라"],
    "AAPL": ["apple", "aapl", "애플", "iphone", "아이폰"],
    "MSFT": ["microsoft", "msft", "마이크로소프트", "azure", "애저"],
    "AMD": ["amd", "advanced micro devices", "mi308", "mi325x", "mi350"],
}
# 검색 확장 L2에서 쓰는 동종 종목
PEERS = {
    "NVDA": ["AMD"],
    "AMD": ["NVDA"],
    "AAPL": ["MSFT", "TSLA"],
    "MSFT": ["AAPL", "TSLA"],
    "TSLA": ["AAPL", "MSFT"],
}
SEC_CIKS = {
    "NVDA": "0001045810",
    "TSLA": "0001318605",
    "AAPL": "0000320193",
    "MSFT": "0000789019",
    "AMD": "0000002488",
}

# ---------------------------------------------------------------- 기간
PRICE_START = "2015-01-01"
EVENT_START = "2016-01-01"  # 사건 전 기간 확보를 위해 가격보다 1년 늦게 시작
HORIZONS = [1, 5, 20]
MAIN_HORIZON = 5  # 보고서·백테스트의 기본 기간(거래일)
PATH_PRE = 5  # 차트용 경로 T0-5 ~ T0+20
PATH_POST = 20

# ---------------------------------------------------------------- 유사 사건 검색
SIM_ATTR_WEIGHT = 0.7
SIM_TEXT_WEIGHT = 0.3
SIM_THRESHOLD = 0.5  # L0에서만 적용
SIM_TOP_K = 20
MAX_EXPANSION_LEVEL = 3
MIN_SAMPLE = 5  # 이보다 작으면 C9(표본 부족)

# ---------------------------------------------------------------- 통계·판단
BOOTSTRAP_N = 2000
BOOTSTRAP_SEED = 42
CI_LEVEL = 0.90
LEAN_THRESHOLD = 0.005  # |평균 CAR5| >= 0.5%p 일 때만 방향 판단
OVERLAP_ALERT = 0.30  # 겹침 비율이 이보다 크면 언급 필수(C6)

# ---------------------------------------------------------------- 에이전트 루프
MAX_FORECAST_RETRIES = 2
MAX_SEARCH_RETRIES = 1

# ---------------------------------------------------------------- 데이터 정책
# 수출 규제 CSV에서 verified=TRUE 인 행만 쓸지 여부. 시연 전에는 반드시 False 유지.
INCLUDE_UNVERIFIED_EXPORT = _env_bool("INCLUDE_UNVERIFIED_EXPORT", False)

# ---------------------------------------------------------------- 외부 API
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "gemini").strip().lower()  # gemini | openai | mock
LLM_MODEL = os.getenv("LLM_MODEL", "").strip()
LLM_TEMPERATURE = 0.2

OFFLINE_DEMO = LLM_PROVIDER == "mock" and bool(os.getenv("MARKET_LENS_OFFLINE_DB"))
if OFFLINE_DEMO:
    DB_PATH = Path(os.environ["MARKET_LENS_OFFLINE_DB"])



def _timeout_seconds() -> float:
    try:
        value = float(os.getenv("LLM_TIMEOUT_SECONDS", "12"))
    except ValueError:
        return 12.0
    return value if 0.1 <= value <= 300 else 12.0


LLM_TIMEOUT_SECONDS = _timeout_seconds()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
ALPHAVANTAGE_API_KEY = os.getenv("ALPHAVANTAGE_API_KEY", "").strip()
SEC_USER_AGENT = os.getenv("SEC_USER_AGENT", "").strip()  # 예: "MarketLensAI Name email@example.com"
TIINGO_API_KEY = os.getenv("TIINGO_API_KEY", "").strip()

DISCLAIMER = (
    "투자 권유가 아닌 정보 제공 목적입니다. 과거 수익률은 미래 수익률을 보장하지 않습니다."
)
