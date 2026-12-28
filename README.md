<div align="center">

# 🔥 续火花

### Douyin Local Streak Renewal Script

**配置驱动的本地自动化引擎 —— 在正确的时间，把正确的消息，发给正确的人。**

[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Playwright](https://img.shields.io/badge/Playwright-Automation-45ba4b?logo=playwright&logoColor=white)](https://playwright.dev/)
[![Windows](https://img.shields.io/badge/Platform-Windows-0078D6?logo=windows&logoColor=white)]()
[![MIT](https://img.shields.io/badge/License-MIT-blue)](LICENSE)
[![Config-Driven](https://img.shields.io/badge/Architecture-Config--Driven-ff6a3d)]()
[![AGENTS.md](https://img.shields.io/badge/Agent-Ready-8a2be2)](AGENTS.md)

</div>

---

## 这是什么

`续火花` 是一套**完全运行在本机、100% 配置驱动**的定时私信引擎。每天在你定义的时刻自动拉起本机 Edge，复用本地浏览器登录态，依次进入指定好友的抖音主页、打开私信面板、键入并**真正提交**一条消息（表情或一句话），用于维持「火花」。

它不是爬虫，不采集数据，不联网回传。好友列表、消息文案、登录 Cookie、执行日志、失败截图全部留在本地磁盘；仓库本身是一份**不含任何个人信息的、可直接公开分发的源码**。

设计上把「调度 / 目标 / 内容」三层从 Python 代码中彻底抽离：

| 层 | 由谁决定 | 载体 |
| --- | --- | --- |
| **何时发** | 使用者 | `schedule.rounds` —— 轮数任意、时刻任意、跨零点 `day_offset` |
| **发给谁** | 使用者 | `targets` · `添加用户.bat` · `--add`（整段分享口令自动提取短链） |
| **发什么** | 使用者 | 全局 `messages` 池，或 `targets[].message` 每人专属文案 / 专属候选池 |
| **怎么算成功** | 引擎 | 5 步发送流水 + 轮次状态去重 + 追加式日志 + 失败自动截图 |

Windows 计划任务只负责「到点把进程拉起来」；轮次守候、去重、异常兜底、浏览器生命周期全在脚本内闭环。`setup_task.py` 按配置**动态生成**任务 XML，因此仓库里没有任何硬编码的个人路径或用户名。其他 Agent 按 [`AGENTS.md`](AGENTS.md) 的接口契约接入即可，`--list --json` 提供机器可读配置视图 —— **定制无需改动一行 Python 源码**。

> [!WARNING]
> 这是自动化操作抖音网页版的工具，可能触发平台风控或违反平台使用条款，账号有被限制的风险。请自行评估后再使用，作者不承担由此产生的任何后果。仅建议用于自己的账号、低频、小范围场景。本项目与抖音 / 字节跳动无任何关联。

---

## 功能

- **双时点两轮**：23:59 启动第一轮，同一个进程守候到 00:01 发第二轮；Windows 计划任务也配置 23:59 + 00:01 两个触发点作兜底。
- **不重复发送**：`发送状态.json` 按「火花夜 + 轮次」记录完成情况；`运行锁.lock` 防止两个进程同时抢同一个浏览器配置。
- **真的发消息**：每个用户走完 5 步并逐步写日志 —— 定位主页 → 点「私信」 → 输入框键入内容 → 点发送/回车提交 → 确认输入框清空且会话中出现该消息。
- **可核查**：`执行日志.txt` 追加记录，`截图/` 在失败时自动留证；`自检.bat` 只读检查环境、计划任务、触发点、轮次状态、上次结果。
- **可选 · 每用户不同消息**：`targets` 每项可单独写 `message`（字符串固定发，或字符串数组作为该用户专属候选池）；不写则用全局 `messages` 随机。日志会标注每个用户的消息来源。
- **可选 · 发链接即加用户**：双击 `添加用户.bat` 粘贴主页链接或整段分享口令，自动提取短链、去重、追加到 `config.json`；也支持 `--add` 命令行。
- **自主定时 / Agent 友好**：`schedule.rounds` 定义任意多轮与任意时刻，计划任务触发点按它自动生成；`--list --json` 提供机器可读配置接口，见 `AGENTS.md`。

---

## 架构一览

```
Windows 任务计划程序   ← setup_task.py 按 schedule.rounds 动态生成 N 个触发点
        │  到点拉起（交互式登录态）
        ▼
    run.py  ──►  续火花.py
                  ├─ load_schedule()     解析轮次表，向后兼容无 schedule 的旧配置
                  ├─ 发送状态.json      按「火花夜 + 轮次」幂等去重
                  ├─ 运行锁.lock        防并发抢同一 BrowserProfile
                  ├─ Playwright + Edge  复用本地登录态，非无头、反自动化检测
                  └─ run_round()        逐用户 5 步发送 ──► 执行日志.txt / 截图/
```

调度与执行解耦：间隔短的轮次由**单进程连续守候**，间隔长的轮次由**独立触发点各自拉起**，二者都靠状态文件收敛到「每轮恰好一次」。

---

## 目录结构

```
.
├── 续火花.py              主脚本（发送 / 调度 / 自检 / 日志）
├── run.py                 计划任务用的英文入口，避免中文命令行乱码
├── login.py               首次扫码登录辅助脚本
├── setup_task.py          动态生成计划任务 XML（不含个人路径）
├── config.example.json    配置模板（首次运行自动复制成 config.json）
├── requirements.txt       playwright
├── 首次登录.bat           扫码登录一次
├── 注册定时任务.bat       生成 XML 并注册每日双触发点任务
├── 取消定时任务.bat       删除计划任务
├── 自检.bat               只读自检
├── 立即发一次.bat         手动跑一轮（不改正式轮次状态）
├── 添加用户.bat           粘贴主页链接，自动加入续火花用户列表
├── 使用说明.txt           本地简明说明
├── .gitignore             排除所有个人/运行数据
├── AGENTS.md              给其他 Agent 的接入与扩展说明
└── LICENSE                MIT
```

以下文件**运行时生成，且已被 `.gitignore` 排除**，不会出现在仓库里：`config.json`、`任务定义.xml`、`BrowserProfile/`（登录 Cookie）、`执行日志.txt`、`截图/`、`发送状态.json`、`运行锁.lock`、`__pycache__/`。

---

## 快速开始（Windows）

环境：Windows 10/11、Python 3.9+、Microsoft Edge 已安装、电脑在 23:59 保持开机且 Windows 处于登录状态。

```bash
# 1. 安装依赖
python -m pip install -r requirements.txt
```

2. 添加要续火花的用户，两种方式任选：

   - **双击 `添加用户.bat`**：粘贴主页链接或整段分享口令后回车，自动提取短链、去重、写入 `config.json`，并打印当前用户列表。
   - **命令行**：`python 续火花.py --add "https://v.douyin.com/xxxxxxxxxxx/" --name 好友A --message 晚安`

   也可以直接编辑 `config.json`（首次运行会自动从 `config.example.json` 复制一份）：

```json
"targets": [
  { "name": "好友A", "url": "https://v.douyin.com/xxxxxxxxxxx/", "enabled": true, "message": "晚安" }
]
```

   `message` 可选：字符串 = 该用户固定发这条，字符串数组 = 该用户专属候选池随机选一条；不写则用全局 `messages` 随机。

> 抖音 App 分享口令形如「长按复制此条消息… https://v.douyin.com/xxxxxxxxxxx/ …」。`添加用户.bat` 和 `--add` 都能从整段口令里自动提取链接，末尾 `:1pm`、`0@2.com` 之类是口令固有字符，会被忽略。

3. 双击 `首次登录.bat` → 在打开的 Edge 里用抖音 App 扫码登录 → 回黑窗口按回车。登录态存进 `BrowserProfile/`，以后自动复用。
4. 双击 `注册定时任务.bat` → 出现 `SUCCESS` 即注册完成。它会按 `config.json` 的 `schedule.rounds` 生成对应数量的触发点，默认任务名 `XuHuoHua`。

   想改时间或增减轮次：编辑 `schedule.rounds`（见下方「自定义定时与扩展」），再重新双击 `注册定时任务.bat`。

可选：双击 `自检.bat` 看环境是否就绪；双击 `立即发一次.bat` 手动跑一轮验证效果（**别频繁用，容易触发风控**）。

---

## 配置项（`config.json`）

| 字段 | 说明 | 默认 |
| --- | --- | --- |
| `targets` | 目标用户列表：`name` 备注、`url` 主页短链、`enabled` 是否启用 | `[]`（必须自行填写） |
| `targets[].message` | **可选**：该用户专属消息（字符串固定发）或专属候选池（字符串数组随机选）；不写则用全局 `messages` | 无 |
| `messages` | 全局消息池，每轮随机选一条；只留一条即固定发送 | `["🔥", "续火花"]` |
| `schedule.rounds` | **自主定时**：轮次表，长度任意；每项 `time`(HH:MM)、`name`、`day_offset`(相对首日加几天，或用 `next_day: true`) | `23:59` + 次日 `00:01` |
| `schedule.task_name` | Windows 计划任务名；改后需重新注册 | `XuHuoHua` |
| `schedule.max_wait_seconds` | 单进程守候下一轮的上限，超出则交给计划任务对应触发点独立启动 | `480` |
| `schedule.catch_up_minutes` | 错过触发后的补发容差（分钟） | `60` |
| `schedule.night_boundary_hour` | 「火花夜」分界小时，用于状态去重的日期键 | `12` |
| `round_names` | 两轮在日志里的名字 | `{"1": "23:59 轮", "2": "00:01 轮"}` |
| `random_delay_seconds` | 首轮前随机延迟，别调大以免漂出时间窗口 | `[0, 10]` |
| `between_targets_seconds` | 同轮内用户之间的间隔 | `[3, 8]` |
| `typing_delay_ms` | 逐字输入的按键间隔，模拟真人 | `[60, 160]` |
| `headless` | `false` 显示 Edge 窗口（推荐），`true` 无窗口 | `false` |
| `channel` | Playwright 浏览器通道 | `msedge` |

---

## 自定义定时与扩展

时间点不写死在代码里。改 `schedule.rounds` 即可，例如每天只在睡前发一轮：

```json
"schedule": { "rounds": [ { "time": "22:30", "name": "睡前轮" } ] }
```

轮次间隔较长时（如 `08:00` / `20:00`），单进程不会傻等 —— 计划任务会为每一轮注册独立触发点，各自启动、由 `发送状态.json` 去重；间隔较短时则一个进程连续守候，避免抢同一个浏览器配置。跨零点用 `day_offset: 1`。

命令行接口：`--add` 加用户、`--remove` 删用户、`--list --json` 输出机器可读配置、`--check` 自检、`--now` 立即跑一轮。完整配置契约、退出码与扩展点见 **[AGENTS.md](AGENTS.md)**，专门给其他 Agent 接入用。

---

## 每天怎么检查

打开 `执行日志.txt` 拉到最底下，每晚的结构是：

```
===== 续火花 开始 =====
===== 第1轮（23:59 轮）开始，共 N 个用户 =====
  [第1轮][1/N] 好友A 消息选择：「晚安」（用户专属消息）
  [1/N] … 第1步 … 第5步：私信已发送成功「晚安」 …
===== 第1轮结果：成功 N / 存疑 0 / 失败 0 / 共 N =====
===== 第2轮（00:01 轮）开始，共 N 个用户 =====
===== 第2轮结果：成功 N / 存疑 0 / 失败 0 / 共 N =====
===== 本次结果：第1轮 成功N/存疑0/失败0，第2轮 成功N/存疑0/失败0 =====
```

失败会写明原因并在 `截图/` 留一张当时的页面截图。抖音网页版私信入口的 DOM 经常改版，脚本内置了多组候选选择器，若日志出现「未找到私信按钮 / 面板未加载」并附截图，按截图调整选择器即可。

---

## 时间精度的如实说明

抖音 IM 面板是异步加载的，实测单轮 3 个用户约需 2~3 分钟。因此：

- 第 1 轮末尾可能跨过 00:01；
- 第 2 轮在第 1 轮结束后、不早于 00:01 发出，实际可能落在 00:01~00:04；
- 这是平台加载速度决定的，不是脚本卡死。若要求严格卡点，需减少目标数量或改用更快的发送通道。

其他限制：睡眠/关机/注销当晚不会执行（任务为交互式 `InteractiveToken`）；双触发点间隔仅 2 分钟，靠状态文件与 `IgnoreNew` 去重，不会重复发送。

---

## 隐私说明

- 仓库**不含任何真实用户链接、账号、Cookie、日志、截图、本机路径或用户名**。
- `setup_task.py` 在每台机器上动态生成 `任务定义.xml`，里面才写入本机 Python 路径、脚本路径和当前用户。
- 用 `添加用户.bat` 或 `--add` 添加的链接**只写入本地 `config.json`**（已被 gitignore），不会进模板、README 或任何提交，因此可以随时加好友而不用担心泄露到仓库。
- 上传前请确认 `git status` 里没有 `config.json` / `BrowserProfile/` / `执行日志.txt` / `截图/`；`config.example.json` 必须保持为不含真实链接的干净模板。
- `AGENTS.md` 是给其他 Agent 的接口契约，改动配置字段时请同步更新它。

---

## License

MIT（见 `LICENSE`）。本项目与抖音/字节跳动无任何关联。
