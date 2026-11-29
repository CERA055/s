#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
「小猫神突击查岗 · 微试炼」题解器。

已探明的题型：
  朱印归正  canvas 印章 + ARIA slider，拖到猫脸扶正
  拂尘扫灰  在画卷上擦拭，凑够 6 次
  摇签寻吉  按 壹→贰→叁 顺序点画卷物件（需模板匹配，暂缓）
  投喂鱼干  拖拽（结构待确认）

核心思路（朱印归正）：slider 拖动时 canvas 实时重绘，而判定只在松手瞬间。
所以全程按住不放，边拖边抓图算角度，找到最正的位置再松手 —— 零试错成本。
"""

import base64
import io
import os
import sys
import time

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))

GRAB_JS = """
() => {
  const dlg = document.querySelector('dialog[open]');
  if (!dlg) return {ok: false};
  const h2 = dlg.querySelector('h2');
  const canvas = dlg.querySelector('canvas');
  const slider = dlg.querySelector('[role="slider"]');
  const thumb = dlg.querySelector('.st-slider-thumb');
  const box = (el) => { if (!el) return null; const r = el.getBoundingClientRect();
    return {x:r.x, y:r.y, w:r.width, h:r.height}; };
  const scene = dlg.querySelector('.st-scrub-box, .st-scene-box');
  return {
    ok: true,
    title: (h2 ? h2.innerText : '').trim(),
    canvas: canvas ? canvas.toDataURL('image/png') : null,
    slider: box(slider),
    thumb: box(thumb),
    scene: box(scene),
    chips: [...dlg.querySelectorAll('.st-target-chip b')].map(b => b.innerText.trim()),
    sceneSrc: (() => { const i = dlg.querySelector('.st-scene-box img'); return i ? i.getAttribute('src') : null; })(),
    now: slider ? slider.getAttribute('aria-valuenow') : null,
    timer: (() => { const t = dlg.querySelector('.st-timer'); return t ? t.innerText : null; })(),
    hint: (() => { const p = dlg.querySelector('.st-hint'); return p ? p.innerText : null; })(),
  };
}
"""


def png_bytes(data_url):
    if not data_url or not data_url.startswith("data:image"):
        return None
    return base64.b64decode(data_url.split(",", 1)[1])


def symmetry_deviation(img_bytes):
    """
    返回"当前图案相对最对称姿态的顺时针偏差（度）"。
    做法：把红色掩码按不同角度旋转，找左右镜像差异最小的角度。
    """
    im = Image.open(io.BytesIO(img_bytes)).convert("RGB")
    arr = np.array(im)
    r, g, b = arr[:, :, 0].astype(int), arr[:, :, 1].astype(int), arr[:, :, 2].astype(int)
    # 只取深红（猫脸），排除棕色外框
    mask = ((r > 120) & (r - g > 90) & (r - b > 90) & (b < 95))
    if mask.sum() < 150:
        # 退而求其次
        mask = ((r > 100) & (r - g > 45) & (r - b > 45))
    if mask.sum() < 150:
        return None
    m8 = Image.fromarray((mask.astype(np.uint8)) * 255)

    best_d, best_deg = 1e9, 0
    for deg in range(0, 180, 3):          # 0~180 足够，对称性有 180° 周期
        a = np.array(m8.rotate(-deg, resample=Image.BILINEAR, fillcolor=0))
        d = np.abs(a.astype(int) - np.fliplr(a).astype(int)).mean()
        if d < best_d:
            best_d, best_deg = d, deg
    # 在最优附近细化
    for deg in range(max(0, best_deg - 2), min(180, best_deg + 3)):
        a = np.array(m8.rotate(-deg, resample=Image.BILINEAR, fillcolor=0))
        d = np.abs(a.astype(int) - np.fliplr(a).astype(int)).mean()
        if d < best_d:
            best_d, best_deg = d, deg
    return float(best_deg), float(best_d)


def grab(page):
    return page.evaluate(GRAB_JS)


def solve_seal(page, verbose=True):
    """朱印归正：按住滑块边拖边算，找到最正的位置再松手。"""
    st = grab(page)
    if not st.get("ok") or not st.get("slider"):
        if verbose:
            print("    [seal] 没有 slider")
        return False

    png = png_bytes(st["canvas"])
    if not png:
        return False
    base = symmetry_deviation(png)
    if not base:
        if verbose:
            print("    [seal] 测不出角度")
        return False
    d0, score0 = base
    if verbose:
        print("    [seal] 初始偏差 %d° (对称差异 %.2f) timer=%s" % (d0, score0, st.get("timer")))

    sl, th = st["slider"], st["thumb"]
    y = th["y"] + th["h"] / 2
    x_start = th["x"] + th["w"] / 2
    x_end = sl["x"] + sl["w"] - 8

    page.mouse.move(x_start, y)
    page.mouse.down()

    def probe(frac):
        """拖到 frac(0~1) 处，返回该位置的角度偏差。"""
        tx = x_start + (x_end - x_start) * frac
        page.mouse.move(tx, y, steps=8)
        page.wait_for_timeout(120)
        s = grab(page)
        p = png_bytes(s.get("canvas"))
        if not p:
            return None
        a = symmetry_deviation(p)
        return a[0] if a else None

    try:
        # 试探方向：拖到 30% 看偏差是变小还是变大
        d30 = probe(0.30)
        if d30 is None:
            page.mouse.up()
            return False
        if verbose:
            print("    [seal] 30%% 处偏差 %d°" % d30)

        # 健壮性：确认拖动真的改变了滑块值，否则后面扫 20 个点全是白费
        chk = grab(page)
        if chk.get("now") == st.get("now") or chk.get("now") is None:
            if verbose:
                print("    [seal] 拖动没生效（aria-valuenow 未变 %s -> %s），放弃"
                      % (st.get("now"), chk.get("now")))
            page.mouse.up()
            return False

        forward = abs(d30) < abs(d0) or (180 - d30) < (180 - d0)
        if verbose:
            print("    [seal] 方向: %s" % ("向右变正" if forward else "向右变歪"))

        # 扫描找最优
        best = (abs(d0), 0.0, d0)
        fracs = [i / 20.0 for i in range(0, 21)] if forward else [1 - i / 20.0 for i in range(0, 21)]
        for f in fracs:
            d = probe(f)
            if d is None:
                continue
            # 以"离 0 或 180 更近"为优（对称性有 180° 周期）
            eff = min(abs(d), abs(180 - d))
            if eff < best[0]:
                best = (eff, f, d)
            if eff <= 4:
                break

        eff, f_best, d_best = best
        if verbose:
            print("    [seal] 最佳 %.0f%% 处 偏差 %d° (有效差 %.1f)" % (f_best * 100, d_best, eff))

        # 停在最佳位置
        tx = x_start + (x_end - x_start) * f_best
        page.mouse.move(tx, y, steps=10)
        page.wait_for_timeout(250)
        page.mouse.up()
        page.wait_for_timeout(600)
        return True
    except Exception as e:
        try:
            page.mouse.up()
        except Exception:
            pass
        if verbose:
            print("    [seal] 异常:", e)
        return False


def solve_scrub(page, verbose=True):
    """拂尘扫灰：在画卷上横扫几行，凑够 6 次拂开。"""
    st = grab(page)
    if not st.get("ok") or not st.get("scene"):
        return False
    sc = st["scene"]
    if verbose:
        print("    [scrub] 画卷 %.0fx%.0f" % (sc["w"], sc["h"]))
    rows = (0.25, 0.45, 0.65, 0.85, 0.35, 0.55, 0.75)
    for ry in rows:
        y = sc["y"] + sc["h"] * ry
        page.mouse.move(sc["x"] + 12, y)
        page.mouse.down()
        for i in range(1, 16):
            page.mouse.move(sc["x"] + 12 + (sc["w"] - 24) * i / 15.0, y)
            page.wait_for_timeout(18)
        page.mouse.up()
        page.wait_for_timeout(220)
    page.wait_for_timeout(500)
    return True


def solve_challenge(page, verbose=True):
    """识别题型并尝试作答。返回 (handled, kind)。"""
    st = grab(page)
    if not st.get("ok"):
        return False, "none"
    title = st.get("title") or ""
    if verbose:
        print("    [challenge] 题型: %s" % title)

    if "朱印归正" in title:
        return solve_seal(page, verbose), "seal"
    if "拂尘扫灰" in title:
        return solve_scrub(page, verbose), "scrub"
    if "摇签寻吉" in title:
        return solve_relic(page, verbose), "relic"
    return False, "unsupported:" + title


if __name__ == "__main__":
    print("这是库，不是脚本。用 test_challenge.py 调用。")

RELIC_SCENE_W, RELIC_SCENE_H = 280, 168

CLICK_JS = """
(args) => {
  const img = document.querySelector('.st-scene-box img');
  if (!img) return false;
  const r = img.getBoundingClientRect();
  const toPage = (rx, ry) => ({
    x: r.left + rx * r.width / args.w,
    y: r.top + ry * r.height / args.h
  });
  for (const [rx, ry] of args.pts) {
    const p = toPage(rx, ry);
    for (const t of ['pointerdown', 'pointerup', 'click']) {
      const ev = (t === 'click')
        ? new MouseEvent('click', {clientX: p.x, clientY: p.y, bubbles: true, cancelable: true, view: window})
        : new PointerEvent(t, {clientX: p.x, clientY: p.y, bubbles: true, cancelable: true, isPrimary: true, pointerId: 1});
      img.dispatchEvent(ev);
    }
  }
  return true;
}
"""


def solve_relic(page, verbose=True):
    """摇签寻吉：识别画卷物件 -> 按 chips 顺序一次连点。"""
    try:
        import relic_vision as RV
    except ImportError:
        if verbose:
            print("    [relic] 缺 relic_vision")
        return False

    st = grab(page)
    if not st.get("ok") or not st.get("sceneSrc"):
        if verbose:
            print("    [relic] 没有画卷")
        return False

    chips = st.get("chips") or []
    if verbose:
        print("    [relic] 目标顺序: %s" % " -> ".join(chips))

    png = png_bytes(st["sceneSrc"])
    if not png:
        return False
    items = RV.analyze_scene(png, verbose=False)
    if verbose:
        print("    [relic] 识别到: %s"
              % ", ".join("%s@(%d,%d)" % (i["name"] or "?", i["cx"], i["cy"]) for i in items))

    pts = []
    used = set()
    for want in chips:
        hit = None
        for idx, it in enumerate(items):
            if idx in used:
                continue
            if it["name"] == want:
                hit = (idx, it)
                break
        if not hit:
            if verbose:
                print("    [relic] 找不到「%s」，放弃" % want)
            return False
        used.add(hit[0])
        pts.append([hit[1]["cx"], hit[1]["cy"]])

    if len(pts) != len(chips):
        return False
    if verbose:
        print("    [relic] 依次点击: %s" % pts)
    page.evaluate(CLICK_JS, {"pts": pts, "w": RELIC_SCENE_W, "h": RELIC_SCENE_H})
    page.wait_for_timeout(900)
    return True
