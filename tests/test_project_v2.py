import io
from zipfile import BadZipFile, ZipFile

import pytest

from src.briefing import impact, project
from src.briefing.storage import Profile, SAMPLE
from src.data import news


def bundle(files):
    buf = io.BytesIO()
    with ZipFile(buf, "w") as z:
        for path, src in files.items():
            z.writestr(path, src)
    return buf.getvalue()


def inventory(
    source="import pandas as pd\npd.read_csv('private-argument')", version="3.1.2"
):
    return project.scan(
        bundle(
            {
                "requirements.txt": f"pandas=={version}\nlanggraph==1.0",
                "src/read.py": source,
            }
        )
    )


def test_empty_profile_and_evidence_levels():
    item = {"title": "Pandas <4.0 read_csv 지원 종료"}
    inv = inventory()
    (card,) = impact.rank([item], Profile(), inventory=inv)
    assert card["priority"] == "P0" and not card["tools"]
    assert card["evidence"]["snippets"] == ["src/read.py:2   pd.read_csv(…)"]
    assert "private-argument" not in str(inv)
    for src, ver, level in [("", "3", "P1"), ("import pandas", "4.0", "P2")]:
        (card,) = impact.rank([item], Profile(), inventory=inventory(src, ver))
        assert card["priority"] == level and not card["evidence"]["calls"]


@pytest.mark.parametrize(
    "expr,expected",
    [
        ("<1.0", False),
        (">=1.0, <2.0", True),
        ("versions before 1.0", False),
        ("versions earlier than 1.0", False),
        ("versions prior to 1.0", False),
        ("version 1.0 and below", True),
        ("1.0 미만", False),
        ("1.0 이하", True),
        ("1.0 이상", True),
        ("1.0 초과", False),
        ("1.0 이전 버전", False),
        ("1.1 released", None),
        ("fixed in 2.0", None),
        (">=1.0, <bad", None),
        ("1.0 이상에서 수정", None),
        ("<1.1 or >=2.0", None),
    ],
)
def test_version_boundaries(expr, expected):
    assert inventory().match({"title": "LangGraph " + expr})["affected"] is expected


def test_versions_and_api_stay_with_owner():
    inv = inventory("import pandas as p, langgraph as g\np.read_csv()\ng.read_csv()")
    res = inv.match_all(
        {
            "title": "LangGraph versions before 1.0, pandas <4.0 read_csv 지원 종료. Fixed in pandas 4.1"
        }
    )
    p, g = res
    assert (
        p["package"] == "pandas"
        and p["affected"]
        and not g["calls"]
        and g["affected"] is False
    )
    assert not inv.match({"title": "pandas 3.2 release, NumPy <2.0"})["spec"]
    assert inv.match({"title": "Fixed in pandas >=3.0"})["affected"] is None


def test_scopes_and_aliases():
    source = """import pandas as pd
from pandas import read_csv as load
pd.read_csv()
def f(pd):
    pd.read_csv()
def g():
    pd.read_csv()
    pd = object()
    pd.read_csv()
def h():
    from another import read_csv as load
    load()
class C:
    pd = None
    pd.read_csv()
    def method(self):
        pd.read_csv()
    def nested(self, load):
        def inner():
            load()
[load() for load in []]
alias = pd.read_csv
alias()
wrap = lambda pd: pd.read_csv()
# pd.read_csv()
s = "load()"
load()
pd = None
pd.read_csv()
"""
    inv = inventory(source)
    assert inv.packages["pandas"].calls == {
        "read_csv": ["src/read.py:3", "src/read.py:17", "src/read.py:27"]
    }
    assert inv.packages["another"].calls == {"read_csv": ["src/read.py:12"]}


def test_no_class_leak_or_indirect_inference():
    inv = inventory("""class C:
    import pandas as x
    def read(self):
        x.read_csv()
def f():
    import pandas as y
    def wrap():
        y.read_csv()
    wrap()
y.read_csv()
""")
    assert inv.packages["pandas"].calls == {"read_csv": ["src/read.py:8"]}


def test_archive_rejected_without_execution():
    with pytest.raises(BadZipFile):
        project.scan(b"not zip")
    with pytest.raises(ValueError):
        project.scan(bundle({"main.py": "x" * 300001}))
    inv = project.scan(
        bundle(
            {"src/bad.py": "if:", "../out.py": "import pandas", ".env": "KEY=private"}
        )
    )
    assert inv.files == inv.skipped == 1 and not inv.packages


def test_dedup_preserves_distinct_conditions_dates_and_sources():
    row = {
        "title": "Pandas <4.0 read_csv 지원 종료",
        "published_at_utc": "2026-11-01",
        "source": "A",
    }
    rows = news.dedup(
        [
            row,
            dict(row, source="B"),
            dict(row, title=row["title"].replace("<", ">")),
            dict(row, published_at_utc="2026-11-02"),
        ]
    )
    assert len(rows) == 3 and rows[0]["coverage"][0]["source"] == "B"
    assert len({news.identity(i) for i in rows}) == 3


def test_profile_order_and_unconfirmed_news():
    batch = impact.samples()
    assert (
        impact.rank(batch, SAMPLE)[0]["title"]
        != impact.rank(batch, Profile(tickers=["AAPL"]))[0]["title"]
    )
    for headline in [
        "Rumor: NVIDIA reports earnings",
        "US denies it announced AI chip export controls",
        "Federal Reserve might cut rates",
    ]:
        card = impact.assess({"title": headline}, SAMPLE)
        assert card["hold"] and not card["targets"]


def test_untracked_package_cannot_donate_call_or_version():
    ev = inventory().match({"title": "pandas <4.0, Polars >=1.0 read_csv 지원 종료"})
    assert ev["affected"] and not ev["calls"]


def test_archive_does_not_keep_readme_body_or_private_dependency_url():
    inv = project.scan(
        bundle(
            {
                "README.md": "private-note pandas",
                "requirements.txt": "pandas @ https://example.invalid/private-url.whl",
            }
        )
    )
    assert inv.match({"title": "pandas release"})["readme"]
    assert "private" not in str(inv)


def test_conflicting_pins_remain_unknown():
    inv = project.scan(bundle({"requirements.txt": "pandas==2.0\npandas==3.0"}))
    assert inv.match({"title": "pandas <3"})["affected"] is None
