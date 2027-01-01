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

import contextlib
import io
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

from attempt_log import Recorder, explain  # noqa: E402

# 从 solver 的 verbose 输出里挑出能说明"做了什么 + 为什么失败"的行
_TRACE_PATTERNS = (
    r"\[challenge\] 题型",
    r"\[reroll",
    r"\[seal\]",
    r"\[feed\]",
    r"\[scrub\]",
    r"\[relic\]",
    r"解题 ->",
    r"换题后",
)


def run_solver(rec, fn, *args, **kwargs):
    """跑解题器，同时把它的动作序列喂给 rec.trace。

    用 tee 方式：既不打断原有 stdout（GitHub 日志照常可读），
    又把关键行提取成结构化轨迹，避免侵入 challenge_solver 内部。
    """
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            result = fn(*args, **kwargs)
    except Exception as e:
        out = buf.getvalue()
        for line in out.splitlines():
            s = line.strip()
            if s:
                rec.step(s)
        rec.step("解题器抛异常: %s: %s" % (type(e).__name__, e))
        raise
    out = buf.getvalue()
    print(out, end="")                       # 原样回放到日志
    for line in out.splitlines():
        s = line.strip()
        if not s:
            continue
        if any(re.search(p, s) for p in _TRACE_PATTERNS):
            rec.step(s)
    return result


def classify_failure(trace, kind_hint=""):
    """根据解题器轨迹推断失败原因（返回 attempt_log.REASONS 的 key）。"""
    joined = " | ".join(trace)
    # 换题相关优先判断：它们解释了"为什么最终没解成"
    if "换题未生效" in joined:
        return "reroll_noeffect"
    if "没有换题入口" in joined:
        return "reroll_exhausted"
    if "拖动没生效" in joined or "aria-valuenow 未变" in joined:
        return "seal_drag_dead"
    if "测不出角度" in joined:
        return "seal_no_angle"
    if "松手后" in joined and "gone': False" in joined:
        return "seal_failed"
    if "no canvas" in joined or "没有画卷" in joined or "拿不到画卷" in joined:
        return "feed_no_canvas"
    if "[feed]" in joined and "timeout" in joined:
        return "feed_failed"
    if "暂不尝试" in joined or "skip_scrub" in joined:
        return "scrub_skipped"
    if "分类不稳" in joined or "relic_skip" in joined:
        return "relic_skipped"
    if "max_reroll" in joined:
        return "reroll_exhausted"
    if "[seal]" in joined:
        return "seal_failed"
    if "[feed]" in joined:
        return "feed_failed"
    if kind_hint:
        return "unsupported_type"
    return "timeout"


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


def wallet_status(page):
    """返回 (wallet 字典, HTTP 状态码)。401 = 登录态失效。"""
    try:
        r = page.request.get(BASE + "/api/wallet", timeout=15000)
        st = r.status
        try:
            j = r.json()
        except Exception:
            j = {}
        if not isinstance(j, dict):
            j = {}
        w = j.get("wallet")
        return (w if isinstance(w, dict) else {}), st
    except Exception:
        return {}, 0


def wallet(page):
    return wallet_status(page)[0]


def open_wallet(page):
    page.goto(BASE + "/wallet", wait_until="domcontentloaded", timeout=60000)
    try:
        page.wait_for_selector("text=供品与兑换", timeout=25000)
    except Exception:
        page.wait_for_timeout(6000)
    page.wait_for_timeout(1200)


