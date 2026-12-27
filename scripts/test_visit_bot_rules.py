"""Classification rules for visit stats. Run: python scripts/test_visit_bot_rules.py"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from visit_stats import classify_user_agent, classify_visit

IPHONE_13 = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 13_2_3 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/13.0.3 Mobile/15E148 Safari/604.1"
)
CHROME_NOW = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)
CHROME_OLD = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
MAC_OLD = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
MAC_NOW = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)


def check(name: str, got, expected) -> None:
    if got != expected:
        raise SystemExit(f"FAIL {name}: {got!r} != {expected!r}")
    print(f"OK  {name}")


def main() -> None:
    check("iphone 13 is bot", classify_user_agent(IPHONE_13)[0], "bot")
    check("chrome 131 is bot", classify_user_agent(CHROME_OLD)[0], "bot")
    check("chrome 159 is human", classify_user_agent(CHROME_NOW)[0], "human")
    check("mac old chrome is bot", classify_user_agent(MAC_OLD)[0], "bot")
    check("mac current chrome stays human", classify_user_agent(MAC_NOW)[0], "human")
    check("googlebot is bot", classify_user_agent("Mozilla/5.0 Googlebot/2.1")[0], "bot")
    check(
        "compatible crawler is bot",
        classify_user_agent("Mozilla/5.0 (compatible; research)")[0],
        "bot",
    )
    check(
        "logged in wins over stale ua",
        classify_visit(IPHONE_13, logged_in=True),
        ("human", "inloggad"),
    )
    print("all rules ok")


if __name__ == "__main__":
    main()
