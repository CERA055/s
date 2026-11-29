#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
朱印归正的角度测量：从 canvas 图判断猫脸偏离"正立"多少度。

原理：猫脸印章是一个红色不规则团块，下巴是距离质心最远的凸出点。
      下巴指向正下方（图像坐标 +Y）时即为"两耳朝上"。
      返回偏差角（度，顺时针为正）。
"""

import io
import sys

import numpy as np
from PIL import Image


def red_mask(arr):
    r = arr[:, :, 0].astype(int)
    g = arr[:, :, 1].astype(int)
    b = arr[:, :, 2].astype(int)
    # 朱红/砖红：R 明显高于 G、B
    return (r > 100) & (r - g > 45) & (r - b > 45)


def measure_deviation(img_bytes):
    """返回 (deviation_deg, info)。deviation 是下巴相对正下方的顺时针偏移。"""
    im = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    arr = np.array(im)
    mask = red_mask(arr)
    ys, xs = np.nonzero(mask)
    if len(xs) < 80:
        return None, {"reason": "red pixels too few", "n": int(len(xs))}

    cx, cy = float(xs.mean()), float(ys.mean())
    # 用距质心最远的点作为下巴尖
    d2 = (xs - cx) ** 2 + (ys - cy) ** 2
    idx = int(np.argmax(d2))
    px, py = float(xs[idx]), float(ys[idx])
    dx, dy = px - cx, py - cy

    # atan2(dx, dy)：以"正下方"为 0，顺时针为正
    dev = np.degrees(np.arctan2(dx, dy))
    return float(dev), {
        "n": int(len(xs)),
        "centroid": (round(cx, 1), round(cy, 1)),
        "chin": (round(px, 1), round(py, 1)),
        "dist": round(float(np.sqrt(d2[idx])), 1),
    }


def main():
    path = sys.argv[1] if len(sys.argv) > 1 else "seal_crop.png"
    with open(path, "rb") as f:
        data = f.read()
    dev, info = measure_deviation(data)
    if dev is None:
        print("测量失败:", info)
        return 1
    print("文件:", path)
    print("偏差角: %.1f°  (正值=下巴偏右下, 负值=偏左下)" % dev)
    print("细节:", info)
    # 需要顺时针转这么多度才扶正
    print("扶正需要顺时针旋转: %.1f°" % (-dev))
    return 0


if __name__ == "__main__":
    sys.exit(main())
