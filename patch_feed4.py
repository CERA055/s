#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
修 FEED_JS 两个 bug：
  1. 列投影 x += 2 导致奇数列全 0，簇被切碎 → 改成步长 1
  2. 背景色用实测值 (237,228,211)，不是猜的 (247,242,228)
"""

P = "challenge_solver.py"
s = open(P, encoding="utf-8").read()

# 1) 背景色
s = s.replace(
    "    const isFg = (r, gg, b) =>\n"
    "      (Math.abs(r - 247) + Math.abs(gg - 242) + Math.abs(b - 228)) > 110;",
    "    // 背景实测为 (237,228,211)（画布四角采样）\n"
    "    const BG = [237, 228, 211];\n"
    "    const isFg = (r, gg, b) =>\n"
    "      (Math.abs(r - BG[0]) + Math.abs(gg - BG[1]) + Math.abs(b - BG[2])) > 90;", 1)

# 2) 列投影步长 1（两处：找猫的循环 + 诊断循环）
s = s.replace(
    "      for (let y = 0; y < h; y += 2) {\n"
    "        for (let x = 0; x < W; x += 2) {\n"
    "          const i = (y * W + x) * 4;\n"
    "          if (d[i + 3] < 128) continue;\n"
    "          if (isFg(d[i], d[i + 1], d[i + 2])) col[x] += 1;\n"
    "        }\n"
    "      }",
    "      for (let y = 0; y < h; y += 2) {\n"
    "        for (let x = 0; x < W; x += 1) {   // 步长必须为 1，否则奇数列恒 0、簇被切碎\n"
    "          const i = (y * W + x) * 4;\n"
    "          if (d[i + 3] < 128) continue;\n"
    "          if (isFg(d[i], d[i + 1], d[i + 2])) col[x] += 1;\n"
    "        }\n"
    "      }", 1)

s = s.replace(
    "        for (let y = y0d; y < y1d; y += 2) {\n"
    "          for (let x = 0; x < W; x += 2) {\n"
    "            const i = (y * W + x) * 4;\n"
    "            if (d0[i + 3] < 128) continue;\n"
    "            const dd = Math.abs(d0[i] - 247) + Math.abs(d0[i + 1] - 242) + Math.abs(d0[i + 2] - 228);\n"
    "            if (dd > 110) { cnt++; col2[x] += 1; }\n"
    "          }\n"
    "        }",
    "        for (let y = y0d; y < y1d; y += 2) {\n"
    "          for (let x = 0; x < W; x += 1) {\n"
    "            const i = (y * W + x) * 4;\n"
    "            if (d0[i + 3] < 128) continue;\n"
    "            const dd = Math.abs(d0[i] - BG[0]) + Math.abs(d0[i + 1] - BG[1]) + Math.abs(d0[i + 2] - BG[2]);\n"
    "            if (dd > 90) { cnt++; col2[x] += 1; }\n"
    "          }\n"
    "        }", 1)

open(P, "w", encoding="utf-8").write(s)
print("fixed: column step + background color")
