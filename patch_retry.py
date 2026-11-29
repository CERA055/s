#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""取消换题次数上限（3 -> 20），但换题过程中一旦检测到冷却就立刻停。"""

import re

files = ("gui_claim.py", "test_challenge.py")
for p in files:
    s = open(p, encoding="utf-8").read()
    before = s

    # 1) 放开次数
    s = s.replace("for attempt in range(3):", "for attempt in range(20):")

    # 2) 每次换题后检查冷却，锁定就停
    s = s.replace(
        '                print("  换一题（第 %d 次）…" % (attempt + 1))\n'
        '                page.wait_for_timeout(2000)\n',
        '                print("  换一题（第 %d 次）…" % (attempt + 1))\n'
        '                page.wait_for_timeout(2000)\n'
        '                try:\n'
        '                    _b = page.locator("body").inner_text(timeout=4000)\n'
        '                except Exception:\n'
        '                    _b = ""\n'
        '                if _hourly_locked(_b):\n'
        '                    print("  换题已触发冷却，停止")\n'
        '                    break\n')

    if s != before:
        open(p, "w", encoding="utf-8").write(s)
        print(p, "patched (retry limit lifted)")
    else:
        print(p, "no change")
