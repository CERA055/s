#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
只负责打开浏览器并停在那里，把操作交给人工/CUA。
进程常驻，直到被 kill。

    python open_browser.py
"""

import os
import time

try:
    from patchright.sync_api import sync_playwright
except ImportError:
    import sys
    sys.exit("先装: pip install patchright")

HERE = os.path.dirname(os.path.abspath(__file__))
PROFILE = os.path.join(HERE, ".browser")
COOKIE_FILE = os.path.join(HERE, "cookie.txt")
BASE = "https://casino.soliumbra.com"


def load_cookies():
    raw = os.environ.get("S_COOKIE", "").strip()
    if not raw:
        raw = open(COOKIE_FILE, encoding="utf-8-sig").read().strip()
    raw = raw.lstrip("\ufeff")
    if raw.lower().startswith("cookie:"):
        raw = raw[7:]
    out = []
    for part in raw.replace("\n", ";").split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            out.append({"name": k.strip(), "value": v.strip(),
                        "domain": "casino.soliumbra.com", "path": "/"})
    return out


def main():
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            PROFILE, channel="chrome", headless=False, no_viewport=True,
            # 去掉两个最显眼的自动化指纹：
            #   --no-sandbox                          无沙箱，bot 检测的经典特征
            #   --disable-blink-features=AutomationControlled  Chrome 会直接弹"不受支持的标记"横幅
            ignore_default_args=["--no-sandbox",
                                 "--disable-blink-features=AutomationControlled"],
        )
        ctx.add_cookies(load_cookies())
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(BASE + "/wallet", wait_until="domcontentloaded", timeout=60000)
        try:
            page.wait_for_selector("text=供品与兑换", timeout=30000)
        except Exception:
            pass
        print("READY pid=%s" % os.getpid(), flush=True)
        # 常驻，别关窗口
        while True:
            time.sleep(30)


if __name__ == "__main__":
    main()
