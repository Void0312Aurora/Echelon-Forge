# 选定 CPU 批量观测

[#636 WP7/WP8](https://github.com/Void0312Aurora/Echelon-Forge/issues/636)。通用 `OwnedFloat64Rows` 是有界、脱离 Owner 的 CPU 缓冲区：字段、单位及可选参考系有序，每行连续、小端 binary64、每个单元独立的有效性字节；有效值有限，缺失值仅使用规范零填充。有效的 0.0 与缺失值严格区分。不依赖 NumPy、渲染或学习框架。上限 4096 行、64 列，列文本最多 256 UTF-8 字节。数值 stride 为（列数 × 8，8）字节，有效性 stride 为（列数，1）字节；字节序列不保证 Native 指针对齐。并非 Native 指针、共享内存、设备视图、时间屏障或零拷贝承诺。

`ef.consumer.owned_float64_rows.v1` 是独立 pin 验证的被动字节格式：ASCII EFBR、uint32 小端规范 JSON 描述符长度、精确 canonical v2 JSON 描述符（profile、dtype、layout、shape、columns），随后为连续数值字节及有效性字节。严格验证长度、profile、pin、描述符、mask 与有效载荷。描述符自身不证明来源以及授权；需要相应语义时应保留实际选定成员的发布证据。独立 SDK 不依赖 CMO 即可读取相同缓冲区。

实际 Embedded `ef.runtime.ordinary_room_temperature.selected_batch` v1 服务绑定同一 RuntimeFacade 中可信组装者事先选定的有序 room-only Owners。逐成员复用现有精确当前发布读取，Owner 拒绝表现为单行缺失，不伪造成功的零值；其他异常传播。不同选定会话可独立关闭。每个成员保留完整实体身份和实际发布索引；初始发布时源间隔缺失，并不等于绝对 World 时钟。调用者须序列化对整个 Owner 的所有访问及修改。此实现不声称已实现通用批量写入、原子多 World 屏障、设备视图、吞吐量保证、训练或 Remote。

测试使用实际 Native 多 World 推进和选定成员退役，并验证独立安装的仅 SDK 的 pin 缓冲区读取器。Batch/Learning 与 WP8 的完整验收条件仍保持未完成。
