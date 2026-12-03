# 自动签到系统 · 从零复现技术规范

> **这份文档的用途**：交给一个没有任何上下文的 AI（或工程师），它能仅凭本文档从零构建出
> 「定时自动完成站点签到/领取 → 自动破解站点自研挑战 → 拿到奖励」的完整系统，
> 并部署为无需本地机器的云端定时任务。
>
> **验收标准**：见文末 §9。达不到 §9 的任一条，说明实现有误。

---

## 0. 背景：你要对付的是什么

目标站点是一个带排行榜的娱乐站。它的"领取"按钮被两层机制保护：

| 层 | 机制 | 特征 |
|---|---|---|
| 第一层 | Cloudflare Turnstile | 可能静默通过，也可能弹复选框 |
| **第二层** | **站点自研「微试炼」**（真正的难点） | 弹窗内限时 13~18 秒的小游戏，共 4 种题型 |

你的脚本必须：**点领取 → 检测是否弹出微试炼 → 按题型破解 → 等 45 秒确认余额变化 → 失败则读冷却时间等待后重试**。

**核心洞察**：微试炼的判定只在**松手/点击的瞬间**发生，且**拖动过程中画面是实时更新的**。
这让你可以"边拖边测量"，把试错成本降到零。

---

## 1. 前置条件

### 1.1 账号与凭据

需要站点会话 cookie（形如 `s_session=...`）。获取方式二选一：

- **人工**：浏览器登录后从 DevTools 复制整条 cookie 字符串
- **自动**：用 Playwright 持久化 profile 走一次 OAuth 登录，之后 `ctx.cookies()` 导出

保存为环境变量 `S_COOKIE`（云端）或本地文件 `cookie.txt`。
解析时注意：可能带 `Cookie:` 前缀、可能有 UTF-8 BOM、可能多行 —— 都要容错。

### 1.2 运行时依赖

```
python 3.12
patchright          # Playwright 的 stealth 分支，必须用它而不是原版 playwright
opencv-python-headless   # 图像识别；缺失会导致解题器整体失效
numpy
pillow
requests
xvfb                # Linux 无头环境下提供虚拟 X display
```

**必须用 `channel="chrome"` + 有头模式（`headless=False`）+ xvfb**。
纯 headless 会被 Turnstile 判定为机器人，卡住 90 秒超时。

### 1.3 必须剔除的自动化指纹

patchright 默认会加两个 flag，**两个都必须显式剔除**：

```python
ignore_default_args=["--no-sandbox",
                     "--disable-blink-features=AutomationControlled"]
```

- `--no-sandbox`：bot 检测的经典信号
- `--disable-blink-features=AutomationControlled`：**Chrome 会为它弹一条"不受支持的命令行标记"横幅**，等于自报身份

`--remote-debugging-port` 去不掉（Playwright 依赖它），但它只监听 localhost，网页 JS 探不到，可以接受。

---

## 2. 系统架构

```
外部 cron（cron-job.org，每小时 :05）
        │  POST GitHub dispatch API（需 fine-grained PAT）
        ▼
GitHub Actions（ubuntu-latest, timeout 30min）
        │
        ├─ apt install xvfb + pip install 依赖
        ├─ xvfb-run python claim_retry.py hourly,daily
        │       │
        │       ├─ 打开 /wallet，读余额
        │       ├─ 点「领取」按钮
        │       ├─ challenge_solver.grab() 判断有无弹窗
        │       ├─ 有弹窗 → solve_with_reroll → 按题型破解
        │       ├─ 等 45s 内余额变化 → 成功则本轮结束
        │       └─ 失败 → 解析冷却 → sleep → 重试（预算 25 分钟内）
        │
        └─ upload artifact: attempts.json（结构化失败记录）
```

### 2.1 文件职责（共 4 个核心文件）

| 文件 | 职责 | 约行数 |
|---|---|---|
| `challenge_solver.py` | 四种题型的识别与破解；`grab()` 抓取弹窗状态 | 800 |
| `claim_retry.py` | 主流程：领取循环、冷却解析、等待重试 | 360 |
| `attempt_log.py` | 每轮记录 outcome/reason/trace，输出 JSON | 170 |
| `.github/workflows/claim.yml` | CI 编排 | 70 |

