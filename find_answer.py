#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
探测：摇签寻吉的答案坐标是不是藏在 React props / 全局变量里。
如果有，就不用做图像识别了。

    python find_answer.py
"""

import json
import os
import sys

try:
    from patchright.sync_api import sync_playwright
except ImportError:
    sys.exit("先装: pip install patchright")

HERE = os.path.dirname(os.path.abspath(__file__))
PROFILE = os.path.join(HERE, ".browser")
COOKIE_FILE = os.path.join(HERE, "cookie.txt")
BASE = "https://casino.soliumbra.com"

PROBE_JS = """
() => {
  const out = {found: [], errors: []};
  const dlg = document.querySelector('dialog[open]');
  if (!dlg) return {ok: false, reason: 'no dialog'};

  const seen = new Set();
  const dump = (obj, depth) => {
    if (!obj || depth > 4) return null;
    if (typeof obj !== 'object') return null;
    if (seen.has(obj)) return null;
    seen.add(obj);
    const o = {};
    for (const k of Object.keys(obj)) {
      if (k.startsWith('__')) continue;
      let v;
      try { v = obj[k]; } catch (e) { continue; }
      if (v === null || v === undefined) continue;
      const t = typeof v;
      if (t === 'string') { o[k] = v.length > 80 ? v.slice(0,80)+'…' : v; }
      else if (t === 'number' || t === 'boolean') { o[k] = v; }
      else if (Array.isArray(v)) {
        if (v.length <= 12 && v.every(x => typeof x !== 'object')) o[k] = v;
        else o[k] = '[array len=' + v.length + ']';
      } else if (t === 'object') {
        const sub = dump(v, depth + 1);
        if (sub && Object.keys(sub).length) o[k] = sub;
      }
    }
    return Object.keys(o).length ? o : null;
  };

  // 1) 遍历 dialog 内所有元素的 React fiber/props
  const all = [dlg, ...dlg.querySelectorAll('*')];
  for (const el of all) {
    for (const k of Object.keys(el)) {
      if (!k.startsWith('__reactProps') && !k.startsWith('__reactFiber')) continue;
      let val;
      try { val = el[k]; } catch (e) { continue; }
      const props = k.startsWith('__reactProps') ? val : (val && val.memoizedProps);
      const d = dump(props, 0);
      if (d) {
        const s = JSON.stringify(d);
        if (/spot|target|hot|coord|pos|point|x:|y:|hit|relic|item/i.test(s)) {
          out.found.push({tag: el.tagName, cls: String(el.className).slice(0,40), key: k, data: d});
        }
      }
    }
  }

  // 2) 看看 window 上有没有暴露的调试对象
  out.windowKeys = Object.keys(window).filter(k =>
    /st|solium|relic|challenge|trial|stage/i.test(k)).slice(0, 40);

  return {ok: true, ...out};
}
"""


def load_cookies():
    raw = os.environ.get("S_COOKIE", "").strip()
    if not raw:
        raw = open(COOKIE_FILE, encoding="utf-8-sig").read().strip()
    raw = raw.lstrip("\ufeff")
    if raw.lower().startswith("cookie:"):
        raw = raw[7:]
    out = []
    for part in raw.replace("\n", ";").split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            out.append({"name": k.strip(), "value": v.strip(),
                        "domain": "casino.soliumbra.com", "path": "/"})
    return out


def main():
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            PROFILE, channel="chrome", headless=False, no_viewport=True,
            ignore_default_args=["--no-sandbox",
                                 "--disable-blink-features=AutomationControlled"])
        ctx.add_cookies(load_cookies())
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(BASE + "/wallet", wait_until="domcontentloaded", timeout=60000)
        try:
            page.wait_for_selector("text=供品与兑换", timeout=25000)
        except Exception:
            page.wait_for_timeout(6000)
        page.wait_for_timeout(1200)

        btn = page.locator('button[aria-label*="整点补给"]').filter(has_text="领取")
        if btn.count() == 0:
            btn = page.locator('button:has-text("领取")')
        if btn.count() == 0:
            print("没有领取按钮（可能已领/冷却）")
            ctx.close()
            return 1
        btn.first.click(timeout=12000)
        page.wait_for_timeout(2600)

        info = page.evaluate(PROBE_JS)
        print("ok:", info.get("ok"), info.get("reason", ""))
        print("window 相关键:", info.get("windowKeys"))
        found = info.get("found") or []
        print("命中 props 数:", len(found))
        for f in found[:6]:
            print("---", f.get("tag"), f.get("cls"))
            print(json.dumps(f.get("data"), ensure_ascii=False)[:900])
        with open(os.path.join(HERE, "answer_probe.json"), "w", encoding="utf-8") as fp:
            json.dump(info, fp, ensure_ascii=False, indent=2)

        ctx.close()
        return 0


if __name__ == "__main__":
    sys.exit(main())
