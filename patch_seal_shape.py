#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
把朱印归正的角度算法换成「纯形状模板匹配」。

关键认知（用户确认后）：
  1. 真实 canvas 是 128x128，印章铺满，不是截图里那种带留白的 370x270
  2. 每局配色随机翻转（红猫头浅底 / 浅猫头深棕底都出现过）
  3. 猫头造型固定：尖角是耳朵（朝上）、圆的是下巴（朝下）

所以要比的是「形状」：Otsu 二值化 + 圆形裁切 + 双极性自适应，
再对 360° 枚举求 IoU。派生图自洽验证 7/7 命中，误差 0°。
"""

P = "challenge_solver.py"
s = open(P, encoding="utf-8").read()

start = s.index("import cv2 as _cv2")
end = s.index("def grab(page):")

NEW = '''import cv2 as _cv2

TEMPLATE_PATH = os.path.join(HERE, "seal_tmpl_real.png")
_TEMPLATE_MASK = None


def _shape_mask(im):
    """把图像压成"纯形状"二值掩码，与配色无关。

    - 灰度 + Otsu：自动分前景/背景
    - 圆形裁切：只保留中间 44% 半径内，丢掉外圈装饰
    - 双极性自适应：配色每局会翻转，取面积较小的那块当主体
    """
    a = np.array(im.convert("L"))
    _, bw = _cv2.threshold(a, 0, 255, _cv2.THRESH_BINARY + _cv2.THRESH_OTSU)
    h, w = bw.shape
    yy, xx = np.mgrid[0:h, 0:w]
    cy, cx = h / 2.0, w / 2.0
    r = min(h, w) * 0.44
    inside = ((yy - cy) ** 2 + (xx - cx) ** 2) <= r * r
    bw = np.where(inside, bw, 255).astype(np.uint8)
    m = (bw > 127).astype(np.uint8)
    if m.sum() > m.size * 0.5:
        m = 1 - m
    return m


def _load_template():
    global _TEMPLATE_MASK
    if _TEMPLATE_MASK is None:
        if not os.path.exists(TEMPLATE_PATH):
            return None
        _TEMPLATE_MASK = _shape_mask(Image.open(TEMPLATE_PATH).convert("RGB"))
    return _TEMPLATE_MASK


def symmetry_deviation(img_bytes, step=3):
    """返回 (需要顺时针旋转的角度, 1-IoU)。

    名字沿用旧调用方，实现是形状模板匹配：IoU 最高者即答案。
    """
    tmpl = _load_template()
    if tmpl is None:
        return None
    try:
        im = Image.open(io.BytesIO(img_bytes)).convert("RGB")
        if im.size != (128, 128):
            im = im.resize((128, 128), Image.LANCZOS)
    except Exception:
        return None

    best = (1e9, 0)
    for deg in range(0, 360, step):
        rot = _shape_mask(im.rotate(-deg, resample=Image.BICUBIC,
                                     fillcolor=(245, 240, 225)))
        inter = int((rot & tmpl).sum())
        union = int((rot | tmpl).sum())
        iou = (inter / union) if union else 0.0
        if 1.0 - iou < best[0]:
            best = (1.0 - iou, deg)

    # 最优附近 1° 细化
    lo = best[1] - step
    for deg in range(lo, lo + 2 * step + 1):
        d = deg % 360
        rot = _shape_mask(im.rotate(-d, resample=Image.BICUBIC,
                                     fillcolor=(245, 240, 225)))
        inter = int((rot & tmpl).sum())
        union = int((rot | tmpl).sum())
        iou = (inter / union) if union else 0.0
        if 1.0 - iou < best[0]:
            best = (1.0 - iou, d)
    return float(best[1]), float(best[0])


'''

s = s[:start] + NEW + s[end:]
open(P, "w", encoding="utf-8").write(s)
print("switched to shape-based template matching")
