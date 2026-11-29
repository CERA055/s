#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
加 solve_with_reroll：遇到解不了的题型就在弹窗内点「换一题」重抽，
直到刷成朱印归正 / 拂尘扫灰 / 投喂鱼干 为止。

同时记录换题后 eyebrow 的关数（「第 X / 2 关」），用来判断换题是
"只换当前关" 还是 "整题从头开始"。
"""

P = "challenge_solver.py"
s = open(P, encoding="utf-8").read()

FN = '''
def _eyebrow(page):
    """读弹窗左上角那行「小猫神突击查岗 · 第 X / 2 关」。"""
    try:
        return page.evaluate("""() => {
          const d = document.querySelector('dialog[open]') || document.querySelector('[role="dialog"]');
          if (!d) return '';
          const eb = d.querySelector('.eyebrow');
          return eb ? eb.innerText.trim() : '';
        }""") or ""
    except Exception:
        return ""


def solve_with_reroll(page, verbose=True, max_reroll=8):
    """能解就解；解不了就在弹窗内换题重抽，直到刷出可解题型。

    返回 (ok, kind)。kind 里带上最后一次的关数，便于观察换题行为。
    """
    SOLVABLE = ("朱印归正", "拂尘扫灰", "投喂鱼干", "喂投鱼干")

    for attempt in range(max_reroll):
        st = grab(page)
        if not st.get("ok"):
            return False, "no_dialog"
        title = st.get("title") or ""
        stage = _eyebrow(page)
        if verbose:
            print("    [reroll %d] %s | %s" % (attempt, title.split("·")[0].strip(), stage))

        if any(k in title for k in SOLVABLE):
            ok, kind = solve_challenge(page, verbose)
            if verbose:
                print("    [reroll %d] 解题 -> %s %s" % (attempt, ok, kind))
            if ok:
                return True, kind
            # 解失败（比如时机没打准），落到下面继续换题

        # 换题
        acted = False
        for sel in ('.st-refresh-btn',
                    'button:has-text("换一题")',
                    'button:has-text("再来一题")'):
            loc = page.locator(sel)
            if loc.count():
                try:
                    loc.first.click(timeout=5000)
                    acted = True
                    break
                except Exception:
                    pass
        if not acted:
            if verbose:
                print("    [reroll] 没有换题入口，放弃")
            return False, "no_refresh"

        page.wait_for_timeout(1900)
        after = _eyebrow(page)
        if verbose:
            print("    [reroll] 换题后关数: %s" % (after or "(弹窗已关)"))

    return False, "max_reroll"

'''

anchor = "def solve_challenge(page, verbose=True):"
if "def solve_with_reroll(" in s:
    print("already present")
else:
    s = s.replace(anchor, FN.strip() + "\n\n\n" + anchor, 1)
    open(P, "w", encoding="utf-8").write(s)
    print("solve_with_reroll inserted")
