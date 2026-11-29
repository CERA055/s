#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
专收「摇签寻吉」样本：抽到该题就把画卷原图 + 目标顺序 + 元素几何全部存下，
然后换题继续。不做答（避免失手），纯粹攒素材用来校准物件分类器。

    python collect_relic.py --max 12
"""

import argparse
import base64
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
OUT = os.path.join(HERE, "relic_samples")
BASE = "https://casino.soliumbra.com"

DUMP = r"""
() => {
  const d = document.querySelector('dialog[open]') || document.querySelector('[role="dialog"]');
  if (!d) return {ok: false};
  const h2 = d.querySelector('h2');
  const eb = d.querySelector('.eyebrow');
  const img = d.querySelector('.st-scene-box img');
  const cv = d.querySelector('canvas');
  return {
    ok: true,
    title: h2 ? h2.innerText.trim() : '',
    stage: eb ? eb.innerText.trim() : '',
    chips: [...d.querySelectorAll('.st-target-chip')].map(c => c.innerText.trim()),
    sceneSrc: img ? img.getAttribute('src') : null,
    canvasData: cv ? cv.toDataURL('image/png') : null,
    canvasSize: cv ? [cv.width, cv.height] : null,
    hint: (() => { const p = d.querySelector('.st-hint'); return p ? p.innerText : null; })(),
    buttons: [...d.querySelectorAll('button')].map(b => b.innerText.trim()).filter(Boolean),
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


def save_b64(src, path):
    if not src or not str(src).startswith("data:image"):
        return False
    with open(path, "wb") as f:
        f.write(base64.b64decode(src.split(",", 1)[1]))
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max", type=int, default=12)
    args = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    got = 0

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            PROFILE, channel="chrome", headless=False, no_viewport=True,
            ignore_default_args=["--no-sandbox",
                                 "--disable-blink-features=AutomationControlled"])
        ctx.add_cookies(load_cookies())
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        for r in range(args.max):
            try:
                page.goto(BASE + "/wallet", wait_until="domcontentloaded", timeout=60000)
            except Exception as _e:
                print("[%d] 页面异常(%s)，重建" % (r, type(_e).__name__))
                try:
                    page = ctx.new_page()
                    page.goto(BASE + "/wallet", wait_until="domcontentloaded", timeout=60000)
                except Exception as _e2:
                    print("  重建失败:", _e2)
                    break
            try:
                page.wait_for_selector("text=供品与兑换", timeout=25000)
            except Exception:
                page.wait_for_timeout(6000)
            page.wait_for_timeout(1000)

            btn = page.locator('button[aria-label*="整点补给"]').filter(has_text="领取")
            if btn.count() == 0:
                btn = page.locator('button:has-text("领取")')
            if btn.count() == 0:
                print("[%d] 无按钮（已领/冷却）" % r)
                time.sleep(5)
                continue
            try:
                btn.first.click(timeout=10000)
            except Exception:
                continue
            page.wait_for_timeout(2700)

            st = page.evaluate(DUMP)
            if not st.get("ok"):
                print("[%d] 无弹窗" % r)
                time.sleep(4)
                continue

            title = st.get("title") or ""
            key = title.split("·")[0].strip()
            print("[%d] %s | %s" % (r, key, st.get("stage", "")))

            if "摇签" in title:
                stamp = int(time.time() * 1000) % 100000000
                base = os.path.join(OUT, "relic_%d" % stamp)
                save_b64(st.get("sceneSrc"), base + "_scene.png")
                save_b64(st.get("canvasData"), base + "_canvas.png")
                with open(base + ".json", "w", encoding="utf-8") as f:
                    json.dump({"title": title, "stage": st.get("stage"),
                               "chips": st.get("chips"), "hint": st.get("hint"),
                               "buttons": st.get("buttons"),
                               "canvasSize": st.get("canvasSize")}, f,
                              ensure_ascii=False, indent=2)
                page.screenshot(path=base + "_page.png")
                got += 1
                print("   ★ 已存 relic_%d_*  chips=%s" % (stamp, st.get("chips")))
                if got >= 6:
                    print("收够 6 份样本")
                    break

            # 换题
            for sel in ('.st-refresh-btn', 'button:has-text("换一题")',
                        'button:has-text("再来一题")'):
                loc = page.locator(sel)
                if loc.count():
                    try:
                        loc.first.click(timeout=4000)
                        break
                    except Exception:
                        pass
            page.wait_for_timeout(4000)

        print("共收样本 %d 份，目录 relic_samples/" % got)
        ctx.close()
        return 0


if __name__ == "__main__":
    sys.exit(main())
