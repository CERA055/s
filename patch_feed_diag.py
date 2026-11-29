#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""给 FEED_JS 加诊断：失败时回报画布真实尺寸、背景采样、以及前景统计。"""

P = "challenge_solver.py"
s = open(P, encoding="utf-8").read()

# 在 catX 判定失败处补诊断
old = "    if (catX === null) return resolve({ok: false, why: 'cat not found', clusters: clusters});"
new = """    if (catX === null) {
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
          for (let x = 0; x < W; x += 2) {
            const i = (y * W + x) * 4;
            if (d0[i + 3] < 128) continue;
            const dd = Math.abs(d0[i] - 247) + Math.abs(d0[i + 1] - 242) + Math.abs(d0[i + 2] - 228);
            if (dd > 110) { cnt++; col2[x] += 1; }
          }
        }
        diag.fgCount = cnt;
        diag.maxCol = Math.round(Math.max.apply(null, Array.from(col2)));
        diag.dataUrl = cv.toDataURL('image/png').slice(0, 40) + '...';
      } catch (e) { diag.err = String(e); }
      return resolve({ok: false, why: 'cat not found', clusters: clusters, diag: diag});
    }"""

if old not in s:
    print("anchor missing")
else:
    s = s.replace(old, new, 1)
    open(P, "w", encoding="utf-8").write(s)
    print("diagnostics added")
