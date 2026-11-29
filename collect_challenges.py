#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
连续抓取多道「微试炼」的画卷，用来判断题目样式的变化程度：
  变化小 → 模板匹配能搞定
  变化大 → 得用视觉模型

    python collect_challenges.py --rounds 6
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
  const img = dlg.querySelector('.st-scene-box img, img.st-scene-img, .st-scene-box img');
  const chips = [...dlg.querySelectorAll('.st-target-chip')].map(c => ({
    mark: (c.querySelector('i') || {}).innerText || '',
    name: (c.querySelector('b') || {}).innerText || '',
    current: c.classList.contains('is-current'),
  }));
  const titles = (dlg.querySelector('h2') || {}).innerText || '';
  return {
    ok: true,
    title: titles.trim(),
    chips,
    src: img ? img.getAttribute('src') : null,
    dlgClass: dlg.className,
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
    m = re.match(r"data:image/(\w+);base64,(.*)", data_url, re.S)
    if not m:
        return False
    with open(path, "wb") as f:
        f.write(base64.b64decode(m.group(2)))
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=20)
    args = ap.parse_args()

    os.makedirs(OUT, exist_ok=True)
    meta = []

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
            print("没有领取按钮（可能已领）")
            ctx.close()
            return 1
        btn.first.click(timeout=15000)
        page.wait_for_timeout(2500)

        for i in range(args.rounds):
            info = page.evaluate(PULL_JS)
            if not info.get("ok"):
                print("[%d] %s" % (i, info.get("reason")))
                break
            name = "challenge_%02d.png" % i
            ok = False
            if info.get("src"):
                ok = save_png(info["src"], os.path.join(OUT, name))
            rec = {
                "round": i,
                "title": info.get("title"),
                "chips": info.get("chips"),
                "img": name if ok else None,
            }
            meta.append(rec)
            print("[%d] %s | 目标: %s | 图: %s"
                  % (i, info.get("title"),
                     " → ".join(c["name"] for c in info.get("chips") or []),
                     name if ok else "无"))

            # 点「换一题」；若已燃尽则点「再来一题」
            acted = False
            refresh = page.locator('.st-refresh-btn')
            if refresh.count():
                try:
                    refresh.first.click(timeout=6000)
                    acted = True
                except Exception:
                    pass
            if not acted:
                again = page.locator('button:has-text("再来一题")')
                if again.count():
                    try:
                        again.first.click(timeout=6000)
                        acted = True
                    except Exception:
                        pass
            if not acted:
                print("  找不到换题入口（可能已关闭弹窗），停")
                break
            page.wait_for_timeout(1800)

        with open(os.path.join(OUT, "meta.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)
        print("\n已保存到 %s" % OUT)
        ctx.close()
        return 0


if __name__ == "__main__":
    sys.exit(main())
