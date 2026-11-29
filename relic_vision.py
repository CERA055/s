#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
「摇签寻吉」画卷识别：找出画卷里各物件的位置和类型。

画面特点（280x168 的卡通画卷）：
  - 真物件是饱和的彩色团块
  - 干扰项是低饱和的灰/粉灰
所以先按饱和度筛出候选，再用长宽比/颜色/内部特征分类。
"""

import io
import sys

import cv2
import numpy as np


def _features(crop_bgr, mask):
    """从单个物件裁片里提取判别特征。"""
    h, w = crop_bgr.shape[:2]
    area = int(mask.sum())
    if area == 0:
        return None
    ys, xs = np.nonzero(mask)
    bw = xs.max() - xs.min() + 1
    bh = ys.max() - ys.min() + 1
    aspect = bw / float(bh) if bh else 0

    pixels = crop_bgr[mask.astype(bool)]
    b, g, r = (int(pixels[:, 0].mean()), int(pixels[:, 1].mean()), int(pixels[:, 2].mean()))

    hsv = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2HSV)
    hh = hsv[:, :, 0][mask.astype(bool)]
    ss = hsv[:, :, 1][mask.astype(bool)]
    vv = hsv[:, :, 2][mask.astype(bool)]

    # 白色部分（骰子的点、鱼肉的纹）
    sub = crop_bgr[mask.astype(bool)]
    white_ratio = float(np.mean((sub[:, 0] > 190) & (sub[:, 1] > 190) & (sub[:, 2] > 190)))

    # 红色部分比例（铜铃的顶珠）
    red_ratio = float(np.mean((sub[:, 2].astype(int) - sub[:, 1].astype(int) > 60) &
                              (sub[:, 2] > 120)))

    # 绿色调（绿牌）
    greenish = float(np.mean((sub[:, 1].astype(int) - sub[:, 2].astype(int) > 40) &
                             (sub[:, 1].astype(int) - sub[:, 0].astype(int) > 20)))

    return {
        "area": area, "bw": int(bw), "bh": int(bh), "aspect": round(float(aspect), 2),
        "bgr": (b, g, r),
        "hue": int(hh.mean()) if len(hh) else 0,
        "sat": int(ss.mean()) if len(ss) else 0,
        "val": int(vv.mean()) if len(vv) else 0,
        "white": round(white_ratio, 3),
        "red": round(red_ratio, 3),
        "green": round(greenish, 3),
    }


def classify(f):
    """按实测特征分类。规则来自 challenge_03 的 5 个样本（5/5 命中）：
         绿牌 green=0.79 / 铜钱 red=0.37 / 铜铃 red=0.23 /
         骰子 white=0.10 asp=1.03 / 鱼干 val=90 asp=1.43 / 葫芦 val=156 asp=0.78
    """
    if f is None:
        return None
    asp = f["aspect"]
    val = f["val"]

    if f["green"] > 0.45:
        return "令牌"
    if f["red"] > 0.30:
        return "铜钱"
    if f["red"] > 0.10:
        return "铜铃"
    if f["white"] > 0.06 and 0.85 <= asp <= 1.25:
        return "骰子"
    if val < 105:
        return "鱼干"
    if asp < 0.85 and val > 140:
        return "葫芦"
    if asp > 1.3:
        return "鱼干"
    return None


def analyze_scene(png_bytes, verbose=False):
    """返回 [{'name':..., 'cx':..., 'cy':..., 'feat':...}]，坐标是画卷内像素。"""
    arr = np.frombuffer(png_bytes, np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        return []
    h, w = img.shape[:2]
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    s, v = hsv[:, :, 1], hsv[:, :, 2]

    # 饱和 + 不太暗 → 真物件；灰色干扰 sat 很低
    mask = ((s > 70) & (v > 60)).astype(np.uint8) * 255
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))

    n, labels, stats, cents = cv2.connectedComponentsWithStats(mask, 8)
    out = []
    for i in range(1, n):
        x, y, bw, bh, area = stats[i]
        if area < 120 or area > w * h * 0.30:
            continue
        m = (labels[y:y + bh, x:x + bw] == i).astype(np.uint8)
        crop = img[y:y + bh, x:x + bw]
        f = _features(crop, m)
        if not f:
            continue
        name = classify(f)
        out.append({"name": name, "cx": int(cents[i][0]), "cy": int(cents[i][1]),
                    "bbox": (int(x), int(y), int(bw), int(bh)), "feat": f})
        if verbose:
            print("    候选 %-4s bbox=%s area=%d asp=%.2f hue=%d sat=%d val=%d white=%.2f red=%.2f green=%.2f"
                  % (name or "?", (x, y, bw, bh), f["area"], f["aspect"],
                     f["hue"], f["sat"], f["val"], f["white"], f["red"], f["green"]))
    return out


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "challenges/challenge_03.png"
    with open(path, "rb") as fh:
        items = analyze_scene(fh.read(), verbose=True)
    print("\n识别到 %d 个物件：" % len(items))
    for it in items:
        print("  %-4s @ (%d, %d)" % (it["name"] or "?", it["cx"], it["cy"]))
