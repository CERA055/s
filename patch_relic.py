#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""给 solve_relic 加失败素材保存：识别不出目标时把画卷和特征存下来，便于扩展分类器。"""

p = "challenge_solver.py"
s = open(p, encoding="utf-8").read()

old = (
    '        if not hit:\n'
    '            if verbose:\n'
    '                print("    [relic] 找不到「%s」，放弃" % want)\n'
    '            return False\n'
)
new = (
    '        if not hit:\n'
    '            if verbose:\n'
    '                print("    [relic] 找不到「%s」，放弃" % want)\n'
    '            try:\n'
    '                import time as _t\n'
    '                import json as _j\n'
    '                stamp = int(_t.time())\n'
    '                with open(os.path.join(HERE, "relic_fail_%d.png" % stamp), "wb") as _f:\n'
    '                    _f.write(png)\n'
    '                with open(os.path.join(HERE, "relic_fail_%d.json" % stamp), "w",\n'
    '                          encoding="utf-8") as _f:\n'
    '                    _j.dump({"chips": chips, "items": items}, _f,\n'
    '                            ensure_ascii=False, indent=2)\n'
    '                if verbose:\n'
    '                    print("    [relic] 已存素材 relic_fail_%d.*" % stamp)\n'
    '            except Exception:\n'
    '                pass\n'
    '            return False\n'
)

if old not in s:
    print("anchor not found")
else:
    s = s.replace(old, new, 1)
    open(p, "w", encoding="utf-8").write(s)
    print("patched solve_relic (save material on miss)")
