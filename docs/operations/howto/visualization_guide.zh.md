# 如何远程观看观战可视化

Viz 是面向场景观看的 **observer/spectator 展示产品**，而非以调试器为主的工具。
全局观战（global spectator）是正常展示模式；平台状态、战术地图和 3D 检视
也不是天然的 debug 专属功能。

与 #492 配套的[观战展示边界 ADR](../../architecture/standards/spectator_presentation_boundary_adr.zh.md)
（[English](../../architecture/standards/spectator_presentation_boundary_adr.md)）
状态为 **Proposed，仅文档（doc-only）**。它描述拟议职责边界，
不表示展示与诊断的分离已经落地；下文说明的是当前 UI 边界。

## 1. 建立 SSH 隧道

无头服务器地址为 `server_ip` 时，在**你的本地电脑**终端执行：

```bash
ssh -L 5000:127.0.0.1:5000 void0312@server_ip
```

请按实际环境替换登录名与主机。使用 VSCode Remote 时，也可在 Ports 视图
转发 `5000` 端口。若服务使用其他端口，请同时调整隧道和浏览器地址。

## 2. 准备服务器环境

以下命令在服务器的**仓库根目录**执行。所选 Python 环境应已具备 viz 依赖，
并可找到兼容的本地 `ef_py` 构建产物。
下面的 native profile 直接推进仿真，不构造训练环境；但共享导入仍带有依赖，
这不表示已提供免训练相关依赖的独立观战安装包。

```bash
# 若此 checkout 使用虚拟环境，且尚未激活：
source .venv/bin/activate

# 查看器依赖，requirements/test.txt 未包含：
python -m pip install flask flask-socketio

# 可选：显式指定已有、包含 ef_py 的本地构建目录。
# export CMO_BUILD_DIR=/absolute/path/to/your/build-output

# 仅在导入配置确有需要时设置，目录应为实际 ef_py 输出位置。
# export PYTHONPATH="/absolute/path/to/ef_py-output${PYTHONPATH:+:$PYTHONPATH}"

# 仅在确认 Conda/系统 libstdc++ 冲突后选用；先核对本机库路径。
# export LD_PRELOAD=/usr/lib/x86_64-linux-gnu/libstdc++.so.6
```

仓库 bootstrap 会发现支持的本地构建布局；`build/` 并非通用的扩展输出位置。
`PYTHONPATH` 与 `LD_PRELOAD` 应按实际构建输出及 Conda/系统环境选用，
并非所有 Linux 主机的必需步骤。

## 3. 选择数据源并启动

优先使用当前维护的[统一入口](../../../examples/viz/run_viz.py)，支持
`--profile` 和 `--scenario`。以下命令已按当前 parser、profile loader 及
仓内 profile/记录产物路径做**静态核对**；这不等于启动服务或构建验证。

**Native spectator source**：无 agent 的 Ford 对 Fujian CSG-S0 场景：

```bash
python3 examples/viz/run_viz.py \
  --profile examples/viz/profiles/naval_csg_s0_ford_vs_fujian_spectator.json
```

该 profile 选择 `session.mode: spectator`、seed `20260930`，
推进 native 场景状态，不要求提供学习模型 checkpoint。

**Recorded source**：同一场景已检入仓库的状态帧：

```bash
python3 examples/viz/run_viz.py \
  --profile examples/viz/profiles/naval_csg_s0_ford_vs_fujian_replay.json
```

该 profile 选择 `session.mode: replay` 及记录产物。CSG loader 会校验
scenario 哈希，因此应保留相互匹配的场景与产物。
两份示例 profile 均为 `auto_start: false`，加载后点击 **START** 开始推进。

已有的 scenario 启动流程继续可用：

```bash
python3 examples/viz/run_viz.py --scenario <path-to-scenario.json>
```

如需 legacy 单会话模式，可使用[旧入口](../../../examples/viz/viz_runner.py)。
其 parser 要求 `--scenario`，不接受 `--profile`：

```bash
python3 examples/viz/viz_runner.py --scenario <path-to-scenario.json>
```

两个入口默认使用 `5000` 端口，可通过 `--port` 调整。
通过隧道在本地浏览器打开 **http://localhost:5000**。

