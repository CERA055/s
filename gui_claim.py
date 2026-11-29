#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
GUI 领取：启动有头真实 Chrome，点页面上的「领取」按钮，让站点前端自己处理 Turnstile。

和 solve_once.py 的关键区别：
  solve_once  = 自己调 API + 自己 render Turnstile widget  → 失败（widget 不受信任）
  gui_claim   = 点页面按钮，完全走站点自己的前端逻辑        → 和真人操作等价

    python gui_claim.py                 # 领整点补给
    python gui_claim.py --kind daily
    python gui_claim.py --dry-run       # 只看有没有按钮，不点
"""

import argparse
import json
import os
import re
import sys
import time

try:
    from patchright.sync_api import sync_playwright
    ENGINE = "patchright"
except ImportError:
    try:
        from playwright.sync_api import sync_playwright
        ENGINE = "playwright"
    except ImportError:
        sys.exit("先装: pip install patchright")

HERE = os.path.dirname(os.path.abspath(__file__))
PROFILE = os.path.join(HERE, ".browser")
COOKIE_FILE = os.path.join(HERE, "cookie.txt")
BASE = "https://casino.soliumbra.com"
API = BASE + "/api"

LABELS = {"daily": "每日签到", "hourly": "整点补给",
          "relief": "救济金", "copper": "游乐铜板"}

sys.path.insert(0, HERE)
try:
    import challenge_solver as CS   # 站点自研微试炼题解器
except Exception as _e:
    print("  [warn] challenge_solver 不可用: %s" % _e)
    CS = None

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



def load_cookies():
    # CI 上没有 cookie.txt（已 gitignore），走 S_COOKIE 环境变量
    raw = os.environ.get("S_COOKIE", "").strip()
    if not raw:
        if not os.path.exists(COOKIE_FILE):
            sys.exit("没有 cookie：设 S_COOKIE 环境变量，或写 cookie.txt")
        raw = open(COOKIE_FILE, encoding="utf-8-sig").read().strip()
    raw = raw.lstrip("\ufeff")
    if raw.lower().startswith("cookie:"):
        raw = raw[7:]
    out = []
    for part in raw.replace("\n", ";").split(";"):
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        out.append({"name": k.strip(), "value": v.strip(),
                    "domain": "casino.soliumbra.com", "path": "/"})
    return out


def api_wallet():
    """用 cookie 直接查钱包，用来确认点击到底有没有生效。"""
    import requests
    s = requests.Session()
    s.headers.update({"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    for c in load_cookies():
        s.cookies.set(c["name"], c["value"], domain=c["domain"], path="/")
    r = s.get(API + "/wallet", timeout=20)
    if r.status_code != 200:
        return None
    return (r.json() or {}).get("wallet") or {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kind", default="hourly", choices=list(LABELS))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--wait", type=int, default=15, help="点击后等多少秒")
    args = ap.parse_args()

    label = LABELS[args.kind]
    print("[%s] 引擎=%s 目标=%s" % (time.strftime("%H:%M:%S"), ENGINE, label))

    before = api_wallet()
    if before is None:
        print("cookie 失效，先跑 capture_login.py")
        return 2
    print("  赠金 %s / 铜板 %s" % (before.get("bonusBalance"), before.get("copperBalance")))

    avail_key = {"daily": "dailyAvailable", "hourly": "hourlyAvailable",
                 "relief": "reliefAvailable", "copper": "copperReliefAvailable"}[args.kind]
    if not before.get(avail_key, True):
        print("  %s 现在不可领，退出" % label)
        return 0

    # 去掉两个最显眼的自动化指纹：
    #   --no-sandbox                                   无沙箱，bot 检测的经典特征
    #   --disable-blink-features=AutomationControlled  Chrome 会为它弹"不受支持的标记"横幅
    # patchright 默认会自己加上这两个，必须显式剔除。
    CLEAN_ARGS = ["--no-sandbox", "--disable-blink-features=AutomationControlled"]
    common = dict(headless=False, no_viewport=True,
                  ignore_default_args=CLEAN_ARGS)
    if ENGINE == "playwright":
        common.update(args=[], ignore_default_args=["--enable-automation"] + CLEAN_ARGS)

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(PROFILE, channel="chrome", **common)
        try:
            ctx.add_cookies(load_cookies())
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            page.goto(BASE + "/wallet", wait_until="domcontentloaded", timeout=60000)
            # SPA 首屏要拉 1.3MB JS，前面固定等 3 秒经常还停在「正在推开庙门……」。
            # 改成等账房的特征元素出现，再兜底多给几秒。
            try:
                page.wait_for_selector("text=供品与兑换", timeout=30000)
            except Exception:
                print("  等「供品与兑换」超时，再等 8 秒兜底")
                page.wait_for_timeout(8000)
            page.wait_for_timeout(1200)

            # 站点有「试炼失手次数过多」的冷却。冷却期内的任何领取点击都会
            # 继续计入失手，所以先读页面提示，命中就直接收手，绝不点。
            LOCK_WORDS = ("失手次数", "稍歇", "冷却中", "试炼失手")
            try:
                body = page.evaluate("() => document.body.textContent || ''")
            except Exception:
                body = ""
            hit = ["locked"] if _hourly_locked(body) else []
            if hit:
                print("  站点冷却中（%s），本轮不动手" % ",".join(hit))
                return 0

            btn = page.locator('button[aria-label*="%s"]' % label).filter(
                has_text=re.compile("领取"))
            n = btn.count()
            print("  找到 %d 个「%s 领取」按钮" % (n, label))
            if n == 0:
                # 兜底：任何文字是「领取」的按钮
                btn = page.locator('button:has-text("领取")')
                n = btn.count()
                print("  兜底选择器找到 %d 个" % n)
            if n == 0:
                print("  没有可点的领取按钮")
                page.screenshot(path=os.path.join(HERE, "gui_nobtn.png"))
                return 1

            if args.dry_run:
                print("  dry-run，不点")
                return 0

            target = btn.first
            target.scroll_into_view_if_needed()
            page.wait_for_timeout(500)
            target.click(timeout=15000)
            page.wait_for_timeout(3000)
            # 硬信号：点了却没弹挑战 = 服务端拒绝（失手过多）
            if CS is not None:
                _st = CS.grab(page)
                if not _st.get("ok"):
                    # 没有弹窗不一定是失败：冷却刚解除时点击会直接发放。
                    # 先查余额再下结论（实测 00:05 那次就是直接到账）。
                    page.wait_for_timeout(1500)
                    _cur = api_wallet()
                    if _cur and not _cur.get(avail_key, True):
                        print("  没有弹窗但钱已到账！赠金 %s" % _cur.get("bonusBalance"))
                        return 0
                    print("  点击后没有挑战弹窗，且余额未变 → 本轮放弃")
                    return 3
            print("  已点击，等 %d 秒…" % args.wait)
            page.wait_for_timeout(3000)

            # ---- 站点自研的「微试炼」 ----
            # 已支持 朱印归正 / 拂尘扫灰；解不了就换一题，最多换 3 次。
            if CS is not None:
                handled, kind = CS.solve_challenge(page, verbose=True)
                if not handled:
                    for attempt in range(0):   # 不换题：换题计入失手，4 次就能换来半小时冷却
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
                            print("  换题入口没了，放弃")
                            break
                        print("  换一题（第 %d 次）…" % (attempt + 1))
                        page.wait_for_timeout(2000)
                        try:
                            _b = page.evaluate("() => document.body.textContent || ''")
                        except Exception:
                            _b = ""
                        if _hourly_locked(_b):
                            print("  换题已触发冷却，停止")
                            break
                        handled, kind = CS.solve_challenge(page, verbose=True)
                        if handled:
                            break

            # patchright 的 profile 太新，CF 会给交互式验证框。
            # CDP 派发的鼠标事件 isTrusted=true，点它有机会过。
            clicked_cb = False
            for _ in range(6):
                page.wait_for_timeout(1500)
                try:
                    frame = page.frame_locator('iframe[src*="challenges.cloudflare.com"]')
                    if frame.locator('body').count() == 0:
                        continue
                    for inner in ('input[type="checkbox"]', '#challenge-stage', 'label'):
                        loc = frame.locator(inner)
                        if loc.count():
                            loc.first.click(timeout=4000, force=True)
                            print("  点了 Turnstile 里的 %s" % inner)
                            clicked_cb = True
                            break
                except Exception:
                    pass
                if clicked_cb:
                    break
            if not clicked_cb:
                print("  没看到 Turnstile 复选框（可能是静默验证）")

            deadline = time.time() + args.wait
            while time.time() < deadline:
                page.wait_for_timeout(1000)
                cur = api_wallet()
                if cur and not cur.get(avail_key, True):
                    print("  成功！赠金 %s / 铜板 %s"
                          % (cur.get("bonusBalance"), cur.get("copperBalance")))
                    page.screenshot(path=os.path.join(HERE, "gui_ok.png"))
                    return 0

            page.screenshot(path=os.path.join(HERE, "gui_timeout.png"))
            print("  %d 秒内没确认到领取成功，截图 gui_timeout.png" % args.wait)
            return 1
        finally:
            ctx.close()


if __name__ == "__main__":
    sys.exit(main())
