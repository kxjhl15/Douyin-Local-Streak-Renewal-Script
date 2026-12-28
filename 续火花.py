# -*- coding: utf-8 -*-
"""
续火花.py
=========
每天 23:59~00:01 自动打开抖音网页版，向 config.json 里指定的用户各发送一条消息。

同目录配套文件：
  config.example.json 配置模板（首次运行会自动复制成 config.json，不会被上传）
  config.json         本地配置：目标主页、消息内容、延迟等（gitignore）
  run.py              给 Windows 计划任务用的英文入口（不用管）
  login.py            首次登录用的辅助脚本
  setup_task.py       动态生成 Windows 计划任务 XML（不含任何个人路径）
  首次登录.bat        首次扫码登录抖音网页版（只需一次）
  注册定时任务.bat    注册每日 23:59 + 00:01 双触发点的计划任务
  取消定时任务.bat    删除计划任务
  自检.bat            只检查环境，不打开浏览器、不发消息
  立即发一次.bat      手动跑一轮，便于测试
  添加用户.bat        粘贴主页链接，自动加入续火花用户列表
  执行日志.txt        每次运行的详细记录（每天检查这个，gitignore）
  截图\\               失败时自动截图，便于排查（gitignore）
  BrowserProfile\\     浏览器登录态（首次登录后自动生成，gitignore，请勿删除）

用法：
  python 续火花.py            正常执行（会真的私信发消息）
  python 续火花.py --now       跳过随机延迟，立即发一次
  python 续火花.py --check    只自检环境，不发消息
  python 续火花.py --add "主页链接或整段口令"   加入续火花用户
                          可选 --name 备注 / --message 专属消息
"""
from __future__ import annotations

import json
import random
import re
import sys
import time
import traceback
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urljoin

BASE = Path(__file__).resolve().parent
CONFIG_FILE = BASE / "config.json"
LOG_FILE = BASE / "执行日志.txt"
SHOT_DIR = BASE / "截图"
PROFILE_DIR = BASE / "BrowserProfile"
LOCK_FILE = BASE / "运行锁.lock"
STATE_FILE = BASE / "发送状态.json"
LOCK_TTL = 1200  # 锁只防并发进程；按轮次去重交给状态文件

TYPING_DELAY = [60, 160]


def stamp() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def log(msg: str, level: str = "INFO") -> None:
    line = f"[{stamp()}] [{level}] {msg}"
    try:
        with LOG_FILE.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass
    try:
        print(line, flush=True)
    except Exception:
        pass


def load_config() -> dict:
    """配置不存在时自动从模板生成，保证 clone 下来就能跑（不含任何真实用户）"""
    if not CONFIG_FILE.exists():
        example = BASE / "config.example.json"
        if not example.exists():
            raise FileNotFoundError("找不到 config.json，也没有 config.example.json 模板")
        CONFIG_FILE.write_text(example.read_text(encoding="utf-8"), encoding="utf-8")
        log("已从 config.example.json 生成 config.json，请先填写 targets 里的目标主页链接")
    with CONFIG_FILE.open("r", encoding="utf-8-sig") as f:
        return json.load(f)


DEFAULT_SCHEDULE = {
    "rounds": [
        {"time": "23:59", "name": "23:59 轮", "day_offset": 0},
        {"time": "00:01", "name": "00:01 轮", "day_offset": 1},
    ],
    "night_boundary_hour": 12,
    "task_name": "XuHuoHua",
    "start_when_available": True,
    "allow_battery": True,
    "max_wait_seconds": 480,
    "catch_up_minutes": 60,
}


def load_schedule(cfg: dict) -> dict:
    """配置驱动的轮次表；旧配置没有 schedule 段时回落到默认两轮（23:59 / 次日 00:01）。

    rounds 每项：time=HH:MM，name=日志里的名字，day_offset=相对火花夜首日加几天，
    next_day=true 等价于 day_offset=1。轮数不限，时间全部由使用者/其他 Agent 自定义。
    """
    sched_cfg = cfg.get("schedule") or {}
    use_legacy_names = not sched_cfg.get("rounds")
    s = dict(DEFAULT_SCHEDULE)
    s.update(sched_cfg)
    rounds = []
    legacy_names = cfg.get("round_names") or {}
    for i, r in enumerate(s.get("rounds") or [], 1):
        if isinstance(r, str):
            r = {"time": r}
        if not isinstance(r, dict) or not r.get("time"):
            continue
        try:
            hh, mm = (int(x) for x in str(r["time"]).strip().split(":"))
            if not (0 <= hh <= 23 and 0 <= mm <= 59):
                raise ValueError
        except Exception:
            log(f"schedule.rounds 第 {i} 项时间格式不合法（应为 HH:MM），已忽略：{r}", "WARN")
            continue
        name = r.get("name") or f"第{i}轮"
        if use_legacy_names:
            name = legacy_names.get(str(i)) or name
        rounds.append({
            "time": f"{hh:02d}:{mm:02d}",
            "name": name,
            "day_offset": int(r.get("day_offset", 1 if r.get("next_day") else 0)),
        })
    if not rounds:
        rounds = [dict(x) for x in DEFAULT_SCHEDULE["rounds"]]
        for i, x in enumerate(rounds, 1):
            x["name"] = legacy_names.get(str(i), x["name"])
    s["rounds"] = rounds
    return s


