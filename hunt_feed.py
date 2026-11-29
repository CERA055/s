#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
专抓「投喂鱼干」的探测器：反复抽题，遇到投喂鱼干就 dump 完整 DOM + 截图 +
把弹窗里所有元素的几何信息都记下来，然后停手（不答题，避免失手）。

    python hunt_feed.py --max 12
"""

import argparse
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
OUT = os.path.join(HERE, "feed_hunt")
BASE = "https://casino.soliumbra.com"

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


DUMP_JS = """
() => {
  const dlg = document.querySelector('dialog[open]') || document.querySelector('[role="dialog"]');
  if (!dlg) return {ok: false};
  const h2 = dlg.querySelector('h2');
  const geo = [...dlg.querySelectorAll('*')].slice(0, 120).map(el => {
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return null;
    return {
      tag: el.tagName,
      cls: typeof el.className === 'string' ? el.className.slice(0, 60) : '',
      id: el.id || '',
      role: el.getAttribute('role') || '',
      aria: el.getAttribute('aria-label') || '',
      txt: (el.innerText || '').trim().slice(0, 40),
      rect: [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)],
      draggable: el.getAttribute('draggable'),
    };
  }).filter(Boolean);
  const imgs = [...dlg.querySelectorAll('img')].map(i => i.getAttribute('src') || '');
  return {
    ok: true,
    title: (h2 ? h2.innerText : '').trim(),
    html: dlg.outerHTML,
    geo: geo,
    imgs: imgs.length,
    imgData: imgs,
    canvas: dlg.querySelectorAll('canvas').length,
    chips: [...dlg.querySelectorAll('.st-target-chip')].map(c => c.innerText.trim()),
    hint: (() => { const p = dlg.querySelector('.st-hint'); return p ? p.innerText : null; })(),
    buttons: [...dlg.querySelectorAll('button')].map(b => b.innerText.trim()).filter(Boolean),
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


def locked(page):
    try:
        b = page.evaluate("() => document.body.textContent || ''")
    except Exception:
        return False
    lines = [l.strip() for l in b.split("\n")]
    for i, ln in enumerate(lines):
        if ln == "整点补给" or ln.startswith("整点补给"):
            seg = " ".join(lines[i:i + 8])
            if "失手" in seg or "没领到" in seg:
                return True
    return False


def open_claim(page):
    page.goto(BASE + "/wallet", wait_until="domcontentloaded", timeout=60000)
    try:
        page.wait_for_selector("text=供品与兑换", timeout=25000)
    except Exception:
        page.wait_for_timeout(7000)
    page.wait_for_timeout(1200)
    btn = page.locator('button[aria-label*="整点补给"]').filter(has_text="领取")
    if btn.count() == 0:
        btn = page.locator('button:has-text("领取")')
    if btn.count() == 0:
        return False
    btn.first.click(timeout=12000)
    page.wait_for_timeout(3000)
    return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--max", type=int, default=12)
    args = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)

    seen_titles = {}

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            PROFILE, channel="chrome", headless=False, no_viewport=True,
            ignore_default_args=["--no-sandbox",
                                 "--disable-blink-features=AutomationControlled"])
        ctx.add_cookies(load_cookies())
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        if not open_claim(page):
            print("点不到领取（可能已领/冷却）")
            ctx.close()
            return 1

        for r in range(args.max):
            st = page.evaluate(DUMP_JS)
            if not st.get("ok"):
                print("[%d] 弹窗不在" % r)
                if locked(page) or not open_claim(page):
                    break
                continue

            title = st.get("title") or "(无)"
            key = title.split("·")[0].strip() or "(无)"
            seen_titles[key] = seen_titles.get(key, 0) + 1
            print("[%d] %s" % (r, title))

            if "投喂鱼干" in title:
                stamp = int(time.time())
                with open(os.path.join(OUT, "feed_%d.html" % stamp), "w", encoding="utf-8") as f:
                    f.write(st.get("html") or "")
                with open(os.path.join(OUT, "feed_%d.json" % stamp), "w", encoding="utf-8") as f:
                    json.dump({k: v for k, v in st.items() if k != "imgData"}, f,
                              ensure_ascii=False, indent=2)
                page.screenshot(path=os.path.join(OUT, "feed_%d.png" % stamp))
                for j, src in enumerate(st.get("imgData") or []):
                    if isinstance(src, str) and src.startswith("data:image"):
                        import base64
                        with open(os.path.join(OUT, "feed_%d_img%d.png" % (stamp, j)), "wb") as f:
                            f.write(base64.b64decode(src.split(",", 1)[1]))
                print("  ★ 已捕获投喂鱼干，存到 feed_hunt/  (%d 个 img, %d 个元素)"
                      % (st.get("imgs", 0), len(st.get("geo") or [])))
                print("  chips:", st.get("chips"))
                print("  hint:", st.get("hint"))
                print("  buttons:", st.get("buttons"))
                ctx.close()
                return 0

            # 换一题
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
                print("  换题入口没了，重载页面续抽")
                if not open_claim(page):
                    print("  重载后也点不到领取，停")
                    break
                continue
            page.wait_for_timeout(1900)
            if locked(page):
                print("  已触发冷却，停止")
                break

        with open(os.path.join(OUT, "seen.json"), "w", encoding="utf-8") as f:
            json.dump(seen_titles, f, ensure_ascii=False, indent=2)
        print("\n本轮见到的题型:", seen_titles)
        ctx.close()
        return 2


if __name__ == "__main__":
    sys.exit(main())