**其余文件都是历史调试脚本，不要新建，也不要参考。**

---

## 3. 第一阶段：侦察（不可跳过）

**在写任何解题代码之前，必须先完成侦察**。跳过这步会让你在错误的假设上浪费数天。

### 3.1 抓取弹窗结构

写一个探针脚本：点领取 → 等 3 秒 → 把 `[role="dialog"]` 的 `outerHTML`、所有 `img` 的 `src`
（base64 画卷）、`canvas.toDataURL()`、以及所有元素的几何信息全部 dump 出来。

**必须记录的关键字段**：

```
title      弹窗 h2 文本（题型名）
eyebrow    左上角「第 X / 2 关」
chips      目标顺序（摇签/拂尘用）
sceneSrc   画卷 base64
canvas     canvas base64
now        slider 的 aria-valuenow
buttons    所有按钮文本
```

### 3.2 换题摸题库 —— **有代价，别猛刷**

「换一题」按钮**计入失手次数**。连续刷 50 次会触发 30~60 分钟锁定。
建议：每轮最多换 2~3 次，摸清 4 种题型即可停手。

### 3.3 已知的 4 种题型

| 题型 | title 关键字 | 交互形式 |
|---|---|---|
| 朱印归正 | `朱印归正` | 拖滑块旋转 128×128 印章，使猫头正立 |
| 投喂鱼干 | `投喂鱼干` / `喂投鱼干` | canvas 内摆锤来回荡，荡到猫嘴边时点按钮 |
| 拂尘扫灰 | `拂尘扫灰` | 在画卷上擦 6 次，再点出目标物件 |
| 摇签寻吉 | `摇签寻吉` | 按 chips 顺序点击画卷里的对应物件 |

**题目标注「第 1 / 2 关」，两关题型可能不同**（例如第 1 关投喂鱼干、第 2 关朱印归正）。
过关后必须把控制权交回分发器处理下一关。

---

## 4. 第二阶段：题型解法规范

### 4.1 通用：`grab(page)`

```javascript
const dlg = document.querySelector('dialog[open]')
         || document.querySelector('[role="dialog"]');   // 站点的容器是后者
```

**这是第一个必须踩对的点**：站点用的是 `<div role="dialog">`，不是原生 `<dialog>`。
只写 `dialog[open]` 会永远返回 `ok:false`，表现为"点了没反应"。

### 4.2 朱印归正

**画面事实**（实测，不可更改）：

| 项 | 值 |
|---|---|
| canvas 内部尺寸 | **128 × 128**（CSS 显示 310×180，有缩放） |
| 构图 | 圆形印章：外圈点状装饰 + 内圈粗环 + 中心猫头剪影 |

**猫头解剖结构（用户确认，这是解题关键）**：

- **尖角 = 耳朵**，应该朝**上**
- **圆钝处 = 下巴**，应该朝**下**
- 猫头中心有白色眼睛和鼻子

**解法**：形状模板匹配。

```python
def _shape_mask(im):
    # 1. 灰度 + Otsu 自动二值化
    # 2. 圆形裁切：只保留中心 0.44R 内的像素（丢掉外圈装饰）
    # 3. 前景判据 = 「不与圆边界接触的那一块」
    #    ⚠️ 不能用「取面积较小的一侧」，也不能用「包含中心点的块」
    #       - 面积判据：旋转会让占比跨过 50%，前景/背景翻转 → 180° 歧义
    #       - 中心判据：猫头中心是白眼睛/白鼻子，中心点常落在空洞里
    # 4. 圆外像素一律清零
```

```python
def symmetry_deviation(img_bytes, step=3):
    tmpl = _load_template()          # seal_tmpl_real.png 经同样 pipeline 得到
    im = Image.open(io.BytesIO(img_bytes)).convert("RGB").resize((128, 128))
    best = (1e9, 0)
    for deg in range(0, 360, step):
        rot = _shape_mask(im.rotate(-deg, fillcolor=(245,240,225)))
        iou = (rot & tmpl).sum() / (rot | tmpl).sum()
        if 1 - iou < best[0]:
            best = (1 - iou, deg)
    # 最优附近用 1° 步长细化
    return best[1], best[0]        # (需要顺时针旋转的角度, 1-IoU)
```

