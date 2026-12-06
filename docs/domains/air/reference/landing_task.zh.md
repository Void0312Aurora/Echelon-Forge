# 着陆任务说明

语言：[英文主文](landing_task.md)；中文配套。

Document kind: `reference`
Lifecycle: `maintained`
Canonical: `docs/domains/air/reference/landing_task.md`
Owner: `domains/air/landing-task`
Last verified: `2026-08-08`

本文档定义了起飞和巡航之后的下一训练阶段的初始着陆任务支架。

## 核验边界

本页记录仓库内的着陆任务接口以及维护中的场景和配置入口。如文本与代码、
场景、配置 schema 或聚焦测试冲突，以后者为准。

## 任务语义

- `command_code = 4`
- 含义：跑道对齐的着陆/最后进近任务
- `target_heading`：跑道最终航向
- `target_altitude`：跑道标高/着陆参考高度
- `target_speed`：进近参考速度（类`Vref`目标）
- `threshold_crossing_height_m`：目标高度超出跑道入口，用于稳定进近；ILS下滑道参考对齐此点
- 垂直航迹引导通过观察中已有的仪表式ILS通道提供：
  `ils_valid`、`loc_dev`、`gs_dev`、`dme_m`

关键设计选择是保持着陆的真实性优先：

- 侧向和垂直航迹提示来自类似航向道/下滑道的可观测项
- 策略不直接获得跑道航向或特权着陆点几何信息
- 跑道几何信息仅用于奖励塑造和成功评估

对于面向人类的可视化和场景语义，着陆路径现在被视为一个序列而不是单个地面点：

- 在ILS最后航向上切入并稳定
- 在跑道入口上方穿越，而不是在接地时
- 在跑道更远处的着陆区内接地
- 保持可控通过滑跑并减速到类似低速停止的状态

## 新任务文件

以下路径均为仓库相对路径：

- 训练场景：
  `scenarios/landing/landing_ils_final_train_v1.json`
- 评估场景：
  `scenarios/landing/landing_ils_final_eval_v1.json`
- 维护的训练配置：
  `examples/config/training/frozen/execution/p4_landing_retrain_v1.json`
- 历史工件来源配置：
  `examples/config/Archive/training/pre_freeze_experiments/p4_landing_full_visual_ils_smoke_v1.json`

## 添加的着陆钩子

环境/目标属性：

- `on_runway_geom`
- `on_runway`
- `on_ground`
- `ground_speed`
- `sink_rate_abs_mps`
- `vertical_speed_abs_mps`
- `ils_localizer_abs`
- `ils_glideslope_abs`
- `dme_m`

奖励钩子：

- `approach_localizer_weight`
- `approach_localizer_improve_weight`
- `approach_glideslope_weight`
- `approach_glideslope_improve_weight`
- `approach_dme_progress_weight`
- `approach_capture_bonus`
- `landing_sink_rate_penalty_weight`

可选的DME质量门控：

- `approach_dme_progress_localizer_band`
- `approach_dme_progress_glideslope_band`
- `approach_dme_progress_quality_power`

着陆奖励设计现在采用混合策略：

- 适度的绝对偏差惩罚保持进近稳定
- 改进奖励为减小航向道/下滑道误差支付
- DME进度可由ILS质量门控，因此错误对齐的俯冲向入口不会像稳定进近一样获得奖励
- 捕获奖励使得“正确继续进近”比故意提前终止更好

跑道接地成功评估使用与任务逻辑相同的实际地面接触包络：具体来说，最终的`altitude_agl`成功阈值与着陆`on_ground`阈值对齐，而不是拒绝稳定着陆滑跑的过于严格的数值。

滑跑停止成功应使用`ground_speed`，而不是`speed`/IAS：

- 指示空速保持相对于空气，即使在飞机物理停止在跑道上后，在有风的情况下也可能保持非零
- 因此滑跑完成由低地面速度加上在跑道地面接触条件判断
- 地面接触模型现在也应用低速刹车保持/静摩擦行为，以使接地不会留下不现实的长时间蠕变尾巴

### 原生恢复状态语义

维护中的严格 FBW 迎角限制器仅衰减使迎角绝对值继续增大的俯仰速率指令。
越过硬限制时，正迎角要求低头恢复，负迎角要求抬头恢复；更强的驾驶员恢复指令
保持原值。这些保护同样作用于法向过载指令环之后。

主轴输入越过现有 0.05 接管死区后建立手动控制权。该 `PilotAction` 持续 active
时，回中仍保留手动 FBW（包括其偏航/侧滑与 ARI 符号）；失活或移除 action
交还控制权。初始中立或近中立的座舱/EW-only action 保留已有任务或滞后指令
控制权。没有其他指令控制者时，active 驾驶员即使回中也按手动处理。

地面接触采用 `LandingGear.extension_state >= 0.5` 判断机轮支撑，与既有前轮
接合阈值一致；仅缺少物理伸展状态时才回退到 `GearState.gear_down`。已折损
起落架失去机轮支撑。观察到自由飞行后的无支撑接地（或首帧直接观察到下降接地）
进入 `CrashedWreck`，并标记附属起落架折损。初始静止、非下降的铺装地面接触
不会仅因 false 起落架标记就被归为机腹着陆。水面及障碍物接触与起落架标记、
接触速度无关，均进入同一残骸/折损路径。

无支撑接触继续使用维护中的半隐式接触求解器，以至少 0.6 的通用机腹刮擦系数
耗能，停用轮胎侧偏柔度、机轮刹车、前轮转向及起落架姿态弹簧。正常有支撑着陆
继续沿用原轮胎求解。手动控制权与已观察到的空中接触历史均保存在原生世界状态中，
支持状态传递。这些是有界恢复/生命周期规则，不代表经过校准的机腹变形、迫降入水
或起落架锁定几何模型。

当前训练默认还包括：

- 着陆代理的跑道相关空中初始位置随机化
- 训练初始位置范围保持在真实捕获包络内，以便策略首先学习跑道航向对齐和稳定进近，而不是立即投入不可恢复的偏移情况
- 一个脚本化的`landing_ils`基线选项，用于在全17维动作空间中进行残差PPO训练

这些钩子很通用，可以支持后续的着陆课程，例如：

- 稳定直线进近ILS
- 偏置航向道恢复
- 侧风着陆
- 拉平/滑跑精炼
- 复飞决策任务

## 限制

- 本页是已实现接口的 reference，不证明 learned landing policy 已通过验收。
- reward hooks 只描述仓库行为，不构成特定机型试飞保真度声明。
- 侧风、拉平优化、复飞决策和更广课程均需独立后续验收。
