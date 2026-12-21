#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
把编译好的 shim libsubstrate.dylib 替换进 IPA，输出新包。

用法：
  1. 用 Mac/Xcode 编译 libsubstrate.c 得到 libsubstrate.dylib（arm64）
  2. 把编译好的 libsubstrate.dylib 放到本脚本同目录
  3. python 替换并打包.py "🄷🅆 PeakWatch_3.0.3.ipa"

输出：<原名>_巨魔修复版.ipa，直接拖进 TrollStore 安装。
"""

import os
import sys
import shutil
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
SHIM = os.path.join(HERE, "libsubstrate.dylib")
TARGET_IN_ZIP = "Payload/PeakWatch.app/libsubstrate.dylib"


def main():
    if not os.path.exists(SHIM):
        print("错误：找不到编译好的 libsubstrate.dylib")
        print("请先在本目录编译 libsubstrate.c 生成 libsubstrate.dylib")
        sys.exit(1)

    if len(sys.argv) < 2:
        print("用法：python 替换并打包.py <原IPA路径>")
        sys.exit(1)

    src = sys.argv[1]
    if not os.path.exists(src):
        print("错误：找不到 IPA：", src)
        sys.exit(1)

    base = os.path.splitext(os.path.basename(src))[0]
    out = os.path.join(os.path.dirname(os.path.abspath(src)), base + "_巨魔修复版.ipa")

    with open(SHIM, "rb") as f:
        shim_bytes = f.read()

    print("原 IPA：", src)
    print("输出：", out)
    print("shim 大小：", len(shim_bytes))

    replaced = False
    with zipfile.ZipFile(src, "r") as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            data = zin.read(item.filename)
            if item.filename == TARGET_IN_ZIP:
                data = shim_bytes
                replaced = True
                print("已替换：", item.filename)
            zout.writestr(item, data)

    if not replaced:
        print("警告：没找到目标文件", TARGET_IN_ZIP)
        print("IPA 结构可能不同，请检查 Payload 下的 .app 名称")
        sys.exit(2)

    print("完成。把新 IPA 拖进 TrollStore 安装。")


if __name__ == "__main__":
    main()