**模板怎么来**：取一张真实 canvas，让**人**看图确认「顺时针转多少度是正立」，
然后 `canvas.rotate(-该角度)` 存为 `seal_tmpl_real.png`。
**不要试图用算法自己找"正立"** —— 见 §8.4。

**拖动执行（关键）**：

```
mouse.move(thumb 中心) → mouse.down()
  → 逐点拖到 frac 位置（steps=12）→ 抓 canvas 算角度
  → 找 |角度| 最小的位置
  → 停在最优位置，wait 600ms（让 canvas 稳定、让手势识别认为"已停稳"）
  → 松手前再抓一次复核角度
  → mouse.up() → wait 2200ms
  → 检查弹窗是否消失
```

**成功判据**：`document.querySelector('[role="dialog"]')` 为 null（弹窗关闭）。
**失败判据**：弹窗还在。`stillSeal:false` 但 `gone:false` 也是失败（题目结束但未过关）。

### 4.3 投喂鱼干

**画面事实**：

| 项 | 值 |
|---|---|
| canvas 内部尺寸 | **240 × 140** |
| 背景色 | **(237, 228, 211)** |
| 构图 | 上排：红点悬点 + 摆线 + 小鱼干；下排：三个物件（骰子/猫头/铜钱之一） |
| 按钮 | `.st-feed-btn`，文本「松钩投喂！」 |

**识别方案（纯几何，禁止用颜色 —— 配色每局随机翻转）**：

```javascript
// 1. 前景判据：与背景色的曼哈顿距离 > 150
const isFg = (r,g,b) =>
    (Math.abs(r-237) + Math.abs(g-228) + Math.abs(b-211)) > 150;
// ⚠️ 阈值必须 150。用 90 时下排三个物件会被中间那条横线连成一整块（横跨 208px），切不开。

// 2. 下排（y > 0.60H）列投影切簇，得 3 块
// 3. 猫 = 宽度最大的那块（实测猫宽 36~39px，铜钱/骰子只有 22~27px）
// 4. 上排（y < 0.60H）前景质心 = 小鱼干
// 5. |鱼x - 猫x| < 10 时触发
```

**⚠️ 列投影的步长必须是 1**。用 `x += 2` 会让奇数列恒为 0，每簇被切成碎片，
宽度都不到最小阈值而被过滤掉，表现为 `clusters: []`。

**⚠️ 点击必须用真实鼠标**：

```python
page.mouse.move(bx, by); page.mouse.down(); page.wait_for_timeout(30); page.mouse.up()
```

以下三种**全部无效**（实测）：

```javascript
btn.click();                                  // ✗
btn.dispatchEvent(new PointerEvent('click')); // ✗
img.dispatchEvent(new MouseEvent('click'));   // ✗
```

**因此架构必须是**：页面内用 `requestAnimationFrame` 每帧采样（60fps），
对齐时**只返回按钮坐标**；Python 侧拿到坐标立刻用真实鼠标点。

单帧耗时 < 1ms，从检测到点击总延迟 < 50ms，完全够用。

### 4.4 拂尘扫灰（可选实现）

流程是**两步**，只做第一步不算过：

1. 在画卷上横扫 7~9 行（每行 16 段，每段间隔 14ms），把灰擦散
2. **再点击露出的目标物件**（目标名在 `chips` 里，形如 `找出【葫芦】`，需正则 `【(.+?)】` 提取）

画卷是 `.st-scrub-box > img`，尺寸 336×180（显示尺寸，非 128 系）。
物件识别见 §4.5 的分类器。

**目标识别不出来时宁可不点**——瞎点必然失手，直接返回 `False` 交给上层换题。

### 4.5 摇签寻吉（可选实现）

画卷 280×168，5~6 个物件随机摆放，另有三团低饱和灰影作干扰。

**分类依据（颜色不可用，同种物件有绿/棕/橙多个版本）**：

| 物件 | 判别特征 |
|---|---|
| 骰子 | 有白点 + 长宽比 0.80~1.30 |
| 鱼干 | 长宽比 ≥ 1.25 |
| 葫芦 | 长宽比 < 0.80 且偏亮 |
| 铜铃 | 上窄下宽（taper ≥ 1.5） |
| 猫爪 | 轮廓复杂度高（多瓣） |
| 铜钱 | 填充率低 + 接近正方 |

