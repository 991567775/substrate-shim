#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
基于 PeakWatch_3.4.0_full_optout_unsigned.dylib 生成两个诊断/修复变体：

1. nodeps : 彻底删除 LC_LOAD_WEAK_DYLIB @executable_path/libsubstrate.dylib
            保留全部 ObjC 类、category、+load、__mod_init_func、内联安全 hook
2. noinit : 在 nodeps 基础上清空 __mod_init_func 与 __objc_catlist/__objc_nlcatlist
            用于二分定位「加载期初始化崩溃」

两版都输出为 _unsigned.dylib，由 macOS CI 用 codesign -f -s - 重新签名。
"""
import struct, sys

SRC = r"C:\Users\wangze\Downloads\substrate-shim\PeakWatch_3.4.0_full_optout_unsigned.dylib"
LC_LOAD_WEAK_DYLIB = 0x80000018
LC_SEGMENT_64 = 0x19


def remove_substrate_load_command(d):
    ncmds = struct.unpack_from("<I", d, 16)[0]
    szcmds = struct.unpack_from("<I", d, 20)[0]
    off = 32
    target = None
    while off < 32 + szcmds:
        cmd, cmdsize = struct.unpack_from("<II", d, off)
        if cmd == LC_LOAD_WEAK_DYLIB:
            noff = struct.unpack_from("<I", d, off + 8)[0]
            name = bytes(d[off + noff:off + cmdsize]).split(b"\x00")[0].decode("utf8", "replace")
            if "libsubstrate" in name:
                target = (off, cmdsize, name)
                break
        off += cmdsize
    assert target is not None, "未找到 libsubstrate 弱依赖"
    at, size, name = target
    print(f"  删除 load command @{hex(at)} size={size}: {name}")
    # 前移后续 load commands，尾部补 0
    tail = bytes(d[at + size:32 + szcmds])
    d[at:at + len(tail)] = tail
    d[at + len(tail):32 + szcmds] = b"\x00" * size
    struct.pack_into("<I", d, 16, ncmds - 1)
    struct.pack_into("<I", d, 20, szcmds - size)
    return d


def clear_sections(d, names):
    ncmds = struct.unpack_from("<I", d, 16)[0]
    off = 32
    done = []
    for _ in range(ncmds):
        cmd, cmdsize = struct.unpack_from("<II", d, off)
        if cmd == LC_SEGMENT_64:
            nsect = struct.unpack_from("<I", d, off + 64)[0]
            so = off + 72
            for _ in range(nsect):
                sname = bytes(d[so:so + 16]).split(b"\x00")[0].decode("utf8", "replace")
                if sname in names:
                    addr, size, foff = struct.unpack_from("<QQI", d, so + 32)
                    if size:
                        if foff:
                            d[foff:foff + size] = b"\x00" * size
                        struct.pack_into("<Q", d, so + 40, 0)
                        done.append((sname, hex(size)))
                so += 80
        off += cmdsize
    print(f"  清空初始化相关节: {done}")
    return d


def main():
    base = bytearray(open(SRC, "rb").read())
    print("输入:", SRC, len(base))

    nodeps = bytearray(base)
    print("[nodeps]")
    remove_substrate_load_command(nodeps)
    open(r"C:\Users\wangze\Downloads\substrate-shim\PeakWatch_3.4.0_nodeps_unsigned.dylib", "wb").write(nodeps)

    noinit = bytearray(nodeps)
    print("[noinit]")
    clear_sections(noinit, ("__mod_init_func", "__objc_catlist", "__objc_nlcatlist"))
    open(r"C:\Users\wangze\Downloads\substrate-shim\PeakWatch_3.4.0_noinit_unsigned.dylib", "wb").write(noinit)

    # 校验 load commands 完整性
    for tag, d in (("nodeps", nodeps), ("noinit", noinit)):
        ncmds = struct.unpack_from("<I", d, 16)[0]
        szcmds = struct.unpack_from("<I", d, 20)[0]
        off = 32
        for _ in range(ncmds):
            cmd, cs = struct.unpack_from("<II", d, off)
            assert cs >= 8 and off + cs <= 32 + szcmds, (tag, hex(cmd), cs)
            off += cs
        assert off == 32 + szcmds, (tag, off, 32 + szcmds)
        print(f"  校验 {tag}: {ncmds} 条 load commands, sizeofcmds={szcmds}, OK")


if __name__ == "__main__":
    main()