## 4. 理解当前展示边界

| 界面/控件 | 当前含义 |
| --- | --- |
| 全局观战（`GOD`） | 正常展示 source 提供的全局状态，并非 debug 特权。 |
| `BLUE` / `RED` | 对单位、观测方所属 track 和真值尾迹施加的局部 **2D 地图 gate**，不是全应用统一观察视角。 |
| `BLUE` / `RED` 中的武器 | 2D 地图当前保守隐藏**全部武器，包括友方武器**、导弹标记及武器 overlay/尾迹；这不是新阵营武器可见性设计已落地的声明。 |
| 3D、单位列表、focus telemetry、兵力条、战斗日志 | 尚未按 2D 视角选择统一过滤，勿视为同一阵营受限态势图。 |
| History 选择 | 仅作**时间线/战斗日志 preview**；地图、3D、列表、focus、兵力条、任务状态和主时钟仍保持 **current source time**。 |

这些是客户端展示控件，不是后端权限校验（backend authorization），
也不更改仿真可见性规则。本次文档 PR 并未实现 #492 拟议边界的 runtime 保证。

已有 CSG 与 Air **recorded-source playback** 通过 viz 数据源路径提供帧，
与在 UI 中选择 history 是两回事；局部 preview 或存在 playback source，
均不表示 UI 已支持任意 seek 或全场景 rewind。
对记录源，“current”指当前播放帧，而非墙钟上的实时仿真。

## 5. 按 Source 能力解读数据

Overlay 和 telemetry 取决于当前 source 实际发布的能力；加载场景不保证
必有传感器、track、EW、武器或 datalink 数据。
上述 CSG-S0 native/recorded 路径当前提供单位状态和空的 tactical-overlay
数组，并未提供完整的传感器/数据链 telemetry。

缺 telemetry 或图层为空**不代表没有活动**。旧版 projection 及当前部分
legacy 展示路径会把缺失字段 fallback 为 `0`、`OFF`、`CLR`；
这些显示值不应被当成实测零值、干扰机关闭或告警接收机无告警的依据。
将数值、推导事件或派生/预设 overlay 用作仿真实况证据前，应核对 source
能力与 provenance。拟议 ADR 要求更清楚的 availability 语义；
本指南不声称这项迁移已经交付。

## 6. 可复现的展示资源选择

统一 app 的默认 asset registry 显式使用 `resource_mode: strict`。六个已发布 GLB
具有独立选定的 metadata pin 和 body identity；后端相对所选 registry 解析 locator，
检查 embedded-only GLB-2 profile，并通过 `/api/viz/presentation/<digest>.glb`
向既有 `GLTFLoader` 提供保留的不可变字节。加载后改变源文件不会改变当前内容；
显式重新加载会再次验证。metadata/body 缺失、pin 不匹配或外部 buffer/image/不支持的
extension 会使加载失败，保留之前的选择，不自动下载或换用另一模型。

服务端接纳新选择后，浏览器卸下旧网格，用 Fetch 完整性检查核对响应，再把同一份
字节交给解码器。活动单位在等待期间显示程序化标记，暂停仿真时也会在解码后换上
新模型。若浏览器加载模型或内嵌图片失败，标记会保留，单位列表显示错误。
可重新加载资源集以重试；同一严格选择下已正常解码的模型会保留。清除配置会恢复
默认注册表，卸下已退出选择的模型。

选择器从仓库根目录解析随附的注册表名，与工作目录无关。随附目录以外的自定义注册表
使用绝对路径，即使与随附文件同名，也按列表显示的路径加载。显式传入空搜索目录列表
会停用发现。

现有自定义 locator 开发流程可显式设置 `resource_mode: developer_preview`；
无 mode 的旧 registry 也保持此兼容行为。原地编辑预览文件后，请重新加载资源集。
预览路径不声明 pinned resource selection，
勿将其按路径解析的结果用作可复现性证据。null asset path 仍表示既有 procedural visual。
原始 `/static` 文件保留为 legacy 开发资源，不能据其 URL 推断已通过严格选择。
identity、renderer、provenance 和 rights 边界见
[Content 契约](../../../python/content/presentation_resource.md)。两种展示模式都不改变仿真
state、observation visibility 或 action authority。
