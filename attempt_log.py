#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
结构化记录每次领取尝试：失败原因 + 完整操作轨迹。

一次「尝试」= 一轮 try_claim。每轮记录：

    seq        轮次
    at         开始时间
    kind       hourly / daily
    outcome    success / already / fail
    reason     失败原因枚举（见 REASONS）
    trace      动作序列，例如
                 点击领取
                 → 弹窗:投喂鱼干
                 → rAF采样 dx=5 frames=1
                 → 真实鼠标点击 (520,533)
                 → 过关
                 → 第2关:朱印归正
                 → 拖动到 70%
                 → 松手，偏差 1°
                 → 弹窗未关(stillSeal=False)
               → 判定失败
    cooldown   站点给出的冷却秒数
    balance    当时赠金
    elapsed    耗时

输出：
  - stdout 的 [ATTEMPT] 行（GitHub Actions 日志直接可读）
  - 结束时的汇总表（按原因计数）
  - attempts.json（artifact 可下载）
"""

import json
import os
import time

# 失败原因枚举 —— 便于统计和定位
REASONS = {
    "auth_expired":       "登录态失效（S_COOKIE 过期，/api/wallet 401）",
    "success":            "领取成功",
    "already":            "已领过/不可领",
    "no_button":          "找不到领取按钮",
    "click_error":        "点击领取抛异常",
    "no_dialog":          "点击后无弹窗且余额未变",
    "unsupported_type":   "题型不支持（拂尘扫灰/摇签寻吉）",
    "reroll_exhausted":   "换题次数用尽仍未遇到可解题型",
    "reroll_noeffect":    "换题未生效（题目/画卷没变）",
    "solver_exception":   "解题器抛异常",
    "seal_failed":        "朱印归正：角度已对准但判定未过",
    "seal_drag_dead":     "朱印归正：拖动未生效",
    "seal_no_angle":      "朱印归正：测不出角度",
    "feed_failed":        "投喂鱼干：采样未命中或点击无效",
    "feed_no_canvas":     "投喂鱼干：找不到画布",
    "scrub_skipped":      "拂尘扫灰：主动跳过",
    "relic_skipped":      "摇签寻吉：主动跳过",
    "timeout":            "限时内未确认到领取成功",
    "cooldown":           "站点冷却中",
    "unknown":            "未归类",
}


def explain(reason):
    return REASONS.get(reason, reason)


class Recorder:
    def __init__(self, path="attempts.json"):
        self.path = path
        self.records = []
        self._cur = None

    # ---------- 单轮 ----------
    def begin(self, kind, label):
        self._cur = {
            "seq": len(self.records) + 1,
            "at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "kind": kind,
            "label": label,
            "outcome": "fail",
            "reason": "unknown",
            "trace": [],
            "cooldown": None,
            "balance": None,
            "elapsed": 0.0,
            "_t0": time.time(),
        }
        return self._cur

    def step(self, msg):
        """记录一步操作。"""
        if self._cur is not None:
            self._cur["trace"].append(msg)

    def note(self, **kw):
        if self._cur is not None:
            self._cur.update(kw)

    def end(self, outcome, reason, cooldown=None, balance=None):
        if self._cur is None:
            return None
        c = self._cur
        c["outcome"] = outcome
        c["reason"] = reason
        c["cooldown"] = cooldown
        if balance is not None:
            c["balance"] = balance
        c["elapsed"] = round(time.time() - c["_t0"], 1)
        c.pop("_t0", None)
        self.records.append(c)
        self._cur = None
        self._print_one(c)
        self._dump()
        return c

    # ---------- 输出 ----------
    def _print_one(self, c):
        flag = "OK " if c["outcome"] == "success" else ("-- " if c["outcome"] == "already" else "FAIL")
        print("[ATTEMPT #%d] %s | %s | %s | 原因=%s(%s) | 冷却=%s | 赠金=%s | %.1fs"
              % (c["seq"], flag, c["at"], c["label"], c["reason"],
                 explain(c["reason"]), c["cooldown"], c["balance"], c["elapsed"]))
        if c["outcome"] == "fail":
            for i, s in enumerate(c["trace"], 1):
                print("            %2d) %s" % (i, s))

    def summary(self):
        total = len(self.records)
        ok = [r for r in self.records if r["outcome"] == "success"]
        fails = [r for r in self.records if r["outcome"] == "fail"]
        print("\n" + "=" * 74)
        print("尝试汇总：共 %d 轮，成功 %d，失败 %d，跳过 %d"
              % (total, len(ok), len(fails),
                 len([r for r in self.records if r["outcome"] == "already"])))
        if fails:
            cnt = {}
            for r in fails:
                cnt[r["reason"]] = cnt.get(r["reason"], 0) + 1
            print("-" * 74)
            print("%-26s %-6s %s" % ("失败原因", "次数", "说明"))
            for k, v in sorted(cnt.items(), key=lambda x: -x[1]):
                print("%-26s %-6d %s" % (k, v, explain(k)))
        if self.records:
            first = self.records[0]["at"]
            last = self.records[-1]["at"]
            print("-" * 74)
            print("时间跨度: %s ~ %s" % (first, last))
        print("=" * 74 + "\n")
        self._dump()

    def _dump(self):
        try:
            with open(self.path, "w", encoding="utf-8") as f:
                json.dump({"records": self.records,
                           "reasons": REASONS}, f, ensure_ascii=False, indent=2)
        except Exception:
            pass
