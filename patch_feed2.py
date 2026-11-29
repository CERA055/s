#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
重写 FEED_JS：放弃颜色（会变），改用位置。

事实：
  - 鱼在上半部摆动（挂在红点垂下的线上）
  - 猫固定在下排正中央（两次截图都在 center）
  - 颜色每局随机：橙鱼/绿猫、绿鱼/黑猫都出现过

所以只做两件事：
  1. 在 y ∈ [0.12H, 0.62H] 范围里找"非背景"像素的 x 质心 = 鱼
  2. 当 |fishX - W/2| < tol 时点「松钩投喂！」
"""

import re

p = "challenge_solver.py"
s = open(p, encoding="utf-8").read()

NEW = r'''FEED_JS = r"""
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

    const y0 = Math.floor(H * 0.12);   // 跳过顶部红点
    const y1 = Math.floor(H * 0.62);   // 只在上半部找鱼
    const cx = W / 2;                  // 猫固定在下排正中

    let frames = 0, best = null, bestDx = 1e9;
    const deadline = args.frames || 900;

    function fishX() {
      let img;
      try { img = g.getImageData(0, y0, W, y1 - y0); }
      catch (e) { return {err: 'getImageData: ' + e}; }
      const d = img.data, h = y1 - y0;
      let sx = 0, n = 0;
      for (let y = 0; y < h; y += 2) {
        for (let x = 0; x < W; x += 2) {
          const i = (y * W + x) * 4;
          if (d[i + 3] < 128) continue;
          const r = d[i], gg = d[i + 1], b = d[i + 2];
          // 背景是浅米色，与它差异大的算前景
          const dist = Math.abs(r - 247) + Math.abs(gg - 242) + Math.abs(b - 228);
          if (dist > 110) { sx += x; n++; }
        }
      }
      if (n < 40) return null;          // 前景太少，本帧无效
      return {x: sx / n, n: n};
    }

    function loop() {
      frames++;
      const f = fishX();
      if (f && f.err) return resolve({ok: false, why: f.err});
      if (f) {
        const dx = Math.abs(f.x - cx);
        if (dx < bestDx) { bestDx = dx; best = Math.round(dx); }
        if (dx < args.tolX) {
          btn.click();
          return resolve({ok: true, frames: frames, dx: Math.round(dx)});
        }
      }
      if (frames > deadline) {
        return resolve({ok: false, why: 'timeout', frames: frames, bestDx: best});
      }
      requestAnimationFrame(loop);
    }
    loop();
  });
}
"""


def solve_feed(page, verbose=True):
    """投喂鱼干：页面内 rAF 采样，鱼摆到猫嘴上方时点「松钩投喂！」。"""
    st = grab(page)
    title = (st or {}).get("title") or ""
    if "鱼干" not in title:
        return False

    for round_no in (1, 2, 3):        # 题目标注「第 X / 2 关」，多给一轮容错
        res = page.evaluate(FEED_JS, {"tolX": 9, "frames": 900})
        if verbose:
            print("    [feed] 第 %d 次尝试: %s" % (round_no, res))
        if not res or not res.get("ok"):
            return False
        page.wait_for_timeout(1400)

        nxt = page.evaluate("""() => {
          const d = document.querySelector('dialog[open]') || document.querySelector('[role="dialog"]');
          if (!d) return null;
          const h2 = d.querySelector('h2');
          const cv = d.querySelector('.st-pendulum-canvas');
          return {title: h2 ? h2.innerText.trim() : '', hasCanvas: !!cv};
        }""")
        if verbose:
            print("    [feed] 弹窗状态: %s" % (nxt,))
        if not nxt or not nxt.get("hasCanvas"):
            return True
        # 关数推进了就继续，没推进说明时机错了，重试
    return True

'''

s = re.sub(r'FEED_JS = r""".*?"""\s*\n\s*\ndef solve_feed\(.*?(?=\ndef |\Z)', NEW, s, flags=re.S)
open(p, "w", encoding="utf-8").write(s)
print("FEED_JS + solve_feed rewritten")
