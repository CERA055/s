# casino.soliumbra.com 自动领取（后台版）

> **本文档是历史记录**：§一~§三、§五~§十一 描述早期「纯 HTTP + 打码平台」方案（已被站点自研微试炼淘汰）。
> 现在跑的是 `claim_retry.py` + `challenge_solver.py`（xvfb + 有头 Chrome）；从零复现看 [SPEC.md](SPEC.md)，云端步骤见其 §6。

## 一、Cloudflare 是怎么拦的

**「服务端按需索要 Turnstile」的 step-up 模式，不是首页挑战页。**

静态抓 HTML 什么都看不到 —— `GET /` 返回 1787 字节纯静态 SPA 外壳，没有
`cf-mitigated: challenge`，没有 `/cdn-cgi/challenge-platform/`，`/cdn-cgi/trace` 直出 200。
挑战是**在你点「领取」发请求之后**才出现。

代码（`/assets/index-RJkm-6Ng.js` 偏移 883396）：

```js
if (Z === "hourly" && z instanceof Ze && z.code === "hourly_turnstile_required") {
  const X = z.details;              // ← 服务端下发，前端无硬编码
  if (X?.action === "turnstile-hourly"
      && typeof X.siteKey === "string" && typeof X.cData === "string") {
    b({ challenge: { action: X.action, siteKey: X.siteKey, cData: X.cData } });
```

| 事实 | 含义 |
|---|---|
| `hourly_turnstile_required` | 只有 **hourly** 有这个分支，daily 没有 |
| `siteKey / cData / action` 服务端下发 | 无法预取，必须先打一次请求 |
| `action === "turnstile-hourly"` | 打码时必须带 |
| 回填 `{"cf-turnstile-response": token}` 重发 | 原接口，不是新端点 |
| 按 session / IP 声誉 / 频率判定 | 不是恒定必验 |
| token 常与 UA 绑定 | 打码平台回传的 `userAgent` 必须用于回填 |

## 二、能不能绕过

1. **让它不索要**（零成本先试）：手机真浏览器手领一次，拿到 `cf_clearance` 后导出完整 cookie。
   `cf_clearance` 绑 UA+IP，4G 的 IP 漂移会失效。
2. **自动满足它**（全自动）：details 明文下发 → 提交 CapSolver/YesCaptcha（带 siteKey+action+cdata）
   → 回填 token 并换 UA。脚本已实现。
3. **真浏览器**：Turnstile 非交互模式对真浏览器通常自动过，但 Termux 跑不动 Chromium。

## 三、后台方案怎么选

关键前提：**签到是纯 HTTP，不需要浏览器**。所以「后台」的本质是「有个地方能常年按点发请求」。

| 方案 | 后台可靠性 | 成本 | cookie 在哪 | 适合 |
|---|---|---|---|---|
| **GitHub Actions** | ★★★★★ 不用你开机 | 免费 | GitHub Secrets | 推荐默认 |
| VPS / NAS / 树莓派 | ★★★★★ | 有机器就行 | 自己机器 | 已有设备 |
| 手机 Termux 守护 | ★★★ 会被 Doze 杀 | 免费 | 手机上 | 不想让 cookie 出本机 |
| 手机 Tasker / Auto.js | ★★ 要屏幕 / 被杀 | 免费 | 手机上 | 不推荐 |

**手机后台不可靠的根因**：Android Doze 在锁屏静止后会把进程冻住，`crond` 到点根本不触发，
唤醒后才补跑一次。`crond` 在 Termux 里就废在这儿，所以下面给的是 `while` + `wakelock` 轮询版。

## 四、GitHub Actions（当前方案）