**这套分类器准确率约 60%，不强求**。识别不出来就返回 `False` 换题。

点击用 §4.3 的 `CLICK_JS`（一次 evaluate 派发全部点击），坐标按
`r.left + rx * r.width / 280` 换算。

### 4.6 题型分发与换题

```python
if "投喂鱼干" in title or "喂投鱼干" in title:  return solve_feed(page)
if "朱印归正" in title:                        return solve_seal(page)
if "拂尘扫灰" in title:                        return solve_scrub(page)
if "摇签寻吉" in title:                        return solve_relic(page)
```

**换题逻辑**（`solve_with_reroll`）：

```
loop max_reroll 次:
    读题型
    可解 → 解；成功则返回
    换题 → 等 1.9s
          → 比对换题前后的 title 和 sceneSrc
          → 两者都没变 = 换题未生效，立即返回（别死循环）
```

**⚠️ 换题会让整题回退到第 1 关**（已过关的第 1 关白过）。所以第 2 关解不了时，
换题的实际收益很低 —— 这点要在设计时接受。

---

## 5. 第三阶段：重试引擎

### 5.1 冷却文案（权威的重试时刻）

失败后站点会在**弹窗内部**显示：

```
试炼失手次数过多，还需歇息 4 分 59 秒。
                    × 先收起
```

解析：

```python
r'还需歇息\s*(\d+)\s*分\s*(\d+)\s*秒'  → 分*60 + 秒
r'还需歇息\s*(\d+)\s*分'                → 分*60
r'还需歇息\s*(\d+)\s*秒'                → 秒
```

**⚠️ 三层坑**：

1. 这段文字**在弹窗里**，不在 `document.body` 中。取文本必须 `body.textContent + dialog.textContent`
2. **必须用 `textContent` 而不是 `innerText`** —— `innerText()` 会漏掉这行
3. 页面上另有一条 `整点补给冷却中，还有 42 分钟` 是**另一个含义**（该奖励本身的刷新等待），
   不要和失手冷却混淆。只认 `还需歇息` 结构。

**别忘了点「先收起」** —— 弹窗不关会挡住后续操作。

### 5.2 主循环

```python
budget_min = 25          # 见 §5.3
deadline = now + budget_min * 60

while 还有未领取的项 and now < deadline:
    for 每个未领项:
        点击领取
        无弹窗 → 查余额：变了算成功；没变则解析冷却
        有弹窗 → solve_with_reroll
                → solver 返回 False 时只需等 6 秒确认到账
                → solver 返回 True 时等满 45 秒（判定可能延迟）
    若全成功 → break
    sleep(min(各冷却) + 20)      # 用 time.sleep，不是 page.wait_for_timeout
    重新加载 /wallet
```

### 5.3 预算与超时（血泪教训）

| 参数 | 值 | 理由 |
|---|---|---|
| 脚本预算 | **25 分钟** | hourly 每小时刷新，单次 run 不需要跑几小时 |
| CI timeout | **30 分钟** | 留 5 分钟给装依赖 |

**曾经设成 330 分钟 / 350 分钟，结果**：单次 run 跑了 **2 小时 3 分钟**，
把后续几小时的 cron 全卡成 `pending`，GitHub 直接取消了排在后面的 run。
表现为"某几个小时完全没跑"。

**另外**：solver 返回 `False`（自己都说没解成）时，**不要照等 45 秒**，
只等 6 秒确认"不是无弹窗直接到账"即可。这一条把单轮从 50 秒压到 10 秒。

### 5.4 无弹窗不一定是失败

冷却刚解除时，点击**不弹挑战、直接发钱**。必须查余额再下结论：

```python
if not st.get("ok"):
    page.wait_for_timeout(1500)
    cur = wallet(page)
    if cur and not cur.get(avail_key, True):
        return True          # 已到账
    return False, parse_cooldown(...)
```

这个误判曾让系统把已经到手的钱记成失败。

---

## 6. 第四阶段：部署到云端

### 6.1 GitHub Actions workflow 要点

