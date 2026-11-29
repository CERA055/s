#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
实验：把「朱印归正」的 slider 拖到几个位置，抓 canvas 图，
搞清楚 pos -> 旋转角度 的映射，以及目标角度对应的 pos。

    python test_seal.py
"""

import base64
import os
import sys

try:
    from patchright.sync_api import sync_playwright
except ImportError:
    sys.exit("先装: pip install patchright")

HERE = os.path.dirname(os.path.abspath(__file__))
PROFILE = os.path.join(HERE, ".browser")
COOKIE_FILE = os.path.join(HERE, "cookie.txt")
OUT = os.path.join(HERE, "seal_probe")
BASE = "https://casino.soliumbra.com"

STATE_JS = """
() => {
  const dlg = document.querySelector('dialog[open]');
  if (!dlg) return null;
  const h2 = dlg.querySelector('h2');
  const slider = dlg.querySelector('[role="slider"]');
  const canvas = dlg.querySelector('canvas');
  return {
    title: h2 ? h2.innerText.trim() : '',
    now: slider ? slider.getAttribute('aria-valuenow') : null,
    pos: slider ? slider.style.getPropertyValue('--pos') : null,
    rect: slider ? (()=>{const r=slider.getBoundingClientRect();
      return {x:r.x,y:r.y,w:r.width,h:r.height};})() : null,
    canvasPng: canvas ? canvas.toDataURL('image/png') : null,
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


def save_data_url(u, path):
    if not u or not u.startswith("data:image"):
        return False
    with open(path, "wb") as f:
        f.write(base64.b64decode(u.split(",", 1)[1]))
    return True


def main():
    os.makedirs(OUT, exist_ok=True)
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
        if btn.count() == 0:
            print("没有领取按钮")
            ctx.close()
            return 1
        btn.first.click(timeout=15000)
        page.wait_for_timeout(4500)

        # 找朱印归正；不是就换题
        for _ in range(6):
            st = page.evaluate(STATE_JS)
            if st and "朱印归正" in st.get("title", ""):
                break
            print("  当前是:", st.get("title") if st else "无")
            if not page.locator('.st-refresh-btn').count():
                print("  换题按钮没了")
                break
            page.locator('.st-refresh-btn').first.click()
            page.wait_for_timeout(1500)
            # 弹窗可能关掉，重新点领取
            if not page.evaluate(STATE_JS):
                btn = page.locator('button[aria-label*="整点补给"]').filter(has_text="领取")
                if btn.count() == 0:
                    btn = page.locator('button:has-text("领取")')
                if btn.count():
                    btn.first.click(timeout=10000)
                    page.wait_for_timeout(4000)
        else:
            pass

        st = page.evaluate(STATE_JS)
        if not st or "朱印归正" not in (st.get("title") or ""):
            print("没抽到朱印归正，当前:", (st or {}).get("title"))
            ctx.close()
            return 2

        print("抽到朱印归正")
        r = st["rect"]
        print("slider rect:", r, "初始 aria-valuenow =", st["now"])
        save_data_url(st["canvasPng"], os.path.join(OUT, "angle_initial.png"))

        # thumb 起点：轨道最左；终点：最右
        y = r["y"] + r["h"] / 2
        x0 = r["x"] + 6
        x1 = r["x"] + r["w"] - 6

        for pct in (0, 20, 40, 60, 80, 100):
            tx = x0 + (x1 - x0) * pct / 100.0
            page.mouse.move(x0, y)
            page.mouse.down()
            # 分步移动，模拟真人
            steps = 12
            for i in range(1, steps + 1):
                page.mouse.move(x0 + (tx - x0) * i / steps, y)
                page.wait_for_timeout(20)
            page.mouse.up()
            page.wait_for_timeout(500)
            s2 = page.evaluate(STATE_JS)
            if not s2:
                print("  弹窗消失")
                break
            fn = os.path.join(OUT, "angle_%03d.png" % pct)
            ok = save_data_url(s2["canvasPng"], fn)
            print("  pos=%3d%% -> aria-valuenow=%s 图=%s" % (pct, s2["now"], "OK" if ok else "无"))
            page.screenshot(path=os.path.join(OUT, "full_%03d.png" % pct))

        ctx.close()
        print("已存到", OUT)
        return 0


if __name__ == "__main__":
    sys.exit(main())
