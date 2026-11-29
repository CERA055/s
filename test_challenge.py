#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
端到端测试：查冷却 -> 点领取 -> 识别题型 -> 解题 -> 验证净增。

    python test_challenge.py                # 正式测试
    python test_challenge.py --check-only   # 只查冷却
"""

import os
import sys

try:
    from patchright.sync_api import sync_playwright
except ImportError:
    sys.exit("先装: pip install patchright")

HERE = os.path.dirname(os.path.abspath(__file__))
PROFILE = os.path.join(HERE, ".browser")
COOKIE_FILE = os.path.join(HERE, "cookie.txt")
BASE = "https://casino.soliumbra.com"

sys.path.insert(0, HERE)
import challenge_solver as C  # noqa: E402


def _hourly_locked(text):
    """在「整点补给」到「救济金」之间的片段里找失败提示。

    用 textContent 而不是 inner_text —— 实测 inner_text() 会漏掉
    「没领到：试炼失手次数过多」这行（它在伪元素/特殊布局里）。
    """
    if not text:
        return False
    i = text.find("整点补给")
    if i < 0:
        return False
    j = text.find("救济金", i)
    seg = text[i:j if j > i else i + 400]
    return ("失手" in seg) or ("没领到" in seg)



def load_cookies():
    raw = open(COOKIE_FILE, encoding="utf-8-sig").read().strip().lstrip("\ufeff")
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
        ctx = p.chromium.launch_persistent_context(
            PROFILE, channel="chrome", headless=False, no_viewport=True,
            ignore_default_args=["--no-sandbox",
                                 "--disable-blink-features=AutomationControlled"])
        ctx.add_cookies(load_cookies())
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(BASE + "/wallet", wait_until="domcontentloaded", timeout=60000)
        try:
            page.wait_for_selector("text=供品与兑换", timeout=30000)
        except Exception:
            page.wait_for_timeout(8000)
        page.wait_for_timeout(1200)

        before = wallet(page)
        print("赠金: %s  hourly 可领: %s"
              % (before.get("bonusBalance"), before.get("hourlyAvailable")))

        try:
            body = page.evaluate("() => document.body.textContent || ''")
        except Exception:
            body = ""

        if _hourly_locked(body):
            print("!! 整点补给仍锁定（失手过多）")
            ctx.close()
            return 3
        if check_only:
            print("冷却已解除")
            ctx.close()
            return 0
        if not before.get("hourlyAvailable", True):
            print("hourly 不可领，退出")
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
        page.screenshot(path=os.path.join(HERE, "after_click.png"))

        # 硬信号：点完没有挑战弹窗 = 服务端拒绝了（失手过多）
        _st = C.grab(page)
        if not _st.get("ok"):
            print("!! 点击后没有挑战弹窗 → 判定为失手过多/锁定，停手")
            ctx.close()
            return 3

        handled, kind = C.solve_challenge(page, verbose=True)
        print("解题: handled=%s kind=%s" % (handled, kind))

        # 解不了就换一题，最多换 3 次
        if not handled:
            for attempt in range(20):
                acted = False
                for sel in ('.st-refresh-btn', 'button:has-text("再来一题")'):
                    loc = page.locator(sel)
                    if loc.count():
                        try:
                            loc.first.click(timeout=5000)
                            acted = True
                            break
                        except Exception:
                            pass
                if not acted:
                    print("  换题入口没了，放弃")
                    break
                print("  换一题（第 %d 次）…" % (attempt + 1))
                page.wait_for_timeout(2000)
                try:
                    _b = page.evaluate("() => document.body.textContent || ''")
                except Exception:
                    _b = ""
                if _hourly_locked(_b):
                    print("  换题已触发冷却，停止")
                    break
                handled, kind = C.solve_challenge(page, verbose=True)
                print("  解题: handled=%s kind=%s" % (handled, kind))
                if handled:
                    break

        page.wait_for_timeout(1500)
        page.screenshot(path=os.path.join(HERE, "after_solve.png"))
        after = wallet(page)
        gained = (after.get("bonusBalance") or 0) - (before.get("bonusBalance") or 0)
        print("赠金 %s -> %s  净增 %s  hourly 可领 %s"
              % (before.get("bonusBalance"), after.get("bonusBalance"),
                 gained, after.get("hourlyAvailable")))
        ctx.close()
        return 0 if gained > 0 else 2


if __name__ == "__main__":
    sys.exit(main())
