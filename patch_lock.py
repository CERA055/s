#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
修冷却检测：改用 document.body.textContent 并按「整点补给 → 救济金」区间截取。
inner_text() 在这站上会漏掉「没领到：试炼失手次数过多」那一行。
"""

import re

FILES = ("challenge_solver.py", "gui_claim.py", "test_challenge.py", "hunt_feed.py")

# 新版检测函数：接受整段 textContent
NEW_FN = '''def _hourly_locked(text):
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
'''

for p in FILES:
    try:
        s = open(p, encoding="utf-8").read()
    except FileNotFoundError:
        continue
    before = s

    # 替换已有函数
    if "def _hourly_locked(" in s:
        s = re.sub(r'def _hourly_locked\(.*?\n(?=\n\n|\ndef )', NEW_FN + "\n", s, count=1, flags=re.S)
    else:
        # 没有就插到 BASE 之后
        anchor = 'BASE = "https://casino.soliumbra.com"'
        if anchor in s:
            s = s.replace(anchor, anchor + "\n\n" + NEW_FN, 1)

    # 调用点统一用 textContent
    s = s.replace('body = page.locator("body").inner_text(timeout=5000)',
                  'body = page.evaluate("() => document.body.textContent || \'\'")')
    s = s.replace('body = page.locator("body").inner_text(timeout=4000)',
                  'body = page.evaluate("() => document.body.textContent || \'\'")')
    s = s.replace('_b = page.locator("body").inner_text(timeout=4000)',
                  '_b = page.evaluate("() => document.body.textContent || \'\'")')
    s = s.replace('b = page.locator("body").inner_text(timeout=4000)',
                  'b = page.evaluate("() => document.body.textContent || \'\'")')

    if s != before:
        open(p, "w", encoding="utf-8").write(s)
        print(p, "patched")
    else:
        print(p, "no change")