def try_claim(page, label, avail_key, wait_sec=45, verbose=True, rec=None):
    """尝试领一次。返回 (是否成功, 冷却秒数或 None)。"""
    import challenge_solver as CS

    def step(msg):
        if rec is not None:
            rec.step(msg)
        if verbose:
            print("  " + msg)

    def done(ok, reason, cooldown=None, cur=None):
        if rec is not None:
            rec.end("success" if ok else "fail", reason, cooldown,
                    (cur or {}).get("bonusBalance"))
        return ok, cooldown

    before, st = wallet_status(page)
    if st == 401:
        step("登录态失效：/api/wallet 返回 401，S_COOKIE 已过期")
        return done(False, "auth_expired", None, None)
    if not before.get(avail_key, True):
        step("%s 已领或不可领，跳过" % label)
        return done(True, "already", cur=before)

    btn = page.locator('button[aria-label*="%s"]' % label).filter(has_text="领取")
    if btn.count() == 0:
        btn = page.locator('button:has-text("领取")')
    if btn.count() == 0:
        step("%s 找不到领取按钮" % label)
        cd = parse_cooldown(body_text(page), label)
        return done(False, "no_button", cd, before)

    step("点击 %s 领取" % label)
    try:
        btn.first.click(timeout=15000)
    except Exception as e:
        step("点击抛异常: %s" % e)
        return done(False, "click_error", None, before)
    page.wait_for_timeout(3000)

    st = CS.grab(page)
    if not st.get("ok"):
        # 没弹窗：可能是冷却刚解除直接发放，也可能真的失败
        step("点击后无挑战弹窗，复查余额")
        page.wait_for_timeout(1500)
        cur = wallet(page)
        if cur and not cur.get(avail_key, True):
            step("无弹窗但已到账，赠金 %s" % cur.get("bonusBalance"))
            return done(True, "success", None, cur)
        cd = parse_cooldown(body_text(page), label)
        step("余额未变（冷却 %s 秒），判定失败" % cd)
        return done(False, "no_dialog", cd, cur or before)

    step("弹窗出现: %s" % (st.get("title") or "")[:24])
    try:
        handled, kind = run_solver(rec, CS.solve_with_reroll, page,
                                   verbose=True, max_reroll=12)
    except Exception as e:
        step("解题器异常: %s" % e)
        txt = body_text(page)
        cd = parse_cooldown(txt, label)
        return done(False, "solver_exception", cd, before)
    step("解题返回: handled=%s kind=%s" % (handled, kind))

    # 解题器自己都说没解成，就没必要再干等满 45 秒——
    # 只需几秒确认它不是"无弹窗直接到账"那种情况。
    # 这一步以前照等 45 秒，是一轮 run 拖到 2.5 小时的主因。
    effective_wait = wait_sec if handled else min(6, wait_sec)

    deadline = time.time() + effective_wait
    while time.time() < deadline:
        page.wait_for_timeout(1000)
        cur = wallet(page)
        if cur and not cur.get(avail_key, True):
            step("确认到账！赠金 %s" % cur.get("bonusBalance"))
            return done(True, "success", None, cur)

    txt = body_text(page)
    cd = parse_cooldown(txt, label)
    if cd:
        m = re.search(r'还需歇息\s*(\d+)\s*分?\s*(\d+)?\s*秒?', txt)
        step("站点提示：%s" % (m.group(0) if m else ("冷却 %d 秒" % cd)))

    # 弹窗里的「先收起」不点掉会挡住后面的操作
    for sel in ('button:has-text("先收起")', 'button:has-text("收起")',
                'button.wallet-dialog-close'):
        loc = page.locator(sel)
        if loc.count():
            try:
                loc.first.click(timeout=3000)
                step("点「先收起」关闭弹窗")
                page.wait_for_timeout(600)
                break
            except Exception:
                pass

    trace = rec.records[-1]["trace"] if (rec and rec.records) else []
    reason = cd and "cooldown" or classify_failure(trace, str(kind))
    step("%.0f 秒内未确认成功，失败原因=%s(%s)"
         % (effective_wait, reason, explain(reason)))
    return done(False, reason, cd, before)


def main(kinds=("hourly", "daily"), budget_min=25):
    """budget 25 分钟：hourly 每小时刷新，一次 run 没必要跑几小时。

    之前给 330 分钟，结果单次 run 跑了 2 小时（10:05Z→12:08Z），
    把后面几个小时的 cron 全卡成 pending，11:05Z 直接被取消。
    25 分钟内足够试 4~5 次，剩下的交给下一个 cron。
    """
    LABELS = {"daily": "每日签到", "hourly": "整点补给"}
    AVAIL = {"daily": "dailyAvailable", "hourly": "hourlyAvailable"}
    deadline = time.time() + budget_min * 60
    rec = Recorder(os.path.join(HERE, "attempts.json"))

    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            PROFILE, channel="chrome", headless=False, no_viewport=True,
            ignore_default_args=["--no-sandbox",
                                 "--disable-blink-features=AutomationControlled"])
        ctx.add_cookies(load_cookies())
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        open_wallet(page)

        pending = {k: True for k in kinds}
        auth_dead = False
        round_no = 0
        while pending and time.time() < deadline:
            round_no += 1
            print("\n=== 第 %d 轮 %s ===" % (round_no, time.strftime("%H:%M:%S")))
            waits = []
            for k in list(pending):
                label = LABELS[k]
                rec.begin(k, label)
                try:
                    ok, cd = try_claim(page, label, AVAIL[k], rec=rec)
                except Exception as e:
                    print("  本轮异常: %s" % e)
                    rec.step("外层异常: %s: %s" % (type(e).__name__, e))
                    rec.end("fail", "solver_exception", None, None)
                    ok, cd = False, None
                if ok:
                    pending.pop(k, None)
                elif cd:
                    waits.append(cd)
                elif rec.records and rec.records[-1].get("reason") == "auth_expired":
                    auth_dead = True
                    break
                else:
                    waits.append(300)      # 没解析到就按 5 分钟兜底
                open_wallet(page)

            if auth_dead:
                print("\n登录态失效：S_COOKIE 已过期（/api/wallet 401）。"
                      "重新登录并更新 Secret 后再跑。")
                break
            if not pending:
                break
            sleep_s = min(waits) + 20 if waits else 300
            sleep_s = min(sleep_s, max(0, deadline - time.time()))
            if sleep_s <= 0:
                break
            print("\n等 %d 分 %d 秒后重试…" % (sleep_s // 60, sleep_s % 60))
            # 等待期间页面可能被关掉（浏览器崩溃/被外部关闭），用 time.sleep 而不是
            # page.wait_for_timeout，避免直接抛 TargetClosedError 让整轮中断。
            time.sleep(sleep_s)
            try:
                open_wallet(page)
            except Exception as e:
                print("  等待后页面不可用（%s），重建" % type(e).__name__)
                try:
                    page = ctx.new_page()
                    open_wallet(page)
                except Exception as e2:
                    print("  重建失败，结束本轮:", e2)
                    break

        print("\n结束。未完成:", list(pending) if pending else "无")
        rec.summary()
        ctx.close()
        if auth_dead:
            return 2
        return 0 if not pending else 1


if __name__ == "__main__":
    ks = sys.argv[1].split(",") if len(sys.argv) > 1 else ["hourly", "daily"]
    sys.exit(main(tuple(ks)))
