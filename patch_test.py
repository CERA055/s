#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""给 test_challenge 加换题重试，和 gui_claim 的行为对齐。"""

p = "test_challenge.py"
s = open(p, encoding="utf-8").read()

old = '''        handled, kind = C.solve_challenge(page, verbose=True)
        print("解题: handled=%s kind=%s" % (handled, kind))
'''
new = '''        handled, kind = C.solve_challenge(page, verbose=True)
        print("解题: handled=%s kind=%s" % (handled, kind))

        # 解不了就换一题，最多换 3 次
        if not handled:
            for attempt in range(3):
                acted = False
                for sel in ('.st-refresh-btn', 'button:has-text("再来一题")'):
                    loc = page.locator(sel)
                    if loc.count():
                        try:
                            loc.first.click(timeout=5000)
                            acted = True
                            break
                        except Exception:
                            pass
                if not acted:
                    print("  换题入口没了，放弃")
                    break
                print("  换一题（第 %d 次）…" % (attempt + 1))
                page.wait_for_timeout(2000)
                handled, kind = C.solve_challenge(page, verbose=True)
                print("  解题: handled=%s kind=%s" % (handled, kind))
                if handled:
                    break
'''

if old not in s:
    print("anchor missing")
else:
    s = s.replace(old, new, 1)
    open(p, "w", encoding="utf-8").write(s)
    print("patched test_challenge with retry")
