#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
常驻抽题器：浏览器只开一次，之后全部靠刷新页面续抽，不再反复开关。

循环逻辑：
  打开账房 → 点领取 → 是投喂鱼干就 dump 并存盘退出
             → 否则换一题（最多 2 次）→ 换题入口没了就刷新页面重来
  检测到"点击后不弹挑战"就认为失手过多，等待后重试（不退出）

    python hunt_daemon.py --minutes 60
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
sys.path.insert(0, HERE)

PROFILE = os.path.join(HERE, ".browser")
COOKIE_FILE = os.path.join(HERE, "cookie.txt")
OUT = os.path.join(HERE, "feed_hunt")
BASE = "https://casino.soliumbra.com"
SOLVABLE = ("投喂鱼干", "喂投鱼干", "朱印归正", "拂尘扫灰")

DUMP_JS = """
() => {
  const dlg = document.querySelector('dialog[open]') || document.querySelector('[role="dialog"]');
  if (!dlg) return {ok: false};
  const h2 = dlg.querySelector('h2');
  const geo = [...dlg.querySelectorAll('*')].slice(0, 150).map(el => {
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return null;
    return {
      tag: el.tagName,
      cls: typeof el.className === 'string' ? el.className.slice(0, 60) : '',
      role: el.getAttribute('role') || '',
      aria: el.getAttribute('aria-label') || '',
      txt: (el.innerText || '').trim().slice(0, 40),
      rect: [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)],
    };
  }).filter(Boolean);
  return {
    ok: true,
    title: (h2 ? h2.innerText : '').trim(),
    html: dlg.outerHTML,
    geo: geo,
    imgs: [...dlg.querySelectorAll('img')].map(i => i.getAttribute('src') || ''),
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


def reload_wallet(page):
    page.goto(BASE + "/wallet", wait_until="domcontentloaded", timeout=60000)
    try:
        page.wait_for_selector("text=供品与兑换", timeout=25000)
    except Exception:
        page.wait_for_timeout(6000)
    page.wait_for_timeout(1200)


def claim_btn(page):
    b = page.locator('button[aria-label*="整点补给"]').filter(has_text="领取")
    if b.count() == 0:
        b = page.locator('button:has-text("领取")')
    return b


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--minutes", type=int, default=60)
    ap.add_argument("--max-swap", type=int, default=2)
    args = ap.parse_args()

    os.makedirs(OUT, exist_ok=True)
    deadline = time.time() + args.minutes * 60
    seen = {}
    rounds = 0

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            PROFILE, channel="chrome", headless=False, no_viewport=True,
            ignore_default_args=["--no-sandbox",
                                 "--disable-blink-features=AutomationControlled"])
        ctx.add_cookies(load_cookies())
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        reload_wallet(page)
        print("浏览器就绪，开始循环（%.0f 分钟内有效）" % args.minutes, flush=True)

        while time.time() < deadline:
            rounds += 1
            print("[%s] 第 %d 轮" % (time.strftime("%H:%M:%S"), rounds), flush=True)

            btn = claim_btn(page)
            if btn.count() == 0:
                print("  没有领取按钮（已领/未刷新）", flush=True)
                reload_wallet(page)
                time.sleep(3)
                continue

            try:
                btn.first.click(timeout=12000)
            except Exception as e:
                print("  点击失败:", e, flush=True)
                reload_wallet(page)
                continue

            page.wait_for_timeout(3000)
            st = page.evaluate(DUMP_JS)
            if not st.get("ok"):
                print("  点击后无弹窗 → 失手过多，等 5 分钟再试", flush=True)
                try:
                    page.wait_for_timeout(5 * 60 * 1000)
                except Exception:
                    print("  等待期间页面被关，重建", flush=True)
                    try:
                        page = ctx.new_page()
                    except Exception as _e:
                        print("  无法新建页面，退出:", _e, flush=True)
                        break
                try:
                    reload_wallet(page)
                except Exception:
                    pass
                continue

            title = st.get("title") or "(无)"
            key = title.split("·")[0].strip() or "(无)"
            seen[key] = seen.get(key, 0) + 1
            print("  题型: %s" % key, flush=True)

            if any(k in title for k in SOLVABLE):
                stamp = int(time.time())
                with open(os.path.join(OUT, "feed_%d.html" % stamp), "w", encoding="utf-8") as f:
                    f.write(st.get("html") or "")
                with open(os.path.join(OUT, "feed_%d.json" % stamp), "w", encoding="utf-8") as f:
                    json.dump({"title": st.get("title"), "chips": st.get("chips"),
                               "hint": st.get("hint"), "buttons": st.get("buttons"),
                               "canvas": st.get("canvas"), "geo": st.get("geo")},
                              f, ensure_ascii=False, indent=2)
                page.screenshot(path=os.path.join(OUT, "feed_%d.png" % stamp))
                for j, src in enumerate(st.get("imgs") or []):
                    if isinstance(src, str) and src.startswith("data:image"):
                        with open(os.path.join(OUT, "feed_%d_img%d.png" % (stamp, j)), "wb") as f:
                            f.write(base64.b64decode(src.split(",", 1)[1]))
                print("  ★★★ 抽到投喂鱼干！已存 feed_hunt/feed_%d.*" % stamp, flush=True)
                try:
                    import challenge_solver as CS
                    _r = CS.solve_with_reroll(page, verbose=True)
                    ok, kind = (_r if isinstance(_r, tuple) else (_r, "feed"))
                    print("  [feed] 解题结果: %s %s" % (ok, kind), flush=True)
                    page.wait_for_timeout(1500)
                    page.screenshot(path=os.path.join(OUT, "feed_after_%d.png" % stamp))
                except Exception as _e:
                    print("  [feed] 解题异常:", _e, flush=True)
                print("  hint:", st.get("hint"), flush=True)
                print("  buttons:", st.get("buttons"), flush=True)
                print("  canvas:", st.get("canvas"), " imgs:", len(st.get("imgs") or []), flush=True)
                ctx.close()
                return 0

            # 换题（首页命中就换）
            swapped = False
            for _ in range(args.max_swap):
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
                    break
                page.wait_for_timeout(1800)
                st2 = page.evaluate(DUMP_JS)
                if st2.get("ok"):
                    t2 = (st2.get("title") or "").split("·")[0].strip()
                    if t2:
                        seen[t2] = seen.get(t2, 0) + 1
                        print("  换成: %s" % t2, flush=True)
                    if any(k in (st2.get("title") or "") for k in SOLVABLE):
                        stamp = int(time.time())
                        with open(os.path.join(OUT, "feed_%d.html" % stamp), "w", encoding="utf-8") as f:
                            f.write(st2.get("html") or "")
                        with open(os.path.join(OUT, "feed_%d.json" % stamp), "w", encoding="utf-8") as f:
                            json.dump({"title": st2.get("title"), "chips": st2.get("chips"),
                                       "hint": st2.get("hint"), "buttons": st2.get("buttons"),
                                       "canvas": st2.get("canvas"), "geo": st2.get("geo")},
                                      f, ensure_ascii=False, indent=2)
                        page.screenshot(path=os.path.join(OUT, "feed_%d.png" % stamp))
                        for j, src in enumerate(st2.get("imgs") or []):
                            if isinstance(src, str) and src.startswith("data:image"):
                                with open(os.path.join(OUT, "feed_%d_img%d.png" % (stamp, j)), "wb") as f:
                                    f.write(base64.b64decode(src.split(",", 1)[1]))
                        print("  ★★★ 投喂鱼干（换题后）已存 feed_%d.*" % stamp, flush=True)
                        try:
                            import challenge_solver as CS2
                            _r2 = CS2.solve_with_reroll(page, verbose=True)
                            print("  [feed] 解题结果: %s" % (_r2,), flush=True)
                            page.wait_for_timeout(1500)
                            page.screenshot(path=os.path.join(OUT, "feed_after_%d.png" % stamp))
                            w = page.evaluate("""() => fetch('/api/wallet', {credentials:'include'}).then(r=>r.json())""")
                            print("  [feed] 钱包:", (w or {}).get("wallet"), flush=True)
                        except Exception as _e2:
                            print("  [feed] 异常:", _e2, flush=True)
                        ctx.close()
                        return 0
                swapped = True

            # 本轮结束：刷新页面重来（不换浏览器）
            reload_wallet(page)
            time.sleep(2)

        print("超时退出。本轮统计:", seen, flush=True)
        with open(os.path.join(OUT, "seen.json"), "w", encoding="utf-8") as f:
            json.dump(seen, f, ensure_ascii=False, indent=2)
        ctx.close()
        return 2


if __name__ == "__main__":
    sys.exit(main())
