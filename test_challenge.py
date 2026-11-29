#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
端到端测试：打开账房 -> 检查是否还在冷却 -> 点领取 -> 识别题型 -> 解题 -> 验证结果。

先查冷却，避免在锁定期白白消耗试炼次数。

    python test_challenge.py
"""

import os
import sys

try:
    from patchright.sync_api import sync_playwright
except ImportError:
    sys.exit("先装: pip install patchright")

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import challenge_solver as C  # noqa: E402

PROFILE = os.path.join(HERE, ".browser")
COOKIE_FILE = os.path.join(HERE, "cookie.txt")
BASE = "https://casino.soliumbra.com"
LOCK_WORDS = ("失手次数", "稍歇", "冷却中", "试炼失手")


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


def wallet(page):
    try:
        r = page.request.get(BASE + "/api/wallet", timeout=15000)
        return (r.json() or {}).get("wallet") or {}
    except Exception:
        return {}


def main():
    check_only = "--check-only" in sys.argv
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(PROFILE, channel="chrome",
                                                   headless=False, no_viewport=True)
        ctx.add_cookies(load_cookies())
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(BASE + "/wallet", wait_until="domcontentloaded", timeout=60000)
        try:
            page.wait_for_selector("text=供品与兑换", timeout=30000)
        except Exception:
            page.wait_for_timeout(8000)
        page.wait_for_timeout(1200)

        before = wallet(page)
        print("赠金: %s  hourly 可领: %s" % (before.get("bonusBalance"), before.get("hourlyAvailable")))
        if not before.get("hourlyAvailable", True):
            print("hourly 不可领，退出")
            ctx.close()
            return 0

        # 先看有没有冷却提示
        body = ""
        try:
            body = page.locator("body").inner_text(timeout=5000)
        except Exception:
            pass
        hit = [w for w in LOCK_WORDS if w in body]
        if hit:
            print("!! 仍在冷却，提示包含: %s" % hit)
            ctx.close()
            return 3
        if check_only:
            print("冷却已解除")
            ctx.close()
            return 0

        btn = page.locator('button[aria-label*="整点补给"]').filter(has_text="领取")
        if btn.count() == 0:
            btn = page.locator('button:has-text("领取")')
        if btn.count() == 0:
            print("没有领取按钮")
            ctx.close()
            return 1

        print("点击领取…")
        btn.first.click(timeout=15000)
        page.wait_for_timeout(3200)

        handled, kind = C.solve_challenge(page, verbose=True)
        print("解题结果: handled=%s kind=%s" % (handled, kind))

        page.wait_for_timeout(1500)
        page.screenshot(path=os.path.join(HERE, "after_solve.png"))
        after = wallet(page)
        print("赠金: %s -> %s  hourly 可领: %s"
              % (before.get("bonusBalance"), after.get("bonusBalance"),
                 after.get("hourlyAvailable")))
        gained = (after.get("bonusBalance") or 0) - (before.get("bonusBalance") or 0)
        print("净增: %s" % gained)

        ctx.close()
        return 0 if gained > 0 else 2


if __name__ == "__main__":
    sys.exit(main())
