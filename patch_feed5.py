#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FEED_JS v5：不再"取中间簇当猫"。改为按【纯白像素占比】挑猫。

依据两次截图对比：
  骰子：方形 + 少量白点
  铃铛：钟形，深色，几乎无白
  猫  ：圆脸 + 两只白眼 + 白鼻 + 白胡须 —— 白色占比明显最高
背景是 (237,228,211)，不算纯白，所以阈值取 R,G>245 就能只圈到猫脸的白。
"""

P = "challenge_solver.py"
s = open(P, encoding="utf-8").read()

old_block_start = s.index("    // 1) 找猫：下半部列投影 -> 三簇 -> 中间那个")
old_block_end = s.index("    if (catX === null) {")

NEW_BLOCK = r'''    // 1) 找猫：下半部列投影 -> 簇 -> 白色占比最高的那个簇 = 猫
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
      const spans = [];
      let st = -1;
      for (let x = 0; x < W; x++) {
        if (col[x] > 3) { if (st < 0) st = x; }
        else if (st >= 0) { spans.push([st, x - 1]); st = -1; }
      }
      if (st >= 0) spans.push([st, W - 1]);
      const good = spans.filter(sp => (sp[1] - sp[0]) >= 8);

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
            if (d[i] > 245 && d[i + 1] > 245 && d[i + 2] > 235) white++;
          }
        }
        scores.push(tot ? white / tot : 0);
      }
      whiteScores = scores.map(v => Math.round(v * 1000) / 1000);

      if (good.length) {
        let bi = 0;
        for (let k = 1; k < scores.length; k++) if (scores[k] > scores[bi]) bi = k;
        catX = (good[bi][0] + good[bi][1]) / 2;
      }
    } catch (e) { return resolve({ok: false, why: 'cat probe: ' + e}); }

'''

s = s[:old_block_start] + NEW_BLOCK + s[old_block_end:]

# 返回值里带上 whiteScores 便于诊断
s = s.replace("clusters: clusters});", "clusters: clusters, whiteScores: whiteScores});")

open(P, "w", encoding="utf-8").write(s)
print("FEED_JS v5: cat chosen by white-pixel ratio")
