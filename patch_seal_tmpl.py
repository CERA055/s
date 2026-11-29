#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
把朱印归正的角度算法从「对称性」换成「模板匹配」。

对称性方法根因错误：这不是对称图形，是侧脸猫头，镜像差异最优点
跟视觉正立完全无关。

现在用用户确认过的真值（原图顺时针 120° 为正立）生成模板
seal_upright_template.png，再对候选角度逐一旋转 + IoU 比对。
实测误差 ≤1°（步长 2°）。
"""

P = "challenge_solver.py"
s = open(P, encoding="utf-8").read()

NEW = '''import cv2 as _cv2

TEMPLATE_PATH = os.path.join(HERE, "seal_upright_template.png")
_TEMPLATE_MASK = None


def _red_mask_img(im):
    """取最大红色连通块（猫头本体），排除棕色外圈与背景。"""
    a = np.array(im.convert("RGB")).astype(int)
    r, g, b = a[:, :, 0], a[:, :, 1], a[:, :, 2]
    m = ((r > 110) & (r - g > 80) & (r - b > 80) & (b < 100)).astype(np.uint8)
    n, lab, stats, _ = _cv2.connectedComponentsWithStats(m, 8)
    if n > 1:
        i = 1 + int(np.argmax(stats[1:, _cv2.CC_STAT_AREA]))
        m = (lab == i).astype(np.uint8)
    return m


def _load_template():
    global _TEMPLATE_MASK
    if _TEMPLATE_MASK is None:
        if not os.path.exists(TEMPLATE_PATH):
            return None
        _TEMPLATE_MASK = _red_mask_img(Image.open(TEMPLATE_PATH).convert("RGB"))
    return _TEMPLATE_MASK


def symmetry_deviation(img_bytes, step=2):
    """返回 (需要顺时针旋转的角度, 1-IoU)。

    名称沿用旧的调用方，但实现已换成模板匹配 —— 与正立模板 IoU 最高者即答案。
    """
    tmpl = _load_template()
    if tmpl is None:
        return None
    try:
        im = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    except Exception:
        return None

    best = (1e9, 0)
    for deg in range(0, 360, step):
        rot = _red_mask_img(im.rotate(-deg, resample=Image.BICUBIC,
                                     fillcolor=(240, 235, 220)))
        inter = int((rot & tmpl).sum())
        union = int((rot | tmpl).sum())
        iou = (inter / union) if union else 0.0
        score = 1.0 - iou
        if score < best[0]:
            best = (score, deg)
    # 在最优附近细化 1°
    lo = max(0, best[1] - step)
    for deg in range(lo, lo + 2 * step + 1):
        d = deg % 360
        rot = _red_mask_img(im.rotate(-d, resample=Image.BICUBIC,
                                     fillcolor=(240, 235, 220)))
        inter = int((rot & tmpl).sum())
        union = int((rot | tmpl).sum())
        iou = (inter / union) if union else 0.0
        if 1.0 - iou < best[0]:
            best = (1.0 - iou, d)
    return float(best[1]), float(best[0])

'''

start = s.index("def symmetry_deviation(img_bytes):")
end = s.index("def grab(page):")
s = s[:start] + NEW + "\n" + s[end:]
open(P, "w", encoding="utf-8").write(s)
print("symmetry_deviation -> template matching")
