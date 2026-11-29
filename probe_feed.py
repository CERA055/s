#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
诊断投喂鱼干：抽到该题时，把 canvas 的完整像素图 + 页面里所有可能的状态对象都 dump 出来。
目标：找到「猫的 x」和「鱼的 x」在 JS 里的出处，彻底绕开图像识别。
"""

import base64
import json
import os
import sys
import time

try:
    from patchright.sync_api import sync_playwright
except ImportError:
    sys.exit("先装: pip install patchright")

HERE = os.path.dirname(os.path.abspath(__file__))
PROFILE = os.path.join(HERE, ".browser")
COOKIE_FILE = os.path.join(HERE, "cookie.txt")
OUT = os.path.join(HERE, "feed_hunt")
BASE = "https://casino.soliumbra.com"

PROBE = r"""
() => {
  const out = {canvas: null, state: [], raf: [], globals: []};
  const cv = document.querySelector('.st-pendulum-canvas');
  if (cv) {
    try { out.canvas = {w: cv.width, h: cv.height, dataUrl: cv.toDataURL('image/png')}; }
    catch (e) { out.canvas = {err: String(e)}; }
  }

  // 1) 扫 canvas 元素自身及祖先的 React props/fiber，找带坐标的字段
  const seen = new Set();
  const scan = (obj, depth, path) => {
    if (!obj || typeof obj !== 'object' || depth > 3 || seen.has(obj)) return null;
    seen.add(obj);
    const o = {};
    for (const k of Object.keys(obj)) {
      if (k.startsWith('__')) continue;
      let v; try { v = obj[k]; } catch (e) { continue; }
      if (v === null || v === undefined) continue;
      const t = typeof v;
      if (t === 'number' || t === 'string' || t === 'boolean') {
        if (typeof v === 'string' && v.length > 60) continue;
        o[k] = v;
      } else if (Array.isArray(v) && v.length <= 10 && v.every(x => typeof x !== 'object')) {
        o[k] = v;
      } else if (t === 'object' && depth < 3) {
        const sub = scan(v, depth + 1, path + '.' + k);
        if (sub && Object.keys(sub).length) o[k] = sub;
      }
    }
    return Object.keys(o).length ? o : null;
  };

  let el = cv;
  let hop = 0;
  while (el && hop < 8) {
    for (const key of Object.keys(el)) {
      if (!key.startsWith('__reactProps') && !key.startsWith('__reactFiber')) continue;
      let val; try { val = el[key]; } catch (e) { continue; }
      const props = key.startsWith('__reactProps') ? val : (val && val.memoizedProps);
      const d = scan(props, 0, hop + ':' + key.slice(0, 16));
      if (d) out.state.push({hop: hop, tag: el.tagName, cls: String(el.className).slice(0, 40), data: d});
    }
    el = el.parentElement;
    hop++;
  }

  // 2) window 上可疑的全局
  for (const k of Object.keys(window)) {
    if (/pend|swing|fish|cat|feed|trial|stage|challenge/i.test(k)) {
      let v; try { v = window[k]; } catch (e) { continue; }
      const d = scan(v, 0, k);
      if (d) out.globals.push({key: k, data: d});
    }
  }
  return out;
}
"""


def load_cookies():
    raw = open(COOKIE_FILE, encoding="utf-8-sig").read().strip().lstrip("\ufeff")
    if raw.lower().startswith("cookie:"):
        raw = raw[7:]
    out = []
    for part in raw.replace("\n", ";").split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            out.append({"name": k.strip(), "value": v.strip(),
                        "domain": "casino.soliumbra.com", "path": "/"})
    return out


def title_of(page):
    return page.evaluate("""() => {
      const d = document.querySelector('dialog[open]') || document.querySelector('[role="dialog"]');
      if (!d) return '';
      const h2 = d.querySelector('h2');
      return h2 ? h2.innerText.trim() : '';
    }""")


def main():
    os.makedirs(OUT, exist_ok=True)
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            PROFILE, channel="chrome", headless=False, no_viewport=True,
            ignore_default_args=["--no-sandbox",
                                 "--disable-blink-features=AutomationControlled"])
        ctx.add_cookies(load_cookies())
        page = ctx.pages[0] if ctx.pages else ctx.new_page()

        for attempt in range(12):
            page.goto(BASE + "/wallet", wait_until="domcontentloaded", timeout=60000)
            try:
                page.wait_for_selector("text=供品与兑换", timeout=25000)
            except Exception:
                page.wait_for_timeout(6000)
            page.wait_for_timeout(1000)

            btn = page.locator('button[aria-label*="整点补给"]').filter(has_text="领取")
            if btn.count() == 0:
                btn = page.locator('button:has-text("领取")')
            if btn.count() == 0:
                print("[%d] 无领取按钮" % attempt)
                time.sleep(4)
                continue
            try:
                btn.first.click(timeout=10000)
            except Exception:
                continue
            page.wait_for_timeout(2800)

            t = title_of(page)
            print("[%d] %s" % (attempt, t or "(无弹窗)"))
            if "鱼干" in t:
                info = page.evaluate(PROBE)
                stamp = int(time.time())
                cv = info.get("canvas") or {}
                if cv.get("dataUrl"):
                    with open(os.path.join(OUT, "canvas_%d.png" % stamp), "wb") as f:
                        f.write(base64.b64decode(cv["dataUrl"].split(",", 1)[1]))
                    print("  canvas 尺寸:", cv.get("w"), "x", cv.get("h"))
                with open(os.path.join(OUT, "probe_%d.json" % stamp), "w", encoding="utf-8") as f:
                    json.dump({"title": t,
                               "canvasSize": [cv.get("w"), cv.get("h")],
                               "state": info.get("state"),
                               "globals": info.get("globals")}, f,
                              ensure_ascii=False, indent=2)
                page.screenshot(path=os.path.join(OUT, "probe_%d.png" % stamp))
                print("  已存 probe_%d.json / canvas_%d.png" % (stamp, stamp))
                print("  state 条目:", len(info.get("state") or []),
                      " globals:", len(info.get("globals") or []))
                ctx.close()
                return 0

            # 换一题
            for sel in ('.st-refresh-btn', 'button:has-text("再来一题")'):
                loc = page.locator(sel)
                if loc.count():
                    try:
                        loc.first.click(timeout=4000)
                        break
                    except Exception:
                        pass
            page.wait_for_timeout(1600)

        print("12 次没遇到投喂鱼干")
        ctx.close()
        return 2


if __name__ == "__main__":
    sys.exit(main())
