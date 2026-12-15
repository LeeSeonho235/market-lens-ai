"""공식 뉴스룸의 제목·링크·발행 시각만 수집한다. 출처별 범위는 docs/FEEDS.md 참고."""

RSS = {
    "efsa": "https://www.efsa.europa.eu/en/press/rss",
    "nist": "https://www.nist.gov/news-events/news/rss.xml",
    "nass": "https://www.nass.usda.gov/rss/news.xml",
    "cisa": "https://www.cisa.gov/cybersecurity-advisories/all.xml",
}
ORIGINS = {
    "efsa": ("EFSA", "efsa.europa.eu", ("www.efsa.europa.eu/en/news/", "www.efsa.europa.eu/en/press/news/")),
    "nist": ("NIST", "nist.gov", "www.nist.gov/news-events/news/"),
    "nass": ("USDA NASS", "nass.usda.gov", (
        "www-origin.nass.usda.gov/newsroom/", "www.nass.usda.gov/newsroom/",
        "www.nass.usda.gov/Newsroom/",
    )),
    "cisa": ("CISA", "cisa.gov", (
        "www.cisa.gov/news-events/", "www.cisa.gov/resources-tools/resources/",
    )),
}
