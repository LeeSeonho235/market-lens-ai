"""임시 DB에서 네트워크를 차단한 채 실제 Streamlit 위젯과 시나리오를 검증한다."""

import shutil
import socket
import sys

import pytest
from streamlit.testing.v1 import AppTest

import config
from scripts.build_demo_cache import run_one, verified
from src import db, scenarios
from src.analysis import datastore
from src.briefing import storage


@pytest.fixture
def offline(tmp_path, monkeypatch):
    original_connect = socket.socket.connect

    def unexpected(sock, address):
        # Windows asyncio는 내부 깨우기용 socketpair를 루프백 TCP로 구현한다.
        # 표준 라이브러리의 해당 호출만 허용하고 앱의 직접 연결은 계속 차단한다.
        if (
            sys.platform == "win32"
            and isinstance(address, tuple)
            and address[0] in {"127.0.0.1", "::1"}
            and sys._getframe(1).f_code is socket._fallback_socketpair.__code__
        ):
            return original_connect(sock, address)
        pytest.fail("외부 연결 시도")

    monkeypatch.setattr(socket.socket, "connect", unexpected)
    monkeypatch.setattr(config, "LLM_PROVIDER", "mock")
    monkeypatch.setattr(config, "LLM_MODEL", "mock-v1")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "OFFLINE_DEMO", True)
    original = db.db_path()
    snapshot = config.ROOT / "data"
    monkeypatch.setattr(config, "IS_SYNTHETIC", False)
    monkeypatch.setattr(config, "DATA_MODE", "real")
    monkeypatch.setattr(config, "PRICES_CSV", snapshot / "processed" / "prices.csv")
    db.set_db_path(shutil.copy(snapshot / "market_lens.db", tmp_path / "demo.db"))
    datastore.reset_store()
    try:
        yield
    finally:
        db.set_db_path(original)
        datastore.reset_store()
        import streamlit as st

        st.cache_resource.clear()


def test_six_offline(offline):
    examples = scenarios.load()
    assert len(examples) == 6
    for example in examples:
        assert verified(run_one(example, "live"))
    for example in examples:
        result = run_one(example, "demo")
        assert verified(result)
        assert all(row.get("llm", {}).get("cached", True) for row in result["trace"])
        if example.get("inject_error"):
            critique = next(row for row in result["trace"] if row["node"] == "critic_agent")
            assert {"C1", "C3"} <= set(critique["badges"])
            assert len(result["forecast_history"]) == 2


def test_profile_buttons_and_market_button(offline):
    run_one(scenarios.by_id("nvda_remote_access"), "live")
    app = AppTest.from_file(str(config.ROOT / "app.py"), default_timeout=20).run()
    assert not app.exception
    assert "테크·시장 브리핑" in [tab.label for tab in app.tabs]

    def button(label):
        return next(b for b in app.button if b.label == label)

    next(field for field in app.text_input if field.label.startswith("추가 관심 기업명")).input("Tesla")
    button("프로필 저장").click().run()
    assert storage.load_profile().companies == ["Tesla"]
    button("읽음").click().run()
    assert "read" in storage.feedback().values()
    button("시장 분석 실행").click().run()
    assert not app.exception
    result = app.session_state["result"]
    assert verified(result)
    assert result["query_event"]["ticker"] == "NVDA"
    assert result["query_event"]["event_type"] == "export_control"


def test_ui_timeout_does_not_expose_detail(offline, monkeypatch):
    from src.llm import client

    monkeypatch.setattr("src.briefing.feeds.sources", lambda: {})
    monkeypatch.setattr(config, "OFFLINE_DEMO", False)
    monkeypatch.setattr(config, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(config, "LLM_MODEL", "timeout-model")

    def timeout(*args, **kwargs):
        raise TimeoutError("private-body")

    monkeypatch.setattr(client, "_call_gemini", timeout)
    app = AppTest.from_file(str(config.ROOT / "app.py"), default_timeout=20).run()
    next(r for r in app.radio if r.label == "실행 모드").set_value("라이브(LLM 호출)").run()
    next(b for b in app.button if b.label == "분석 실행").click().run()
    assert not app.exception
    assert any("응답 시간 초과" in item.value for item in app.error)
    assert "private-body" not in str(app.session_state["result"])
    assert not app.session_state["result"].get("report")
