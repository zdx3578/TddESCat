# V22 五十七项未配置逐步效果读数的能力

台北时间 2026 年 12 月 28 日，星期一。已核对实现主线 `impl/2026-12-26-v22-cap-gap-cognition` 的 [7c6794de](https://github.com/zdx3578/TddESCat/commit/7c6794de4ced40dcaca410c2189de23d07c54d49)。该合并提交的两个父提交是 `65fe3bfe` 和 `679229c0`。**已合入监控，跳过第 00 篇的重复合并操作。** 生产运行、反馈接纳与实效仍分别取证。已增量复查 [1e36229b](https://github.com/zdx3578/TddESCat/commit/1e36229b0a447b1859394d5f2db6d6015b364f4d) 的首次重置修订，目录分组未变。

[四十项原生映射](02-四十项原生调用的效果追踪与再用验证.md) · [十七项另行复核](03-十七项独立复核的逐步接入与归因.md) · [算法、接入位置与例子](04-逐步反馈算法与独立复核协议.md) · [回归方法与可执行检查](05-逐项回归、反例和上线验收.md)

**本地 Codex 当前入口**　先读[第 14 篇的两个里程碑](14-本地Codex两项实施与关系完整性验收.md)。按[第 11 篇的构造断点](11-从像素构建到机制使用的必要关系溯源.md)定位，在[第 12 篇](12-从遗漏反例到原生CAP证明与验证方法生长.md)核对必要关系推导、原生构造、反例扩列和验证方法生成，使用[第 13 篇](13-公开轨迹的关系发现反证与后续复算.md)的真实公开轨迹复算。在 [17a3587f](https://github.com/zdx3578/TddESCat/commit/17a3587fd0130aac4afc945c905117038058eb7c) 的配置中，实时 24、复核 9、专项 46，去重 78 项已全部映射。原 38、58、65 改为检查实效。以下早期清单保留作历史对照。

**结构验证复核**　先读 [原生 CAP 结构验证与真实效果的双重准入](08-原生CAP结构验证与真实效果的双重准入.md)、[二十组范畴逐用途验收](09-二十组范畴能力的结构证明与反例验收.md)及[可复算反例与公开回放](10-结构验证的源码试验与公开回放复算.md)。历史快照的清单继续保留。在 [实现基线 7a7ec2db](https://github.com/zdx3578/TddESCat/commit/7a7ec2db34637b9f73798d9ace382a76d49856e6)，78 项中已有 75 项配置至少一种效果读数。第 38、58、65 项按第 09 篇核最新分支后补齐。优先落实已证域能否覆盖本次真实用途，二十组计划分类与运行结果须分别报告。

**后续补充**　[动态准入、最小实验和修订再用](06-从对象与变化算子到控制的动态准入和误差分配.md) · [实测门槛、样本量和复算代码](07-公开回放门槛对照与置信下限复算.md)。先用两篇补充核对里程碑一中的对象、算子、组合与控制。第 01 至 05 篇的分组保留原始审计口径。[实现提交 384068bd 的配置](https://github.com/zdx3578/TddESCat/blob/384068bd38119993bba12441f5224b765b5eb59e/config/v22_health_metrics.json) 已给 22 项配置实时指标，另给 9 项配置复核指标。请按最新目录查缺和复验，已配置的项仍要检查实际分母、反证和后续独立使用。

## 给本地 Codex 的执行指令

在已整合的实现主线上保留当前开发成果，先核对最新提交和运行构建。先读第 04 篇，按下列顺序落实第 02、03 篇的逐项要求，然后按第 05 篇回归。每一项都要能回答“当时为什么该用、是否真用、结果如何、哪一步先错、是否扩大、谁修订了什么、后续哪次独立使用证明有效”。保留旧 21 项的原分子分母，复核它们共享的签发、组合和控制边界。禁止给未执行、未到期、无对照或仅有调用的能力填成功。保持正式公开接口，独立评分文件不得进入求解器。

### 里程碑一　把错误追到下一次实发，共 24 项

把第 14 篇的选择、计数和位置反例接到下面的原有任务。先由原件与用途独立生成应验范围，再查提议是否交齐。双侧共同漏项必须可见。

1. 先补第 75、02、03、05、06、04、42、60 项。用同一批次、同一尝试、原始事件和独立确认组，统一签发前声明、事后一次入账和撤权核验。缺数据必须能直接定位到未交付环节。
2. 再补第 08、11、12、16、17、19 项。先从第 23 项已有的多格整步错误倒查局部读数与组合层，区分错误来源、缺少读数与预测被覆盖。接回原问题修订。
3. 接入第 39、28、26、27、30 项，沿目标生产者、同一命令的全部义务、对照、重开跟到真实后继。第 78 项只由独立干预核定贡献。
4. 完成第 67、68、69、77 项。每步先记录，下一次可用决策实际处置，每五步和尾窗复查。不等待整局结束才发现失效。首批验收用同一组公开记录复核“首次误差到后继实收”完整链。

### 里程碑二　把计算和方法改动追到用途收益，共 33 项

将第 14 篇的验证程序生成、不同构造路径留出检验、撤证与再用接入同一批次。区分已配置、已执行、已证、实际消费和独立兑现。

1. 先核第 33、36、37、38、43、44、45、46、49、58、59、64 项。由原生范畴计算优先复用已有求解与证明，独立重算检查接口、值、来源、撤证及完整代价。
2. 再接第 40、41、47、48、50、51、52、53、54、56、57 项。专算保留专业求解职责，统一记录进入哪个提议、是否改变合法决策、后续结果。禁止为了拿到原生调用数而增设空转请求。
3. 第 34、61、62、63 项核对本地资格、跨域复用及归属。第 65、70、71、72、73、74 项沿独立试验、实际采纳、再次使用和祖先撤回验证每一代。保留原任务分组，不新建平行学习器。

## 为什么不能用调用次数做效果验收

[v22_health_catalog.py 第 52 行](https://github.com/zdx3578/TddESCat/blob/7c6794de4ced40dcaca410c2189de23d07c54d49/scripts/v22_health_catalog.py#L52) 将 [v22_workplan.json](https://github.com/zdx3578/TddESCat/blob/7c6794de4ced40dcaca410c2189de23d07c54d49/config/v22_workplan.json)、[v22_health_metrics.json](https://github.com/zdx3578/TddESCat/blob/7c6794de4ced40dcaca410c2189de23d07c54d49/config/v22_health_metrics.json) 与 [v22_capabilities.py 第 809 行](https://github.com/zdx3578/TddESCat/blob/7c6794de4ced40dcaca410c2189de23d07c54d49/scripts/v22_capabilities.py#L809) 中的调用映射合并。[v22_health_catalog.py 第 92 行](https://github.com/zdx3578/TddESCat/blob/7c6794de4ced40dcaca410c2189de23d07c54d49/scripts/v22_health_catalog.py#L92) 优先显示有分母的读数，其次显示已观察请求，再区分等待与另查。**21、40、17 是代码配置分组**。空输入实测为 61 项等待、17 项另查。它们不代表某局实际用过多少能力。

按全部 78 项反查，40 项里 **22 项没有任何独占请求标签**，其余 18 项有至少一个独占标签，仍需验证消费。以下为只投入一次指定计数、不给效果读数时，原函数返回的关联项。无需启动游戏即可复算。

| 输入的一次请求 | 显示原生活动的能力 | 验收需要的额外证据 |
|---|---|---|
| `gain_select` | 17、53、59、71 | 极小解、决策改选、复用节省和方法生成分别取证 |
| `reader_policy` | 12、17、19、71 | 仅拟合读者，不能顺带给新维度或生成器记功 |
| `duties` | 05、30、32 | 派发责任、问题重开和改变对象选择要分开 |
| `window_order` | 67、68 | 区分取得优先权和实际影响命令 |
| `authority.31` | 65、70、73 | 同一许可不证明定位正确、谱系有效和自我模型准确 |
| `revision_trial` | 70、73、74 | 一次试验不能证明两代已经实用 |

还有从旧审计到本次源码的变动。第 28 项已有 [联合目标求解](https://github.com/zdx3578/TddESCat/blob/7c6794de4ced40dcaca410c2189de23d07c54d49/julia/TddESCat/src/RoleProposals.jl#L308)。第 40、41 项在冻结工作计划仍为“未连主路”，当前可见[条件式角色重排](https://github.com/zdx3578/TddESCat/blob/7c6794de4ced40dcaca410c2189de23d07c54d49/julia/TddESCat/src/MechanismLearning.jl#L419)和[位置恢复入口](https://github.com/zdx3578/TddESCat/blob/7c6794de4ced40dcaca410c2189de23d07c54d49/julia/TddESCat/src/OnlineDriver.jl#L954)。第 17 项对部分未解范围已有逐族见证。第 68 项亦可核首发及首次使用。优先复用这些代码。旧分类只作历史记录，实际是否触发、选中和有益分别取证。

## 逐项索引

点击任务号可跳到生产源码、指标、修订方法及反例。表中“共用”表示本项所有请求名都与其他任务关联，“含独占”仅描述有独占标签。两者都未配置专属过程比率。

### 四十项只有原生请求映射

| 任务 | 能力 | 请求映射 | 实施分工 |
|---|---|---|---|
| [02](02-四十项原生调用的效果追踪与再用验证.md#task-02) | Pre-action Commitment（唯一派发与事前封存） | 含独占 | 签发与恢复 |
| [03](02-四十项原生调用的效果追踪与再用验证.md#task-03) | Single Recording of Confirmed Events（确认组与一次入账） | 含独占 | 签发与恢复 |
| [04](02-四十项原生调用的效果追踪与再用验证.md#task-04) | Scoped Claim Reduction（逐用途归约与撤权） | 含独占 | 签发与恢复 |
| [05](02-四十项原生调用的效果追踪与再用验证.md#task-05) | Per-action Adjudication（遗漏交接与逐步裁决） | 共用 | 签发与恢复 |
| [06](02-四十项原生调用的效果追踪与再用验证.md#task-06) | Checkpoint Recovery and Transition（恢复与跨关交接） | 含独占 | 签发与恢复 |
| [08](02-四十项原生调用的效果追踪与再用验证.md#task-08) | Clock and Delayed Effect Attribution（时钟与延迟归因） | 共用 | 作用与区别 |
| [11](02-四十项原生调用的效果追踪与再用验证.md#task-11) | Numeric Properties and Clearance（数值属性与间距） | 含独占 | 作用与区别 |
| [12](02-四十项原生调用的效果追踪与再用验证.md#task-12) | Relational Dimensions and Directional Readings（关系维度与方向读数） | 含独占 | 作用与区别 |
| [16](02-四十项原生调用的效果追踪与再用验证.md#task-16) | Unclaimed Observation Discovery（遗漏发现与首次提问） | 含独占 | 作用与区别 |
| [17](02-四十项原生调用的效果追踪与再用验证.md#task-17) | Minimal Conditions and Deletion Witnesses（极小条件与删项见证） | 含独占 | 作用与区别 |
| [19](02-四十项原生调用的效果追踪与再用验证.md#task-19) | Dimension Publication and Conflict Reopening（新维度发布与冲突重开） | 共用 | 作用与区别 |
| [26](02-四十项原生调用的效果追踪与再用验证.md#task-26) | Joint Experiment and Successor Identification（联合实验与后继辨识） | 共用 | 混合目标与重选 |
| [27](02-四十项原生调用的效果追踪与再用验证.md#task-27) | Independent Intervention and Stability（独立干预与稳定性） | 共用 | 混合目标与重选 |
| [28](02-四十项原生调用的效果追踪与再用验证.md#task-28) | Goal Regression and Necessary Writes（目标倒推与必要写入） | 共用 | 混合目标与重选 |
| [30](02-四十项原生调用的效果追踪与再用验证.md#task-30) | Pending Work and Experiment Reopening（等待任务与实验重开） | 含独占 | 跨窗与复查 |
| [33](02-四十项原生调用的效果追踪与再用验证.md#task-33) | Multidimensional Partial Order Retrieval（六轴偏序检索） | 含独占 | 接管纯计算 |
| [36](02-四十项原生调用的效果追踪与再用验证.md#task-36) | Typed Role Interface Gluing（角色接口拼接） | 含独占 | 接管纯计算 |
| [37](02-四十项原生调用的效果追踪与再用验证.md#task-37) | Open Relation Programs and String Diagrams（开放程序与弦图） | 含独占 | 接管纯计算 |
| [39](02-四十项原生调用的效果追踪与再用验证.md#task-39) | Goal Producer Lookup（目标生产者反查） | 共用 | 混合目标与重选 |
| [42](02-四十项原生调用的效果追踪与再用验证.md#task-42) | Selective Proof Retraction（证明撤销与替代） | 共用 | 签发与恢复 |
| [43](02-四十项原生调用的效果追踪与再用验证.md#task-43) | Computational Capability Resolution（计算能力目录） | 共用 | 接管纯计算 |
| [44](02-四十项原生调用的效果追踪与再用验证.md#task-44) | Typed Relational Join（类型化关系连接） | 含独占 | 接管纯计算 |
| [45](02-四十项原生调用的效果追踪与再用验证.md#task-45) | Concept Closure and Rational Rank（概念闭包与有理秩） | 含独占 | 接管纯计算 |
| [46](02-四十项原生调用的效果追踪与再用验证.md#task-46) | Minimal Distinction Search（最小区别求解） | 共用 | 接管纯计算 |
| [49](02-四十项原生调用的效果追踪与再用验证.md#task-49) | Integer Expression Induction（整数表达式归纳） | 含独占 | 接管纯计算 |
| [53](02-四十项原生调用的效果追踪与再用验证.md#task-53) | Information Gain and Experiment Selection（信息价值与选路） | 共用 | 专算与选路 |
| [56](02-四十项原生调用的效果追踪与再用验证.md#task-56) | Effect Anti-Unification（作用反统一） | 含独占 | 专算与选路 |
| [58](02-四十项原生调用的效果追踪与再用验证.md#task-58) | Incremental View Maintenance（增量维护与续算） | 共用 | 接管纯计算 |
| [59](02-四十项原生调用的效果追踪与再用验证.md#task-59) | Shared Computation and Lossless Compression（共享计算与保真压缩） | 共用 | 接管纯计算 |
| [60](02-四十项原生调用的效果追踪与再用验证.md#task-60) | Knowledge Source Admission（知识来源与准入） | 共用 | 签发与恢复 |
| [61](02-四十项原生调用的效果追踪与再用验证.md#task-61) | Knowledge Grounding（知识实例化与适用性） | 含独占 | 迁移与准入 |
| [64](02-四十项原生调用的效果追踪与再用验证.md#task-64) | Computational Reification（计算过程对象化） | 含独占 | 接管纯计算 |
| [65](02-四十项原生调用的效果追踪与再用验证.md#task-65) | Self-Reference and Self-Modeling（实际自指与自我模型） | 共用 | 递归发明 |
| [67](02-四十项原生调用的效果追踪与再用验证.md#task-67) | Attention Allocation（注意选择与跨窗等待） | 共用 | 跨窗与复查 |
| [68](02-四十项原生调用的效果追踪与再用验证.md#task-68) | Metacognitive Control（内部调控与行动改变） | 共用 | 跨窗与复查 |
| [69](02-四十项原生调用的效果追踪与再用验证.md#task-69) | Cross-Purpose Availability（局部信息跨用途共享） | 共用 | 跨窗与复查 |
| [70](02-四十项原生调用的效果追踪与再用验证.md#task-70) | Capability Gap Identification（能力缺口定位） | 共用 | 递归发明 |
| [71](02-四十项原生调用的效果追踪与再用验证.md#task-71) | Method Synthesis（新方法构造与验证） | 共用 | 递归发明 |
| [73](02-四十项原生调用的效果追踪与再用验证.md#task-73) | Active Method Lineage（生效父本与撤回） | 共用 | 递归发明 |
| [74](02-四十项原生调用的效果追踪与再用验证.md#task-74) | Recursive Self-Improvement（递归改进发现器） | 共用 | 递归发明 |

### 十七项需要另行复核

| 任务 | 能力 | 核验入口 | 实施分工 |
|---|---|---|---|
| [34](03-十七项独立复核的逐步接入与归因.md#task-34) | Cross-Game Role Rebinding（跨游戏角色重绑） | 封存迁移 | 迁移与准入 |
| [38](03-十七项独立复核的逐步接入与归因.md#task-38) | Interface-Preserving Partition Rewriting（分区保真改写） | 固定输入与结构反例 | 接管纯计算 |
| [40](03-十七项独立复核的逐步接入与归因.md#task-40) | Vector Symbolic Architecture（向量符号改绑） | 固定输入与结构反例 | 专算与选路 |
| [41](03-十七项独立复核的逐步接入与归因.md#task-41) | Vector Function Architecture（相对位置函数） | 固定输入与结构反例 | 专算与选路 |
| [47](03-十七项独立复核的逐步接入与归因.md#task-47) | Constraint Solving and Guard Synthesis（约束与条件合成） | 固定输入与结构反例 | 专算与选路 |
| [48](03-十七项独立复核的逐步接入与归因.md#task-48) | Deterministic Planning Fragment（确定片段规划） | 固定输入与结构反例 | 专算与选路 |
| [50](03-十七项独立复核的逐步接入与归因.md#task-50) | Algebraic Tree Decision Diagram（代数树决策图） | 固定输入与结构反例 | 专算与选路 |
| [51](03-十七项独立复核的逐步接入与归因.md#task-51) | Batched Literal Counting（批量条件计数） | 固定输入与结构反例 | 专算与选路 |
| [52](03-十七项独立复核的逐步接入与归因.md#task-52) | Probabilistic Circuits（概率电路学习） | 固定输入与结构反例 | 专算与选路 |
| [54](03-十七项独立复核的逐步接入与归因.md#task-54) | Probability-Threshold Preimage（概率后继前像） | 固定输入与结构反例 | 专算与选路 |
| [57](03-十七项独立复核的逐步接入与归因.md#task-57) | Top-Down Library Learning for E-Graphs（结构程序归纳） | 固定输入与结构反例 | 专算与选路 |
| [62](03-十七项独立复核的逐步接入与归因.md#task-62) | Prior Transfer Evaluation（经验迁移准入） | 封存迁移 | 迁移与准入 |
| [63](03-十七项独立复核的逐步接入与归因.md#task-63) | Knowledge and Invention Attribution（知识与发明归属） | 封存迁移 | 迁移与准入 |
| [72](03-十七项独立复核的逐步接入与归因.md#task-72) | Modifier Attribution（修改器的独立贡献） | 独立方法试验与父代撤回 | 递归发明 |
| [75](03-十七项独立复核的逐步接入与归因.md#task-75) | Native Collection and Build Identity（原生采集与构建身份） | 公开回执与原件复核 | 跨窗与复查 |
| [77](03-十七项独立复核的逐步接入与归因.md#task-77) | Review Cadence and Use（复核节奏与有效消费） | 跨步重读与撤证 | 跨窗与复查 |
| [78](03-十七项独立复核的逐步接入与归因.md#task-78) | Causal Attribution at Divergence（实际影响与分叉归因） | 同前缀独立干预 | 跨窗与复查 |

## 六种独立核验方法覆盖哪些任务

沿用目录主核验方法，每项只归一组。任务如需次级证据，按逐项说明追加。表中归组不能替代逐项实测。

| 主核验方法 | 数量 | 任务号 |
|---|---:|---|
| 固定输入与结构反例 | 22 | 11、12、17、36、37、38、39、40、41、43、44、45、46、47、48、49、50、51、52、54、56、57 |
| 跨步重读与撤证 | 18 | 16、19、30、33、42、58、59、60、61、65、67、68、69、70、77、04、06、08 |
| 同前缀独立干预 | 5 | 26、27、28、53、78 |
| 封存迁移 | 3 | 34、62、63 |
| 公开回执与原件复核 | 5 | 64、75、02、03、05 |
| 独立方法试验与父代撤回 | 4 | 71、72、73、74 |
