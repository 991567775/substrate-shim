// 空白对照 dylib：无任何构造函数、无 ObjC、无外部依赖、无 hook。
// 仅用于验证「单个 dylib 注入链路 + ad-hoc 签名」本身是否会导致闪退。
int diag_blank_entry(void) { return 0; }
