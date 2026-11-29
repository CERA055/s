#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
「摇签寻吉」画卷识别（形状优先 —— 同一物件有绿/棕/橙多个颜色版本，颜色不可靠）。

画卷 280x168，5~6 个物件随机摆放，另有三团低饱和灰影作干扰。
先用饱和度筛候选，再按几何特征分类：

  骰子   有白点 + 接近方形
  鱼干   扁长（asp >= 1.25）
  葫芦   竖长 + 偏亮 + 填充率低（上下双圆）
  铜铃   上窄下宽（顶部球 + 喇叭口）
  猫爪   兜底（多瓣、无白点）
"""

import sys

import cv2
import numpy as np


def _features(crop_bgr, mask):
    m = mask.astype(bool)
    ys, xs = np.nonzero(m)
    if len(xs) < 20:
        return None
    bw = int(xs.max() - xs.min() + 1)
    bh = int(ys.max() - ys.min() + 1)
    area = int(m.sum())
    aspect = bw / float(bh) if bh else 0.0

    # 上窄下宽比：比较最上 1/3 与最下 1/3 的最大行宽
    idx = np.nonzero(m.any(axis=1))[0]
    if len(idx) >= 6:
        hgt = int(idx.max() - idx.min() + 1)
        seg = max(1, hgt // 3)

        def maxrun(y0, y1):
            best = 0
            for y in range(max(0, y0), min(y1, m.shape[0])):
                r = m[y]
                if r.any():
                    px = np.nonzero(r)[0]
                    best = max(best, int(px.max() - px.min() + 1))
            return best

        top_w = maxrun(int(idx.min()), int(idx.min()) + seg)
        bot_w = maxrun(max(int(idx.min()), int(idx.max()) - seg), int(idx.max()) + 1)
    else:
        top_w = bot_w = bw
    taper = (bot_w / float(top_w)) if top_w else 0.0

    # 腰部比：中间 1/3 最窄行宽 / 整体最大行宽。葫芦收腰，铜铃不收。
    waist = 1.0
    if len(idx) >= 6:
        hgt2 = int(idx.max() - idx.min() + 1)
        mid0 = int(idx.min()) + hgt2 // 3
        mid1 = int(idx.max()) - hgt2 // 3
        if mid1 > mid0:
            mid_w = maxrun(mid0, mid1)
            waist = (mid_w / float(bw)) if bw else 1.0

    pixels = crop_bgr[m]
    b, g, r = (int(pixels[:, 0].mean()), int(pixels[:, 1].mean()), int(pixels[:, 2].mean()))

    hsv = cv2.cvtColor(crop_bgr, cv2.COLOR_BGR2HSV)
    sat = int(hsv[:, :, 1][m].mean()) if area else 0
    val = int(hsv[:, :, 2][m].mean()) if area else 0

    white = float(np.mean((pixels[:, 0] > 190) & (pixels[:, 1] > 190) & (pixels[:, 2] > 190)))
    red = float(np.mean((pixels[:, 2].astype(int) - pixels[:, 1].astype(int) > 60) &
                        (pixels[:, 2] > 120)))
    green = float(np.mean((pixels[:, 1].astype(int) - pixels[:, 2].astype(int) > 40) &
                          (pixels[:, 1].astype(int) - pixels[:, 0].astype(int) > 20)))
    fill = area / float(bw * bh) if bw and bh else 0.0

    # 轮廓复杂度 = 周长^2 / (4*pi*面积)。正圆 ≈ 1，多瓣/锯齿越大。
    import math as _math
    mu8 = (m.astype(np.uint8)) * 255
    cnts, _ = cv2.findContours(mu8, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if cnts and area:
        c = max(cnts, key=cv2.contourArea)
        per = cv2.arcLength(c, True)
        compact = (per * per) / (4.0 * _math.pi * area)
    else:
        compact = 99.0

    return {
        "area": area, "bw": bw, "bh": bh,
        "aspect": round(float(aspect), 3),
        "taper": round(float(taper), 3),
        "waist": round(float(waist), 3),
        "fill": round(float(fill), 3),
        "compact": round(float(compact), 3),
        "bgr": (b, g, r), "sat": sat, "val": val,
        "white": round(white, 3), "red": round(red, 3), "green": round(green, 3),
    }


def classify(f):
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
    # 猫爪：轮廓复杂（多瓣），优先判掉，避免被当成铜钱
    if f.get("compact", 0) >= 1.9 and fill < 0.72:
        return "猫爪"
    # 铜钱：圆环，轮廓规整 + 填充率低
    if fill < 0.62 and 0.85 <= asp <= 1.20 and white < 0.05:
        return "铜钱"
    # 铜铃：平滑上窄下宽
    if taper >= 1.50:
        return "铜铃"
    # 令牌：方形高填充 + 偏绿
    if fill > 0.72 and 0.80 <= asp <= 1.25 and f["green"] > 0.40:
        return "令牌"
    return "猫爪"


def analyze_scene(png_bytes, verbose=False):
    arr = np.frombuffer(png_bytes, np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        return []
    h, w = img.shape[:2]
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    s, v = hsv[:, :, 1], hsv[:, :, 2]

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
            print("    候选 %-4s (%3d,%3d) asp=%.2f taper=%.2f waist=%.2f fill=%.2f "
                  "val=%-3d white=%.2f compact=%.2f"
                  % (name or "?", int(cents[i][0]), int(cents[i][1]),
                     f["aspect"], f["taper"], f.get("waist", 1.0),
                     f["fill"], f["val"], f["white"], f.get("compact", 0)))
    return out


if __name__ == "__main__":
    path = sys.argv[1] if len(sys.argv) > 1 else "relic_fail_1795940617.png"
    with open(path, "rb") as fh:
        data = fh.read()
    items = analyze_scene(data, verbose=True)
    print("\n共 %d 个：" % len(items))
    for it in items:
        print("  %-4s @ (%d, %d)" % (it["name"] or "?", it["cx"], it["cy"]))
