#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""hunt_daemon：换题后命中投喂鱼干的分支也要调用 solve_feed。"""

p = "hunt_daemon.py"
s = open(p, encoding="utf-8").read()

old = '                        print("  ★★★ 投喂鱼干（换题后）已存 feed_%d.*" % stamp, flush=True)'
new = ('                        print("  ★★★ 投喂鱼干（换题后）已存 feed_%d.*" % stamp, flush=True)\n'
       '                        try:\n'
       '                            import challenge_solver as CS2\n'
       '                            _r2 = CS2.solve_feed(page, verbose=True)\n'
       '                            print("  [feed] 解题结果: %s" % (_r2,), flush=True)\n'
       '                            page.wait_for_timeout(1500)\n'
       '                            page.screenshot(path=os.path.join(OUT, "feed_after_%d.png" % stamp))\n'
       '                            w = page.evaluate("""() => fetch(\'/api/wallet\', {credentials:\'include\'}).then(r=>r.json())""")\n'
       '                            print("  [feed] 钱包:", (w or {}).get("wallet"), flush=True)\n'
       '                        except Exception as _e2:\n'
       '                            print("  [feed] 异常:", _e2, flush=True)')

if old not in s:
    print("anchor missing")
else:
    s = s.replace(old, new, 1)
    open(p, "w", encoding="utf-8").write(s)
    print("patched: swapped-branch now solves feed")