```yaml
on:
  schedule:
    - cron: "13 * * * *"      # GitHub 自己的 cron，极不可靠，仅作兜底
  workflow_dispatch:           # 主要靠外部触发

concurrency:
  group: claim
  cancel-in-progress: false    # 排队而非取消

jobs:
  claim:
    runs-on: ubuntu-latest
    timeout-minutes: 30
    steps:
      - checkout / setup-python 3.12
      - sudo apt-get install -y xvfb fonts-noto-cjk
      - pip install patchright requests numpy pillow opencv-python-headless
      - xvfb-run -a --server-args="-screen 0 1600x900x24" \
          python claim_retry.py hourly,daily
      - if: always()
        upload-artifact: attempts.json + seal_samples/*.png
```

**⚠️ `opencv-python-headless` 不能漏**。缺了它 `import cv2` 失败，
整个解题器变成 `None`，表现为"点完按钮就干等 45 秒超时"，
而且**日志里只有一行 `[warn] challenge_solver 不可用: No module named 'cv2'`**，极易被忽略。

### 6.2 外部定时触发

GitHub 的 `schedule` 实测极不可靠（曾 11 小时只触发 1 次，整点前后是高负载丢弃区）。
**必须**用外部服务（cron-job.org 免费档即可）每小时 POST：

```
POST https://api.github.com/repos/{OWNER}/{REPO}/actions/workflows/claim.yml/dispatches
Authorization: Bearer {fine-grained PAT}
Body: {"ref":"main"}
```

PAT 权限：`Actions: Read and write` + `Metadata: Read-only`（后者强制，无害）。

### 6.3 cookie 注入

云端没有浏览器 profile，必须把 cookie 作为 Secret 注入：

```yaml
env:
  S_COOKIE: ${{ secrets.S_COOKIE }}
```

代码里读 `os.environ["S_COOKIE"]`，解析成 Playwright 的 cookie 数组：

```python
{"name": k, "value": v, "domain": "example.com", "path": "/"}
```

**cookie 过期**会让脚本以非 0 退出，job 变红，GitHub 会发邮件告警 —— 这是有意的。

---

## 7. 观测与记录

每一轮必须留下结构化记录，否则出问题只能靠猜。

### 7.1 记录格式

```
[ATTEMPT #3] FAIL | 2026-11-30 21:33:38 | 整点补给 | 原因=cooldown(站点冷却中) | 冷却=283 | 赠金=92000 | 46.6s
             1) 点击 整点补给 领取
             2) 弹窗出现: 摇签寻吉 · 领整点补给
             3) [reroll 0] 摇签寻吉 | 第 1 / 2 关
             4) [reroll] 换题后: 投喂鱼干 · 领整点补给
             ...
             37) 6 秒内未确认成功，失败原因=cooldown
```

### 7.2 失败原因枚举（必须分类，不能只写"失败"）

| key | 含义 |
|---|---|
| `success` | 领取成功 |
| `already` | 已领过/不可领 |
| `no_button` | 找不到领取按钮 |
| `click_error` | 点击抛异常 |
| `no_dialog` | 点击后无弹窗且余额未变 |
| `unsupported_type` | 题型不在能力范围（换题用尽） |
| `reroll_exhausted` | 换题次数用尽 |
| `reroll_noeffect` | 换题未生效（题目/画卷没变） |
| `solver_exception` | 解题器抛异常 |
| `seal_failed` | 朱印归正：角度已对准但判定未过 |
| `seal_drag_dead` | 朱印归正：拖动未生效 |
| `seal_no_angle` | 朱印归正：测不出角度 |
| `feed_failed` | 投喂鱼干：采样未命中/点击无效 |
| `feed_no_canvas` | 投喂鱼干：找不到画布 |
| `scrub_skipped` / `relic_skipped` | 主动跳过 |
| `timeout` | 限时内未确认成功 |
| `cooldown` | 站点冷却中 |

### 7.3 trace 采集（零侵入写法）

不要改解题器内部去打点。用 stdout tee：

```python
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    result = fn(*args, **kwargs)
out = buf.getvalue()
print(out, end="")                       # 原样回放到日志
for line in out.splitlines():
    if re.search(r"\[seal\]|\[feed\]|\[reroll|题型", line):
        rec.step(line.strip())           # 提取成结构化轨迹
```

