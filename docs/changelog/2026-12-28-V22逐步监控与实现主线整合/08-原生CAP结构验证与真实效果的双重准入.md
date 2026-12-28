# 原生 CAP 结构验证与真实效果的双重准入

台北时间 2026 年 12 月 28 日，星期一。主线源码基线 [7a7ec2db](https://github.com/zdx3578/TddESCat/commit/7a7ec2db34637b9f73798d9ace382a76d49856e6)，计划基线 [5f962a3a](https://github.com/zdx3578/TddESCat/commit/5f962a3a232c51c80f78b1827a289ec30bba3a0b)。配套[二十组逐项验收](09-二十组范畴能力的结构证明与反例验收.md)与[本次可复算试验](10-结构验证的源码试验与公开回放复算.md)。本文区分已查到的行为和下一步实施要求，保持现有两个里程碑。

> **Structural Verification（结构验证）与 Empirical Validation（经验验证）必须对同一用途分别回答。** 每个消费者应在使用前提出结论依赖的结构条件。凡可在声明的有限域内判定的条件，优先用原生 Categories, Algorithms, Programming（范畴、算法与编程，CAP）构造并核对，保留可独立复算的见证或反例。结构结论仅覆盖明确核实的域、关系和版本。凡涉及尚未发生的作用、真实控制、因果或迁移，另以事前冻结的预测和真实公开行动核验。经验命中不能抵销结构矛盾，数学构造成立不能替代未来实收。

**接续修订**　“消费者应提出条件”现在由[构造与实际读取双向追溯](11-从像素构建到机制使用的必要关系溯源.md)落实。按[原生证明与验证方法生成](12-从遗漏反例到原生CAP证明与验证方法生长.md)处理上游和下游同时遗漏的关系，配合[公开反例](13-公开轨迹的关系发现反证与后续复算.md)及[两个里程碑](14-本地Codex两项实施与关系完整性验收.md)。本文的实现和配置数字保留原核查时点。

## 一、此前是否已经要求过

| 计划原文 | 已要求 | 本次把哪一步落实到验收 |
|---|---|---|
| 12 月 25 日 [给本地 Codex 的接续算法](https://github.com/zdx3578/TddESCat/blob/5f962a3a232c51c80f78b1827a289ec30bba3a0b/docs/changelog/2026-12-25-V21范畴操作全面复查与原生CAP补足/07-给本地Codex的两项接续算法与验收.md#L73) | 明确提到 MemberRelations 的单种内部关系应扩展为按当前问题读取成员、外部端点和方向 | 下游要使用“谁在谁右侧”时，冻结方向边并要求用同一对应逐条回验 |
| 12 月 26 日 [对象算子与范畴控制](https://github.com/zdx3578/TddESCat/blob/5f962a3a232c51c80f78b1827a289ec30bba3a0b/docs/changelog/2026-12-26-V21跨游戏最小差异抽象与滚动视域/从对象整体到递归发明的闭环复核/02-对象算子与范畴控制的两项实施.md#L12) | 点明内部邻接与跨角色关系强度不同 | 将这个缺口变为可重现的六种置换反例，并区分局部正例与整体拒绝 |
| 12 月 27 日 [七项主责与原生算法落点](https://github.com/zdx3578/TddESCat/blob/5f962a3a232c51c80f78b1827a289ec30bba3a0b/docs/changelog/2026-12-27-V22统一认知架构/全架构范畴复用与接管复核/01-七项主责与通用范畴算法落点.md#L27) | 等化子、同一成员的自然性、联合拉回、可逆重绑、保持及后继 | 记录各自证明了什么、缺了哪些前提、具体拒绝或保留了哪个候选 |
| 12 月 27 日 [同一见证与递归修订](https://github.com/zdx3578/TddESCat/blob/5f962a3a232c51c80f78b1827a289ec30bba3a0b/docs/changelog/2026-12-27-V22统一认知架构/全架构范畴复用与接管复核/02-同一见证与递归修订的实现计划.md#L45)、[二十组范畴逐项审计](https://github.com/zdx3578/TddESCat/blob/5f962a3a232c51c80f78b1827a289ec30bba3a0b/docs/changelog/2026-12-27-V22统一认知架构/七十八项与二十组能力逐项闭环审计/02-二十组范畴能力的实际调用和接管范围.md#L7) | 先联接具体实例，再按用途投影。冲突保留，未知不外推。数学构造的反馈针对使用条件与许可 | 把静态清单转为按需产生的验证结果，逐步追到实际读者、撤回、再次使用 |
| 12 月 28 日 [独立复核协议](https://github.com/zdx3578/TddESCat/blob/5f962a3a232c51c80f78b1827a289ec30bba3a0b/docs/changelog/2026-12-28-V22逐步监控与实现主线整合/04-逐步反馈算法与独立复核协议.md#L50)、[动态准入](https://github.com/zdx3578/TddESCat/blob/5f962a3a232c51c80f78b1827a289ec30bba3a0b/docs/changelog/2026-12-28-V22逐步监控与实现主线整合/06-从对象与变化算子到控制的动态准入和误差分配.md#L138) | 固定输入硬核验与后续真实再用已分开，提出使用原生构造 | 先检查结构证明范围，再查经验资格及承诺长度。两项分别出结论，不平均成一个分数 |

**判断。** 早期计划里已有具体数学要求，许多生产路径也已采用。当前可见缺口是各处核验的适用范围与实际消费者之间缺少统一的逐用途对账。此前只在个别入口检查“能否构造”，或只在报告里要求“独立验证”，均不足以证明每一步下游判断的前提都已覆盖。

## 二、从具体源码判断哪些已在起作用

Groups, Algorithms, Programming（群、算法与编程，GAP）承担算法与事务，CAP 在其中提供范畴构造。Julia 的检查、GAP 的普通集合运算、CAP 的实际构造、封存后的独立复核应分别注明来源。

| 问题与源码位置 | 当前逻辑及能确认的效果 | 仍需补的条件及后果 |
|---|---|---|
| 公开帧能否重建。[ActionFrameDiff.jl 第 31 行](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/julia/TddESCat/src/ActionFrameDiff.jl#L31)、[AdjacentIntake.jl 第 379 行](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/julia/TddESCat/src/AdjacentIntake.jl#L379) | Julia 生成有序差分及净差分，回放时与每帧原件比对。[ACRebuild](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/gap/ActionCognition/gap/FiniteActions.gi#L482) 另有原生等化子、补集及整帧重建，[专项入口](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/tests/bench/v22_response_audit.py#L206) 调用它 | 在这里核到的普通入账路径用 Julia。不能用专项调用证明每个线上窗口都经 CAP。需要从同一前驱和公开帧独立回验新增窗口，分别报告原生核对与已有逐帧核对 |
| 对象是否保留关系。[MemberRelations.jl 第 5 行](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/julia/TddESCat/src/MemberRelations.jl#L5)、[CommonActions.jl 第 368 行](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/julia/TddESCat/src/CommonActions.jl#L368)、[CommonBindings.jl 第 77 行](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/julia/TddESCat/src/CommonBindings.jl#L77) | 检查平移下的完整足迹、组内有向邻接、分块覆盖及确定置换的双射性。遇冲突可删掉规则或拒绝绑定 | 该函数明示只覆盖组内关系。换位保持局部仍可能破坏跨角色关系。需要同一个成员对应贯穿本次依赖的所有端点。其他接口已有图检查，不能仅据这一函数推断整条系统放行错误 |
| 可否把读数提升为作用。[ACFiniteAction](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/gap/ActionCognition/gap/FiniteActions.gi#L395)、[NativeProjection.jl 第 8 行](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/julia/TddESCat/src/NativeProjection.jl#L8) | 在已知稳定行的像上构造局部箭头，回代检查，冲突行有见证。Julia 对投影重算代表、重复、分裂 | 训练域足够与未见条件可迁移分开。使用时必须带上作用域、后继、冲突与未知行，不能只取“至少有一个稳定块” |
| 角色能否整体拼合。[ACRolePushout](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/gap/ActionCognition/gap/FiniteActions.gi#L744)、[RolePushout.jl 第 37 行](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/julia/TddESCat/src/RolePushout.jl#L37)、[CategoryBackend.jl 第 170 行](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/julia/TddESCat/src/CategoryBackend.jl#L170)、[LocalEffects.jl 第 833 行](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/julia/TddESCat/src/LocalEffects.jl#L833) | 原生拉回公共端口，核对类型，推出并回代。Julia 核每次端口出现和有向边。非唯一、冲突或未知的接口不能沿这条路径编译成确定作用 | 已对输入契约内的端口形成实质约束。仍需证明本次用到的必要关系没有在形成契约之前就被遗漏。缓存复用也要关联新读者 |
| 同一命令能否同时满足义务。[JointGoalFiber](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/gap/ActionCognition/gap/FiniteActions.gi#L192)、[NativeGoals.jl 第 71 行](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/julia/TddESCat/src/NativeGoals.jl#L71)、[RoleProposals.jl 第 354 行](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/julia/TddESCat/src/RoleProposals.jl#L354) | 原生等化子取各列满足行，拉回求共享行。宿主保留获准所有者，删除不相容提议。[分块处理](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/gap/ActionCognition/gap/FiniteActions.gi#L287) 的 32 是每次处理的候选行数，循环覆盖整组 | 输入列本身由上游提供。要从冻结目标独立反查必要保持、禁写、时限与全部已知后继。此处的 32 不能解释第 07 篇的两次漏格 |
| 控制是否允许。[ControlQualifications.jl 第 838 行](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/julia/TddESCat/src/ControlQualifications.jl#L838)、[Transactions.gi 第 291 行](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/gap/ActionCognition/gap/Transactions.gi#L291) | 现有预检核关系拥有者、动作、作用域、版本及冲突。原生证据裁决另核独立来源和既有许可 | 在已存在的预检内验证本用途全部结构前提，不能因有某一项对象资格就越过后继或保持要求。保留原有因果及交接门槛 |
| 已经能追到哪些错误。[v22_foundation.py 第 44 行](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/scripts/v22_foundation.py#L44)、[v22_foundation.py 第 135 行](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/scripts/v22_foundation.py#L135)、[v22_goal_producers.py 第 132 行](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/scripts/v22_goal_producers.py#L132) | 已按阶段记录新增、修复和存续的端点错误，按已签对象组分开判断实收与最终组合，另可从历史复核目标生产者 | 对象组仍由已声明目标生成。独立目标要求而未声明的成员需另外反查。无独立依据时保留未解释残差，不能把屏幕所有变化都算成某个对象的遗漏 |
| 撤证与复核。[v22_proof_replay.py 第 13 行](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/scripts/v22_proof_replay.py#L13)、[v22_proof_effects.py 第 35 行](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/scripts/v22_proof_effects.py#L35)、[v22_settled_effects.py 第 44 行](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/scripts/v22_settled_effects.py#L44) | 必需根加完整替代路径求最小闭包，按用途撤证，复核同一事件、命令和前缀。已有原件对账 | 把结构见证接到相同依赖图。纯构造缓存还在不代表其授权仍在。独立复核器只能检查，不得反向给求解器提供未来结果 |
| 二十组能否逐组报实绩。[ActionTransport.jl 第 81 行](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/julia/TddESCat/src/ActionTransport.jl#L81)、[v22_health_catalog.py 第 140 行](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/scripts/v22_health_catalog.py#L140)、[v22_capabilities.py 第 1672 行](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/scripts/v22_capabilities.py#L1672) | 请求有会话、序号、流量。能力按有试次的指标与实际请求分组。范畴表从固定计划读取名称、程度、关联任务和验收说明 | 当前表本身不能回答本次谁应验、谁真验、反例拦下谁、哪次撤回后独立复用。给每组增加运行结果与原件引用，保留计划列作为对照 |

[启动要求](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/gap/ActionCognition/gap/FiniteActions.gi#L542) 列出 16 种有限集操作，由 [原生服务启动](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/gap/ActionCognition/bin/serve.g#L814) 检查可计算性。[四个扩展包入口](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/gap/ActionCognition/gap/FiniteActions.gi#L505) 只在特定任务加载，[专项](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/tests/bench/v22_constructions.py#L105) 还会对照交换方块与拼合。可计算、实际计算、使用缓存、改变决策、改善效果是五个不同事实，必须分别记。

### 当前 78 项与二十组是什么关系

按 [当前配置](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/config/v22_health_metrics.json#L1)，有 24 项设实时读数，9 项设一般复核读数，43 项进入专门效果核验，第 27 项同时存在实时与后验读数。并集为 **75 项，余 38、58、65 三项不在这三类显式映射中**。从 `e4682e4b` 到当前基线，后验结算映射增加 18 项。配置数不能与第 01 篇历史时点的待补清单直接相减。有映射不保证产生试次。没有映射也不能排除专门测试、其他证据链或正在合并的工作。二十组是横跨这些能力的数学条件，按实际用途应用，不能把 78 项配置数换算成二十组完成率。

## 三、把证明接到实际消费者

先从消费者反推它必需的事实。以“只移动左侧角色，右侧保持，终点后仍可执行指定命令”为例。左侧身份需要对象对应，方向来自参照和有向边，右侧每个必要成员要有显式保持，终点需要已声明的后继条件。如果只从候选自己列出的成员开始验证，漏掉右侧会使后续所有检查都在一个过小的集合上成立。

### 按用途只问三类问题

1. **事实是否完整。** 分别从公开帧与菜单、冻结目标与保持项、上一次已批准的接口及未清偿问题提取所需关系。每个条件注明来源、成员、时间、读者和何时可判。还原原始发生次数。提案可增加说明，不能静默缩小消费者要求。
2. **同一对应能否成立。** 对每个合法候选求全部满足要求的具体绑定，沿公共角色限制、拼合并回代。候选有解时保留所有会改变用途的不同答案和各自来源。仅当所有幸存解释投影到当前用途给出相同结论时，才能采用该共同结论。不能把不同解释各自满足的一项条件拼成同一个见证。
3. **该证据可以支持哪次使用。** 对纯重建验到公开事实即可。对候选预测先冻结结论及已知缺口，再等待实收。强控制要求结构完整、来源有效、全部必要后继已覆盖，并通过原有独立控制许可及[第 06 篇](06-从对象与变化算子到控制的动态准入和误差分配.md)要求。缺少未来证据走合法探查，不把预言当成事实。

```mermaid
flowchart TD
    Goal["目标、用途与必要保持"] --> Need["独立列出必验关系"]
    Public["公开原件及有效来源"] --> Need
    Need --> Check["原生构造与逐关系回代"]
    Check --> Verdict{"本次用途证据"}
    Verdict -->|有反例| Drop["拒绝错误绑定并撤受影响许可"]
    Verdict -->|缺读或分歧| Probe["取已证共同部分或合法辨识实验"]
    Verdict -->|已覆盖| Authority{"现有控制资格"}
    Authority -->|不足| Probe
    Authority -->|有效| Dispatch["签发一次并保存预言"]
    Probe --> Receipt["核对真实公开回执"]
    Dispatch --> Receipt
    Receipt --> Review["分别结算结构、预测、控制和进展"]
    Drop --> Repair["保留反例并修订最小受影响部分"]
    Review -->|实收反驳| Repair
    Review -->|独立支持| Reuse["后续新机会重绑并再次验证"]
    Repair --> Need
    Reuse --> Need
    classDef known fill:#dbeafe,stroke:#1d4ed8,color:#1e3a8a
    classDef pending fill:#fef3c7,stroke:#d97706,color:#78350f
    classDef valid fill:#dcfce7,stroke:#16a34a,color:#14532d
    classDef failed fill:#ffe4e6,stroke:#e11d48,color:#881337
    class Goal,Public,Need,Check,Receipt known
    class Verdict,Probe,Authority pending
    class Dispatch,Review,Reuse valid
    class Drop,Repair failed
```

### 算法一　用同一对应核验有向关系、重数及共同变化

**每种关系都要声明保留强度。** 只要求正向保持时，源中每个已知关系需在目标存在对应关系，目标额外关系不自动否定弱结论。若声称二者同构，必须在声明域内核对双射、所有关系的双向全对应、端点次序与角色、重数及逆映射。若只声称商或抽象，则检查同类同答、商投影与细化恢复来源，不强求多对一压缩可逆。

```text
核验用途关系（冻结前缀，消费者，候选解释）
    从消费者必要输入和独立来源得到每种应验关系及覆盖域
    用类型、相位、合法参数与有效根限制候选成员对应
    对每种关系，从同一成员对应生成全部映射后关系
        联合对照关系名、参数顺序、方向、端点角色和出现次数
        对要求保留属性的关系，同时比对属性值和单位
        只在域已封闭时把缺边当成已知不存在
        将每个关系的可行对应沿同一绑定标识求交
    若交集空，区分已知反证、输入不全和根本没有候选
    若声称同构，回代两个逆复合，反向检查额外关系与重复边
    若仍多解，先按本次控制、保持与必要后继投影，再决定是否需区分
    输出已核域、未覆盖项、冲突原行、有效支撑及本次允许的用途
```

具体接入从 [motion_rule](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/julia/TddESCat/src/CommonActions.jl#L65) 已有内部证明起步。新增所需关系涉及两个角色时，复用 [join_effect_roles](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/julia/TddESCat/src/CategoryBackend.jl#L103) 的时间、端口与联合行，不为每一条边分配不同的成员置换。对重复边将每次出现作为独立元素，源端点、目标端点、类型、时相都是该元素的投影。原生按这些投影取联合拉回，检查两条端点复合，重复元素分别核重数或存在一对一边对应。要声称唯一成员身份，还需排除其他满足约束的置换。不同边的对称互换若不影响当前用途，可以保留多解。

**不能只查最后输出。** 对一个输入，“先按原作用变换再换坐标”与“先换坐标再按重绑后的作用变换”应在声明域内给出相同的必要效果。分别核输出值、成员对应、端口、保持项、未决域和时间顺序。两个程序数值相同但支撑不同，可以共用纯数学值，不能共用撤证资格。若目标还要求保留未来选择，检查每个已声明后继的合法菜单和必要关系。

### 算法二　局部作用提升、组合前后回代及后继保证

1. **投影。** 在相同前缀和用途上把输入读数相同的已知行分组。输出包括必要写入、保持、时相和消费者实际读取的后继。组内异答时保留能区分的两条原行，独立保存未知。用 [ActionProjection](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/gap/ActionCognition/gap/FiniteActions.gi#L335) 和局部像上的分解回代原行。不可将未观测行从分母抹去后宣布全域成立。
2. **拼合。** 对每个端口保留允许值集合和来源。交集空且已知约束已互斥，则拒绝该绑定。无观测是缺证。多值保留歧义。对跨端口关联约束应连接整行，不能逐列取交就宣布存在联合解。若要求唯一作用，用完整解集投影核对当前用途是否单值。
3. **组合。** 从已签作用、原目标和显式保持独立计算应交付的集合，保留每条写入的供应者。将中间组合与最终结果逐一回代到各已接受接口。经合法有序覆盖的原写入须有替代理由和替代后的最终义务。无替代的漏写在提交前拒绝确定承诺。对尚无预交付依据的残差，等公开回执到达后再定位，不能借答案修补本步。
4. **后继。** 对同一合法命令和共同绑定，先检查有无一个已知可行后继，再检查是否有违反保持、时限或后续可选性的可能后继。有限已知域上以拉回求违规后继，将违规后继投影回命令，从合法域扣除。另剔除后继为空、覆盖未闭合或存在必要未知的命令。只有在已声明模型内可作保证，模型是否适用于真实环境仍需验证。
5. **组合再验。** 把最终候选送入 [已有原生预检](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/julia/TddESCat/src/ControlQualifications.jl#L838) 前，核对义务版本和见证范围。若仲裁、命令参数、绑定、后继、保持或证据根变化，按受影响范围重算。实际可签发的必须是重算后的同一命令。保留正式公开接口、唯一派发、一次结算。

### 算法三　证明失效、自我反馈和再次使用

**最小保留内容。** 每一次使用能追溯到哪个事件与前缀、哪个读者为何提出了什么条件、这些条件依赖哪些原始行和版本、哪些成立或未定、实际采用或拒绝了什么、最终收到什么。跨语言沿用现有会话及请求序号。保留两类记录，数学结果按等价输入共享，使用事实按本次消费者独立保存。缓存命中时引用首次构造结果，重新绑定当前的域和证明来源。严禁用调用次数推算实际使用次数。

```text
收到新证据、反证、撤源或版本变化
    从原始行反查所有依赖者，不影响无关用途
    标记旧证明待核，对每个受影响用途重算必要根及完整替代路径
    将无外根的循环保留为未证。尚有独立完整支撑的用途重新绑定
    有结构反例时，保存首个失败关系及两条路径，撤销不再成立的确定结论
    结构成立但实收失败时，先查作用域、输入遗漏、相位和竞争解释
    生成能分开支持行与反例行的最少前置区别，重算受影响商与组合
    重放原反例和已保留正例。独立确认后，等待另一次真实消费
    只有修订版本确被读到、预言获验证，才能关闭该用途的再用问题
```

确定的数学等式无须靠重复试验“训练正确”。若独立回算同一输入得到不同结果，隔离实现、缓存或编码异常，禁止用统计命中率盖过。若数学等式成立但现实预言错误，重开当前模型或证据的适用条件，保留依然正确的有限等式。若结果正确却从未影响选令，只记预测或计算复用。控制增益另由真实同前缀干预确认。

### 实施顺序与责任边界

- [接收原生回答](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/julia/TddESCat/src/ActionTransport.jl#L96) 时保留原生操作、会话序号和输入回指。[角色结构缓存](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/julia/TddESCat/src/RolePushout.jl#L28) 命中不产生新请求。每位读者仍需核本次绑定、已证关系和使用前提。普通 GAP 枚举与实际使用 CAP 构造分列，不能凭操作名推断内部必经路径。
- [生成作用程序](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/julia/TddESCat/src/LocalEffects.jl#L855) 之前将独立要求和实际交付端口逐个配对。若两份关系共享角色，则必须用同一绑定，不能先分别投影掉共同身份。单纯重复同一声明不会增加覆盖。
- [淘汰不相容候选](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/julia/TddESCat/src/RoleProposals.jl#L384) 时保留被拒原因与证据。若所有候选是因缺读而挂起，把所欠关系交给已有实验和窗口调度。控制预检只消费当前有效结论。
- [独立按步对账](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/scripts/v22_settled_effects.py#L25) 已检查事件、决策与动作。再核同一根下的多个供应者、不同相位与不同读者，确保一个供应者的原生证明不会落到另一个同令提议上。为依赖同一根的所有后继验证撤源前后的一致性。

## 四、把结构验证写进实时监控和两个里程碑

[覆盖入口](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/scripts/v22_health_catalog.py#L156) 保留当前能力计数。增加与计划并列的运行结果，先按同一尝试、确认组、消费者、用途、版本、关系和首次出现的义务去重。一次原生构造可支持多次使用，一次使用可涉及多种范畴。父级按原始问题聚合，禁止将二十组次数求和当作动作数。

| 每步要回答的问题 | 分母与裁决 |
|---|---|
| 该验的是否都验过 | 独立列出的适用义务为分母，已实际核过且结论可复算为分子。缺输入、未计算、不适用分开。没有分母为未知 |
| 已声称成立的能否独立重建 | 所有声称通过的见证为分母，对应关系、作用域及必要来源均通过独立核验为分子。未被抽到的记录不能算验证通过 |
| 结构错误是否被挡下 | 已确证冲突的适用候选中，在受影响用途被拒绝的数量。未知越权另列。另测合格正例有多少被误拒绝 |
| 是否真实使用 | 被采纳的提议、被剔除的冲突、只计算未读取、缓存新读者分别计。纯计算的替代核对语义与成本，不能给控制信用 |
| 错误是否扩散 | 按同一失败原件记录本步新增受影响的有效许可、仍被读取的后继、已修复数、实际错误命令数。已撤销后仍使用一次即单列 |
| 结构成立后是否有效 | 用已冻结且到期可比的真实使用为分母，分开统计作用、整步、保持、控制、进展。另报覆盖与未决 |
| 修订是否成功 | 分列原反例回归、独立确认、后续可再用机会、真实使用、再次兑现。仅原例回归不得关闭 |

确定性准入要求所有强承诺的必要结构条件都有适用且有效的证明。**不可核仍放行、错误绑定放行、确定冲突放行、撤证后沿旧许可再用、重复发令均要求零次。** 独立逐项重算与给定可判定正反例应完全一致。未知率不强制为零，须报告积压、最长等待及是否转入实验。零机会不能写成 100%。发现硬冲突本步处理，下一次使用前重核。每五步及尾窗由 [诊断入口](https://github.com/zdx3578/TddESCat/blob/7a7ec2db34637b9f73798d9ace382a76d49856e6/julia/TddESCat/src/WindowDiagnosis.jl#L983) 汇总，按同口径机会窗检查持续恶化。没有可用试验时等待条件改变，继续其他合法任务。

**里程碑一　先验证对象到命令的全部必要关系。** 先做第 10 篇六置换试验、过程恢复及同读数异后继试验。接回原生有限集构造、接口拼合、共同命令、失效闭包和实际读者。先只记录并与原轨迹核对，再让确定性失败在原预检内阻止越权。对原生全帧核验做按新增窗口批量传输和复用，对比原件与资源消耗。未经实际原生核对的窗口单列。公开 25 款同参短程逐步对账。不能靠拒绝所有候选取得零错放，需正例、反例、未知和真实使用。

**里程碑二　沿现有主线扩展二十组及再用。** 按第 09 篇补齐验证与反例。每组有机会才触发，先核专题分支是否已合入，再接主报告和消费逻辑。保存一条修订后新确认、新机会真实复用和一条撤证后拒绝旧版本的完整原件。无真实机会保持待验。逐动作保留 ACTION1 至 ACTION7 的合法菜单、实发与可比范围，ACTION6 核公开坐标映射，ACTION7 隔离。按现有批次规则推进 25 款各 300 步，分别报告结构、真实作用、控制和关卡进展。

**禁止两个捷径。** 不在 Python 报告端重造在线裁判，不为没有对应数学问题的步骤强行运行二十套运算。原生运算只在有明确问题时执行，原生结果必须让下一位真实消费者能够检查并使用。
