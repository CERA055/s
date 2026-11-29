#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
加入「投喂鱼干」解法：canvas 内 rAF 高频采样，小鱼干摆到猫嘴边时立刻点「松钩投喂！」。

为什么必须在页面内跑：摆锤周期短，外部每次读取要几十毫秒，误差过大。
在页面里 requestAnimationFrame 每帧读 getImageData，对齐那一帧直接 click。
"""

p = "challenge_solver.py"
s = open(p, encoding="utf-8").read()

FEED_JS = '''
FEED_JS = r"""
(args) => {
  return new Promise((resolve) => {
    const cv = document.querySelector('.st-pendulum-canvas');
    if (!cv) return resolve({ok: false, why: 'no canvas'});
    let g;
    try { g = cv.getContext('2d', {willReadFrequently: true}); }
    catch (e) { return resolve({ok: false, why: 'ctx: ' + e}); }
    let W = cv.width, H = cv.height;
    const btn = document.querySelector('.st-feed-btn');
    if (!btn) return resolve({ok: false, why: 'no button'});

    let frames = 0, bestDx = 1e9, best = null;
    const deadline = args.frames || 900;   // 约 15 秒 @60fps

    function sample() {
      let img;
      try { img = g.getImageData(0, 0, W, H); }
      catch (e) { return {err: 'getImageData: ' + e}; }
      const d = img.data;
      let fx = 0, fy = 0, fn = 0;
      let cx = 0, cy = 0, cn = 0, cbot = 0;
      for (let y = 0; y < H; y += 2) {
        for (let x = 0; x < W; x += 2) {
          const i = (y * W + x) * 4;
          const r = d[i], gg = d[i + 1], b = d[i + 2], a = d[i + 3];
          if (a < 128) continue;
          // 小鱼干：橙黄（R 高、G 中、B 低）
          if (r > 175 && gg > 100 && gg < 200 && b < 120 && (r - b) > 90) {
            fx += x; fy += y; fn++;
          }
          // 猫头：深绿（G 明显高于 R 和 B）
          if (gg > 65 && (gg - r) > 20 && (gg - b) > 8 && r < 150) {
            cx += x; cy += y; cn++;
            if (y > cbot) cbot = y;
          }
        }
      }
      if (!fn || !cn) return null;
      return {
        fishX: fx / fn, fishY: fy / fn, fishN: fn,
        catX: cx / cn, catY: cy / cn, catN: cn, catBottom: cbot,
      };
    }

    function loop() {
      frames++;
      const st = sample();
      if (st && st.err) return resolve({ok: false, why: st.err});
      if (st) {
        // 猫嘴 ≈ 猫头水平中心，垂直在猫头底部附近
        const mouthX = st.catX;
        const mouthY = st.catBottom - H * 0.06;
        const dx = Math.abs(st.fishX - mouthX);
        const dy = Math.abs(st.fishY - mouthY);
        if (dx < bestDx) { bestDx = dx; best = {dx: Math.round(dx), dy: Math.round(dy)}; }
        if (dx < args.tolX && dy < args.tolY) {
          btn.click();
          return resolve({ok: true, frames: frames, hit: {dx: Math.round(dx), dy: Math.round(dy)}});
        }
      }
      if (frames > deadline) {
        return resolve({ok: false, why: 'timeout', frames: frames, best: best});
      }
      requestAnimationFrame(loop);
    }
    loop();
  });
}
"""


def solve_feed(page, verbose=True):
    """投喂鱼干：页面内 rAF 采样，摆动对齐时点「松钩投喂！」。"""
    st = grab(page)
    title = (st or {}).get("title") or ""
    if "鱼干" not in title and "喂" not in title:
        return False

    for round_no in (1, 2):          # 这题标注「第 X / 2 关」，最多两轮
        res = page.evaluate(FEED_JS, {"tolX": 14, "tolY": 26, "frames": 900})
        if verbose:
            print("    [feed] 第 %d 关结果: %s" % (round_no, res))
        if not res or not res.get("ok"):
            return False
        page.wait_for_timeout(1200)
        # 过关后可能还有下一关；若弹窗消失说明整题完成
        nxt = page.evaluate("""() => {
          const d = document.querySelector('dialog[open]') || document.querySelector('[role="dialog"]');
          if (!d) return null;
          const h2 = d.querySelector('h2');
          const cv = d.querySelector('.st-pendulum-canvas');
          return {title: h2 ? h2.innerText.trim() : '', hasCanvas: !!cv};
        }""")
        if not nxt or not nxt.get("hasCanvas"):
            if verbose:
                print("    [feed] 弹窗已关闭，题目完成")
            return True
    return True

'''

# 插到 solve_scrub 之前
anchor = "def solve_scrub(page, verbose=True):"
if FEED_JS.strip() not in s:
    s = s.replace(anchor, FEED_JS.strip() + "\n\n\n" + anchor, 1)
    open(p, "w", encoding="utf-8").write(s)
    print("inserted solve_feed")
else:
    print("already inserted")

# 分发里加上
s = open(p, encoding="utf-8").read()
if '"投喂鱼干" in title' not in s:
    s = s.replace(
        '    if "拂尘扫灰" in title:',
        '    if "投喂鱼干" in title or "喂投鱼干" in title:\n'
        '        return solve_feed(page, verbose), "feed"\n'
        '    if "拂尘扫灰" in title:', 1)
    open(p, "w", encoding="utf-8").write(s)
    print("dispatcher wired")
else:
    print("dispatcher already wired")
