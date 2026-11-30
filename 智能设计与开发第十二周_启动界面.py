# -*- coding: utf-8 -*-
"""
火灾报警演示系统 - PyCharm 一键启动脚本

在 PyCharm 里直接运行本文件（Run），就会弹出完整界面：
左边是输入源与检测参数，中间是视频画面，右边是报警事件记录。
点界面上的「▶ 开始检测」后，检测到火焰/烟雾即弹出报警弹窗。

说明：
    - 本脚本只是转到真正的程序入口 FireAlarmApp/main.py 执行，界面逻辑都在那边。
    - 优先使用纯英文路径 D:\\IntelligentDesignWeek12，找不到时回退到桌面中文目录。

使用方法：
    在 PyCharm 中右键本文件 → Run '智能设计与开发第十二周_启动界面'
"""

import os
import runpy
import sys

# 纯英文路径优先（与中文文件夹是同一份内容）
APP_DIR = r"D:\IntelligentDesignWeek12\FireAlarmApp"
if not os.path.exists(os.path.join(APP_DIR, "main.py")):
    APP_DIR = r"C:\Users\方越\Desktop\智能设计与开发第十二周\FireAlarmApp"

if not os.path.exists(os.path.join(APP_DIR, "main.py")):
    print("[ERROR] 找不到 FireAlarmApp/main.py：%s" % APP_DIR)
    sys.exit(1)

print("启动界面，程序目录：%s" % APP_DIR)

# 切换工作目录并把程序目录放进模块搜索路径，保证 models/、data/ 等相对路径正确
os.chdir(APP_DIR)
sys.path.insert(0, APP_DIR)

# 以 __main__ 身份执行真正入口，等价于 python main.py
runpy.run_path(os.path.join(APP_DIR, "main.py"), run_name="__main__")
