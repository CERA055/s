#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
把「是否锁定」的判断从"读文本"改成"点击后有没有弹窗"。

原因：截图里看得到「没领到：试炼失手次数过多」，但它在
textContent / 伪元素 / 属性里全都找不到 —— 是点击失败后的瞬时反馈，
刷新即消失。唯一可靠的信号是：点击后挑战弹窗出没出来。
"""

import re

# ---------- 1) test_challenge.py ----------
p = "test_challenge.py"
s = open(p, encoding="utf-8").read()

old = '''        print("点击领取…")
        btn.first.click(timeout=15000)
        page.wait_for_timeout(3200)
        page.screenshot(path=os.path.join(HERE, "after_click.png"))

        handled, kind = C.solve_challenge(page, verbose=True)'''
new = '''        print("点击领取…")
        btn.first.click(timeout=15000)
        page.wait_for_timeout(3200)
        page.screenshot(path=os.path.join(HERE, "after_click.png"))

        # 硬信号：点完没有挑战弹窗 = 服务端拒绝了（失手过多）
        _st = C.grab(page)
        if not _st.get("ok"):
            print("!! 点击后没有挑战弹窗 → 判定为失手过多/锁定，停手")
            ctx.close()
            return 3

        handled, kind = C.solve_challenge(page, verbose=True)'''
if old in s:
    s = s.replace(old, new, 1)
    open(p, "w", encoding="utf-8").write(s)
    print(p, "patched (dialog-missing => locked)")
else:
    print(p, "anchor missing")

# ---------- 2) gui_claim.py ----------
p = "gui_claim.py"
s = open(p, encoding="utf-8").read()
marker = '            target.click(timeout=15000)\n'
if marker in s and "点击后没有挑战弹窗" not in s:
    s = s.replace(
        marker,
        marker +
        '            page.wait_for_timeout(3000)\n'
        '            # 硬信号：点了却没弹挑战 = 服务端拒绝（失手过多）\n'
        '            if CS is not None:\n'
        '                _st = CS.grab(page)\n'
        '                if not _st.get("ok"):\n'
        '                    print("  点击后没有挑战弹窗 → 失手过多，本轮放弃")\n'
        '                    return 3\n', 1)
    open(p, "w", encoding="utf-8").write(s)
    print(p, "patched")
else:
    print(p, "skipped")
