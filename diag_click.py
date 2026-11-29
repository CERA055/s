#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""点一次领取，然后 dump 页面状态，用于定位「弹窗不出现」的原因。"""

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

DBG_JS = """
() => {
  const q = (s) => document.querySelectorAll(s).length;
  const lines = document.body.innerText.split(String.fromCharCode(10));
  return {
    dialogAll: q('dialog'),
    dialogOpen: q('dialog[open]'),
    roleDialog: q('[role="dialog"]'),
    trialNodes: q('.st-dialog-body') + q('.st-stage') + q('.st-seal') + q('.st-scrub') + q('.st-relic'),
    iframes: [...document.querySelectorAll('iframe')].map(f => (f.src || '').slice(0, 80)),
    clickableClaimBtns: [...document.querySelectorAll('button')]
        .filter(b => b.innerText.trim() === '领取')
        .map(b => ({label: b.getAttribute('aria-label'), disabled: b.disabled,
                    cls: String(b.className).slice(0, 50)})),
    interestingLines: lines.filter(l => /试炼|失手|冷却|没领到|补给|签到/.test(l)).slice(0, 8),
  };
}
"""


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


def main():
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            PROFILE, channel="chrome", headless=False, no_viewport=True,
            ignore_default_args=["--no-sandbox",
                                 "--disable-blink-features=AutomationControlled"])
        ctx.add_cookies(load_cookies())
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(BASE + "/wallet", wait_until="domcontentloaded", timeout=60000)
        try:
            page.wait_for_selector("text=供品与兑换", timeout=25000)
        except Exception:
            page.wait_for_timeout(6000)
        page.wait_for_timeout(1500)

        print("=== 点击前 ===")
        print(page.evaluate(DBG_JS))

        btn = page.locator('button[aria-label*="整点补给"]').filter(has_text="领取")
        if btn.count() == 0:
            btn = page.locator('button:has-text("领取")')
        print("按钮数:", btn.count())
        if btn.count() == 0:
            ctx.close()
            return 1

        box = btn.first.bounding_box()
        print("按钮位置:", box)
        btn.first.scroll_into_view_if_needed()
        page.wait_for_timeout(400)
        btn.first.click(timeout=15000)
        print("已点击，等 3.5 秒…")
        page.wait_for_timeout(3500)

        page.screenshot(path=os.path.join(HERE, "diag_after_click.png"))
        print("\n=== 点击后 ===")
        info = page.evaluate(DBG_JS)
        for k, v in info.items():
            print("  %s: %s" % (k, v))
        print("\n截图: diag_after_click.png")
        ctx.close()
        return 0


if __name__ == "__main__":
    sys.exit(main())
