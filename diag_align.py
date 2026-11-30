#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
诊断：形状掩码是否需要质心/尺度对齐。

现象：6 张朱印 canvas 两两最高 IoU 只有 0.65~0.72（自身才 1.0），
说明形状相同但位置和尺度不一致，导致"最相似角度"本身就偏。

本脚本对比三种掩码的对齐质量：
  A. 现状        灰度 + Otsu + 圆裁 + 双极性
  B. A + 质心平移
  C. B + 尺度归一化（按前景等效半径缩放）
"""

import glob

import cv2
import numpy as np
from PIL import Image


def mask_raw(im):
    a = np.array(im.convert("L"))
    _, bw = cv2.threshold(a, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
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


def centroid(m):
    ys, xs = np.nonzero(m)
    if len(xs) == 0:
        return None
    return xs.mean(), ys.mean(), len(xs)


def mask_aligned(im, scale_norm=False, out=128):
    """质心居中（可选尺度归一化）后返回 out x out 掩码。"""
    m = mask_raw(im)
    c = centroid(m)
    if c is None:
        return np.zeros((out, out), np.uint8)
    cx, cy, area = c
    # 等效半径
    r_eq = (area / np.pi) ** 0.5
    if scale_norm and r_eq > 1:
        s = (out * 0.34) / r_eq          # 让前景等效半径固定占画面 34%
    else:
        s = 1.0
    # 平移 + 缩放：把质心搬到画布中心
    M = np.array([[s, 0, out / 2.0 - s * cx],
                  [0, s, out / 2.0 - s * cy]], dtype=np.float32)
    warped = cv2.warpAffine(m.astype(np.uint8) * 255, M, (out, out),
                            flags=cv2.INTER_NEAREST, borderValue=0)
    return (warped > 127).astype(np.uint8)


def best_iou(a_mask, im_b, fn, step=6):
    best = 0.0
    best_deg = 0
    for deg in range(0, 360, step):
        rot = fn(im_b.rotate(-deg, resample=Image.BICUBIC, fillcolor=(245, 240, 225)))
        u = int((rot | a_mask).sum())
        i = int((rot & a_mask).sum())
        if u and i / u > best:
            best = i / u
            best_deg = deg
    return best, best_deg


def main():
    files = sorted(glob.glob("seal_samples/canvas_*.png"))
    imgs = []
    for f in files:
        im = Image.open(f).convert("RGB")
        if im.size != (128, 128):
            im = im.resize((128, 128), Image.LANCZOS)
        imgs.append((f.split("\\")[-1].split("/")[-1], im))

    for label, fn in (("A 现状", mask_raw),
                      ("B 质心对齐", lambda im: mask_aligned(im, False)),
                      ("C 质心+尺度", lambda im: mask_aligned(im, True))):
        vals = []
        for i in range(len(imgs)):
            for j in range(i + 1, len(imgs)):
                ma = fn(imgs[i][1])
                v, _ = best_iou(ma, imgs[j][1], fn)
                vals.append(v)
        print("%-12s 跨样本最高IoU: 平均 %.3f  最低 %.3f  最高 %.3f"
              % (label, np.mean(vals), np.min(vals), np.max(vals)))


if __name__ == "__main__":
    main()