def round_datetime(round_def: dict, night: str) -> datetime:
    """某轮在指定火花夜的绝对时刻（night 格式 YYYY-MM-DD）"""
    hh, mm = (int(x) for x in round_def["time"].split(":"))
    d = datetime.strptime(night, "%Y-%m-%d")
    return d + timedelta(days=int(round_def.get("day_offset", 0)), hours=hh, minutes=mm)


SHORT_LINK_RE = re.compile(r"https?://v\.douyin\.com/[A-Za-z0-9_-]+/?")
USER_LINK_RE = re.compile(r"https?://(?:www\.)?douyin\.com/user/[A-Za-z0-9_=-]+/?")


def extract_profile_url(text: str) -> str | None:
    """从整段抖音分享口令里提取主页链接；支持 v.douyin.com 短链与 www.douyin.com/user/ 长链"""
    if not text:
        return None
    m = SHORT_LINK_RE.search(text)
    if m:
        return m.group(0).rstrip("/") + "/"
    m = USER_LINK_RE.search(text)
    if m:
        return m.group(0)
    return None


def url_key(url: str) -> str:
    return (url or "").strip().rstrip("/").split("?")[0]


def add_target(raw: str, name: str | None = None, message: str | None = None) -> int:
    """把一条主页链接（或整段分享口令）加入 config.json 的 targets。

    自动去重、自动编号；可选 --name 指定备注、--message 指定该用户专属消息。
    只写本地 config.json（已被 gitignore 排除），不会改模板、不会上传任何链接。
    """
    url = extract_profile_url(raw)
    if not url:
        log("未识别到抖音主页链接，请粘贴完整分享口令或 https://v.douyin.com/xxx/ 链接", "FAIL")
        log("===== 添加用户结果：失败（链接无法识别） =====")
        return 2
    cfg = load_config()
    targets = cfg.setdefault("targets", [])
    for t in targets:
        if url_key(t.get("url", "")) == url_key(url):
            log(f"该用户已在列表中：{t.get('name')} -> {t.get('url')}（enabled={t.get('enabled', True)}），未重复添加", "WARN")
            log("===== 添加用户结果：已存在，无需改动 =====")
            return 0
    item = {"name": name or f"用户{len(targets) + 1}", "url": url, "enabled": True}
    if message:
        item["message"] = message
    targets.append(item)
    CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if isinstance(message, str) and message:
        extra = f"，专属消息「{message}」"
    elif isinstance(message, list) and message:
        extra = f"，专属候选池 {len(message)} 条"
    else:
        extra = "（消息走全局随机）"
    log(f"已添加续火花用户：{item['name']} -> {url}{extra}", "OK")
    for j, t in enumerate(targets, 1):
        log(f"  当前列表 {j}/{len(targets)}：{t.get('name')} -> {t.get('url')}（enabled={t.get('enabled', True)}）")
    log(f"===== 添加用户结果：成功，当前共 {len(targets)} 个用户（仅写入本地 config.json，不会上传） =====")
    return 0


def list_targets(as_json: bool = False) -> int:
    """列出当前配置与目标用户；--json 输出机器可读格式，方便其他 Agent 直接消费"""
    cfg = load_config()
    sched = load_schedule(cfg)
    data = {
        "config_file": str(CONFIG_FILE),
        "task_name": sched.get("task_name"),
        "rounds": sched["rounds"],
        "messages": cfg.get("messages") or [],
        "targets": cfg.get("targets") or [],
    }
    if as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    else:
        print(f"配置文件：{data['config_file']}")
        print(f"任务名：{data['task_name']}｜轮次：" + "、".join(
            f"{r['time']}({r['name']})" for r in data["rounds"]))
        print(f"全局消息池：{data['messages']}")
        print(f"目标用户 {len(data['targets'])} 个：")
        for i, t in enumerate(data["targets"], 1):
            _, src = pick_message(t, data["messages"] or ["续火花"])
            print(f"  {i}. {t.get('name')} | {t.get('url')} | enabled={t.get('enabled', True)} | {src}")
    return 0


