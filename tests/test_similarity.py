import numpy as np

from src.analysis.similarity import Query, candidates, mask_unknown_at_query, search_with_expansion


def q_for(store, event_id, ticker):
    e = store.event(event_id)
    return Query(e["event_type"], ticker, e["attrs"], e["t0"], e["description"], e["event_id"])


def test_tighten_query_never_mixes_ease_before_l3(synthetic_store):
    s = synthetic_store
    q = q_for(s, "XC-2026-11-16", "NVDA")
    for level in (0, 1, 2):
        df = candidates(s, q, level)
        dirs = {a["direction"] for a in df["attrs"]}
        assert dirs <= {"tighten"}, (level, dirs)
    df3 = candidates(s, q, 3)
    assert "ease" in {a["direction"] for a in df3["attrs"]}


def test_no_future_events(synthetic_store):
    s = synthetic_store
    q = q_for(s, "XC-2025-04-15", "NVDA")
    for level in range(4):
        df = candidates(s, q, level)
        assert (df["t0"] < q.t0).all()
        assert q.event_id not in set(df["event_id"])


def test_msft_expands_to_l2(synthetic_store):
    s = synthetic_store
    q = q_for(s, "XC-2026-11-16", "MSFT")
    df, level, log = search_with_expansion(s, q)
    assert log[0]["n"] == 0 and level == 2 and len(df) >= 5


def test_mask_returns_not_known_at_query_time(synthetic_store):
    s = synthetic_store
    q = q_for(s, "XC-2026-11-16", "NVDA")
    df = candidates(s, q, 0)
    # 질의 T0를 마지막 유사 사건 T0의 2거래일 뒤로 당기면 그 사건의 CAR5/CAR20은 아직 모르는 값
    last_t0 = df["t0"].max()
    pos = s.cal.position(last_t0)
    fake_q_t0 = s.cal.index[pos + 2].strftime("%Y-%m-%d")
    m = mask_unknown_at_query(s, df, fake_q_t0)
    row = m[m["t0"] == last_t0].iloc[0]
    assert not np.isnan(row["car1"]) and np.isnan(row["car5"]) and np.isnan(row["car20"])
