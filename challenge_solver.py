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
import re
import sys
import time

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))

GRAB_JS = """
() => {
  // 站点的挑战容器是 <div role="dialog">，不是原生 <dialog>。两个都要兜住。
  const dlg = document.querySelector('dialog[open]') || document.querySelector('[role="dialog"]');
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


import cv2 as _cv2

TEMPLATE_PATH = os.path.join(HERE, "seal_tmpl_real.png")
_TEMPLATE_MASK = None


def _shape_mask(im):
    """把图像压成"纯形状"二值掩码，与配色无关。

    关键：极性判定必须与旋转无关。

    之前用「取面积较小的一侧」，结果图像一转，面积占比就跨过 50%，
    前景/背景会翻转 —— 导致 0° 和 180° 的 IoU 几乎一样高，
    算法随机挑一个，实测就偏了 177°（用户看图确认 +180° 才是正立）。

    改法：猫头一定盖住画面中心，所以「包含中心像素的连通块」就是前景，
    这个判据在任何旋转下都成立。
    """
    a = np.array(im.convert("L"))
    _, bw = _cv2.threshold(a, 0, 255, _cv2.THRESH_BINARY + _cv2.THRESH_OTSU)
    h, w = bw.shape
    yy, xx = np.mgrid[0:h, 0:w]
    cy, cx = h / 2.0, w / 2.0
    r = min(h, w) * 0.44
    inside = ((yy - cy) ** 2 + (xx - cx) ** 2) <= r * r
    bw = np.where(inside, bw, 255).astype(np.uint8)

    # 前景判据：圆内「不与圆边界接触」的那一块。
    # 猫头被背景包住，必然不碰圆边；背景则贴在圆边上。
    # 不能用「包含中心点」——猫头中间有白眼睛/白鼻子，中心常落在空洞里。
    m_white = (bw > 127).astype(np.uint8)
    m_black = 1 - m_white

    def pick_enclosed(m):
        n, lab, stats, _ = _cv2.connectedComponentsWithStats(m, 8)
        hh, ww = m.shape
        touches = set()
        rr = int(min(hh, ww) * 0.44)
        yy2, xx2 = np.mgrid[0:hh, 0:ww]
        ring = (((yy2 - hh / 2.0) ** 2 + (xx2 - ww / 2.0) ** 2) > (rr * 0.97) ** 2) & \
               (((yy2 - hh / 2.0) ** 2 + (xx2 - ww / 2.0) ** 2) <= (rr * 1.02) ** 2)
        for l in np.unique(lab[ring]):
            if l != 0:
                touches.add(int(l))
        best_l, best_a = 0, 0
        for l in range(1, n):
            if l in touches:
                continue
            a = int(stats[l, _cv2.CC_STAT_AREA])
            if a > best_a:
                best_a, best_l = a, l
        if best_l == 0:
            return None
        return (lab == best_l).astype(np.uint8)

    pick = pick_enclosed(m_white)
    if pick is None or pick.sum() < 200:
        alt = pick_enclosed(m_black)
        if alt is not None and alt.sum() > (pick.sum() if pick is not None else 0):
            pick = alt
    if pick is None:                     # 兜底：面积较小的那块
        pick = m_white if m_white.sum() <= m_black.sum() else m_black

    # 圆外一律清掉
    pick = np.where(inside, pick, 0).astype(np.uint8)
    return pick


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

    # 顺手存一份原始 canvas，用来验证模板能不能跨局通用
    try:
        sd = os.path.join(HERE, "seal_samples")
        os.makedirs(sd, exist_ok=True)
        fn = os.path.join(sd, "canvas_%d.png" % int(time.time() * 1000))
        with open(fn, "wb") as _f:
            _f.write(png)
        if verbose:
            print("    [seal] 已存原始画布 %s" % os.path.basename(fn))
    except Exception:
        pass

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
        now_after, now_before = chk.get("now"), st.get("now")
        # 只有"明确读到了值且和原来一样"才算拖动无效。
        # 读到 None 往往只是滑块被 React 重建的瞬间，不能据此放弃。
        if now_after is not None and now_after == now_before:
            if verbose:
                print("    [seal] 拖动确实没生效（aria-valuenow 仍是 %s），放弃" % now_after)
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
            # symmetry_deviation 现在已消除 180° 歧义，d 就是"还需转多少度"
            eff = abs(d)
            if eff < best[0]:
                best = (eff, f, d)
            if eff <= 5:
                break

        eff, f_best, d_best = best
        if verbose:
            print("    [seal] 最佳 %.0f%% 处 偏差 %d° (有效差 %.1f)" % (f_best * 100, d_best, eff))

        # 停在最佳位置
        tx = x_start + (x_end - x_start) * f_best
        page.mouse.move(tx, y, steps=12)
        # 松手前多停一会儿：让 canvas 重绘稳定，也让站点手势识别认定"已停稳"
        page.wait_for_timeout(600)
        # 松手前再确认一次角度
        _pre = grab(page)
        _pre_png = png_bytes(_pre.get("canvas"))
        if _pre_png:
            _r2 = symmetry_deviation(_pre_png)
            if _r2 and verbose:
                print("    [seal] 松手前实测偏差 %.0f°" % _r2[0])
        page.mouse.up()
        page.wait_for_timeout(2200)

        # 松手后必须验证真的过关，否则算失败（之前会假成功，导致上层不换题）
        chk = page.evaluate('''() => {
          const d = document.querySelector('dialog[open]') || document.querySelector('[role=dialog]');
          if (!d) return {gone: true};
          const h2 = d.querySelector('h2');
          const eb = d.querySelector('.eyebrow');
          const cv = d.querySelector('.st-seal-canvas');
          return {gone: false,
                  title: h2 ? h2.innerText.trim() : '',
                  stage: eb ? eb.innerText.trim() : '',
                  stillSeal: !!cv};
        }''')
        if verbose:
            print('    [seal] 松手后: %s' % (chk,))
        # 只有弹窗真的关掉才算这题过了；弹窗还在 = 没解开
        return bool(chk.get('gone'))
    except Exception as e:
        try:
            page.mouse.up()
        except Exception:
            pass
        if verbose:
            print("    [seal] 异常:", e)
        return False


FEED_JS = r"""
(args) => {
  return new Promise((resolve) => {
    const cv = document.querySelector('.st-pendulum-canvas');
    if (!cv) return resolve({ok: false, why: 'no canvas'});
    let g;
    try { g = cv.getContext('2d', {willReadFrequently: true}); }
    catch (e) { return resolve({ok: false, why: 'ctx: ' + e}); }
    const W = cv.width, H = cv.height;
    const btn = document.querySelector('.st-feed-btn');
    if (!btn) return resolve({ok: false, why: 'no button'});

    // 背景实测为 (237,228,211)（画布四角采样）
    const BG = [237, 228, 211];
    const isFg = (r, gg, b) =>
      (Math.abs(r - BG[0]) + Math.abs(gg - BG[1]) + Math.abs(b - BG[2])) > 150;

    function clustersOf(col, thresh) {
      const out = [];
      let st = -1;
      for (let x = 0; x < W; x++) {
        if (col[x] > thresh) { if (st < 0) st = x; }
        else if (st >= 0) { out.push([st, x - 1]); st = -1; }
      }
      if (st >= 0) out.push([st, W - 1]);
      return out.filter(c => (c[1] - c[0]) >= 6).map(c => (c[0] + c[1]) / 2);
    }

    // 1) 找猫：下半部列投影 -> 簇 -> 白色占比最高的那个簇 = 猫
    let catX = null, clusters = null, whiteScores = null;
    try {
      const y0 = Math.floor(H * 0.58), y1 = Math.floor(H * 0.98);
      const img = g.getImageData(0, y0, W, y1 - y0);
      const d = img.data, h = y1 - y0;

      // 列投影（步长 1）
      const col = new Float32Array(W);
      for (let y = 0; y < h; y += 2) {
        for (let x = 0; x < W; x += 1) {
          const i = (y * W + x) * 4;
          if (d[i + 3] < 128) continue;
          if (isFg(d[i], d[i + 1], d[i + 2])) col[x] += 1;
        }
      }

      // 切簇
      // 阈值降到 >0，然后把间隔 <8 的相邻段合并（否则猫头边缘会被切碎）
      const raw = [];
      let st = -1;
      for (let x = 0; x < W; x++) {
        if (col[x] > 0) { if (st < 0) st = x; }
        else if (st >= 0) { raw.push([st, x - 1]); st = -1; }
      }
      if (st >= 0) raw.push([st, W - 1]);

      const good = raw.filter(sp => (sp[1] - sp[0]) >= 8);

      clusters = good.map(sp => Math.round((sp[0] + sp[1]) / 2));

      // 每个簇算"纯白像素占比"——猫最高
      const scores = [];
      for (const sp of good) {
        let white = 0, tot = 0;
        for (let y = 0; y < h; y += 1) {
          for (let x = sp[0]; x <= sp[1]; x += 1) {
            const i = (y * W + x) * 4;
            if (d[i + 3] < 128) continue;
            tot++;
            if (d[i] > 225 && d[i + 1] > 225 && d[i + 2] > 233) white++;   // 背景 B=211，白/浅灰 B 明显更高
          }
        }
        scores.push(tot ? white / tot : 0);
      }
      whiteScores = scores.map(v => Math.round(v * 1000) / 1000);
      var spansInfo = good.map(sp => (sp[1] - sp[0] + 1));

      if (good.length) {
        // 猫头是三个物件里最大的（实测宽约 65px，铜钱/骰子只有 ~30px），
        // 所以直接用簇宽度挑，不依赖颜色（颜色每局都变）。
        let bi = 0;
        for (let k = 1; k < good.length; k++) {
          if ((good[k][1] - good[k][0]) > (good[bi][1] - good[bi][0])) bi = k;
        }
        catX = (good[bi][0] + good[bi][1]) / 2;
      }
    } catch (e) { return resolve({ok: false, why: 'cat probe: ' + e}); }

    if (catX === null) {
      // 诊断：报出画布尺寸、四角与中心的像素、以及下半部前景计数
      let diag = {W: W, H: H, corners: [], fgCount: 0, maxCol: 0};
      try {
        const img0 = g.getImageData(0, 0, W, H);
        const d0 = img0.data;
        const px = (x, y) => {
          const i = (y * W + x) * 4;
          return [d0[i], d0[i + 1], d0[i + 2], d0[i + 3]];
        };
        diag.corners = [px(2, 2), px(W - 3, 2), px(2, H - 3), px(W - 3, H - 3),
                        px(Math.floor(W / 2), Math.floor(H / 2))];
        const y0d = Math.floor(H * 0.58), y1d = Math.floor(H * 0.98);
        let cnt = 0;
        const col2 = new Float32Array(W);
        for (let y = y0d; y < y1d; y += 2) {
          for (let x = 0; x < W; x += 1) {
            const i = (y * W + x) * 4;
            if (d0[i + 3] < 128) continue;
            const dd = Math.abs(d0[i] - BG[0]) + Math.abs(d0[i + 1] - BG[1]) + Math.abs(d0[i + 2] - BG[2]);
            if (dd > 150) { cnt++; col2[x] += 1; }
          }
        }
        diag.fgCount = cnt;
        diag.maxCol = Math.round(Math.max.apply(null, Array.from(col2)));
        diag.dataUrl = cv.toDataURL('image/png').slice(0, 40) + '...';
      } catch (e) { diag.err = String(e); }
      return resolve({ok: false, why: 'cat not found', clusters: clusters, diag: diag});
    }

    // 2) 逐帧追鱼：上半部前景质心
    let frames = 0, bestDx = 1e9, best = null;
    const deadline = args.frames || 900;
    const cy0 = Math.floor(H * 0.10), cy1 = Math.floor(H * 0.58);

    function fishX() {
      let img;
      try { img = g.getImageData(0, cy0, W, cy1 - cy0); }
      catch (e) { return {err: 'fish probe: ' + e}; }
      const d = img.data, h = cy1 - cy0;
      let sx = 0, n = 0;
      for (let y = 0; y < h; y += 2) {
        for (let x = 0; x < W; x += 2) {
          const i = (y * W + x) * 4;
          if (d[i + 3] < 128) continue;
          if (isFg(d[i], d[i + 1], d[i + 2])) { sx += x; n++; }
        }
      }
      if (n < 40) return null;
      return sx / n;
    }

    function loop() {
      frames++;
      const fx = fishX();
      if (fx && fx.err) return resolve({ok: false, why: fx.err});
      if (fx !== null) {
        const dx = Math.abs(fx - catX);
        if (dx < bestDx) { bestDx = dx; best = Math.round(dx); }
        if (dx < args.tolX) {
          const r = btn.getBoundingClientRect();
          return resolve({ok: true, frames: frames, dx: Math.round(dx),
                          catX: Math.round(catX), fishX: Math.round(fx),
                          clusters: clusters, widths: (typeof spansInfo !== "undefined" ? spansInfo : null),
                          btn: [Math.round(r.left + r.width / 2), Math.round(r.top + r.height / 2)]});
        }
      }
      if (frames > deadline) {
        return resolve({ok: false, why: 'timeout', frames: frames,
                        bestDx: best, catX: Math.round(catX), clusters: clusters, whiteScores: whiteScores});
      }
      requestAnimationFrame(loop);
    }
    loop();
  });
}
"""


def solve_feed(page, verbose=True):
    """投喂鱼干：先定位猫，再等鱼摆到猫嘴上方点「松钩投喂！」。"""
    st = grab(page)
    title = (st or {}).get("title") or ""
    if "鱼干" not in title:
        return False

    for round_no in (1, 2, 3):
        res = page.evaluate(FEED_JS, {"tolX": 10, "frames": 900})
        if verbose:
            print("    [feed] 第 %d 次: %s" % (round_no, res))
        if not res or not res.get("ok"):
            return False
        # 页面内只负责报警，真正的点击在这里用真实鼠标做
        _before_stage = _stage(page)
        bp = res.get("btn")
        if bp:
            try:
                page.mouse.move(bp[0], bp[1])
                page.mouse.down()
                page.wait_for_timeout(30)
                page.mouse.up()
                if verbose:
                    print("    [feed] 真实鼠标点击 (%d,%d)" % (bp[0], bp[1]))
            except Exception as _e:
                print("    [feed] 鼠标点击失败:", _e)
        page.wait_for_timeout(1500)

        nxt = page.evaluate("""() => {
          const d = document.querySelector('dialog[open]') || document.querySelector('[role="dialog"]');
          if (!d) return null;
          const h2 = d.querySelector('h2');
          const eb = d.querySelector('.eyebrow');
          return {title: h2 ? h2.innerText.trim() : '',
                  stage: eb ? eb.innerText.trim() : '',
                  hasCanvas: !!d.querySelector('.st-pendulum-canvas')};
        }""")
        if verbose:
            print("    [feed] 状态: %s" % (nxt,))
        if not nxt or not nxt.get("hasCanvas"):
            # 先确认这一关真的推进了
            if not nxt:
                return True                      # 弹窗都关了，整题完成
            if _stage(page)[0] <= _before_stage[0]:
                if verbose:
                    print("    [feed] 关数没变，判定失败")
                return False
            # 题目还有下一关（不同题型），交回分发器继续
            if nxt and nxt.get("title"):
                if verbose:
                    print("    [feed] 进入下一关: %s" % nxt.get("title"))
                # 注意：solve_challenge 返回 (ok, kind) 元组，
                # 而 solve_feed 的契约是 bool。这里必须只取 bool，
                # 否则上层 ok,kind=... 解包后 ok 会变成元组、恒为真。
                _r = solve_challenge(page, verbose)
                return _r[0] if isinstance(_r, tuple) else bool(_r)
            return True
    return True


def solve_scrub(page, verbose=True):
    """拂尘扫灰：先把灰擦散，再点出露出的目标物件。

    实测提示语：「余灰已散，轻点图样」「看准露出的「葫芦」点一下即可
    （按住拖动可继续擦净余灰）」——所以只擦不点，是不算过的。
    """
    try:
        import relic_vision as RV
    except ImportError:
        RV = None

    st = grab(page)
    if not st.get("ok") or not st.get("scene"):
        return False
    sc = st["scene"]
    raw_target = (st.get("chips") or [None])[0]
    target_name = None
    if raw_target:
        _m = re.search(r"【(.+?)】", raw_target)
        target_name = _m.group(1) if _m else raw_target.strip()
    if verbose:
        print("    [scrub] 画卷 %.0fx%.0f  目标=%s" % (sc["w"], sc["h"], target_name))

    # 1) 横扫擦灰（多来几行，确保灰散）
    rows = (0.20, 0.35, 0.50, 0.65, 0.80, 0.28, 0.42, 0.58, 0.72)
    for ry in rows:
        y = sc["y"] + sc["h"] * ry
        page.mouse.move(sc["x"] + 10, y)
        page.mouse.down()
        for i in range(1, 17):
            page.mouse.move(sc["x"] + 10 + (sc["w"] - 20) * i / 16.0, y)
            page.wait_for_timeout(14)
        page.mouse.up()
        page.wait_for_timeout(140)
    page.wait_for_timeout(700)

    # 2) 抓擦后的画卷，找目标物件并点击
    st2 = grab(page)
    png = png_bytes((st2 or {}).get("sceneSrc"))
    if not png or RV is None:
        if verbose:
            print("    [scrub] 拿不到画卷或没有识别器")
        return False

    items = RV.analyze_scene(png, verbose=False)
    if verbose:
        print("    [scrub] 擦后识别: %s"
              % ", ".join("%s@(%d,%d)" % (i["name"], i["cx"], i["cy"]) for i in items))

    pick = None
    if target_name:
        for it in items:
            if it["name"] == target_name:
                pick = it
                break
    if pick is None:
        # 瞎点必然失手，宁可不点交给换题
        if verbose:
            print("    [scrub] 目标「%s」未识别，放弃（不点）" % target_name)
        return False

    before = _stage(page)
    page.evaluate(CLICK_JS, {"pts": [[pick["cx"], pick["cy"]]],
                             "w": RELIC_SCENE_W, "h": RELIC_SCENE_H})
    if verbose:
        print("    [scrub] 已点击 %s @ (%d,%d)" % (pick["name"], pick["cx"], pick["cy"]))
    ok = _progressed(page, before)
    if verbose:
        print("    [scrub] 是否过关: %s" % ok)
    return ok


def _stage(page):
    """返回 (当前关, 总关数)，读不到就当 (0, 0)。"""
    eb = _eyebrow(page)
    m = re.search(r"第\s*(\d+)\s*/\s*(\d+)", eb)
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


def _dialog_open(page):
    try:
        return bool(page.evaluate(
            "() => !!(document.querySelector('dialog[open]') || document.querySelector('[role=\"dialog\"]'))"))
    except Exception:
        return False


def _progressed(page, before_stage, wait_ms=1200):
    """弹窗关掉，或者关号比之前大，才算这一关过了。"""
    page.wait_for_timeout(wait_ms)
    if not _dialog_open(page):
        return True
    now = _stage(page)
    return now[0] > before_stage[0]


def _eyebrow(page):
    """读弹窗左上角那行「小猫神突击查岗 · 第 X / 2 关」。"""
    try:
        return page.evaluate("""() => {
          const d = document.querySelector('dialog[open]') || document.querySelector('[role="dialog"]');
          if (!d) return '';
          const eb = d.querySelector('.eyebrow');
          return eb ? eb.innerText.trim() : '';
        }""") or ""
    except Exception:
        return ""


def solve_with_reroll(page, verbose=True, max_reroll=8):
    """能解就解；解不了就在弹窗内换题重抽，直到刷出可解题型。

    返回 (ok, kind)。kind 里带上最后一次的关数，便于观察换题行为。
    """
    SOLVABLE = ("朱印归正", "拂尘扫灰", "投喂鱼干", "喂投鱼干")

    for attempt in range(max_reroll):
        st = grab(page)
        if not st.get("ok"):
            return False, "no_dialog"
        title = st.get("title") or ""
        stage = _eyebrow(page)
        if verbose:
            print("    [reroll %d] %s | %s" % (attempt, title.split("·")[0].strip(), stage))

        if any(k in title for k in SOLVABLE):
            ok, kind = solve_challenge(page, verbose)
            if verbose:
                print("    [reroll %d] 解题 -> %s %s" % (attempt, ok, kind))
            if ok:
                return True, kind
            # 解失败（比如时机没打准），落到下面继续换题

        # 换题
        acted = False
        for sel in ('.st-refresh-btn',
                    'button:has-text("换一题")',
                    'button:has-text("再来一题")'):
            loc = page.locator(sel)
            if loc.count():
                try:
                    loc.first.click(timeout=5000)
                    acted = True
                    break
                except Exception:
                    pass
        if not acted:
            if verbose:
                print("    [reroll] 没有换题入口，放弃")
            return False, "no_refresh"

        page.wait_for_timeout(1900)
        after = _eyebrow(page)
        st_after = grab(page)
        if verbose:
            print("    [reroll] 换题后: %s | %s"
                  % (after or "(弹窗已关)", (st_after.get("title") or "")[:20]))

        # 换题是否真的生效：标题和画卷都没变 = 没换成功，再点也没用
        if st_after.get("ok"):
            same_title = (st_after.get("title") or "") == title
            same_scene = (st_after.get("sceneSrc") or "") == (st.get("sceneSrc") or "")
            if same_title and same_scene:
                if verbose:
                    print("    [reroll] 换题未生效（题目和画卷都没变），停止重试")
                return False, "reroll_noeffect"

    return False, "max_reroll"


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
    if "投喂鱼干" in title or "喂投鱼干" in title:
        return solve_feed(page, verbose), "feed"
    # 拂尘扫灰/摇签寻吉暂不尝试：物件分类器不稳，点错照样失手还浪费时间。
    # 直接交给上层换题，把 45 秒预算留给可靠的两种。
    if "拂尘扫灰" in title:
        if verbose:
            print("    [scrub] 暂不尝试（分类器不稳），直接换题")
        return False, "skip_scrub"
    if "摇签寻吉" in title:
        # 物件分类器还不够稳（葫芦/铜铃、猫爪/铜钱会混），
        # 主动放弃，让外层换一题去碰朱印归正或拂尘扫灰。
        if verbose:
            print("    [relic] 分类不稳，跳过，换一题")
        return False, "relic_skip"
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
            try:
                import time as _t
                import json as _j
                stamp = int(_t.time())
                with open(os.path.join(HERE, "relic_fail_%d.png" % stamp), "wb") as _f:
                    _f.write(png)
                with open(os.path.join(HERE, "relic_fail_%d.json" % stamp), "w",
                          encoding="utf-8") as _f:
                    _j.dump({"chips": chips, "items": items}, _f,
                            ensure_ascii=False, indent=2)
                if verbose:
                    print("    [relic] 已存素材 relic_fail_%d.*" % stamp)
            except Exception:
                pass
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
