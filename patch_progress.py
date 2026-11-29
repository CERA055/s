#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
统一成功判据：所有 solver 都必须证明「关卡真的前进了」才算过。

之前 solve_scrub / solve_feed 都直接 return True，上层于是以为成功、不换题，
结果整轮白跑。改法：
  - 记录进入时的 (关号, 总关数)
  - 完成后重新读：关号变大，或弹窗消失 → 成功
"""

P = "challenge_solver.py"
s = open(P, encoding="utf-8").read()

HELPER = '''
def _stage(page):
    """返回 (当前关, 总关数)，读不到就当 (0, 0)。"""
    eb = _eyebrow(page)
    m = re.search(r"第\\s*(\\d+)\\s*/\\s*(\\d+)", eb)
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


def _dialog_open(page):
    try:
        return bool(page.evaluate(
            "() => !!(document.querySelector('dialog[open]') || document.querySelector('[role=\\"dialog\\"]'))"))
    except Exception:
        return False


def _progressed(page, before_stage, wait_ms=1200):
    """弹窗关掉，或者关号比之前大，才算这一关过了。"""
    page.wait_for_timeout(wait_ms)
    if not _dialog_open(page):
        return True
    now = _stage(page)
    return now[0] > before_stage[0]
'''

if "def _stage(page):" not in s:
    anchor = "def _eyebrow(page):"
    s = s.replace(anchor, HELPER.strip() + "\n\n\n" + anchor, 1)
    print("helpers inserted")

# ---- solve_scrub：结尾处验证 ----
old_scrub = '''    page.evaluate(CLICK_JS, {"pts": [[pick["cx"], pick["cy"]]],
                             "w": RELIC_SCENE_W, "h": RELIC_SCENE_H})
    if verbose:
        print("    [scrub] 已点击 %s @ (%d,%d)" % (pick["name"], pick["cx"], pick["cy"]))
    page.wait_for_timeout(900)
    return True'''
new_scrub = '''    before = _stage(page)
    page.evaluate(CLICK_JS, {"pts": [[pick["cx"], pick["cy"]]],
                             "w": RELIC_SCENE_W, "h": RELIC_SCENE_H})
    if verbose:
        print("    [scrub] 已点击 %s @ (%d,%d)" % (pick["name"], pick["cx"], pick["cy"]))
    ok = _progressed(page, before)
    if verbose:
        print("    [scrub] 是否过关: %s" % ok)
    return ok'''
if old_scrub in s:
    s = s.replace(old_scrub, new_scrub, 1)
    print("solve_scrub now verifies")
else:
    print("solve_scrub anchor missing")

# ---- solve_feed：第一关点击后验证 ----
old_feed = '''        bp = res.get("btn")
        if bp:
            try:
                page.mouse.move(bp[0], bp[1])
                page.mouse.down()
                page.wait_for_timeout(30)
                page.mouse.up()'''
new_feed = '''        _before_stage = _stage(page)
        bp = res.get("btn")
        if bp:
            try:
                page.mouse.move(bp[0], bp[1])
                page.mouse.down()
                page.wait_for_timeout(30)
                page.mouse.up()'''
if old_feed in s:
    s = s.replace(old_feed, new_feed, 1)
    print("solve_feed records stage")

old_feed2 = '''        if not nxt or not nxt.get("hasCanvas"):
            # 本关过了；题目可能还有下一关（不同题型），交回分发器继续
            if nxt and nxt.get("title"):'''
new_feed2 = '''        if not nxt or not nxt.get("hasCanvas"):
            # 先确认这一关真的推进了
            if not nxt:
                return True                      # 弹窗都关了，整题完成
            if _stage(page)[0] <= _before_stage[0]:
                if verbose:
                    print("    [feed] 关数没变，判定失败")
                return False
            # 题目还有下一关（不同题型），交回分发器继续
            if nxt and nxt.get("title"):'''
if old_feed2 in s:
    s = s.replace(old_feed2, new_feed2, 1)
    print("solve_feed verifies stage progress")

open(P, "w", encoding="utf-8").write(s)
