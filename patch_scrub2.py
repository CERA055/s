#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scrub：从「找出【X】」提取目标名；识别不到就放弃（不瞎点），交给换题。"""

p = "challenge_solver.py"
s = open(p, encoding="utf-8").read()

# 1) 提取目标名
s = s.replace(
    '    target_name = (st.get("chips") or [None])[0]\n',
    '    raw_target = (st.get("chips") or [None])[0]\n'
    '    target_name = None\n'
    '    if raw_target:\n'
    '        _m = re.search(r"【(.+?)】", raw_target)\n'
    '        target_name = _m.group(1) if _m else raw_target.strip()\n', 1)

# 2) 识别不到就不点
s = s.replace(
    '    if pick is None and items:\n'
    '        # 兜底：目标没识别出来就点最大的那个\n'
    '        pick = max(items, key=lambda x: x["feat"]["area"])\n'
    '        if verbose:\n'
    '            print("    [scrub] 目标「%s」未识别，退而点最大物件 %s"\n'
    '                  % (target_name, pick["name"]))\n'
    '\n'
    '    if pick is None:\n'
    '        return False\n',
    '    if pick is None:\n'
    '        # 瞎点必然失手，宁可不点交给换题\n'
    '        if verbose:\n'
    '            print("    [scrub] 目标「%s」未识别，放弃（不点）" % target_name)\n'
    '        return False\n', 1)

# 3) 确保 re 已导入
if "\nimport re\n" not in s:
    s = s.replace("import os\n", "import os\nimport re\n", 1)

open(p, "w", encoding="utf-8").write(s)
print("patched scrub: extract target + no blind click")
