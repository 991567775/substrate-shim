/*
 * libsubstrate.c — 巨魔/TrollStore 环境的最小 Substrate 替代层
 *
 * 只导出 PeakWatch.dylib 实际需要的 MSHookMessageEx。
 * 用 objc runtime 的 method_setImplementation 实现 method swizzling，
 * 不写 __TEXT 段，不需要越狱权限，不依赖 libstdc++。
 *
 * 编译（需要 Xcode 命令行工具 / theos 的 arm64 toolchain）：
 *   clang -dynamiclib -arch arm64 -o libsubstrate.dylib libsubstrate.c \
 *         -framework Foundation -install_name @executable_path/libsubstrate.dylib
 *   ldid -S libsubstrate.dylib
 *
 * 编译产物放到 .app 目录，替换原来的 libsubstrate.dylib。
 */

#include <objc/runtime.h>
#include <objc/message.h>
#include <dlfcn.h>
#include <stdio.h>

/* Substrate 的 MSHookMessageEx 签名 */
void MSHookMessageEx(Class cls, SEL selector, IMP replacement, IMP *result);

/* 对应的兼容实现：纯 method swizzling */
void MSHookMessageEx(Class cls, SEL selector, IMP replacement, IMP *result) {
    if (cls == NULL || selector == NULL || replacement == NULL) {
        return;
    }

    Method method = class_getInstanceMethod(cls, selector);
    if (method == NULL) {
        /* 尝试类方法（元类） */
        method = class_getInstanceMethod(object_getClass((id)cls), selector);
    }
    if (method == NULL) {
        return;
    }

    IMP original = method_getImplementation(method);
    if (result != NULL) {
        *result = original;
    }
    method_setImplementation(method, replacement);
}

/* MSHookFunction 的 stub：tweak 未使用，返回 0 避免符号解析失败 */
void *MSHookFunction(void *symbol, void *replacement, void **result) {
    if (result != NULL) {
        *result = symbol;
    }
    return symbol;
}

/* MSFindSymbol 的 stub */
void *MSFindSymbol(void *image, const char *name) {
    if (name == NULL) {
        return NULL;
    }
    return dlsym(image != NULL ? image : RTLD_DEFAULT, name);
}
