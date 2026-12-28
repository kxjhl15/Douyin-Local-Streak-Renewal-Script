# -*- coding: utf-8 -*-
"""首次登录辅助脚本：打开抖音网页版，人工扫码登录后按回车，登录态自动存进 BrowserProfile。"""
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = Path(__file__).resolve().parent
PROFILE = BASE / "BrowserProfile"

with sync_playwright() as pw:
    ctx = pw.chromium.launch_persistent_context(
        user_data_dir=str(PROFILE),
        channel="msedge",
        headless=False,
        ignore_default_args=["--enable-automation"],
        args=["--disable-blink-features=AutomationControlled", "--no-first-run", "--no-default-browser-check"],
        viewport={"width": 1366, "height": 860},
    )
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.goto("https://www.douyin.com/", wait_until="domcontentloaded", timeout=30000)
    print("=" * 56)
    print("请在打开的 Edge 窗口里，用手机抖音 App 扫码登录（或手机号登录）。")
    print("确认已进入首页、右上角显示你的头像后，回到这个黑窗口按【回车】。")
    print("=" * 56)
    input()
    names = {c["name"].lower() for c in ctx.cookies()}
    ok = bool(names & {"sessionid", "sessionid_ss", "sid_tt", "uid_tt", "passport_csrf_token"})
    ctx.close()

if ok:
    print("登录成功，登录态已保存到 BrowserProfile\\，之后每天脚本会自动使用。")
else:
    print("未检测到登录 Cookie，可能没登录成功；请重新运行 首次登录.bat 再试一次。")