### 7.4 结束汇总

```
尝试汇总：共 5 轮，成功 2，失败 3
失败原因                   次数   说明
unsupported_type          2     题型不支持
cooldown                  1     站点冷却中
```

同时写 `attempts.json`，用 `if: always()` 上传成 artifact —— 即使 job 失败也要能取到。

---

## 8. 陷阱清单（每一项都真实踩过，会浪费你数小时到数天）

### 8.1 选择器

- 挑战容器是 `<div role="dialog">`，**不是** `<dialog>`。只查 `dialog[open]` 永远拿不到。

### 8.2 事件

- `element.click()` / `dispatchEvent(new PointerEvent)` / `dispatchEvent(new MouseEvent)`
  **全部不被接受**。只有 Playwright 的真实 `page.mouse.*` 有效。
- 因此高频采样必须在页面内做（rAF），Python 只负责拿坐标后点击。

### 8.3 依赖

- CI 缺 `opencv-python-headless` → 解题器整体失效，日志只有一行 warn。
- Linux 必须 `xvfb-run`，纯 headless 过不了 Turnstile。

### 8.4 图像判据（最容易反复翻车的地方）

| 错误做法 | 后果 |
|---|---|
| 用颜色区分物件 | 配色每局随机翻转，必错 |
| 用「面积较小的一侧」定前景 | 旋转会跨过 50%，前景/背景翻转 → **180° 歧义**，角度偏 177° |
| 用「包含中心点的连通块」定前景 | 猫头中心是白眼睛/白鼻子，中心落在空洞里 |
| 前景阈值取 90（投喂鱼干） | 下排三物件被横线连成一块，切不开 |
| 列投影步长用 2 | 奇数列恒 0，簇被切碎，`clusters: []` |

**正确做法**：形状判据用「不与圆边界接触的块」；颜色完全不参与；阈值实测标定。

### 8.5 冷却与失手

- 失手惩罚是**固定约 283 秒**（4 分 43 秒），不是递增。
- 换题**计入失手**，刷多了会锁 30~60 分钟。
- 冷却文案**在弹窗内**且 `innerText` 读不到。

### 8.6 CI 编排

- 单次 run 跑太久会把后续 cron 挤成 pending 并被取消 → 预算必须 ≤ 30 分钟。
- GitHub 原生 cron 不可靠 → 必须外部触发。

### 8.7 代码维护

- 用正则批量改代码时，`re.sub(r'def foo\(.*?(?=\ndef )', ...)` 这种模式
  **会吃掉后一个定义**（实测把 `LABELS` 和 `import ... as CS` 一起删了，
  导致云端 `NameError` 秒挂）。改完必须跑一次真实入口，不能只看 `py_compile`。

---

## 9. 验收清单

按顺序验证，全部通过才算完成：

| # | 检查项 | 通过标准 |
|---|---|---|
| 1 | 云端能装完依赖 | job 日志出现 `按站点冷却时间重试领取` 步骤开始 |
| 2 | 能读到账户 | 日志出现 `赠金 XXXXX` |
| 3 | 能找到领取按钮 | 日志出现 `找到 1 个「整点补给 领取」按钮` |
| 4 | 能识别题型 | 日志出现 `[challenge] 题型: XXX` |
| 5 | 投喂鱼干能过 | `[feed] dx=N` + `真实鼠标点击` + 状态变为第 2 关 |
| 6 | 朱印归正能过 | `[seal] 松手后: {'gone': True}` |
| 7 | 能确认到账 | 日志出现 `确认到账！赠金 XXX`，且余额实际增加 |
| 8 | 冷却重试生效 | 失败后日志出现 `还需歇息 X 分 Y 秒` 与 `等 N 分 M 秒后重试` |
| 9 | 记录完整 | artifact 里 `attempts.json` 含每条 trace 与 reason |
| 10 | 连续 3 小时稳定 | 每小时都出现一次 `OK` 记录 |

**最终判据**：连续 3 天，每天都能看到 `hourly` 和 `daily` 的余额增加，
且单次 run 耗时都在 30 分钟内。

---

## 10. 已知能力边界（如实告知需求方，不要粉饰）

