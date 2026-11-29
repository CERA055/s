#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""离线验证 CLICK_JS 的坐标换算（不消耗真实试炼次数）。"""

import os
import sys

try:
    from patchright.sync_api import sync_playwright
except ImportError:
    sys.exit("先装: pip install patchright")

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import challenge_solver as C  # noqa: E402

PNG = ("data:image/png;base64,"
       "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")

HTML = (
    '<html><body style="margin:0">'
    '<div class="st-scene-box" style="width:560px;height:336px">'
    '<img id="scene" draggable="false" src="' + PNG + '" '
    'style="width:100%;height:100%;display:block">'
    '</div></body></html>'
)

INJECT = """
() => {
  window.__clicks = [];
  const img = document.getElementById('scene');
  ['pointerdown','pointerup','click'].forEach(function(t){
    img.addEventListener(t, function(e){
      const r = img.getBoundingClientRect();
      window.__clicks.push({type: t,
                            rx: Math.round(e.clientX - r.left),
                            ry: Math.round(e.clientY - r.top)});
    });
  });
  return true;
}
"""


def main():
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True, args=["--headless=new"])
        page = b.new_page()
        page.set_content(HTML)
        page.wait_for_timeout(200)
        page.evaluate(INJECT)
        diag = page.evaluate("""() => {
          const r = document.getElementById('scene').getBoundingClientRect();
          return {ct: typeof window.__clicks, rect: [r.left, r.top, r.width, r.height]};
        }""")
        print("诊断:", diag)

        pts = [[70, 40], [140, 84], [210, 120]]
        ok = page.evaluate(C.CLICK_JS, {"pts": pts, "w": C.RELIC_SCENE_W, "h": C.RELIC_SCENE_H})
        clicks = page.evaluate("() => window.__clicks")
        b.close()

    print("evaluate 返回:", ok)
    clicks = clicks or []
    print("捕获事件数:", len(clicks), "（期望 3 点 x 3 事件 = 9）")

    by_pt = {}
    for c in clicks:
        by_pt.setdefault((c["rx"], c["ry"]), []).append(c["type"])

    expect = [(x * 2, y * 2) for x, y in pts]
    got = sorted(by_pt.keys())
    print("期望落点(2倍缩放):", expect)
    print("实际落点          :", got)

    ok_all = len(got) == len(expect)
    for (ex, ey), (gx, gy) in zip(expect, got):
        dx, dy = abs(ex - gx), abs(ey - gy)
        good = dx <= 2 and dy <= 2
        ok_all = ok_all and good
        print("  (%d,%d) vs (%d,%d)  差(%d,%d)  %s" % (ex, ey, gx, gy, dx, dy, "OK" if good else "FAIL"))

    types_ok = bool(by_pt) and all(
        sorted(v) == ["click", "pointerdown", "pointerup"] for v in by_pt.values())
    print("每点都派发 pointerdown/pointerup/click:", types_ok)
    passed = ok_all and types_ok and len(clicks) == 9
    print("结论:", "通过" if passed else "不通过")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
