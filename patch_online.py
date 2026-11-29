#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
为「线上能用」做减法：

1. solve_challenge 只解两个已验证可靠的题型（朱印归正、投喂鱼干），
   拂尘扫灰/摇签寻吉直接返回 False —— 之前拂尘虽然能擦，但物件分类器
   会把 3 个东西都认成骰子，点错照样失手，还白烧 3 秒擦图时间。
2. solve_with_reroll 增加「换题是否真的生效」校验：换题后画卷/标题没变
   就认为换题失败，立刻收手，避免同一个题反复擦、反复换直到超时。
"""

P = "challenge_solver.py"
s = open(P, encoding="utf-8").read()

# ---------- 1) solve_challenge 收窄 ----------
old_dispatch = '''    if "投喂鱼干" in title or "喂投鱼干" in title:
        return solve_feed(page, verbose), "feed"
    if "拂尘扫灰" in title:
        return solve_scrub(page, verbose), "scrub"
    if "摇签寻吉" in title:'''
new_dispatch = '''    if "投喂鱼干" in title or "喂投鱼干" in title:
        return solve_feed(page, verbose), "feed"
    # 拂尘扫灰/摇签寻吉暂不尝试：物件分类器不稳，点错照样失手还浪费时间。
    # 直接交给上层换题，把 45 秒预算留给可靠的两种。
    if "拂尘扫灰" in title:
        if verbose:
            print("    [scrub] 暂不尝试（分类器不稳），直接换题")
        return False, "skip_scrub"
    if "摇签寻吉" in title:'''
if old_dispatch in s:
    s = s.replace(old_dispatch, new_dispatch, 1)
    print("dispatch narrowed")
else:
    print("dispatch anchor missing")

# ---------- 2) 换题生效校验 ----------
old_reroll = '''        page.wait_for_timeout(1900)
        after = _eyebrow(page)
        if verbose:
            print("    [reroll] 换题后关数: %s" % (after or "(弹窗已关)"))'''
new_reroll = '''        page.wait_for_timeout(1900)
        after = _eyebrow(page)
        st_after = grab(page)
        if verbose:
            print("    [reroll] 换题后: %s | %s"
                  % (after or "(弹窗已关)", (st_after.get("title") or "")[:20]))

        # 换题是否真的生效：标题和画卷都没变 = 没换成功，再点也没用
        if st_after.get("ok"):
            same_title = (st_after.get("title") or "") == title
            same_scene = (st_after.get("sceneSrc") or "") == (st.get("sceneSrc") or "")
            if same_title and same_scene:
                if verbose:
                    print("    [reroll] 换题未生效（题目和画卷都没变），停止重试")
                return False, "reroll_noeffect"'''
if old_reroll in s:
    s = s.replace(old_reroll, new_reroll, 1)
    print("reroll effectiveness check added")
else:
    print("reroll anchor missing")

open(P, "w", encoding="utf-8").write(s)
