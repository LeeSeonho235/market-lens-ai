"""LLM 출력 스키마(pydantic). 모든 LLM 응답은 여기 정의된 모양으로 검증한다."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


# ------------------------------------------------------------------ news_agent
class NewsAttrs(BaseModel):
    # export_control
    direction: Literal["tighten", "ease", "unknown"] = "unknown"
    scope: Literal["chips", "equipment", "entity", "remote_access", "unknown"] = "unknown"
    # fomc
    action: Literal["hike", "cut", "hold", "unknown"] = "unknown"
    # earnings
    surprise_class: Literal["beat", "miss", "inline", "unknown"] = "unknown"


class NewsAnalysis(BaseModel):
    event_type: Literal["earnings", "fomc", "export_control", "out_of_scope"]
    tickers: list[str] = Field(default_factory=list, description="NVDA,TSLA,AAPL,MSFT,AMD 중에서만")
    attrs: NewsAttrs = Field(default_factory=NewsAttrs)
    summary_ko: str = Field(description="한국어 3~5문장 요약. 기사에 있는 사실만.")
    key_points: list[str] = Field(default_factory=list, description="핵심 포인트 2~4개, 한국어")
    source_ids: list[str] = Field(default_factory=list, description="근거가 된 출처 ID(S1, S2...)")
    classification_confidence: Literal["low", "medium", "high"] = "medium"


# ------------------------------------------------------------------ forecast_agent
class RefItem(BaseModel):
    text: str
    refs: list[str] = Field(default_factory=list, description="[F#]/[S#] ID 목록")


class Scenario(BaseModel):
    condition: str
    tendency: str
    horizon: Literal[1, 5, 20] = 5
    refs: list[str] = Field(default_factory=list)


class Forecast(BaseModel):
    base_rate_text: str
    bull_factors: list[RefItem] = Field(default_factory=list)
    bear_factors: list[RefItem] = Field(default_factory=list)
    scenarios: list[Scenario] = Field(default_factory=list)
    lean: Literal["상승", "하락", "중립"]
    lean_reason: RefItem
    horizon_days: Literal[5] = 5
    confidence: Literal["참고용(표본 부족)", "낮음", "보통"]
    counterexamples_mentioned: list[str] = Field(default_factory=list, description="언급한 반례 event_id")


# ------------------------------------------------------------------ critic_agent (LLM 부분)
class CounterCase(BaseModel):
    arguments: list[RefItem] = Field(default_factory=list, description="반대 방향의 가장 강한 논거 3개")
    regime_differences: list[RefItem] = Field(default_factory=list, description="과거와 지금의 환경 차이")
    material: bool = Field(description="전망을 다시 써야 할 만큼 중대한 문제가 있으면 true")
    material_reason: str = ""


# ------------------------------------------------------------------ report_agent
class ReportSummary(BaseModel):
    headline: str = Field(description="한 문장 요약. 숫자는 [F#]로만.")
    summary: str = Field(description="2~3문장 요약. 숫자는 [F#]로만.")
