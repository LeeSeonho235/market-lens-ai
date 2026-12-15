"""Playwright 선택 검사. 개인 설정을 변경하지 않는 로컬 데모 전용."""

import argparse
import io
import os
import re
import shutil
from pathlib import Path
from zipfile import ZipFile

from playwright.sync_api import sync_playwright


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--port", type=int, default=8501)
    cli.add_argument("--screens", type=Path)
    options = cli.parse_args()
    if options.screens:
        options.screens.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as engine:
        browser = engine.chromium.launch(executable_path=os.environ.get("CHROMIUM_PATH") or shutil.which("chromium"))
        page = browser.new_page(viewport={"width": 1440, "height": 900}, locale="ko-KR")
        page.set_default_timeout(13000)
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
        assert page.locator('[role="tablist"]:visible').first.get_by_role("tab").count() == 6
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
        click("프로젝트 근거 보기")
        check("코드 근거 펼치기")
        shot("project")
        buf = io.BytesIO()
        with ZipFile(buf, "w") as z:
            z.writestr("requirements.txt", "pandas==3.1.2")
            z.writestr(
                "src/probe.py", "import pandas as pd\npd.read_csv('redacted-argument')"
            )
        page.get_by_text("다른 프로젝트 확인하기 · ZIP 업로드", exact=True).first.click()
        field = page.locator("input[type=file]").first

        def upload(data):
            field.set_input_files(
                {"name": "demo.zip", "mimeType": "application/zip", "buffer": data}
            )
            wait()

        upload(buf.getvalue())
        check("probe.py:2")
        assert "redacted-argument" not in page.locator("body").inner_text()
        tab("개요")
        tab("프로젝트 영향")
        check("세션 분석 캐시")
        upload(b"invalid")
        check("일반 ZIP")
        page.reload()
        check("오늘의 브리핑")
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
        tab("시연실")
        check("모바일 기기")
        shot("profiles")

        def demo(i, expected):
            page.get_by_text(re.compile("^" + str(i) + r"\s+")).filter(
                visible=True
            ).first.click()
            check(expected)

        demo(2, "코드 근거 펼치기")
        demo(3, "긴급 알림 제외")
        demo(4, "NVDA 분석으로 연결")
        click("NVDA 분석으로 연결")
        check("같은 사건의 세션 결과 재사용")
        tab("시연실")
        demo(5, "오류 주입 후 실행")
        click("오류 주입 후 실행")
        check("실행 타임라인")
        check("노드 처리 합계")
        check("전망 재작성")
        check("C1(")
        check("C3(")
        shot("monitor")
        tab("시연실")
        demo(6, "금융 분석 보류")
        tab("백테스트")
        check("54.9%")
        shot("backtest")
        page.set_viewport_size({"width": 390, "height": 844})
        for title, label in [
            ("프로젝트 영향", "project"),
            ("금융 분석", "market"),
            ("캘린더", "calendar"),
            ("테크 브리핑", "briefing"),
            ("에이전트 모니터", "monitor"),
            ("백테스트", "backtest"),
        ]:
            tab(title)
            shot(label + "-390")
        tab("설정")
        page.get_by_text("텔레그램 뉴스 알림 · 24시간 모니터링", exact=True).first.click()
        check("읽기 전용 안내")
        for width, height in [(390, 844), (1440, 900)]:
            page.set_viewport_size({"width": width, "height": height})
            page.wait_for_timeout(450)
            menus = page.locator('[role="tablist"]:visible')
            assert menus.count() == 2
            assert [m.get_by_role("tab").all_inner_texts() for m in menus.all()] == [
                ["개요", "테크 브리핑", "프로젝트 영향", "금융 분석", "캘린더", "더보기"],
                ["에이전트 모니터", "백테스트", "시연실", "설정"],
            ]
            check("하루 최대 10건")
            assert page.get_by_role("link", name="최근 수집 및 전송 결과").get_attribute("href").endswith("/actions/workflows/news-alerts.yml")
            shot(f"alerts-{width}")
        assert not failures, failures
        browser.close()


if __name__ == "__main__":
    main()