> 本节已按 2026-12 的现状重写。完整从零步骤（建仓 → Secret → fine-grained PAT →
> cron-job.org → 验收 → 排错）在 [**SPEC.md §6**](SPEC.md#6-第四阶段部署到云端)。

现在云端跑的是 `claim_retry.py` + `challenge_solver.py`：xvfb + 有头 Chrome 过 Turnstile，
再由解题器处理站点的「微试炼」题型，失败按站点冷却时间等待后重试。**不再是纯 HTTP 方案**，
所以旧版这里的 CapSolver / Telegram 变量都不需要了。

| 项 | 现状 |
|---|---|
| 入口 | `workflow_dispatch`（cron-job.org 每小时 :05 打 dispatch API） |
| 兜底 | GitHub 自带 `cron: "13 * * * *"`，实测极不可靠，忽略它 |
| 单次 run | `timeout-minutes: 30`，脚本自身预算 25 分钟 |
| Secret | 只有 `S_COOKIE`（整条 Cookie 头）一个 |
| 仓库可见性 | **Public**（Actions 分钟不限；private 的 2000 分钟/月撑不住 24×30min/天） |

试跑：Actions → s → Run workflow，日志里出现 `=== 第 1 轮` 与 `确认到账！赠金` 即通。

`continue-on-error: true` 让领取失败时 job 依旧显示绿色，**不要用绿灯/失败邮件当监控**，
判据只有 artifact `claim-log/attempts.json` 里的 `outcome`。
## 五、手机 Termux（cookie 不出本机）

```bash
pkg install python termux-api
pip install requests
mkdir -p ~/s && cd ~/s   # 放 s_claim.py + cookie.txt
chmod +x run_termux.sh
mkdir -p ~/.termux/boot
cp run_termux.sh ~/.termux/boot/claim.sh && chmod +x ~/.termux/boot/claim.sh
```

三件必须做的，否则一定被杀：

1. 装 **Termux:Boot** 插件并打开一次（开机自启）
2. 系统设置 → 电池 → Termux → **不限制 / 允许后台活动**
3. `run_termux.sh` 里的 `termux-wake-lock`（已自带）

`run_termux.sh` 用 `while true; sleep 20` 轮询，整点后 05 分领补给，零点那轮连 daily 一起做。
纯 `crond` 在 Doze 下不可靠，所以没用它。

## 六、用法

```bash
python s_claim.py --check                     # 验登录态
python s_claim.py --kind daily
python s_claim.py --kind hourly               # 有打码平台会自动用
python s_claim.py --all --notify --quiet-ok   # daily + hourly，只在失败时推 TG
```

退出码：

| 码 | 含义 |
|---|---|
| 0 | 成功（含 `hourly_not_ready` 这种正常态） |
| 1 | 一般失败 |
| 2 | 登录态失效，重新导出 cookie |

## 七、验证过的

`test_stepup.py` 用本地 mock server 模拟服务端索要 Turnstile：

```
[1] hourly(带 solver) -> ok=True  claimed_after_turnstile
[2] daily(无需验证)   -> ok=True  claimed
[3] hourly(无 solver) -> ok=False turnstile_needed      ← 如实报告，不假装成功
[4] hourly(手动 token)-> ok=True  claimed_after_turnstile
ALL PASS
```

断言了「回填请求的 UA 必须换成解 token 时的 UA」。另外实测过环境变量注入路径能正常打到
真实站点（`S_COOKIE` 伪造值 → 真实 401，退出码 2）。

```bash
python test_stepup.py
```

---

## 八、部署快照（2026-11-27，历史）

| 项 | 值 |
|---|---|
| 仓库 | https://github.com/CERA055/s （快照时为 private，现已 public） |
| 工作流 | `claim.yml`，`cron: "3 * * * *"` → 每小时第 3 分跑 |
| Secret | `S_COOKIE`（`s_session` 那一条，53 字节） |
| 首次验证 | run 45858142698，14s，全绿 |
| 实测领取 | 2026-11-27 00:00:52 daily +700000；00:01:00 hourly +140000，全程未触发 Turnstile |

> 以上是 2026-11-27 纯 HTTP 方案时期的快照。当前部署：仓库 **public**、入口 `workflow_dispatch`（cron-job.org 每小时 :05）、`timeout-minutes: 30`、脚本预算 25 分钟；详见 §四 与 SPEC.md §6。

## 九、配置时踩到的坑（都是真踩出来的）

1. **gh 打印 "Authentication complete." 后不能立刻杀进程。**
   它还要写 hosts/凭据库，脚本一 `terminate()`，授权在 GitHub 侧成功但本地什么都没留。
   表现为「明明授权了，`gh auth status` 还说没登录」。必须 `proc.wait()` 等它自己退出。

2. **推送 `.github/workflows/*.yml` 需要 `workflow` scope。**
   默认 `repo` scope 不够，报 `refusing to allow an OAuth App to create or update workflow`。
   `gh auth refresh -h github.com -s workflow` 补上。

3. **PowerShell 5.1 会把无 BOM 的 UTF-8 `.ps1` 当 GBK 读。**
   中文全变乱码（`瑙ｅ帇鍒?`），引号错配报一堆 `MissingEndCurlyBrace`。
   解决办法：脚本存成 UTF-8 **with BOM**。

4. **here-string 的结束符 `"@` 必须顶格**，缩进就会解析失败。

5. **`gh secret set` 不要写 `--body -`**，那会把字面量 `-` 存成 secret 值。
   不给 `--body` 时它从 stdin 读，管道传进去才对。

6. **本地分支 `master` vs 仓库默认 `main`**：`git push -u origin main` 会 refspec 不匹配。

7. **`$ErrorActionPreference = "Stop"` 会把原生命令的 stderr 当终止错误**，
   `gh repo view` 查一个不存在的仓库就直接中断脚本。改成 `Continue` 自己看 `$LASTEXITCODE`。

8. **Android 上浏览器 cookie 拿不到**：未 root 时 `/data/data` 不可达，且 v20 用
   Android Keystore 加密。**桌面 Edge 的 Cookies 文件被运行中的进程独占锁定**，
   `copy2`、纯字节读、`immutable=1` URI 全部 `PermissionError`。
   最后是 Playwright 的 `context.cookies()` 直接拿内存里的 cookie 解决的 ——
   这是唯一能拿到 HttpOnly 会话的方式。

## 十、cookie 过期怎么办

Discord OAuth 的 session 会失效（实测约 28~30 天）。表现：run 只跑几秒就结束，
日志写 `登录态失效：/api/wallet 返回 401`，原因 `auth_expired`，并且 job 变红。

重新拿 cookie 一条命令：

```bash
python capture_login.py --push   # 弹 Chrome 登录一次，写 cookie.txt 并更新 Secret S_COOKIE
gh workflow run claim.yml        # 想立刻验证就打一发；不打就等下一个 :05
```

`capture_login.py` 用持久化 profile（`.browser/`）。隔了一个月，Discord 那边通常也要重新授权
（可能还要收一次验证码）。没有 `gh` 就手动把 `cookie.txt` 里的值贴到
Repo → Settings → Secrets → `S_COOKIE`。
---

## 十一、cron 踩坑：整点高负载会直接丢掉任务

**现象**：2026-11-27 00:25 部署完成，到 11:33 只有 **1 次** `schedule` 运行（08:57），
其余 11 个小时的 cron 全部没触发。补领只能靠手动 `gh workflow run`。

**根因**：`cron: "3 * * * *"` 撞在 GitHub 官方点名的拥堵时段。

> High load times include the start of every hour. To decrease the chance of delay,
> schedule your workflow to run at a different time of the hour.
> — GitHub Docs, *Events that trigger workflows → schedule*

`:00~:05` 是全网仓库最集中的区间，任务被延迟甚至静默丢弃。这不是延迟，是**丢**。

**修复**：改成 `17` 和 `47`，双份冗余，都避开整点。

**一个有用的实测结论**：整点补给**整点后整小时都能领**——
08:57 领到、11:34 领到，都在整点后 30~57 分钟。所以完全不用卡整点，
只要每小时可靠触发一次就行。

### 如果错峰之后还是漏

GitHub 免费额度按分钟计（private repo 2000 分钟/月），
2 次/小时 ≈ 1488 分钟/月已经接近上限，不能再加次数。兜底两条路：

1. **外部定时器**（推荐）：cron-job.org 免费，每小时 POST 一次 GitHub dispatch API
   ```
   POST https://api.github.com/repos/CERA055/s/actions/workflows/claim.yml/dispatches
   Authorization: Bearer <fine-grained PAT, 只开 Actions:write>
   Accept: application/vnd.github+json
   Body: {"ref":"main"}
   ```
   需要一个新的 fine-grained PAT，权限只给这一个仓库的 `Actions: write`。

2. **仓库转 public + 长跑 job**：public repo 的 Actions 分钟数免费无限，
   可以起一个 `timeout-minutes: 330` 的 job 内部循环领，对 cron 的依赖从每小时降到每 5.5 小时。
   代价是代码和运行日志公开（cookie 在 secret 里不会泄露，但余额会打在日志里）。

### 当前限制

- 2 次/小时覆盖 11 分钟和 41 分钟两个时间点，仍可能漏。
- 漏了就是漏了——`hourly` 每小时重置，无法补领。
- 每次运行约 15 秒，按分钟计费向上取整。
---

## 十二、长跑方案（当前架构）与杀软冲突

### 为什么改成 daemon

第一版是「cron 每小时唤醒 → 跑 15 秒 → 退出」。实测这套在 11 小时里只成功 1 次，
因为 GitHub 的 schedule 在整点高负载时会静默丢弃任务。

现在换成：**cron 只当唤醒信号，`daemon.py` 一次启动连续跑 5.5 小时**，
在内部自己按整点领。可靠性要求从「每小时成功」降到「每 5.5 小时成功一次」，
容错窗口直接扩大 5.5 倍。

```
cron :07 唤醒 → daemon 跑 05:xx~10:xx → 期间自己领 5-6 次
排队的 cron 在 daemon 退出后立刻接手
```

验证：2026-11-27 13:01:30 daemon 在 13:00 那轮领到了 140000。

### 本地计划任务被卡巴斯基删了

加本地 `schtasks` 冗余时，任务创建成功但几分钟后消失。原因是这三件事连起来
在卡巴斯基 System Watcher 眼里就是后门：

| 行为 | 对应 ATT&CK |
|---|---|
| `schtasks /sc hourly` 注册定时任务 | T1053.005 Scheduled Task |
| 定时拉起 `python.exe` 跑脚本 | 解释器持久化 |
| 脚本定期 POST 到远程站点 | T1071 应用层协议回连 |

在卡巴斯基里把这个目录 / 这个任务排除后重建即可。

### 编码坑（第三次踩）

`.bat` 必须纯 ASCII（cmd 按 GBK 读）；`.ps1` 必须 UTF-8 **with BOM**（PowerShell 5.1 无 BOM 就当 ANSI）；
`claim.log` 首次创建用 `utf-8-sig` 写入，否则 PowerShell `Get-Content` 读出来全是乱码。

## 十三、命名

所有 `soliumbra*` 已重命名为 `s*`：目录 `s/`、主脚本 `s_claim.py`、
仓库 `CERA055/s`（public）、secret `S_COOKIE`、计划任务 `SClaim`。
只有目标域名 `casino.soliumbra.com` 保留原样。
---

## 十四、站点自研「微试炼」（2026-11-29 上线）

Cloudflare Turnstile 之外，站点又加了一层自己的挑战，弹窗标题统一是
「小猫神突击查岗 · 微试炼」，限时 13~15 秒（顶部那条"线香"就是倒计时）。

已探明 4 种题型：

| 题型 | 结构 | 判定方式 |
|---|---|---|
| **朱印归正** | `canvas.st-seal-canvas` (128×128) + `div[role=slider][aria-valuemin=0][aria-valuemax=1000]` | 拖滑块把猫脸扶正，**松手时判定** |
| **拂尘扫灰** | `div.st-scrub-box > img` + 计数器「已拂开 N / 6」 | 在画卷上擦 6 次 |
| **摇签寻吉** | `span.st-target-chip`（壹→贰→叁）+ `img.st-scene-box` (base64 画卷) | 按顺序点画卷里的对应物件 |
| **投喂鱼干** | 未取到 DOM | 拖拽 |

### 关键设计：拖动中测量，松手前不判定

朱印归正的滑块拖动时 canvas 实时重绘，但判定只在 `mouse.up()` 那一瞬。
所以可以 `mouse.down()` 后一路拖、一路 `canvas.toDataURL()` 取图算角度，
找到最正的位置再 `up()` —— **全程零试错成本**。

角度用"对称性扫描"：把深红掩码（排除棕色外框）按不同角度旋转，
取左右镜像差异最小的角度。在样本上稳定收敛到 51~55°，差异值 7.51（最差 22.86）。

### 摇签寻吉的画卷识别

画卷 280×168，5~6 个物件随机摆在固定槽位，另有三团低饱和灰影作干扰。
用「饱和度筛候选 + 颜色/形状分类」，在 challenge_03 上 5/5 命中：

| 物件 | 判别特征 |
|---|---|
| 铜钱 | red > 0.30（橙红圆环） |
| 铜铃 | 0.10 < red ≤ 0.30（棕身 + 红顶珠） |
| 骰子 | white > 0.06 且 0.85 ≤ 长宽比 ≤ 1.25 |
| 鱼干 | val < 105（最暗、细长） |
| 葫芦 | 长宽比 < 0.85 且 val > 140（最亮） |
| 令牌 | green > 0.45（绿牌） |

识别出坐标后，**必须在一次 `page.evaluate` 里连点**：

```js
for (const [rx, ry] of pts) {
  for (const t of ['pointerdown','pointerup','click']) {
    img.dispatchEvent(new PointerEvent(t, {clientX, clientY, bubbles:true}));
  }
}
```

三次点击全在同一个 tick 内，总耗时 < 50ms。

**为什么不能用鼠标逐个点**：通过 MCP/CUA 每次点击是一次工具往返，约 2 秒，
3 次就是 6 秒，而限时只有 5~13 秒——物理上做不完。

### 冷却机制（踩过的坑）

连续失手会触发：「没领到：试炼失手次数过多，请稍歇片刻再来」，**持续 30 分钟以上**。
冷却期内每点一次领取都会继续累计，所以 `gui_claim.py` 里加了守卫：

```python
LOCK_WORDS = ("失手次数", "稍歇", "冷却中", "试炼失手")
if any(w in page_body): 直接跳过本轮，不点
```

换一题（「换一题」/「再来一题」）**也算一次失手**，所以不要为了摸题库猛点。

### 顺带修掉的自动化指纹

patchright 默认会给 Chrome 加两个 flag，都是明显的 bot 特征：

| flag | 问题 |
|---|---|
| `--no-sandbox` | 无沙箱，bot 检测的经典信号 |
| `--disable-blink-features=AutomationControlled` | **Chrome 会直接弹横幅**"您使用的是不受支持的命令行标记" |

两个都要显式剔除：

```python
ignore_default_args=["--no-sandbox",
                     "--disable-blink-features=AutomationControlled"]
```

`--remote-debugging-port` 去不掉（Playwright 依赖它），但它只监听 localhost，网页 JS 探不到。

### 投喂鱼干（2026-11-29 攻克）

**两关制**：题目标注「第 1 / 2 关」，两关题型可能不同（例如第 1 关投喂鱼干、
第 2 关朱印归正或摇签寻吉）。solve_feed 过关后会把控制权交回 solve_challenge
继续处理下一关。

**画面结构**（实测）：

| 项 | 值 |
|---|---|
| canvas 内部尺寸 | **240 x 140**（CSS 显示 310x180，注意换算） |
| 背景色 | **(237, 228, 211)** |
| 元素 | 顶部红点(悬点) + 摆线 + 小鱼干；下排三个物件 |
| 按钮 | utton.st-feed-btn 「松钩投喂！」 |

**识别方案（纯几何，不用颜色 —— 颜色每局都变，橙鱼/绿鱼/红鱼、绿猫/黑猫/红猫都出现过）**：

1. 前景判据：|R-237|+|G-228|+|B-211| > 150
   - **阈值必须 150**：90 时下排三个物件会被中间那条横线连成一整块
2. 下排（y > 0.60H）做列投影切簇 → 应得 3 块
   - **猫 = 宽度最大的那块**（实测猫宽 36~39px，铜钱/骰子只有 23~27px）
3. 上排（y < 0.60H）前景质心 = 小鱼干
4. |鱼x - 猫x| < 10 时触发

**致命坑：合成事件不被接受**

`js
btn.click();                              // ✗ 无效
btn.dispatchEvent(new PointerEvent(...)); // ✗ 无效
`

只有**真实鼠标**才行：

`python
page.mouse.move(bx, by); page.mouse.down(); page.wait_for_timeout(30); page.mouse.up()
`

所以流程是「页面内 rAF 只负责报警并回传按钮坐标，Python 侧立刻用真实鼠标点」。
实测 dx=1 时点击，第 1 关稳定通过。

