#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
探测「领取失败后的冷却文案」到底长什么样，以及能不能解析出确切的重试时间。

做法：点一次领取 → 不管成败 → 把页面上所有跟"重试/冷却/失手/稍后/还有"相关的
文本全部打出来，并尝试用几种正则提取秒数。
"""

import os
import re
import sys

try:
    from patchright.sync_api import sync_playwright
except ImportError:
    sys.exit("先装: pip install patchright")

HERE = os.path.dirname(os.path.abspath(__file__))
PROFILE = os.path.join(HERE, ".browser")
COOKIE_FILE = os.path.join(HERE, "cookie.txt")
BASE = "https://casino.soliumbra.com"

KEYS = ("冷却", "失手", "没领到", "稍歇", "稍后", "重试", "还有", "再试", "限制", "频繁")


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


def parse_wait(text):
    """尝试从文本里解析冷却剩余秒数。"""
    pats = [
        (r"(\d+)\s*小时\s*(\d+)\s*分", lambda m: int(m.group(1)) * 3600 + int(m.group(2)) * 60),
        (r"(\d+)\s*小时", lambda m: int(m.group(1)) * 3600),
        (r"(\d+)\s*分\s*(\d+)\s*秒", lambda m: int(m.group(1)) * 60 + int(m.group(2))),
        (r"还有\s*(\d+)\s*分钟", lambda m: int(m.group(1)) * 60),
        (r"(\d+)\s*分钟", lambda m: int(m.group(1)) * 60),
        (r"(\d+)\s*秒", lambda m: int(m.group(1))),
    ]
    for pat, fn in pats:
        m = re.search(pat, text)
        if m:
            return fn(m), pat
    return None, None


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
        page.wait_for_timeout(1200)

        def dump(tag):
            txt = page.evaluate("() => document.body.textContent || ''")
            print("=== %s ===" % tag)
            hits = []
            for kw in KEYS:
                for m in re.finditer(kw, txt):
                    s = max(0, m.start() - 40)
                    e = min(len(txt), m.end() + 60)
                    frag = txt[s:e].replace("\n", " ")
                    if frag not in hits:
                        hits.append(frag)
            for h in hits[:12]:
                print("  …%s…" % h)
            if not hits:
                print("  (没有命中关键词)")
            return txt

        dump("点击前")

        for kind, label in (("daily", "每日签到"), ("hourly", "整点补给")):
            btn = page.locator('button[aria-label*="%s"]' % label).filter(has_text="领取")
            if btn.count() == 0:
                print("%s: 无领取按钮（已领或冷却）" % label)
                continue
            print("\n>>> 点击 %s 领取" % label)
            btn.first.click(timeout=12000)
            page.wait_for_timeout(4000)

            # 有弹窗就关掉，逼出失败提示
            has_dlg = page.evaluate("""() => {
              const d = document.querySelector('dialog[open]') || document.querySelector('[role="dialog"]');
              return !!(d && (d.querySelector('.st-dialog-body') || d.querySelector('canvas')));
            }""")
            print("   有挑战弹窗:", has_dlg)
            if has_dlg:
                for sel in ('.st-refresh-btn', 'button:has-text("换一题")'):
                    loc = page.locator(sel)
                    if loc.count():
                        try:
                            loc.first.click(timeout=4000)
                            break
                        except Exception:
                            pass
                page.wait_for_timeout(1500)
                # 关掉弹窗
                for sel in ('button.wallet-dialog-close', 'button[aria-label*="关闭"]'):
                    loc = page.locator(sel)
                    if loc.count():
                        try:
                            loc.first.click(timeout=4000)
                            break
                        except Exception:
                            pass
                page.wait_for_timeout(2500)

            txt = dump("点击 %s 之后" % label)
            secs, pat = parse_wait(txt)
            print("   解析冷却时间: %s 秒  (匹配模式 %s)" % (secs, pat))
            page.screenshot(path=os.path.join(HERE, "cooldown_%s.png" % kind))
            break   # 一次就够，别把两个都刷了

        ctx.close()
        return 0


if __name__ == "__main__":
    sys.exit(main())
