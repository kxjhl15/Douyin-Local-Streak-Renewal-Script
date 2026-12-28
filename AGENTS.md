# AGENTS.md · 给其他 Agent 的接入与扩展说明

本仓库是**配置驱动**的抖音网页版定时私信工具。改造/复用时**不需要改 Python 源码**：所有时间、用户、消息、任务名都在 `config.json` 里，命令行提供机器可读接口。

> 前置：Windows + Python 3.9+ + Microsoft Edge + `python -m pip install -r requirements.txt`。
> 平台风险：自动化私信可能触发风控或违反平台条款，账号风险由使用者承担。

---

## 1. 最小接入流程

```bash
git clone <repo> && cd <repo>
python -m pip install -r requirements.txt
# config.json 不存在时，脚本会自动从 config.example.json 复制一份
python 续火花.py --list --json        # 查看当前配置（机器可读）
python 续火花.py --add "https://v.douyin.com/xxxxxxxxxxx/" --name 好友A
# 首次登录：双击 首次登录.bat 扫码（登录态存 BrowserProfile/，仅本地）
# 定时：双击 注册定时任务.bat（按 schedule.rounds 生成计划任务）
python 续火花.py --check              # 只读自检，返回 0 表示无阻塞问题
```

`config.json` 与 `BrowserProfile/` 均被 `.gitignore` 排除，**任何真实用户链接/登录态都不会进仓库**。

---

## 2. 配置契约（`config.json`，UTF-8 JSON）

| 字段 | 类型 | 含义 |
| --- | --- | --- |
| `targets` | array | 目标用户；每项 `{name, url, enabled}`，`url` 为 `https://v.douyin.com/xxx/` 短链或 `https://www.douyin.com/user/xxx` 长链 |
| `targets[].message` | string \| string[] | 可选：该用户专属消息，或专属候选池随机选一条；不写则用 `messages` |
| `messages` | string[] | 全局消息池，每轮随机一条；只留一条即固定发送 |
| `schedule.rounds` | array | **核心**：轮次表，长度任意。每项 `{time:"HH:MM", name, day_offset, next_day}`；`day_offset` = 相对火花夜首日加几天，`next_day:true` 等价 `day_offset:1` |
| `schedule.task_name` | string | Windows 计划任务名，默认 `XuHuoHua`；改后需重新注册任务 |
| `schedule.night_boundary_hour` | int | 「火花夜」分界小时，默认 12（用于状态去重的日期键） |
| `schedule.max_wait_seconds` | int | 单进程最多守候多久等下一轮，默认 480；超出则交给计划任务对应触发点独立启动 |
| `schedule.catch_up_minutes` | int | 错过触发后的补发容差，默认 60 分钟；超过则跳过该轮 |
| `schedule.start_when_available` | bool | 错过是否补跑，默认 true |
| `schedule.allow_battery` | bool | 电池供电是否运行，默认 true |
| `random_delay_seconds` | [int,int] | 首轮前随机延迟，默认 `[0,10]` |
| `between_targets_seconds` | [int,int] | 同轮用户间隔，默认 `[3,8]` |
| `typing_delay_ms` | [int,int] | 逐字输入间隔，默认 `[60,160]` |
| `headless` | bool | 是否无窗口，默认 false |
| `channel` | string | Playwright 浏览器通道，默认 `msedge` |
| `round_names` | object | **兼容旧配置**：无 `schedule.rounds` 时用于给默认两轮命名 |

**向后兼容**：没有 `schedule` 段时，自动回落到默认两轮 `23:59` + 次日 `00:01`。

---

## 3. CLI 接口（`续火花.py`）

| 命令 | 作用 |
| --- | --- |
| `python 续火花.py` | 正常执行：按 `schedule.rounds` 发未完成轮次（由计划任务调用） |
| `python 续火花.py --now` | 立即跑一轮，不等待时刻、不写正式轮次状态 |
| `python 续火花.py --check` | 只读自检：配置、依赖、登录态、计划任务触发点、轮次状态、上次结果 |
| `python 续火花.py --add "<链接或整段分享口令>" [--name X] [--message Y]` | 自动提取链接、去重、追加到 `config.json` |
| `python 续火花.py --remove "<链接或名字>"` | 移除用户 |
| `python 续火花.py --list [--json]` | 列出配置与用户；`--json` 输出机器可读 JSON（推荐 Agent 用） |
| `python setup_task.py` | 按 `schedule.rounds` 生成 `任务定义.xml`（UTF-16） |
| `python setup_task.py --name` | 只打印任务名，供 `.bat` 读取 |

退出码：`0` 成功/无阻塞，`1` 存在失败或存疑，`2` 未登录或未配置目标用户，`3` 未捕获异常。

配套 `.bat`（双击即可，自动探测 `python` 或 `py -3`）：`首次登录.bat`、`注册定时任务.bat`、`取消定时任务.bat`、`自检.bat`、`立即发一次.bat`、`添加用户.bat`。

---

## 4. 常见扩展点（按需求选，均无需改源码）

1. **改时间 / 增减轮次** → 编辑 `schedule.rounds`，再双击 `注册定时任务.bat`。例如只发一次：
   ```json
   "schedule": { "rounds": [ { "time": "22:30", "name": "睡前轮" } ] }
   ```
   例如三轮：`08:00` / `12:30` / `23:45`，每项 `day_offset: 0`。跨零点用 `day_offset: 1`。
2. **加用户** → `--add`（支持把整段抖音分享口令直接丢进来，脚本会正则提取短链）或双击 `添加用户.bat`；重复链接不会新增。
3. **给某人固定内容** → 该项加 `"message": "晚安"`；给某人一组候选 → `"message": ["🔥","滴滴"]`。
4. **换浏览器/无头** → 改 `channel` / `headless`。
5. **换调度器** → 不用 `注册定时任务.bat`，改用自己的 cron/调度器按 `schedule.rounds` 的时刻调用 `python 续火花.py`；`发送状态.json` 按「火花夜 + 轮次」去重，重复触发不会重发。
6. **改任务名** → `schedule.task_name`，注册/取消 bat 会自动读取。
7. **接入自己的程序** → 用 `--list --json` 读配置、`--add`/`--remove` 写配置，或直接读 `执行日志.txt`（每行 `[时间] [级别] 内容`）。

---

## 5. 运行时产物（都在本地，勿提交）

`config.json`、`任务定义.xml`、`BrowserProfile/`（登录 Cookie）、`执行日志.txt`、`截图/`、`发送状态.json`、`运行锁.lock`、`__pycache__/`。

`发送状态.json` 只保留最近 7 个火花夜；`运行锁.lock` 只防并发进程，不按时间挡轮次。

---

## 6. 注意事项

- 抖音 IM 面板异步加载，单用户约 10~30 秒；多用户串行时后续轮次可能顺延，日志会写清每一轮的时间。
- 计划任务为 `InteractiveToken`，需要 Windows 处于已登录状态；睡眠/关机可能缺失。
- 想改 DOM 选择器时，才需要动 `续火花.py` 里的 `private_button_makers` / `input_makers` / `send_makers`；其余逻辑保持配置驱动。
- 请勿把 `config.example.json` 替换成含真实用户链接的文件再提交；它必须是干净的模板。