def remove_target(raw: str) -> int:
    """按链接或名字移除用户，只改本地 config.json"""
    url = extract_profile_url(raw)
    key = url_key(url) if url else ""
    cfg = load_config()
    targets = cfg.get("targets") or []
    kept, removed = [], []
    for t in targets:
        match = (key and url_key(t.get("url", "")) == key) or (raw and raw.strip() == str(t.get("name", "")))
        (removed if match else kept).append(t)
    if not removed:
        log(f"未找到匹配的用户（{raw}），未做改动", "WARN")
        log("===== 移除用户结果：未找到 =====")
        return 1
    cfg["targets"] = kept
    CONFIG_FILE.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for t in removed:
        log(f"已移除续火花用户：{t.get('name')} -> {t.get('url')}", "OK")
    log(f"===== 移除用户结果：成功，当前共 {len(kept)} 个用户 =====")
    return 0


def screenshot(page, tag: str) -> str:
    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    p = SHOT_DIR / f"{datetime.now():%Y%m%d_%H%M%S}_{tag}.png"
    try:
        page.screenshot(path=str(p), full_page=False)
        return str(p.relative_to(BASE))
    except Exception as e:
        return f"(截图失败: {e})"


def night_key(cfg: dict | None = None) -> str:
    """同一个「火花夜」共用一个日期键；分界小时可用 schedule.night_boundary_hour 调整"""
    if cfg is None:
        try:
            cfg = load_config()
        except Exception:
            cfg = {}
    try:
        boundary = int(load_schedule(cfg).get("night_boundary_hour", 12))
    except Exception:
        boundary = 12
    n = datetime.now()
    return (n if n.hour >= boundary else n - timedelta(days=1)).strftime("%Y-%m-%d")


