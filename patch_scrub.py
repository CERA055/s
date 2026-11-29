#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""重写 solve_scrub：擦散灰之后，还要点一下露出的目标物件。"""

import re

p = "challenge_solver.py"
s = open(p, encoding="utf-8").read()

new_fn = '''def solve_scrub(page, verbose=True):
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
    target_name = (st.get("chips") or [None])[0]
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
    if pick is None and items:
        # 兜底：目标没识别出来就点最大的那个
        pick = max(items, key=lambda x: x["feat"]["area"])
        if verbose:
            print("    [scrub] 目标「%s」未识别，退而点最大物件 %s"
                  % (target_name, pick["name"]))

    if pick is None:
        return False

    page.evaluate(CLICK_JS, {"pts": [[pick["cx"], pick["cy"]]],
                             "w": RELIC_SCENE_W, "h": RELIC_SCENE_H})
    if verbose:
        print("    [scrub] 已点击 %s @ (%d,%d)" % (pick["name"], pick["cx"], pick["cy"]))
    page.wait_for_timeout(900)
    return True

'''

s2 = re.sub(r'def solve_scrub\(page.*?(?=\ndef |\Z)', new_fn, s, flags=re.S)
if s2 == s:
    print("solve_scrub not found")
else:
    open(p, "w", encoding="utf-8").write(s2)
    print("solve_scrub rewritten")
