"""Playwright 선택 검사. 개인 설정을 변경하지 않는 로컬 데모 전용."""

import argparse
import os
import shutil
from pathlib import Path

from playwright.sync_api import sync_playwright


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--port", type=int, default=8501)
    cli.add_argument("--screens", type=Path)
    cli.add_argument("--start", choices=["home","stories","analysis","demos","mobile"], default="home")
    options = cli.parse_args()
    if options.screens:
        options.screens.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as engine:
        browser = engine.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or shutil.which("chromium"))
        page = browser.new_page(viewport={"width": 1440, "height": 900}, locale="ko-KR")
        page.set_default_timeout(32000)
        failures = []
        page.on("pageerror", lambda err: failures.append(type(err).__name__))
        page.goto(f"http://127.0.0.1:{options.port}")

        def wait():
            page.wait_for_timeout(500)
            page.wait_for_function(
                """()=>!document.querySelector('[data-test-script-state="running"]')"""
            )
            page.wait_for_timeout(280)
            assert not page.locator('[data-testid="stException"]:visible').count()

        def check(text):
            page.get_by_text(text, exact=False).filter(visible=True).first.wait_for()
            wait()

        def click(text, role="button"):
            page.get_by_role(role, name=text, exact=True).first.click()
            wait()

        def tab(text):
            if (
                text in ("시연실", "설정", "에이전트 모니터", "백테스트")
                and page.get_by_role("tab", name="더보기").get_attribute("aria-selected")
                != "true"
            ):
                click("더보기", "tab")
            click(text, "tab")
            assert (
                page.get_by_role("tab", name=text, exact=True).get_attribute(
                    "aria-selected"
                )
                == "true"
            )

        def shot(label):
            page.locator('[data-testid="stMain"]').evaluate("e=>e.scrollTo(0,0)")
            page.wait_for_timeout(300)
            sizes = page.evaluate(
                """()=>[document.documentElement,document.querySelector('.stMain'),document.querySelector('.stMainBlockContainer')].map(e=>[e.scrollWidth,e.clientWidth])"""
            )
            assert all(sw <= cw + 1 for sw, cw in sizes), (label, sizes)
            clipped = page.locator(
                ".lens .step:visible, .lens .lead:visible, .lens .measure:visible, .lens .board:visible"
            ).evaluate_all(
                "arr=>arr.filter(e=>e.scrollWidth>e.clientWidth+2 || e.scrollHeight>e.clientHeight+2).map(e=>[e.className,e.scrollWidth,e.clientWidth,e.scrollHeight,e.clientHeight])"
            )
            assert not clipped, (label, clipped)
            if options.screens:
                page.screenshot(path=options.screens / (label + ".png"))
            print("OK", label, sizes, flush=True)

        check("오늘의 브리핑")
        check("AI 응답 예시")
        assert page.locator('[role="tablist"]:visible').first.get_by_role("tab").count() == 5
        steps = ["home", "stories", "analysis", "demos", "mobile"]
        if steps.index(options.start) <= 0:
            dictionary = page.get_by_text("용어 사전", exact=True)
            dictionary.click()
            check("종목 수익률에서 SPY 수익률을 매일 빼고")
            shot("glossary")
            dictionary.click()
            assert page.locator(".lens img.area").evaluate(
                "e=>e.complete && e.naturalWidth>0"
            )
            assert (
                page.locator(".stApp").evaluate("e=>getComputedStyle(e).backgroundColor")
                == "rgb(11, 14, 18)"
            )
            for w, h in [(1920, 1080), (1440, 900), (1366, 768), (390, 844)]:
                page.set_viewport_size({"width": w, "height": h})
                shot(f"overview-{w}")
            page.set_viewport_size({"width": 1440, "height": 900})
        if steps.index(options.start) <= 1:
            for w, h in [(1440, 940), (390, 844)]:
                page.set_viewport_size({"width": w, "height": h})
                tab("경제 캘린더")
                day = page.locator(".mlc button.day:visible").first
                day.click()
                assert day.get_attribute("aria-pressed") == "true"
                shot(f"calendar-{w}")
                page.locator(".mlc button.reset:visible").click()
                assert day.get_attribute("aria-pressed") == "false"
                tab("홈")
                page.locator(".st-key-trend_frame button:visible").first.click()
                check("최근 사건")
                check("기사 근거와 영향 가정")
                shot(f"trend-{w}")
                click("필터 해제")
                check("기사 필터")
                sector = page.locator('[data-testid="stSelectbox"]:visible').filter(has_text="섹터 선택")
                sector.get_by_role('button',name='Open').click()
                page.get_by_role("option", name="헬스케어").click()
                check("이 조건에 맞는 기사가 없습니다")
                shot(f"empty-{w}")
                click("필터 해제")
                check("기사 필터")
                page.get_by_text("발행일 · KST", exact=True).first.wait_for()
                tab("홈")
                click("영향과 과거 반응 보기")
                check("과거 반응 비교 종목")
                compare = page.get_by_role("combobox", name="과거 반응 비교 종목")
                compare.scroll_into_view_if_needed()
                compare.click()
                compare.press("ArrowDown")
                page.get_by_role("option", name="TSLA", exact=True).wait_for()
                page.get_by_role("option", name="TSLA", exact=True).click()
                wait()
                if options.screens:
                    page.screenshot(path=options.screens / f"article-{w}.png")
                assert compare.input_value() == "TSLA", compare.input_value()
                check("5일 상승 3/7건")
                check("-3.54%")
                title = page.get_by_text("동일 조건의 과거 주가 반응").filter(visible=True).first
                title.evaluate("e=>e.scrollIntoView({block:'start'})")
                page.wait_for_timeout(550)
                if options.screens:
                    page.screenshot(path=options.screens / f"reactions-{w}.png")
                chart = page.locator('[data-testid="stPlotlyChart"]:visible').first
                chart.evaluate("e=>e.scrollIntoView({block:'start'})")
                page.wait_for_timeout(400)
                if options.screens:
                    page.screenshot(path=options.screens / f"history-chart-{w}.png")
                table = page.locator('[data-testid="stDataFrame"]:visible').first
                table.evaluate("e=>e.scrollIntoView({block:'center'})")
                assert table.bounding_box()["width"] <= w
                page.wait_for_timeout(300)
                if options.screens:
                    page.screenshot(path=options.screens / f"table-{w}.png")
                click("필터 해제")
                tab("홈")
            page.set_viewport_size({"width":1440,"height":900})
        if steps.index(options.start) <= 2:
            click("금융 뉴스 보기")
            check("시장 분석 실행")
            shot("briefing")
            click("시장 분석 실행")
            check("HTML 보고서 다운로드")
            shot("market")
            page.locator("a.chip.f:visible").first.click()
            page.wait_for_function("()=>document.querySelector('details.fact-list[open] tr:target')")
            page.locator("details.fact-list summary:visible").first.click()
            click("에이전트 기록 보기")
            check("실행 타임라인")
            click("금융 결과 보기")
            check("HTML 보고서 다운로드")
            for w, h in [(1366, 768), (390, 844)]:
                page.set_viewport_size({"width": w, "height": h})
                page.wait_for_timeout(550)
                target = page.locator('[data-testid="stPlotlyChart"]:visible').first
                target.evaluate("e=>e.scrollIntoView({block:'start'})")
                page.wait_for_timeout(420)
                assert (
                    target.bounding_box()["width"] <= w
                    and target.bounding_box()["height"] >= 260
                )
                if options.screens:
                    page.screenshot(path=options.screens / f"charts-{w}.png")
            page.set_viewport_size({"width": 1440, "height": 900})
            with page.expect_download() as info:
                click("HTML 보고서 다운로드")
            doc = info.value.path().read_text(encoding="utf-8")
            assert "반대 근거" in doc and "NVDA" in doc and "CAR5" in doc
            if options.screens:
                info.value.save_as(options.screens / "market.html")
            print("OK report", len(doc), flush=True)
        if steps.index(options.start) <= 3:
            tab("시연실")
            check("산업 경로부터 과거 반응까지")
            shot("profiles")
            click("NVDA 분석으로 연결")
            check("같은 사건의 세션 결과 재사용" if options.start != "demos" else "HTML 보고서 다운로드")
            tab("시연실")
            click("오류 주입 후 실행")
            check("실행 타임라인")
            check("노드 처리 합계")
            check("전망 재작성")
            check("C1(")
            check("C3(")
            shot("monitor")
            tab("시연실")
            tab("백테스트")
            check("54.9%")
            shot("backtest")
        if steps.index(options.start) <= 4:
            page.set_viewport_size({"width": 390, "height": 844})
            for title, label in [
                ("AI 종목 분석", "market"),
                ("경제 캘린더", "calendar"),
                ("테크·시장 브리핑", "briefing"),
                ("에이전트 모니터", "monitor"),
                ("백테스트", "backtest"),
            ]:
                tab(title)
                shot(label + "-390" if label != "calendar" else "calendar-overview-390")
            tab("설정")
            page.get_by_text("텔레그램 뉴스 알림 · 24시간 모니터링", exact=True).first.click()
            check("읽기 전용 안내")
            for width, height in [(390, 844), (1440, 900)]:
                page.set_viewport_size({"width": width, "height": height})
                page.wait_for_timeout(450)
                menus = page.locator('[role="tablist"]:visible')
                assert menus.count() == 2
                assert [m.get_by_role("tab").all_inner_texts() for m in menus.all()] == [
                    ["홈", "테크·시장 브리핑", "AI 종목 분석", "경제 캘린더", "더보기"],
                    ["에이전트 모니터", "백테스트", "시연실", "설정"],
                ]
                check("하루 최대 10건")
                assert page.get_by_role("link", name="최근 수집 및 전송 결과").get_attribute("href").endswith("/actions/workflows/news-alerts.yml")
                shot(f"alerts-{width}")
        assert not failures, failures
        browser.close()


if __name__ == "__main__":
    main()
