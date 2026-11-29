#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
诊断新的人机验证：点开领取，dump 出挑战弹窗的 DOM 结构，判断是什么题型。

    python probe_challenge.py
"""

import json
import os
import sys
import time

try:
    from patchright.sync_api import sync_playwright
except ImportError:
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


DUMP_JS = """
() => {
  const out = {};
  const dlg = document.querySelector('dialog[open]')
           || document.querySelector('[role="dialog"]')
           || document.querySelector('.wallet-dialog');
  out.dialogFound = !!dlg;
  if (dlg) {
    out.dialogClass = dlg.className;
    out.text = (dlg.innerText || '').slice(0, 800);
    out.html = dlg.outerHTML.slice(0, 12000);
    out.selectors = {
      canvas: dlg.querySelectorAll('canvas').length,
      img: dlg.querySelectorAll('img').length,
      range: dlg.querySelectorAll('input[type=range]').length,
      buttons: [...dlg.querySelectorAll('button')].map(b => b.innerText.trim()).filter(Boolean),
      draggable: dlg.querySelectorAll('[draggable="true"]').length,
      svg: dlg.querySelectorAll('svg').length,
    };
  }
  out.iframes = [...document.querySelectorAll('iframe')].map(f => f.src);
  return out;
}
"""


def main():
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

        btn = page.locator('button[aria-label*="整点补给"]').filter(has_text="领取")
        if btn.count() == 0:
            btn = page.locator('button:has-text("领取")')
        print("领取按钮数:", btn.count())
        if btn.count() == 0:
            print("没按钮，可能已领过")
            ctx.close()
            return 1

        btn.first.click(timeout=15000)
        print("已点击，等 4 秒让挑战出现…")
        page.wait_for_timeout(4000)

        page.screenshot(path=os.path.join(HERE, "probe_1.png"))
        info = page.evaluate(DUMP_JS)
        print("\n=== 弹窗是否存在:", info.get("dialogFound"))
        print("=== iframe:", info.get("iframes"))
        if info.get("dialogFound"):
            print("=== class:", info.get("dialogClass"))
            print("=== 选择器统计:", json.dumps(info.get("selectors"), ensure_ascii=False))
            print("=== 纯文本:\n", info.get("text"))
            with open(os.path.join(HERE, "probe_dialog.html"), "w", encoding="utf-8") as f:
                f.write(info.get("html") or "")
            print("=== HTML 已存 probe_dialog.html (%d 字符)" % len(info.get("html") or ""))

        ctx.close()
        return 0


if __name__ == "__main__":
    sys.exit(main())
