#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
按站点自己给出的冷却时间重试，直到领取成功。

站点会在领取失败后显示：
    整点补给冷却中，还有 42 分钟
    每日签到冷却中，还有 7 小时 39 分钟

这份时间是权威的重试时刻。于是流程变成：
    尝试领取 → 失败 → 解析「还有 X」→ 睡到那个时刻 → 再试 → 直到成功或超出预算

GitHub Actions 单个 job 上限 6 小时，所以总预算设 330 分钟留出余量。
"""

import os
import re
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
BASE = "https://casino.soliumbra.com"

sys.path.insert(0, HERE)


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


def parse_cooldown(text, label):
    """解析「<label>冷却中，还有 X 分钟 / X 小时 Y 分钟」，返回秒数或 None。

    注意只认「冷却中，还有」这个结构，避免误匹配「4 小时一次」这类说明文字。
    """
    if not text:
        return None

    # 失手后的真实提示（在挑战弹窗内部）：
    #   试炼失手次数过多，还需歇息 4 分 59 秒。
    m = re.search(r'还需歇息\s*(\d+)\s*分\s*(\d+)\s*秒', text)
    if m:
        return int(m.group(1)) * 60 + int(m.group(2))
    m = re.search(r'还需歇息\s*(\d+)\s*分', text)
    if m:
        return int(m.group(1)) * 60
    m = re.search(r'还需歇息\s*(\d+)\s*秒', text)
    if m:
        return int(m.group(1))

    i = text.find(label)
    if i < 0:
        return None
    seg = text[i:i + 120]
    m = re.search(r"冷却中[，,]\s*还有\s*(\d+)\s*小时\s*(\d+)\s*分钟", seg)
    if m:
        return int(m.group(1)) * 3600 + int(m.group(2)) * 60
    m = re.search(r"冷却中[，,]\s*还有\s*(\d+)\s*分钟", seg)
    if m:
        return int(m.group(1)) * 60
    m = re.search(r"冷却中[，,]\s*还有\s*(\d+)\s*秒", seg)
    if m:
        return int(m.group(1))
    m = re.search(r"冷却中[，,]\s*还有\s*(\d+)\s*小时", seg)
    if m:
        return int(m.group(1)) * 3600
    return None


def body_text(page):
    """页面主体 + 挑战弹窗内的文本一起取。

    「试炼失手次数过多，还需歇息 X」这条提示只存在于弹窗里。
    """
    try:
        return page.evaluate("""() => {
          let t = document.body.textContent || '';
          const d = document.querySelector('dialog[open]') || document.querySelector('[role="dialog"]');
          if (d) t += ' ' + (d.textContent || '');
          return t;
        }""")
    except Exception:
        return ""


def wallet(page):
    try:
        r = page.request.get(BASE + "/api/wallet", timeout=15000)
        return (r.json() or {}).get("wallet") or {}
    except Exception:
        return {}


def open_wallet(page):
    page.goto(BASE + "/wallet", wait_until="domcontentloaded", timeout=60000)
    try:
        page.wait_for_selector("text=供品与兑换", timeout=25000)
    except Exception:
        page.wait_for_timeout(6000)
    page.wait_for_timeout(1200)


def try_claim(page, label, avail_key, wait_sec=45, verbose=True):
    """尝试领一次。返回 (是否成功, 冷却秒数或 None)。"""
    import challenge_solver as CS

    before = wallet(page)
    if not before.get(avail_key, True):
        if verbose:
            print("  %s 已领或不可领，跳过" % label)
        return True, None

    btn = page.locator('button[aria-label*="%s"]' % label).filter(has_text="领取")
    if btn.count() == 0:
        btn = page.locator('button:has-text("领取")')
    if btn.count() == 0:
        if verbose:
            print("  %s 找不到领取按钮" % label)
        return False, parse_cooldown(body_text(page), label)

    if verbose:
        print("  点击 %s 领取…" % label)
    try:
        btn.first.click(timeout=15000)
    except Exception as e:
        print("  点击失败:", e)
        return False, None
    page.wait_for_timeout(3000)

    st = CS.grab(page)
    if not st.get("ok"):
        # 没弹窗：可能是冷却刚解除直接发放，也可能真的失败
        page.wait_for_timeout(1500)
        cur = wallet(page)
        if cur and not cur.get(avail_key, True):
            print("  没弹窗但已到账！赠金 %s" % cur.get("bonusBalance"))
            return True, None
        cd = parse_cooldown(body_text(page), label)
        print("  没弹窗且余额未变（冷却 %s 秒）" % cd)
        return False, cd

    handled, kind = CS.solve_challenge(page, verbose=True)
    print("  解题: %s %s" % (handled, kind))

    deadline = time.time() + wait_sec
    while time.time() < deadline:
        page.wait_for_timeout(1000)
        cur = wallet(page)
        if cur and not cur.get(avail_key, True):
            print("  成功！赠金 %s" % cur.get("bonusBalance"))
            return True, None

    txt = body_text(page)
    cd = parse_cooldown(txt, label)
    if cd:
        m = re.search(r'还需歇息\s*(\d+)\s*分?\s*(\d+)?\s*秒?', txt)
        print("  站点提示：还需歇息 %s" % (m.group(0) if m else cd))
    print("  %d 秒内未成功（冷却 %s 秒）" % (wait_sec, cd))

    # 弹窗里的「先收起」不点掉会挡住后面的操作
    for sel in ('button:has-text("先收起")', 'button:has-text("收起")',
                'button.wallet-dialog-close'):
        loc = page.locator(sel)
        if loc.count():
            try:
                loc.first.click(timeout=3000)
                print("  已点「先收起」关闭弹窗")
                page.wait_for_timeout(600)
                break
            except Exception:
                pass
    return False, cd


def main(kinds=("hourly", "daily"), budget_min=330):
    LABELS = {"daily": "每日签到", "hourly": "整点补给"}
    AVAIL = {"daily": "dailyAvailable", "hourly": "hourlyAvailable"}
    deadline = time.time() + budget_min * 60

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            PROFILE, channel="chrome", headless=False, no_viewport=True,
            ignore_default_args=["--no-sandbox",
                                 "--disable-blink-features=AutomationControlled"])
        ctx.add_cookies(load_cookies())
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        open_wallet(page)

        pending = {k: True for k in kinds}
        round_no = 0
        while pending and time.time() < deadline:
            round_no += 1
            print("\n=== 第 %d 轮 %s ===" % (round_no, time.strftime("%H:%M:%S")))
            waits = []
            for k in list(pending):
                label = LABELS[k]
                ok, cd = try_claim(page, label, AVAIL[k])
                if ok:
                    pending.pop(k, None)
                elif cd:
                    waits.append(cd)
                else:
                    waits.append(300)      # 没解析到就按 5 分钟兜底
                open_wallet(page)

            if not pending:
                break
            sleep_s = min(waits) + 20 if waits else 300
            sleep_s = min(sleep_s, max(0, deadline - time.time()))
            if sleep_s <= 0:
                break
            print("\n等 %d 分 %d 秒后重试…" % (sleep_s // 60, sleep_s % 60))
            page.wait_for_timeout(int(sleep_s * 1000))
            open_wallet(page)

        print("\n结束。未完成:", list(pending) if pending else "无")
        ctx.close()
        return 0 if not pending else 1


if __name__ == "__main__":
    ks = sys.argv[1].split(",") if len(sys.argv) > 1 else ["hourly", "daily"]
    sys.exit(main(tuple(ks)))
