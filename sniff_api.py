#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
拦截 /api/wallet/claim/* 的响应，看「微试炼」的题目数据是不是服务端下发的。
如果响应里带物件坐标/答案，CI 里就能零识别直接点。

    python sniff_api.py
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

captured = []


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


def on_response(resp):
    try:
        if "claim" not in resp.url and "wallet" not in resp.url:
            return
        if resp.request.method not in ("POST", "GET"):
            return
        body = None
        try:
            body = resp.text()
        except Exception:
            pass
        if body and ("stage" in body or "trial" in body or "relic" in body
                     or "spot" in body or "turnstile" in body):
            captured.append({"url": resp.url, "status": resp.status, "body": body[:4000]})
    except Exception:
        pass


def main():
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            PROFILE, channel="chrome", headless=False, no_viewport=True,
            ignore_default_args=["--no-sandbox",
                                 "--disable-blink-features=AutomationControlled"])
        ctx.add_cookies(load_cookies())
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.on("response", on_response)
        page.goto(BASE + "/wallet", wait_until="domcontentloaded", timeout=60000)
        try:
            page.wait_for_selector("text=供品与兑换", timeout=25000)
        except Exception:
            page.wait_for_timeout(6000)
        page.wait_for_timeout(1200)

        # 冷却检查
        try:
            body = page.locator("body").inner_text(timeout=4000)
        except Exception:
            body = ""
        for w in ("失手次数", "稍歇", "冷却中"):
            if w in body:
                print("!! 冷却中（%s），先不点" % w)
                ctx.close()
                return 3

        btn = page.locator('button[aria-label*="整点补给"]').filter(has_text="领取")
        if btn.count() == 0:
            btn = page.locator('button:has-text("领取")')
        if btn.count() == 0:
            print("没有领取按钮")
            ctx.close()
            return 1

        print("点领取，监听接口…")
        btn.first.click(timeout=12000)
        page.wait_for_timeout(3000)

        print("\n=== 捕获到 %d 条相关响应 ===" % len(captured))
        for c in captured:
            print("--- %s [%s]" % (c["url"].split("/api", 1)[-1], c["status"]))
            print(c["body"][:1500])
            print()

        # 也 dump 当前弹窗的 html，便于对照
        dlg = page.evaluate("""() => {
          const d = document.querySelector('dialog[open]');
          return d ? {title: (d.querySelector('h2')||{}).innerText, html: d.outerHTML.slice(0,3000)} : null;
        }""")
        if dlg:
            print("=== 弹窗 ===")
            print("标题:", dlg.get("title"))

        with open(os.path.join(HERE, "api_sniff.json"), "w", encoding="utf-8") as f:
            json.dump(captured, f, ensure_ascii=False, indent=2)
        print("已存 api_sniff.json")
        ctx.close()
        return 0


if __name__ == "__main__":
    sys.exit(main())
