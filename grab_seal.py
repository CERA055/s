#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
只抓「朱印归正」的 canvas 图和 slider 状态，不做任何拖动。
用于离线分析"当前角度 -> 目标角度"的换算。

    python grab_seal.py
"""

import base64
import json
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

GRAB_JS = """
() => {
  const dlg = document.querySelector('dialog[open]');
  if (!dlg) return {ok:false};
  const canvas = dlg.querySelector('canvas');
  const slider = dlg.querySelector('[role="slider"]');
  const r = canvas ? canvas.getBoundingClientRect() : null;
  const sr = slider ? slider.getBoundingClientRect() : null;
  return {
    ok: true,
    title: (dlg.querySelector('h2')||{}).innerText || '',
    canvasPng: canvas ? canvas.toDataURL('image/png') : null,
    canvasRect: r ? {x:r.x,y:r.y,w:r.width,h:r.height} : null,
    now: slider ? slider.getAttribute('aria-valuenow') : null,
    pos: slider ? slider.style.getPropertyValue('--pos') : null,
    sliderRect: sr ? {x:sr.x,y:sr.y,w:sr.width,h:sr.height} : null,
    thumbRect: (()=>{const t=dlg.querySelector('.st-slider-thumb');
      if(!t) return null; const b=t.getBoundingClientRect();
      return {x:b.x,y:b.y,w:b.width,h:b.height};})(),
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
        print("按钮数:", btn.count())
        if btn.count() == 0:
            print("没有领取按钮")
            ctx.close()
            return 1
        btn.first.click(timeout=15000)
        page.wait_for_timeout(5000)
        page.screenshot(path=os.path.join(HERE, "grab_after_click.png"))
        try:
            body = page.locator("body").inner_text(timeout=3000)
            for kw in ("失手次数", "稍歇", "冷却", "已燃尽"):
                if kw in body:
                    print("页面提示包含:", kw)
        except Exception:
            pass

        st = page.evaluate(GRAB_JS)
        if not st.get("ok"):
            print("没弹窗")
            ctx.close()
            return 2

        print("标题:", st["title"])
        print("aria-valuenow:", st["now"], " --pos:", st["pos"])
        print("canvas rect:", st["canvasRect"])
        print("slider rect:", st["sliderRect"])
        print("thumb rect:", st["thumbRect"])

        if st.get("canvasPng"):
            raw = base64.b64decode(st["canvasPng"].split(",", 1)[1])
            path = os.path.join(HERE, "seal_now.png")
            with open(path, "wb") as f:
                f.write(raw)
            print("canvas 已存 seal_now.png", len(raw), "bytes")
        else:
            print("没有 canvas（可能不是朱印归正）")

        with open(os.path.join(HERE, "seal_state.json"), "w", encoding="utf-8") as f:
            json.dump({k: v for k, v in st.items() if k != "canvasPng"},
                      f, ensure_ascii=False, indent=2)

        ctx.close()
        return 0


if __name__ == "__main__":
    sys.exit(main())
