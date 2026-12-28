# -*- coding: utf-8 -*-
"""计划任务用的英文入口：只负责转调 续火花.py，避免中文命令行在计划任务里乱码。"""
import runpy
from pathlib import Path

runpy.run_path(str(Path(__file__).with_name("续火花.py")), run_name="__main__")
