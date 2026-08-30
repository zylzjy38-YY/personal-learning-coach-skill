# Rust 语言路线

- 核心覆盖所有权、移动、复制、借用、生命周期、`Option`、`Result`、模式匹配、错误传播、struct、enum、trait、泛型和模块。
- 区分编译期所有权错误、越界 `panic`、不当 `unwrap` 和错误传播遗漏；说明 `panic` 与可恢复错误的边界。
- 使用 RustRover 或 CLion，结合编译器诊断、Cargo、测试、文档和 backtrace。先预测所有权或调用状态，再由工具核对。
- 项目需有明确错误处理、测试、依赖与可复现构建，不用其他语言的资源规则替代 Rust 语义。
