# Runtime Providers

`src/runtime/providers` 是已准入 provider catalog 与 composition-root adapter
的原生集成边界，将具体 engine/model implementation 绑定到
`src/runtime/composition` 的 Runtime 领域适配器，再进入独立 native kernel 的真实
catalog/session。`RuntimeFactory` 提供领域 identity，kernel 的 `ProviderInstance`、
`ConstructionContext`、`LifecycleEffect` 和 `BorrowedService<T>` 提供通用机制。
静态 core/facade 与单独编译的共享 backend 使用同一路径。

该层可以依赖 native engine owner、抽象 model interface、components、models 与
runtime contracts，但不得定义第二套 manifest resolver、绕过 native admission，
或把 provider callback 放入仿真 step hot path。纯标准库 Python Runtime producer 是独立 host-side value 层，
降低到同一个原生独立 composition 边界；Node host adapter 未准入。
