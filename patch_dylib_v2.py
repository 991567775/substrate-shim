#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
PeakWatch.dylib 巨魔环境修复版 v2

在 v1（内联 MSHookMessageEx + 弱化 libsubstrate 依赖）基础上，针对
崩溃日志中的 map_images_nolock / objc::lookup8 写 __DATA_CONST 只读页：

- 清空 __objc_catlist / __objc_nlcatlist（FLEXBlock category 会挂到主程序类上，
  触发 objc 在 map_images 阶段注册 selector 并写只读的 __DATA_CONST）
- 输出未签名文件，交给 macOS CI 的 ldid -S 重新计算代码签名

用法: python patch_dylib_v2.py <输入dylib> <输出dylib>
"""
import struct, sys, hashlib

CAVE = 0x1000
MS_STUB = 0x5790F4
STUB_CLASS_GET_INSTANCE_METHOD = 0x579130
STUB_METHOD_EXCHANGE = 0x57919C
LC_LOAD_DYLIB = 0xC
LC_LOAD_WEAK_DYLIB = 0x80000018
LC_SEGMENT_64 = 0x19


def b_bl(pc, target):
    off = (target - pc) // 4
    assert -0x200000 <= off < 0x200000
    return 0x94000000 | (off & 0x03FFFFFF)


def b_branch(pc, target):
    off = (target - pc) // 4
    assert -0x200000 <= off < 0x200000
    return 0x14000000 | (off & 0x03FFFFFF)


def stp_pre(Rt, Rt2, Rn, imm):
    imm7 = (imm // 8) & 0x7F
    return 0xA9000000 | (imm7 << 15) | (Rt2 << 10) | (Rn << 5) | Rt


def ldp_post(Rt, Rt2, Rn, imm):
    imm7 = (imm // 8) & 0x7F
    return 0xA8C00000 | (imm7 << 15) | (Rt2 << 10) | (Rn << 5) | Rt


def str_imm(Rt, Rn, imm):
    assert imm % 8 == 0
    return 0xF9000000 | (((imm // 8) & 0xFFF) << 10) | (Rn << 5) | Rt


def ldr_imm(Rt, Rn, imm):
    assert imm % 8 == 0
    return 0xF9400000 | (((imm // 8) & 0xFFF) << 10) | (Rn << 5) | Rt


def add_imm(Rd, Rn, imm):
    return 0x91000000 | ((imm & 0xFFF) << 10) | (Rn << 5) | Rd


def cbz(Rt, off_words):
    return 0xB4000000 | ((off_words & 0x7FFFF) << 5) | Rt


def cbnz(Rt, off_words):
    return 0xB5000000 | ((off_words & 0x7FFFF) << 5) | Rt


def build_hook_impl():
    code = []
    SP = 31
    code.append(stp_pre(29, 30, SP, -48))
    code.append(add_imm(29, SP, 0))
    code.append(str_imm(31, SP, 16))
    code.append(str_imm(31, SP, 24))
    code.append(str_imm(2, SP, 32))
    code.append(add_imm(20, 3, 0))
    bl1 = len(code); code.append(0x94000000)
    cbz_i = len(code); code.append(0xB4000000)
    code.append(add_imm(19, 0, 0))
    code.append(add_imm(0, 19, 0))
    code.append(add_imm(1, SP, 16))
    bl2 = len(code); code.append(0x94000000)
    cbnz_i = len(code); code.append(0xB5000000)
    code.append(ldr_imm(8, SP, 32))
    code.append(str_imm(8, 20, 0))
    done = len(code)
    code.append(ldp_post(29, 30, SP, 48))
    code.append(0xD65F03C0)

    base = CAVE
    addr = lambda i: base + i * 4
    code[bl1] = b_bl(addr(bl1), STUB_CLASS_GET_INSTANCE_METHOD)
    code[bl2] = b_bl(addr(bl2), STUB_METHOD_EXCHANGE)
    code[cbz_i] = cbz(0, (addr(done) - addr(cbz_i)) // 4)
    code[cbnz_i] = cbnz(20, (addr(done) - addr(cbnz_i)) // 4)
    return b"".join(struct.pack("<I", w) for w in code)


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else r"C:\Users\wangze\Downloads\PeakWatch.dylib"
    out = sys.argv[2] if len(sys.argv) > 2 else r"C:\Users\wangze\Downloads\substrate-shim\PeakWatch_unsigned.dylib"
    aggressive = len(sys.argv) > 3 and sys.argv[3] == "--aggressive"
    clear_names = ("__objc_catlist", "__objc_nlcatlist", "__objc_classlist", "__objc_protolist") if aggressive else ("__objc_catlist", "__objc_nlcatlist")
    d = bytearray(open(src, "rb").read())
    print("输入:", src, len(d), "bytes")

    # 1. 内联 MSHookMessageEx 实现
    impl = build_hook_impl()
    assert all(b == 0 for b in d[CAVE:CAVE + len(impl)]), "code cave 非空"
    d[CAVE:CAVE + len(impl)] = impl
    print(f"[1] 内联 MSHookMessageEx @ {hex(CAVE)} ({len(impl)} bytes)")

    # 2. 重定向 stub
    branch = b_branch(MS_STUB, CAVE)
    d[MS_STUB:MS_STUB + 12] = struct.pack("<III", branch, 0xD503201F, 0xD503201F)
    print(f"[2] 重定向 stub @ {hex(MS_STUB)} -> {hex(CAVE)}")

    # 3. 遍历 load commands：弱化 Substrate 依赖 + 清空 category 列表
    ncmds = struct.unpack_from("<I", d, 16)[0]
    szcmds = struct.unpack_from("<I", d, 20)[0]
    off = 32
    weak_done = 0
    cat_cleared = []
    while off < 32 + szcmds:
        cmd, cmdsize = struct.unpack_from("<II", d, off)
        if cmd == LC_LOAD_DYLIB:
            nameoff = struct.unpack_from("<I", d, off + 8)[0]
            name = bytes(d[off + nameoff:off + cmdsize]).split(b"\x00")[0].decode("utf-8", "replace")
            if "libsubstrate" in name:
                struct.pack_into("<I", d, off, LC_LOAD_WEAK_DYLIB)
                weak_done += 1
                print(f"[3] 弱化依赖 @{hex(off)}: {name}")
        elif cmd == LC_SEGMENT_64:
            nsect = struct.unpack_from("<I", d, off + 64)[0]
            so = off + 72
            for j in range(nsect):
                sname = bytes(d[so:so + 16]).split(b"\x00")[0].decode("utf-8", "replace")
                if sname in clear_names:
                    old = struct.unpack_from("<Q", d, so + 40)[0]
                    struct.pack_into("<Q", d, so + 40, 0)  # section_64.size = 0
                    cat_cleared.append((sname, old))
                so += 80
        off += cmdsize
    assert weak_done == 1, f"期望 1 个 libsubstrate 依赖，实际 {weak_done}"
    print(f"[4] 清空 ObjC category 列表节: {cat_cleared}")

    open(out, "wb").write(d)
    print(f"\n输出(待签名): {out}  size={len(d)}  sha256={hashlib.sha256(d).hexdigest()}")


if __name__ == "__main__":
    main()
