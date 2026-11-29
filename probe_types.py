#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
枚举「微试炼」的所有题型，并把每种的完整 DOM 存下来。
每种题型只存第一份样本，方便逐个分析交互方式。

    python probe_types.py --max 30
"""

import argparse
import base64
import json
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
OUT = os.path.join(HERE, "challenges")
BASE = "https://casino.soliumbra.com"

PULL_JS = """
() => {
  const dlg = document.querySelector('dialog[open]')
           || document.querySelector('[role="dialog"]');
  if (!dlg) return {ok: false, reason: 'no dialog'};
  const h2 = dlg.querySelector('h2');
  const imgs = [...dlg.querySelectorAll('img')].map(i => i.getAttribute('src') || '');
  return {
    ok: true,
    title: (h2 ? h2.innerText : '').trim(),
    html: dlg.outerHTML,
    imgCount: imgs.length,
    imgs: imgs,
    classes: [...new Set([...dlg.querySelectorAll('*')].map(e => e.className).filter(c => typeof c === 'string' && c))].slice(0, 60),
  };
}
"""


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


def save_png(data_url, path):
    m = re.match(r"data:image/(\w+);base64,(.*)", data_url or "", re.S)
    if not m:
        return False
    with open(path, "wb") as f:
        f.write(base64.b64decode(m.group(2)))
    return True


def open_challenge(page):
    """重新加载并点开领取，返回是否成功打开挑战。"""
    page.goto(BASE + "/wallet", wait_until="domcontentloaded", timeout=60000)
    try:
        page.wait_for_selector("text=供品与兑换", timeout=30000)
    except Exception:
        page.wait_for_timeout(8000)
    page.wait_for_timeout(1200)
    btn = page.locator('button[aria-label*="整点补给"]').filter(has_text="领取")
    if btn.count() == 0:
        btn = page.locator('button:has-text("领取")')
    if btn.count() == 0:
        return False
    btn.first.click(timeout=15000)
    page.wait_for_timeout(2500)
    return True


def next_one(page):
    """换一题 / 再来一题。"""
    for sel in ('.st-refresh-btn', 'button:has-text("再来一题")', 'button:has-text("换一题")'):
        loc = page.locator(sel)
        if loc.count():
            try:
                loc.first.click(timeout=5000)
                page.wait_for_timeout(1600)
                return True
            except Exception:
                pass
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max", type=int, default=30)
    args = ap.parse_args()

    os.makedirs(OUT, exist_ok=True)
    seen = {}          # title -> 样本序号
    samples = []

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(PROFILE, channel="chrome",
                                                   headless=False, no_viewport=True)
        ctx.add_cookies(load_cookies())
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        if not open_challenge(page):
            print("打不开挑战（可能已领过）")
            ctx.close()
            return 1

        for i in range(args.max):
            info = page.evaluate(PULL_JS)
            if not info.get("ok"):
                print("[%d] 弹窗没了，重新打开" % i)
                if not open_challenge(page):
                    break
                info = page.evaluate(PULL_JS)
                if not info.get("ok"):
                    break

            title = info.get("title") or "(无标题)"
            key = title.split("·")[0].strip()
            is_new = key not in seen
            if is_new:
                seen[key] = i
                idx = len(seen) - 1
                with open(os.path.join(OUT, "type_%d_%s.html" % (idx, key)), "w",
                          encoding="utf-8") as f:
                    f.write(info.get("html") or "")
                page.screenshot(path=os.path.join(OUT, "type_%d_%s.png" % (idx, key)))
                for j, src in enumerate(info.get("imgs") or []):
                    if src.startswith("data:image"):
                        save_png(src, os.path.join(OUT, "type_%d_%s_img%d.png" % (idx, key, j)))
                print("[%d] ★新题型: %s | img数=%d" % (i, title, info.get("imgCount")))
            else:
                print("[%d]   重复: %s" % (i, title))

            samples.append({"round": i, "title": title, "key": key})
            if not next_one(page):
                print("  换题入口没了，重载页面继续")
                if not open_challenge(page):
                    break

        with open(os.path.join(OUT, "types.json"), "w", encoding="utf-8") as f:
            json.dump({"types": list(seen.keys()), "samples": samples},
                      f, ensure_ascii=False, indent=2)

        print("\n=== 共 %d 种题型 ===" % len(seen))
        for k in seen:
            print("  -", k)
        ctx.close()
        return 0


if __name__ == "__main__":
    sys.exit(main())
