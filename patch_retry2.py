#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""给 gui_claim 的换题循环补上冷却检测（缩进是 24 空格）。"""

p = "gui_claim.py"
s = open(p, encoding="utf-8").read()

old = (
    '                        print("  换一题（第 %d 次）…" % (attempt + 1))\n'
    '                        page.wait_for_timeout(2000)\n'
)
new = (
    '                        print("  换一题（第 %d 次）…" % (attempt + 1))\n'
    '                        page.wait_for_timeout(2000)\n'
    '                        try:\n'
    '                            _b = page.locator("body").inner_text(timeout=4000)\n'
    '                        except Exception:\n'
    '                            _b = ""\n'
    '                        if _hourly_locked(_b):\n'
    '                            print("  换题已触发冷却，停止")\n'
    '                            break\n'
)

if old not in s:
    print("anchor not found")
else:
    s = s.replace(old, new, 1)
    open(p, "w", encoding="utf-8").write(s)
    print("patched gui_claim cooldown guard in retry loop")
