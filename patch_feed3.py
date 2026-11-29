#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""FEED_JS v3：先真的把猫找出来（下排三簇取中间），再用它的 x 对准鱼。"""

P = "challenge_solver.py"
s = open(P, encoding="utf-8").read()

JS = r'''FEED_JS = r"""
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

    const isFg = (r, gg, b) =>
      (Math.abs(r - 247) + Math.abs(gg - 242) + Math.abs(b - 228)) > 110;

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

    // 1) 找猫：下半部列投影 -> 三簇 -> 中间那个
    let catX = null, clusters = null;
    try {
      const y0 = Math.floor(H * 0.58), y1 = Math.floor(H * 0.98);
      const img = g.getImageData(0, y0, W, y1 - y0);
      const d = img.data, h = y1 - y0;
      const col = new Float32Array(W);
      for (let y = 0; y < h; y += 2) {
        for (let x = 0; x < W; x += 2) {
          const i = (y * W + x) * 4;
          if (d[i + 3] < 128) continue;
          if (isFg(d[i], d[i + 1], d[i + 2])) col[x] += 1;
        }
      }
      const cs = clustersOf(col, 3);
      clusters = cs.map(v => Math.round(v));
      if (cs.length >= 2) {
        cs.sort((a, b) => a - b);
        catX = cs.length >= 3 ? cs[1] : cs[Math.floor(cs.length / 2)];
      } else if (cs.length === 1) {
        catX = cs[0];
      }
    } catch (e) { return resolve({ok: false, why: 'cat probe: ' + e}); }

    if (catX === null) return resolve({ok: false, why: 'cat not found', clusters: clusters});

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
          btn.click();
          return resolve({ok: true, frames: frames, dx: Math.round(dx),
                          catX: Math.round(catX), fishX: Math.round(fx),
                          clusters: clusters});
        }
      }
      if (frames > deadline) {
        return resolve({ok: false, why: 'timeout', frames: frames,
                        bestDx: best, catX: Math.round(catX), clusters: clusters});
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
        res = page.evaluate(FEED_JS, {"tolX": 8, "frames": 900})
        if verbose:
            print("    [feed] 第 %d 次: %s" % (round_no, res))
        if not res or not res.get("ok"):
            return False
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
            return True
    return True
'''

start = s.index('FEED_JS = r"""')
end = s.index("def solve_scrub(")
s = s[:start] + JS + "\n\n" + s[end:]
open(P, "w", encoding="utf-8").write(s)
print("FEED_JS v3 installed")
