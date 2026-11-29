#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""给 relic_vision 加 waist（腰部收窄比）并重排分类规则。"""

p = "relic_vision.py"
s = open(p, encoding="utf-8").read()

# 1) _features 里补 waist
old_taper_end = '    taper = (bot_w / float(top_w)) if top_w else 0.0\n'
new_taper_end = (
    '    taper = (bot_w / float(top_w)) if top_w else 0.0\n'
    '\n'
    '    # 腰部比：中间 1/3 最窄行宽 / 整体最大行宽。葫芦收腰，铜铃不收。\n'
    '    waist = 1.0\n'
    '    if len(idx) >= 6:\n'
    '        hgt2 = int(idx.max() - idx.min() + 1)\n'
    '        mid0 = int(idx.min()) + hgt2 // 3\n'
    '        mid1 = int(idx.max()) - hgt2 // 3\n'
    '        if mid1 > mid0:\n'
    '            mid_w = maxrun(mid0, mid1)\n'
    '            waist = (mid_w / float(bw)) if bw else 1.0\n'
)
assert old_taper_end in s
s = s.replace(old_taper_end, new_taper_end, 1)

# 2) 把 waist 塞进返回字典
s = s.replace('"taper": round(float(taper), 3),',
              '"taper": round(float(taper), 3),\n        "waist": round(float(waist), 3),', 1)

# 3) 重写 classify
import re
new_classify = '''def classify(f):
    if f is None:
        return None
    asp, val = f["aspect"], f["val"]
    white, taper, fill = f["white"], f["taper"], f["fill"]
    waist = f.get("waist", 1.0)

    # 骰子：白点 + 接近方形（绿底白点也算）
    if white > 0.05 and 0.80 <= asp <= 1.30:
        return "骰子"
    # 鱼干：扁长
    if asp >= 1.25:
        return "鱼干"
    # 葫芦：收腰（中间明显窄于两端）
    if waist < 0.72 and asp < 0.98:
        return "葫芦"
    # 铜钱：圆环，填充率低、接近正方
    if fill < 0.60 and 0.85 <= asp <= 1.20 and white < 0.05:
        return "铜钱"
    # 铜铃：平滑上窄下宽
    if taper >= 1.50:
        return "铜铃"
    # 令牌：方形高填充 + 偏绿
    if fill > 0.72 and 0.80 <= asp <= 1.25 and f["green"] > 0.40:
        return "令牌"
    return "猫爪"

'''
s = re.sub(r'def classify\(f\):.*?(?=\ndef |\Z)', new_classify, s, flags=re.S)

# 4) verbose 里带上 waist
s = s.replace('f["taper"], f["fill"], f["val"], f["white"])',
              'f["taper"], f["fill"], f["val"], f["white"])\n'
              '            print("           waist=%.2f" % f.get("waist", 1.0))', 1)

open(p, "w", encoding="utf-8").write(s)
print("patched relic_vision (waist + new rules)")
