#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
修朱印归正的核心缺陷：对称性有 180° 周期，分不清「正立」和「倒立」。

164° 和 16° 的镜像差异一样小，但 164° 的猫脸是倒的。
加一个朝向判据：正立时「上部比下部宽」（耳朵在上、下巴在下）。
"""

P = "challenge_solver.py"
s = open(P, encoding="utf-8").read()

NEW_FN = '''def symmetry_deviation(img_bytes):
    """返回 (最正立的角度, 对称差异)。

    纯对称性有 180° 周期：转过 180° 后镜像差异同样小，但图案是倒的。
    所以先用对称性筛出候选，再用「上部比下部宽」挑出真正正立的那个。
    """
    im = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    arr = np.array(im)
    r, g, b = arr[:, :, 0].astype(int), arr[:, :, 1].astype(int), arr[:, :, 2].astype(int)
    mask = ((r > 120) & (r - g > 90) & (r - b > 90) & (b < 95))
    if mask.sum() < 150:
        mask = ((r > 100) & (r - g > 45) & (r - b > 45))
    if mask.sum() < 150:
        return None
    m8 = Image.fromarray((mask.astype(np.uint8)) * 255)

    cands = []
    for deg in range(0, 180, 2):
        rot = np.array(m8.rotate(-deg, resample=Image.BILINEAR, fillcolor=0))
        sym = float(np.abs(rot.astype(int) - np.fliplr(rot).astype(int)).mean())
        h = rot.shape[0] // 2
        top = float(rot[:h].sum())
        bot = float(rot[h:].sum())
        up = 1 if top > bot else 0
        cands.append((sym, deg, up, top, bot))

    cands.sort(key=lambda x: x[0])
    pool = cands[:max(3, len(cands) // 6)]        # 对称性最好的那一小撮
    upright = [c for c in pool if c[2] == 1]
    best = upright[0] if upright else pool[0]
    return float(best[1]), float(best[0])

'''

start = s.index("def symmetry_deviation(img_bytes):")
end = s.index("def grab(page):")
s = s[:start] + NEW_FN + "\n" + s[end:]
open(P, "w", encoding="utf-8").write(s)
print("symmetry_deviation now orientation-aware")