| 题型 | 能力 | 说明 |
|---|---|---|
| 投喂鱼干 | ✅ 稳定 | dx 2~9 均可命中 |
| 朱印归正 | ✅ 可用 | 角度误差 ~7°，实测能过 |
| 拂尘扫灰 | ⚠️ 半成品 | 擦灰有效，点目标依赖分类器，约 60% 准确 |
| 摇签寻吉 | ⚠️ 半成品 | 同上 |

**因此**：两关里只要出现「投喂鱼干」或「朱印归正」，就有较大概率通关；
若两关都是另两种，换题重来。

**实测命中率**：约 25% 的单次尝试能成功，但因为有「冷却→重试」循环，
25 分钟内通常能成功一次（实测 5 次尝试中 2 次成功）。

---

## 附录 A：必须实机标定的量

以下数值**不能靠猜**，必须自己抓图测量（本文档给出的是实测值，可直接用）：

```python
# 朱印归正
SEAL_CANVAS = (128, 128)
SEAL_CIRCLE_RATIO = 0.44           # 圆裁半径 = min(w,h) * 0.44
SEAL_TEMPLATE = "seal_tmpl_real.png"   # 人工确认「正立」后 rotate(-角度) 生成
SEAL_ANGLE_STEP = 3                # 粗扫步长，细化用 1

# 投喂鱼干
FEED_CANVAS = (240, 140)
FEED_BG = (237, 228, 211)
FEED_FG_THRESHOLD = 150
FEED_CAT_ROW = 0.60                # y > 0.60H 为下排
FEED_TOL_X = 10                    # |鱼x - 猫x| < 10 触发
FEED_MAX_FRAMES = 900              # 约 15 秒 @60fps

# 摇签寻吉
RELIC_SCENE = (280, 168)

# 重试
BUDGET_MIN = 25
CONFIRM_WAIT_SOLVED = 45           # solver 说成功时等多久
CONFIRM_WAIT_FAILED = 6            # solver 说失败时等多久
COOLDOWN_PAD = 20                  # 冷却基础上多等 20 秒

# CI
JOB_TIMEOUT_MIN = 30
```

## 附录 B：成功日志长什么样

```
=== 第 3 轮 21:51:15 ===
  点击 整点补给 领取
  弹窗出现: 投喂鱼干 · 领整点补给
    [reroll 0] 投喂鱼干 | 小猫神突击查岗 · 第 1 / 2 关
    [feed] 第 1 次: {'ok': True, 'frames': 1, 'dx': 7, 'catX': 72, 'fishX': 65,
                     'clusters': [72, 146, 198], 'widths': [34, 17, 23], 'btn': [562, 675]}
    [feed] 真实鼠标点击 (562, 675)
    [feed] 状态: {'title': '朱印归正', 'stage': '第 2 / 2 关', 'hasCanvas': False}
    [feed] 进入下一关: 朱印归正 · 领整点补给
    [challenge] 题型: 朱印归正
    [seal] 初始偏差 160° (对称差异 0.27) timer=18s
    [seal] 最佳 45% 处 偏差 1°
    [seal] 松手前实测偏差 1°
    [seal] 松手后: {'gone': True}          ← 过关
  解题返回: handled=True kind=feed
  确认到账！赠金 184000
[ATTEMPT #3] OK  | 2026-11-30 21:51:15 | 整点补给 | 原因=success | 赠金=184000 | 17.0s
```

## 附录 C：失败日志长什么样（用于对照排查）

```
  点击 整点补给 领取
  弹窗出现: 摇签寻吉 · 领整点补给
    [reroll 0] 摇签寻吉 | 第 1 / 2 关
    [reroll] 换题后: 第 1 / 2 关 | 朱印归正 · 领整点补给
    [reroll 1] 朱印归正 | 第 1 / 2 关
    [seal] 初始偏差 88°
    [seal] 最佳 20% 处 偏差 3°
    [seal] 松手后: {'gone': False, 'stillSeal': False}   ← 未过关
    [reroll 1] 解题 -> False seal
    [reroll] 没有换题入口，放弃
  站点提示：还需歇息 4 分 43 秒
  点「先收起」关闭弹窗
  6 秒内未确认成功，失败原因=cooldown(站点冷却中)
```

---

*本文档由实际运行系统反向整理，所有数值、正则、阈值均来自实测。*
