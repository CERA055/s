((args) => {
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
})