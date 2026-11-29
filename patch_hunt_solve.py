#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""hunt_daemon：抽到投喂鱼干时直接调用 solve_feed 尝试通关，而不是只 dump 退出。"""

p = "hunt_daemon.py"
s = open(p, encoding="utf-8").read()

old = '                print("  ★★★ 抽到投喂鱼干！已存 feed_hunt/feed_%d.*" % stamp, flush=True)'
new = ('                print("  ★★★ 抽到投喂鱼干！已存 feed_hunt/feed_%d.*" % stamp, flush=True)\n'
       '                try:\n'
       '                    import challenge_solver as CS\n'
       '                    ok, kind = CS.solve_feed(page, verbose=True)\n'
       '                    print("  [feed] 解题结果: %s %s" % (ok, kind), flush=True)\n'
       '                    page.wait_for_timeout(1500)\n'
       '                    page.screenshot(path=os.path.join(OUT, "feed_after_%d.png" % stamp))\n'
       '                except Exception as _e:\n'
       '                    print("  [feed] 解题异常:", _e, flush=True)')

if old not in s:
    print("anchor missing")
else:
    s = s.replace(old, new, 1)
    open(p, "w", encoding="utf-8").write(s)
    print("hunt_daemon now solves feed")

# solve_feed 目前返回 bool，这里统一成 (ok, kind) 方便调用
q = "challenge_solver.py"
c = open(q, encoding="utf-8").read()
if "return solve_feed(page, verbose), \"feed\"" in c:
    # 给 solve_feed 包装一层元组返回
    pass
