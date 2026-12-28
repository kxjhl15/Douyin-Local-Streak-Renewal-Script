# -*- coding: utf-8 -*-
"""
setup_task.py
=============
动态生成 Windows 计划任务定义 XML（UTF-16），供「注册定时任务.bat」使用。

为什么动态生成：
  XML 里必须写本机 python.exe 绝对路径、run.py 绝对路径、当前 Windows 用户，
  这些属于个人环境信息，不能硬编码进仓库。生成物 任务定义.xml 已被 .gitignore 排除。

也可以单独运行：python setup_task.py
"""
from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta
from pathlib import Path

BASE = Path(__file__).resolve().parent
RUN_PY = BASE / "run.py"
XML_FILE = BASE / "任务定义.xml"

TEMPLATE = '''<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>续火花：每天 23:59 与 00:01 各发一轮私信</Description>
  </RegistrationInfo>
  <Triggers>
    <CalendarTrigger>
      <StartBoundary>{start1}</StartBoundary>
      <Enabled>true</Enabled>
      <ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay>
    </CalendarTrigger>
    <CalendarTrigger>
      <StartBoundary>{start2}</StartBoundary>
      <Enabled>true</Enabled>
      <ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay>
    </CalendarTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      <UserId>{user}</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>true</StartWhenAvailable>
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
'''


def current_user() -> str:
    domain = os.environ.get("USERDOMAIN") or os.environ.get("COMPUTERNAME") or ""
    name = os.environ.get("USERNAME") or ""
    return f"{domain}\\{name}".strip("\\")


def main() -> int:
    now = datetime.now()
    start1 = now.replace(hour=23, minute=59, second=0, microsecond=0)
    start2 = (now + timedelta(days=1)).replace(hour=0, minute=1, second=0, microsecond=0)
    xml = TEMPLATE.format(
        start1=start1.strftime("%Y-%m-%dT%H:%M:%S"),
        start2=start2.strftime("%Y-%m-%dT%H:%M:%S"),
        user=current_user(),
        python=str(Path(sys.executable).resolve()),
        run_py=str(RUN_PY),
    )
    XML_FILE.write_text(xml, encoding="utf-16")
    # 生成后立刻校验，避免把坏 XML 交给 schtasks
    import xml.etree.ElementTree as ET
    root = ET.fromstring(XML_FILE.read_text(encoding="utf-16"))
    ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
    starts = [e.text for e in root.findall(".//t:StartBoundary", ns)]
    print("已生成 任务定义.xml（本机专用，不会上传 GitHub）")
    print("  触发点 :", starts)
    print("  命令   :", root.find(".//t:Command", ns).text)
    print("  参数   :", root.find(".//t:Arguments", ns).text)
    print("  用户   :", root.find(".//t:UserId", ns).text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
