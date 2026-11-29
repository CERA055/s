#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
题库采集器：等冷却解除后连续抽题，把每种题型的 DOM / 图片 / JS 状态全部存档。
抽到再次锁死为止（或达到上限）。

    python harvest.py --max 60 --wait-min 5
"""

import argparse
import base64
import json
import os
import re
import sys
import time

try:
    from patchright.sync_api import sync_playwright
except ImportError:
    sys.exit("先装: pip install patchright")

HERE = os.path.dirname(os.path.abspath(__file__))
PROFILE = os.path.join(HERE, ".browser")
COOKIE_FILE = os.path.join(HERE, "cookie.txt")
OUT = os.path.join(HERE, "harvest")
BASE = "https://casino.soliumbra.com"
LOCK_WORDS = ("失手次数", "稍歇", "冷却中", "试炼失手")

DUMP_JS = """
() => {
  const dlg = document.querySelector('dialog[open]');
  if (!dlg) return {ok: false};
  const h2 = dlg.querySelector('h2');
  const imgs = [...dlg.querySelectorAll('img')].map(i => i.getAttribute('src') || '');
  const canvas = dlg.querySelector('canvas');
  const slider = dlg.querySelector('[role="slider"]');
  return {
    ok: true,
    title: (h2 ? h2.innerText : '').trim(),
    html: dlg.outerHTML,
    imgs: imgs,
    canvas: canvas ? canvas.toDataURL('image/png') : null,
    now: slider ? slider.getAttribute('aria-valuenow') : null,
    hint: (() => { const p = dlg.querySelector('.st-hint'); return p ? p.innerText : null; })(),
    chips: [...dlg.querySelectorAll('.st-target-chip')].map(c => c.innerText.trim()),
    meter: (() => { const m = dlg.querySelector('.st-scrub-meter'); return m ? m.innerText : null; })(),
    timer: (() => { const t = dlg.querySelector('.st-timer'); return t ? t.innerText : null; })(),
    buttons: [...dlg.querySelectorAll('button')].map(b => b.innerText.trim()).filter(Boolean),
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
    if not u or not str(u).startswith("data:image"):
        return False
    try:
        with open(path, "wb") as f:
            f.write(base64.b64decode(u.split(",", 1)[1]))
        return True
    except Exception:
        return False


def click_claim(page):
    btn = page.locator('button[aria-label*="整点补给"]').filter(has_text="领取")
    if btn.count() == 0:
        btn = page.locator('button:has-text("领取")')
    if btn.count() == 0:
        return False
    try:
        btn.first.click(timeout=12000)
        return True
    except Exception:
        return False


def reload_ready(page):
    page.goto(BASE + "/wallet", wait_until="domcontentloaded", timeout=60000)
    try:
        page.wait_for_selector("text=供品与兑换", timeout=25000)
    except Exception:
        page.wait_for_timeout(6000)
    page.wait_for_timeout(1000)


def locked(page):
    try:
        body = page.locator("body").inner_text(timeout=4000)
    except Exception:
        return False
    return any(w in body for w in LOCK_WORDS)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max", type=int, default=60)
    ap.add_argument("--wait-min", type=int, default=5)
    args = ap.parse_args()

    os.makedirs(OUT, exist_ok=True)
    catalog = []

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(PROFILE, channel="chrome",
                                                   headless=False, no_viewport=True)
        ctx.add_cookies(load_cookies())
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        reload_ready(page)

        # ---- 阶段 1：等冷却解除 ----
        for i in range(24):
            if not locked(page):
                print("[%s] 冷却已解除" % time.strftime("%H:%M:%S"))
                break
            print("[%s] 冷却中（第 %d 次检查），%d 分钟后复查"
                  % (time.strftime("%H:%M:%S"), i + 1, args.wait_min), flush=True)
            page.wait_for_timeout(args.wait_min * 60 * 1000)
            # 只刷新 DOM 文本判断，不做整页 reload（快且不打扰页面状态）
            try:
                page.evaluate("() => document.body.innerText.slice(0,2000)")
            except Exception:
                reload_ready(page)
        else:
            print("冷却一直没解除，放弃")
            ctx.close()
            return 3

        # ---- 阶段 2：连续抽题 ----
        seen = {}
        if not click_claim(page):
            print("点不到领取按钮")
            ctx.close()
            return 1
        page.wait_for_timeout(3500)

        for r in range(args.max):
            st = page.evaluate(DUMP_JS)
            if not st.get("ok"):
                print("  [%d] 弹窗不在，重新点领取" % r)
                reload_ready(page)
                if not click_claim(page):
                    print("  点不到领取，停")
                    break
                page.wait_for_timeout(3200)
                st = page.evaluate(DUMP_JS)
                if not st.get("ok"):
                    break

            title = st.get("title") or "(无)"
            key = title.split("·")[0].strip() or "(无)"
            idx = len(seen)
            is_new = key not in seen

            rec = {"round": r, "key": key, "title": title,
                   "chips": st.get("chips"), "hint": st.get("hint"),
                   "meter": st.get("meter"), "timer": st.get("timer"),
                   "buttons": st.get("buttons"), "aria_now": st.get("now"),
                   "has_canvas": bool(st.get("canvas")),
                   "img_count": len(st.get("imgs") or [])}
            if is_new:
                seen[key] = idx
                with open(os.path.join(OUT, "t%d_%s.html" % (idx, key)), "w",
                          encoding="utf-8") as f:
                    f.write(st.get("html") or "")
                page.screenshot(path=os.path.join(OUT, "t%d_%s.png" % (idx, key)))
                if st.get("canvas"):
                    save_data_url(st["canvas"], os.path.join(OUT, "t%d_%s_canvas.png" % (idx, key)))
                for j, src in enumerate(st.get("imgs") or []):
                    save_data_url(src, os.path.join(OUT, "t%d_%s_img%d.png" % (idx, key, j)))
                print("[%d] ★ %-12s canvas=%s imgs=%d hint=%s"
                      % (r, key, bool(st.get("canvas")), len(st.get("imgs") or []),
                         (st.get("hint") or "")[:30]))
            else:
                print("[%d]   %s" % (r, key))
            catalog.append(rec)

            # 换一题 / 再来一题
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
                print("  换题入口没了 → 重载继续")
                reload_ready(page)
                if locked(page):
                    print("  !! 已进入冷却，停止")
                    break
                if not click_claim(page):
                    break
                page.wait_for_timeout(3200)
                continue

            page.wait_for_timeout(1700)
            if locked(page):
                print("  !! 进入冷却，停止")
                break

        with open(os.path.join(OUT, "catalog.json"), "w", encoding="utf-8") as f:
            json.dump({"types": list(seen.keys()), "records": catalog},
                      f, ensure_ascii=False, indent=2)

        print("\n=== 共 %d 种题型 ===" % len(seen))
        for k in seen:
            print("  -", k)
        ctx.close()
        return 0


if __name__ == "__main__":
    sys.exit(main())