def load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_state(st: dict) -> None:
    keys = sorted(st.keys())[-7:]  # 只留最近 7 个夜晚
    try:
        STATE_FILE.write_text(json.dumps({k: st[k] for k in keys}, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        log(f"状态文件写入失败：{e}", "WARN")


def wait_for_unlock(timeout: int = 60) -> bool:
    """锁只用于防止两个进程同时打开同一个 BrowserProfile，不再按时间挡掉第二轮"""
    start = time.time()
    while LOCK_FILE.exists() and time.time() - start < timeout:
        age = time.time() - LOCK_FILE.stat().st_mtime
        if age > LOCK_TTL:
            log("清理过期运行锁", "WARN")
            try:
                LOCK_FILE.unlink(missing_ok=True)
            except Exception:
                pass
            break
        time.sleep(2)
    if LOCK_FILE.exists():
        return False
    try:
        LOCK_FILE.write_text(stamp(), encoding="utf-8")
    except Exception as e:
        log(f"无法创建运行锁（不影响本次执行）：{e}", "WARN")
    return True


def wait_for_round(round_def: dict, night: str, max_wait: int, catch_up: int) -> bool:
    """按配置等到本轮时刻；返回 False 表示超出守候上限或已错过，应交给计划任务对应触发点"""
    target = round_datetime(round_def, night)
    secs = (target - datetime.now()).total_seconds()
    tag = f"「{round_def['name']}」{round_def['time']}"
    if secs > max_wait:
        log(f"{tag} 距现在 {int(secs / 60)} 分钟，超出单进程守候上限 {int(max_wait / 60)} 分钟；"
            f"本进程不等待，交给计划任务对应触发点执行")
        return False
    if secs < -catch_up * 60:
        log(f"{tag} 已过去 {int(-secs / 60)} 分钟（超过补发容差 {catch_up} 分钟），跳过", "WARN")
        return False
    if secs > 0:
        log(f"等待 {int(secs)} 秒到 {round_def['time']} 执行 {tag}")
        time.sleep(secs)
    return True


def release_lock() -> None:
    try:
        LOCK_FILE.unlink(missing_ok=True)
    except Exception:
        pass


def find_locator(page, makers):
    for make in makers:
        try:
            loc = make()
            if loc.count() > 0 and loc.first.is_visible():
                return loc.first
        except Exception:
            continue
    return None


def try_click(page, makers, timeout: int = 4000) -> bool:
    for make in makers:
        try:
            loc = make()
            if loc.count() > 0 and loc.first.is_visible():
                loc.first.click(timeout=timeout, no_wait_after=True)
                return True
        except Exception:
            continue
    return False


def private_button_makers(page):
    return [
        lambda: page.get_by_role("button", name="私信"),
        lambda: page.get_by_role("button", name="发消息"),
        lambda: page.get_by_text("私信", exact=True),
        lambda: page.get_by_text("发消息", exact=True),
        lambda: page.locator('[data-e2e="user-info"] button:has-text("私信")'),
        lambda: page.locator('button:has-text("私信")'),
        lambda: page.locator('div[class*="btn"]:has-text("私信")'),
    ]


def input_makers(page):
    return [
        lambda: page.locator('[data-e2e="message-input"] [contenteditable="true"]'),
        lambda: page.locator('[contenteditable="true"]:not([data-e2e*="search"])').last,
        lambda: page.locator('textarea:not([placeholder*="搜索"])').last,
        lambda: page.locator('[data-placeholder*="发送消息"]'),
        lambda: page.locator('input[placeholder*="消息"]:not([placeholder*="搜索"])'),
    ]


def wait_for_chat_input(page, timeout: int = 30):
    """抖音 IM 面板是异步加载的（实测约 9~12 秒），必须轮询等待输入框出现"""
    start = time.time()
    while time.time() - start < timeout:
        box = find_locator(page, input_makers(page))
        if box is not None:
            return box, round(time.time() - start, 1)
        page.wait_for_timeout(1000)
    return None, float(timeout)


def send_makers(page):
    return [
        lambda: page.get_by_role("button", name="发送"),
        lambda: page.get_by_text("发送", exact=True),
        lambda: page.locator('[data-e2e="message-send"]'),
        lambda: page.locator('[class*="sendBtn"]'),
        lambda: page.locator('[class*="send-btn"]'),
    ]


def blocked(page) -> bool:
    for kw in ("安全验证", "请完成验证", "验证码", "滑动验证", "账号异常"):
        try:
            if page.get_by_text(kw, exact=False).count() > 0:
                return True
        except Exception:
            pass
    return False


def bubble_visible(page, text: str) -> bool:
    """发送后检查会话区是否出现这条内容，作为「确实发出去了」的旁证"""
    try:
        return page.get_by_text(text, exact=True).count() > 0
    except Exception:
        return False


def send_to_target(context, page, target: dict, message: str, idx: int, total: int) -> str:
    """打开主页只是定位这个人；真正要做的是点私信 -> 输入内容 -> 点发送。返回 OK / WARN / FAIL"""
    label = f"[{idx}/{total}] {target.get('name', '未命名')}"
    url = target["url"]

    # 第 1 步：打开主页定位目标用户（这一步不是发送，只是找到人）
    page.goto(url, wait_until="domcontentloaded", timeout=30000)
    page.wait_for_timeout(2500)
    landed = page.url
    log(f"{label} 第1步/共5步：打开主页定位用户 {url} -> {landed}")

    # 短链有时落到视频页/分享页，尽量跳到用户主页
    if "/user/" not in landed:
        href = None
        try:
            a = page.locator('a[href*="/user/"]').first
            if a.count() > 0:
                href = a.get_attribute("href")
        except Exception:
            pass
        if href:
            page.goto(urljoin(landed, href), wait_until="domcontentloaded", timeout=30000)
            page.wait_for_timeout(2000)
            log(f"{label} 已从分享页跳到用户主页：{page.url}")
        else:
            log(f"{label} 未落到 /user/ 主页，仍尝试查找私信入口", "WARN")

    if blocked(page):
        log(f"{label} 页面出现安全验证/异常提示，跳过；截图：{screenshot(page, f'{idx}_验证')}", "FAIL")
        return "FAIL"

    # 第 2 步：点「私信」打开聊天窗口，并耐心等 IM 面板异步加载出来
    before = set(context.pages)
    if not try_click(page, private_button_makers(page), timeout=8000):
        log(f"{label} 未找到「私信/发消息」按钮（页面可能改版或需先关注）；截图：{screenshot(page, f'{idx}_无私信按钮')}", "FAIL")
        return "FAIL"
    page.wait_for_timeout(1500)
    fresh = [p for p in context.pages if p not in before]
    mp = fresh[-1] if fresh else page

    box, waited = wait_for_chat_input(mp, timeout=30)
    if box is None:
        log(f"{label} 私信面板 30 秒未渲染出输入框，重试点击一次「私信」", "WARN")
        try_click(page, private_button_makers(page), timeout=8000)
        box, waited2 = wait_for_chat_input(mp, timeout=20)
        waited += waited2
    if box is None:
        log(f"{label} 已点「私信」但等待 {waited:.0f} 秒仍未出现输入框（可能被风控拦截或加载失败）；"
            f"截图：{screenshot(mp, f'{idx}_面板未加载')}", "FAIL")
        return "FAIL"
    log(f"{label} 第2步：已点击「私信」，聊天面板加载耗时 {waited:.0f} 秒"
        + ("（新标签页）" if fresh else ""))

    # 第 3 步：把这一个表情 / 这一句话打进私信输入框
    box.click(timeout=5000)
    try:
        box.press_sequentially(message, delay=random.randint(*TYPING_DELAY))
    except Exception:
        try:
            box.fill(message)
        except Exception:
            pass
    typed = ""
    try:
        typed = (box.text_content() or "").strip()
    except Exception:
        try:
            typed = (box.input_value() or "").strip()
        except Exception:
            pass
    if message not in typed:  # emoji 逐字输入可能丢字；占位文字可能混在 text_content 里，故用包含判断
        try:
            box.fill(message)
        except Exception:
            pass
    log(f"{label} 第3步：已在私信输入框键入「{message}」")
    mp.wait_for_timeout(500)

    # 第 4 步：点「发送」，找不到按钮就按回车
    how = "点击「发送」按钮"
    if not try_click(mp, send_makers(mp), timeout=3000):
        how = "按回车"
        try:
            box.press("Enter", timeout=3000)
        except Exception:
            pass
    log(f"{label} 第4步：已{how}提交发送")
    mp.wait_for_timeout(1500)

    # 第 5 步：确认真的发出去了（输入框清空 + 会话里能看到这条内容）
    remaining = ""
    try:
        remaining = (box.text_content() or "").strip()
    except Exception:
        try:
            remaining = (box.input_value() or "").strip()
        except Exception:
            pass
    seen = bubble_visible(mp, message)
    # 抖音 IM 的输入框是 contenteditable，占位文字「发送消息」是文本节点；
    # 发送成功后 text_content 仍会读到它，不能当成"还有内容没发出去"。
    placeholder_words = ("发送消息", "发消息", "输入消息", "说点什么")
    cleared = (remaining == "") or any(w in remaining for w in placeholder_words)
    if cleared:
        log(f"{label} 第5步：私信已发送成功「{message}」（输入框已清空回到占位状态"
            + ("，会话中可见该消息" if seen else "") + "）", "OK")
        return "OK"
    log(f"{label} 已点发送但输入框仍有内容，未能确认；截图：{screenshot(mp, f'{idx}_未确认')}", "WARN")
    return "WARN"


def check_task_xml() -> dict:
    """只读解析 Windows 计划任务定义文件；不调用被安全策略拉黑的 schtasks.exe"""
    task = "XuHuoHua"
    try:
        task = str(load_schedule(load_config()).get("task_name") or task)
    except Exception:
        pass
    p = Path(r"C:\Windows\System32\Tasks") / task
    if not p.exists():
        return {"exists": False}
    try:
        import xml.etree.ElementTree as ET
        d = p.read_bytes()
        text = d.decode("utf-16") if d[:2] in (b"\xff\xfe", b"\xfe\xff") else d.decode("utf-8-sig")
        root = ET.fromstring(text)
        ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
        def one(tag):
            e = root.find(".//t:" + tag, ns)
            return e.text if e is not None else None
        return {
            "exists": True,
            "starts": [e.text for e in root.findall(".//t:StartBoundary", ns)],
            "interval": one("DaysInterval"), "enabled": one("Enabled"),
            "command": one("Command"), "args": one("Arguments"),
            "logon": one("LogonType"), "battery": one("DisallowStartIfOnBatteries"),
            "when_available": one("StartWhenAvailable"), "instances": one("MultipleInstancesPolicy"),
        }
    except Exception as e:
        return {"exists": True, "error": str(e)}


def self_check() -> int:
    log("===== 自检开始（不打开浏览器、不发送消息）=====")
    ok, warn = True, 0
    cfg = {}
    def W(msg):
        nonlocal warn
        warn += 1
        log(msg, "WARN")
    try:
        cfg = load_config()
        targets = [t for t in cfg.get("targets", []) if t.get("enabled", True)]
        msgs = cfg.get("messages") or []
        log(f"配置读取：正常，启用目标 {len(targets)} 个，消息 {len(msgs)} 条")
        if not targets:
            log("配置不完整：config.json 的 targets 为空，请填写目标用户主页链接（格式见 config.example.json）", "FAIL")
            ok = False
        if not msgs:
            log("配置不完整：messages 不能为空", "FAIL")
            ok = False
        for t in targets:
            custom = t.get("message")
            if isinstance(custom, str) and custom.strip():
                src = f"专属消息「{custom}」"
            elif isinstance(custom, list) and [x for x in custom if isinstance(x, str) and x.strip()]:
                src = f"专属候选池 {len([x for x in custom if isinstance(x, str) and x.strip()])} 条"
            elif custom not in (None, "", []):
                W(f"目标 {t.get('name')} 的 message 格式不合法（应为字符串或字符串数组），将忽略并回退到全局 messages")
                src = "全局随机（message 格式不合法，已回退）"
            else:
                src = f"全局随机（{len(msgs)} 条）"
            log(f"目标：{t.get('name')} -> {t.get('url')}｜{src}")
        lo, hi = cfg.get("random_delay_seconds", [0, 110])
        log(f"随机延迟 {lo}~{hi} 秒；每轮串行 {len(targets)} 个用户，实测单轮约 2~3 分钟")
        sched = load_schedule(cfg)
        log("轮次表（schedule.rounds）：" + "、".join(
            f"{r['time']}({r['name']}" + (f",+{r['day_offset']}天" if r["day_offset"] else "") + ")"
            for r in sched["rounds"]))
        log(f"任务名 {sched.get('task_name')}，守候上限 {sched.get('max_wait_seconds')} 秒，"
            f"补发容差 {sched.get('catch_up_minutes')} 分钟")
        if len(targets) > 1:
            W("抖音 IM 面板加载慢，多用户串行发送时后续轮次可能顺延，属正常现象")
    except Exception as e:
        log(f"配置读取失败：{e}", "FAIL")
        ok = False
    try:
        import playwright  # noqa
        log("playwright 库：已安装")
    except Exception as e:
        log(f"playwright 库缺失：{e}", "FAIL")
        ok = False
    edge = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    log(f"Edge 浏览器：{'已找到' if edge.exists() else '未找到'}")
    log(f"执行日志可写：{LOG_FILE}")
    if PROFILE_DIR.exists() and any(PROFILE_DIR.iterdir()):
        log("登录态 BrowserProfile：已存在")
    else:
        log("登录态 BrowserProfile：尚未创建，请先双击「首次登录.bat」扫码登录", "FAIL")
        ok = False

    t = check_task_xml()
    if not t.get("exists"):
        log("计划任务 XuHuoHua：未注册 —— 双击「注册定时任务.bat」，否则不会自动执行", "FAIL")
        ok = False
    elif t.get("error"):
        W(f"计划任务文件存在但解析失败：{t['error']}")
    else:
        starts = t.get("starts") or []
        log(f"计划任务：已注册，触发点 {len(starts)} 个 {starts}，每 {t.get('interval')} 天，Enabled={t.get('enabled')}")
        log(f"  执行命令：{t.get('command')} {t.get('args')}")
        log(f"  登录方式：{t.get('logon')}，错过不补跑：{t.get('when_available')=='false'}，"
            f"电池供电时不运行：{t.get('battery')=='true'}，并发策略：{t.get('instances')}")
        if t.get("enabled") != "true":
            log("计划任务未启用", "FAIL")
            ok = False
        if t.get("battery") == "true":
            W("笔记本用电池时 23:59 不会执行，请插电")
        if t.get("when_available") == "false":
            W("错过触发时间不会补跑（睡眠/关机当晚就没了）")
        if t.get("logon") == "InteractiveToken":
            W("需 Windows 处于已登录状态，锁屏/注销时可能无法弹出浏览器")
        expected = len(load_schedule(cfg)["rounds"])
        if len(starts) < expected:
            W(f"当前触发点 {len(starts)} 个，少于配置的 {expected} 轮；请双击「注册定时任务.bat」按 schedule 重新注册")
        else:
            log(f"触发点已覆盖配置的 {expected} 轮：{starts}")

    if LOCK_FILE.exists():
        age = int(time.time() - LOCK_FILE.stat().st_mtime)
        if age < LOCK_TTL:
            W(f"运行锁存在（{age} 秒前），{LOCK_TTL - age} 秒内的新执行会被跳过")
    else:
        log("运行锁：无（正常）")

    try:
        st = load_state()
        nk = night_key(cfg)
        cur = st.get(nk, {})
        r1 = f"已完成 {cur['1']}" if "1" in cur else "未发"
        r2 = f"已完成 {cur['2']}" if "2" in cur else "未发"
        log(f"最近火花夜 {nk} 轮次状态：第1轮 {r1}；第2轮 {r2}")
        first = load_schedule(cfg)["rounds"][0]
        log(f"下一轮火花夜 {datetime.now().strftime('%Y-%m-%d')} {first['time']}（{first['name']}）")
    except Exception as e:
        W(f"读取轮次状态失败：{e}")

    try:
        import re
        # 只认真正的"本次结果"行，避免把自检里引用旧结果的行也收进来（会越滚越长）
        pat = re.compile(r"^\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\] \[(?:INFO|WARN|FAIL|OK)\] ===== 本次结果")
        lines = [l.strip() for l in LOG_FILE.read_text(encoding="utf-8").splitlines() if pat.match(l.strip())]
        if lines:
            last = lines[-1]
            log("上次运行结果：" + last.replace("===== 本次结果", "本次结果"))
            bad = sum(int(x) for x in re.findall(r"(?:失败|存疑)\s*(\d+)", last))
            if bad:
                W("上次运行存在失败/存疑，建议看日志末尾与截图目录")
        else:
            W("日志里还没有一次真实运行结果（目前只有自检记录）")
    except Exception as e:
        W(f"读取历史日志失败：{e}")
    log(f"===== 自检结束：{'无阻塞问题' if ok else '存在阻塞问题'}，风险提示 {warn} 条 =====")
    return 0 if ok else 1


def pick_message(target: dict, messages: list) -> tuple[str, str]:
    """可选功能：每个用户可单独配置 message，没配就用全局 messages 随机选。

    message 可以是字符串（该用户固定发这条），也可以是字符串数组（该用户自己的候选池，随机选一条）。
    返回 (消息内容, 来源说明)，来源写进日志方便每天核对。
    """
    custom = target.get("message")
    if isinstance(custom, str) and custom.strip():
        return custom, "用户专属消息"
    if isinstance(custom, list):
        pool = [x for x in custom if isinstance(x, str) and x.strip()]
        if pool:
            return random.choice(pool), "用户专属候选池"
    return random.choice(messages), "全局随机"


def run_round(ctx, page, cfg, round_no: int, round_name: str) -> dict:
    """给所有启用用户各发一条，返回统计"""
    targets = [t for t in cfg.get("targets", []) if t.get("enabled", True)]
    messages = cfg.get("messages") or ["续火花"]
    stat = {"OK": 0, "WARN": 0, "FAIL": 0}
    log(f"===== 第{round_no}轮（{round_name}）开始，共 {len(targets)} 个用户 =====")
    for i, t in enumerate(targets, 1):
        msg, src = pick_message(t, messages)
        log(f"[第{round_no}轮][{i}/{len(targets)}] {t.get('name')} 消息选择：「{msg}」（{src}）")
        try:
            stat[send_to_target(ctx, page, t, msg, i, len(targets))] += 1
        except Exception as e:
            log(f"[第{round_no}轮][{i}/{len(targets)}] {t.get('name')} 执行异常：{e}", "FAIL")
            try:
                screenshot(page, f"R{round_no}_{i}_异常")
            except Exception:
                pass
            stat["FAIL"] += 1
        if i < len(targets):
            a, b = cfg.get("between_targets_seconds", [3, 8])
            time.sleep(random.randint(int(a), int(b)))
    log(f"===== 第{round_no}轮结果：成功 {stat['OK']} / 存疑 {stat['WARN']} / 失败 {stat['FAIL']} / 共 {len(targets)} =====")
    return stat


def run() -> int:
    cfg = load_config()
    global TYPING_DELAY
    TYPING_DELAY = cfg.get("typing_delay_ms", [60, 160])
    log("===== 续火花 开始 =====")

    if not wait_for_unlock():
        log("另一个实例正在运行，本次跳过（避免同一浏览器配置冲突）", "WARN")
        log("===== 本次结果：跳过 =====")
        return 0
    try:
        if not [t for t in cfg.get("targets", []) if t.get("enabled", True)]:
            log("config.json 的 targets 为空：请填写要发送的目标用户主页链接后再运行", "FAIL")
            log("===== 本次结果：失败（未配置目标用户） =====")
            return 2

        nk = night_key(cfg)
        st = load_state()
        night = st.setdefault(nk, {})
        manual = "--now" in sys.argv
        sched = load_schedule(cfg)
        rdefs = sched["rounds"]
        max_wait = int(sched.get("max_wait_seconds", 480))
        catch_up = int(sched.get("catch_up_minutes", 60))
        if manual:
            night = {}  # 手动测试不读、也不写正式轮次状态
            log(f"火花夜 {nk}，手动立即模式：只跑一轮，不按时刻等待")
        else:
            log(f"火花夜 {nk}，轮次表：" + "、".join(
                f"{r['time']}({r['name']}" + (f",+{r['day_offset']}天" if r["day_offset"] else "") + ")"
                for r in rdefs))
        if not manual and all(str(i) in night for i in range(1, len(rdefs) + 1)):
            log(f"===== 本次结果：{len(rdefs)} 轮均已完成，跳过 =====")
            return 0

        # 首轮前只做小幅随机延迟，避免像旧的 0~110 秒那样漂出时间窗口
        if not manual:
            lo, hi = cfg.get("random_delay_seconds", [0, 10])
            d = random.randint(int(lo), int(hi))
            log(f"首轮前随机延迟 {d} 秒")
            time.sleep(d)

        if not PROFILE_DIR.exists() or not any(PROFILE_DIR.iterdir()):
            log("未找到浏览器登录态，请先双击「首次登录.bat」扫码登录一次", "FAIL")
            log("===== 本次结果：失败（未登录） =====")
            return 2

        from playwright.sync_api import sync_playwright
        results = {}
        with sync_playwright() as pw:
            ctx = pw.chromium.launch_persistent_context(
                user_data_dir=str(PROFILE_DIR),
                channel=cfg.get("channel", "msedge"),
                headless=bool(cfg.get("headless", False)),
                ignore_default_args=["--enable-automation"],
                args=[
                    "--disable-blink-features=AutomationControlled",
                    "--no-first-run",
                    "--no-default-browser-check",
                ],
                viewport={"width": 1366, "height": 860},
            )
            ctx.add_init_script("Object.defineProperty(navigator,'webdriver',{get:()=>undefined})")
            log("浏览器已启动（" + ("无头模式" if cfg.get("headless") else "Edge 有头模式") + "）")
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            try:
                page.goto("https://www.douyin.com/", wait_until="domcontentloaded", timeout=30000)
                page.wait_for_timeout(2500)
                cookies = {c["name"].lower() for c in ctx.cookies()}
                if not (cookies & {"sessionid", "sessionid_ss", "sid_tt", "uid_tt", "passport_csrf_token"}):
                    log("登录态已失效，请重新双击「首次登录.bat」扫码登录；截图：" + screenshot(page, "未登录"), "FAIL")
                    log("===== 本次结果：失败（登录态失效） =====")
                    ctx.close()
                    return 2
                log("登录态检测：通过")
            except Exception as e:
                log(f"打开抖音网页版时出现异常（继续执行）：{e}", "WARN")

            for rnd in range(1, len(rdefs) + 1):
                rd = rdefs[rnd - 1]
                if str(rnd) in night:
                    log(f"第{rnd}轮（{rd['name']}）已标记完成，跳过")
                    continue
                if not manual and not wait_for_round(rd, nk, max_wait, catch_up):
                    break
                results[rnd] = run_round(ctx, page, cfg, rnd, rd["name"])
                if manual:
                    break  # 手动模式只跑一轮
                night[str(rnd)] = stamp()
                save_state(st)
            ctx.close()

        summary = "，".join(
            f"第{r}轮 成功{v['OK']}/存疑{v['WARN']}/失败{v['FAIL']}" for r, v in results.items()
        ) or "无执行轮次"
        log(f"===== 本次结果：{summary} =====")
        return 1 if any(v["FAIL"] or v["WARN"] for v in results.values()) else 0
    finally:
        release_lock()


def main() -> int:
    try:
        flag = next((f for f in ("--add", "--添加用户") if f in sys.argv), None)
        if flag:
            i = sys.argv.index(flag)
            tail = sys.argv[i + 1:]
            parts = []
            for a in tail:
                if a.startswith("--"):
                    break
                parts.append(a)
            raw = " ".join(parts).strip()
            if not raw:
                print("请粘贴抖音主页链接或整段分享口令，然后按回车：")
                try:
                    raw = input().strip()
                except EOFError:
                    raw = ""
            def opt(key):
                if key in sys.argv and len(sys.argv) > sys.argv.index(key) + 1:
                    return sys.argv[sys.argv.index(key) + 1]
                return None
            return add_target(raw, opt("--name"), opt("--message"))
        if "--list" in sys.argv or "--list-users" in sys.argv:
            return list_targets(as_json="--json" in sys.argv)
        if "--remove" in sys.argv:
            i = sys.argv.index("--remove")
            val = " ".join(a for a in sys.argv[i + 1:] if not a.startswith("--"))
            return remove_target(val)
        if "--check" in sys.argv or "--自检" in sys.argv:
            return self_check()
        return run()
    except Exception:
        log("脚本发生未捕获异常，堆栈如下：\n" + traceback.format_exc(), "FAIL")
        log("===== 本次结果：异常终止，请检查上面的堆栈 =====")
        return 3


if __name__ == "__main__":
    sys.exit(main())
