#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""给 relic_vision 加 compactness（轮廓复杂度）：猫爪多瓣→复杂，铜钱圆环→规整。"""

p = "relic_vision.py"
s = open(p, encoding="utf-8").read()

# 1) _features 计算 compactness
old = '    fill = area / float(bw * bh) if bw and bh else 0.0\n'
new = (
    '    fill = area / float(bw * bh) if bw and bh else 0.0\n'
    '\n'
    '    # 轮廓复杂度 = 周长^2 / (4*pi*面积)。正圆 ≈ 1，多瓣/锯齿越大。\n'
    '    import math as _math\n'
    '    mu8 = (m.astype(np.uint8)) * 255\n'
    '    cnts, _ = cv2.findContours(mu8, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)\n'
    '    if cnts and area:\n'
    '        c = max(cnts, key=cv2.contourArea)\n'
    '        per = cv2.arcLength(c, True)\n'
    '        compact = (per * per) / (4.0 * _math.pi * area)\n'
    '    else:\n'
    '        compact = 99.0\n'
)
assert old in s
s = s.replace(old, new, 1)

# 2) 放进返回字典
s = s.replace('"fill": round(float(fill), 3),',
              '"fill": round(float(fill), 3),\n        "compact": round(float(compact), 3),', 1)

# 3) 调整 classify：先用 compactness 区分猫爪与圆环
s = s.replace(
    '    # 铜钱：圆环，填充率低、接近正方\n'
    '    if fill < 0.60 and 0.85 <= asp <= 1.20 and white < 0.05:\n'
    '        return "铜钱"',
    '    # 猫爪：轮廓复杂（多瓣），优先判掉，避免被当成铜钱\n'
    '    if f.get("compact", 0) >= 1.9 and fill < 0.72:\n'
    '        return "猫爪"\n'
    '    # 铜钱：圆环，轮廓规整 + 填充率低\n'
    '    if fill < 0.62 and 0.85 <= asp <= 1.20 and white < 0.05:\n'
    '        return "铜钱"', 1)

# 4) verbose 输出带上 compact
s = s.replace('f["fill"], f["val"], f["white"]))',
              'f["fill"], f["val"], f["white"]))\n'
              '            print("           compact=%.2f" % f.get("compact", 0))', 1)

# 5) 修掉上一步可能引入的重复括号（保持简单：重建那两行）
s = s.replace(
    '                     f["aspect"], f["taper"], f.get("waist", 1.0),\n'
    '                     f["fill"], f["val"], f["white"]))\n'
    '            print("           compact=%.2f" % f.get("compact", 0))',
    '                     f["aspect"], f["taper"], f.get("waist", 1.0),\n'
    '                     f["fill"], f["val"], f["white"], f.get("compact", 0)))', 1)

open(p, "w", encoding="utf-8").write(s)
print("patched compactness")
