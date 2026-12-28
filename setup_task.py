# -*- coding: utf-8 -*-
"""
setup_task.py
=============
按 config.json 的 schedule.rounds 动态生成 Windows 计划任务定义 XML（UTF-16），
供「注册定时任务.bat」使用。时间点、轮数、任务名全部来自配置，无需改代码。

用法：
  python setup_task.py            生成 任务定义.xml（本机专用，gitignore 排除）
  python setup_task.py --name     只打印任务名，供 .bat 读取，不写文件
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

BASE = Path(__file__).resolve().parent
RUN_PY = BASE / "run.py"
XML_FILE = BASE / "任务定义.xml"

# 复用主脚本的 load_schedule，保证配置只有一份解析逻辑
_spec = importlib.util.spec_from_file_location("xh_core", BASE / "续火花.py")
core = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(core)

TRIGGER = """    <CalendarTrigger>
      <StartBoundary>{start}</StartBoundary>
      <Enabled>true</Enabled>
      <ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay>
    </CalendarTrigger>
"""

TEMPLATE = """<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>续火花：按 config.json 的 schedule.rounds 每日定时发送私信</Description>
  </RegistrationInfo>
  <Triggers>
{triggers}  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{user}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>{no_battery}</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>{no_battery}</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>{when_available}</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <IdleSettings>
      <StopOnIdleEnd>false</StopOnIdleEnd>
      <RestartOnIdle>false</RestartOnIdle>
    </IdleSettings>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <Hidden>false</Hidden>
    <RunOnlyIfIdle>false</RunOnlyIfIdle>
    <WakeToRun>false</WakeToRun>
    <ExecutionTimeLimit>PT30M</ExecutionTimeLimit>
    <Priority>7</Priority>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>{python}</Command>
      <Arguments>{run_py}</Arguments>
    </Exec>
  </Actions>
</Task>
"""


def read_config() -> dict:
    for name in ("config.json", "config.example.json"):
        p = BASE / name
        if p.exists():
            try:
                return json.loads(p.read_text(encoding="utf-8-sig"))
            except Exception:
                return {}
    return {}


def current_user() -> str:
    domain = os.environ.get("USERDOMAIN") or os.environ.get("COMPUTERNAME") or ""
    name = os.environ.get("USERNAME") or ""
    return f"{domain}\\{name}".strip("\\")


def main() -> int:
    sched = core.load_schedule(read_config())
    task_name = str(sched.get("task_name") or "XuHuoHua")
    if "--name" in sys.argv:
        print(task_name)
        return 0

    now = datetime.now()
    parts = []
    for r in sched["rounds"]:
        hh, mm = (int(x) for x in r["time"].split(":"))
        d = (now + timedelta(days=int(r.get("day_offset", 0)))).replace(
            hour=hh, minute=mm, second=0, microsecond=0)
        parts.append(TRIGGER.format(start=d.strftime("%Y-%m-%dT%H:%M:%S")))
    no_battery = "false" if sched.get("allow_battery", True) else "true"
    when_available = "true" if sched.get("start_when_available", True) else "false"
    xml = TEMPLATE.format(
        triggers="".join(parts),
        user=current_user(),
        python=str(Path(sys.executable).resolve()),
        run_py=str(RUN_PY),
        no_battery=no_battery,
        when_available=when_available,
    )
    XML_FILE.write_text(xml, encoding="utf-16")

    import xml.etree.ElementTree as ET
    root = ET.fromstring(XML_FILE.read_text(encoding="utf-16"))
    ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
    starts = [e.text for e in root.findall(".//t:StartBoundary", ns)]
    print(f"已生成 任务定义.xml（任务名 {task_name}，本机专用，不会上传 GitHub）")
    print("  触发点 :", starts)
    print("  命令   :", root.find(".//t:Command", ns).text)
    print("  参数   :", root.find(".//t:Arguments", ns).text)
    print("  用户   :", root.find(".//t:UserId", ns).text)
    print(f"  电池可运行：{no_battery == 'false'}，错过可补跑：{when_available == 'true'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
