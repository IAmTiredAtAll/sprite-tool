#!/usr/bin/env python3
"""
精灵图切割工具 - Sprite Cutter
将图像按流水算法自动切割物体，支持区块拆分和 Aseprite 导出。

用法:
    python main.py

依赖:
    pip install Pillow numpy
"""

import sys
import os

# 确保项目根目录在模块搜索路径中
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.app import main


if __name__ == "__main__":
    main()
