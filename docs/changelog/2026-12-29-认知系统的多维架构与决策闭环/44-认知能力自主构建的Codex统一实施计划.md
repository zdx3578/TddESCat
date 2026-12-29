# 认知能力自主构建的 Codex 统一实施计划

台北时间 2026 年 12 月 29 日，星期二。实现依据 [50cef03e7fe0](https://github.com/zdx3578/TddESCat/tree/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415)，后续实现分支 `impl/2026-12-26-v22-cap-gap-cognition`。本计划与研究程序在固定文档分支 `docs/2026-12-26-v22-cap-gap-cognition`。本篇是本轮任务的唯一实施入口。

**建议现在就动手。完成第 41 篇的内核后，可以让具体读法、局部判断和再用条件开始生长。要让过去由人设计的功能也能自己长出来，还需实现识别缺口、合成程序、找到调用者、验证使用效果和改进生成方法的共同过程。** 先让一个很小的功能在这里经历完整生命周期，再扩展到对象、机制、控制与方法。

本篇给四个里程碑。[第 45 篇](45-从范畴构造到可交付认知能力的逐项验收.md)作为逐项验收附表，覆盖上次十个能力方向、六种表示、十二种构造和八类数学运算。[第 46 篇](46-移除具名判断后由公开历史重建可执行程序的原生实证.md)提供新跑通的原生有限程序合成实验和可直接复算的程序。

| 里程碑 | 首次必须做成的行为 | 结束时必须能交给下一步的产物 |
|---|---|---|
| 1　从实际调用重建可执行能力 | 移除具名判断与固定入口，恢复程序、自动导出读取要求，让原有调用者使用 | 一个带证据、可调用、可撤回的纯程序及独立核对器 |
| 2　没有现成答案时生成新属性和预测 | 在真实公开轨迹上，从旧读数无法满足的后继要求发现新问题，生成此前未登记的读法、对象或记忆区别 | 新用途的事前预测、受影响的偏序和依赖，以及一条失败修订再用链 |
| 3　让生成能力改变实验与控制 | 有一项自动形成的问题或动作前提实际改变仲裁，逐成员核局部结果及目标外影响 | 一条有独立对照的行动链，目标、保护条件、进度与未决项分账 |
| 4　使产生能力的方法本身可改进 | 从独立修订中产生生成规则，换未见问题再生成一个子程序，反例可撤并重新生成 | 方法的代际记录、独立新用途、适用域、成本和失败后的恢复证据 |

原有[两组项目任务](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/config/v22_workplan.json#L6-L19)不重新编号。第一组的签发、作用、重选、复查由本轮前三项逐步交付。第二组的原生纯计算及选路从第一项就用，第三项核迁移，第四项验递归发明。原[第 41 篇](41-最小内核进入现有主循环的Codex两阶段实施计划.md)第一阶段对应本轮前两项，第二阶段在本轮第三项落实行动，在第四项落实方法再生成。[原生接入](15-原生范畴计算接入与两阶段实施验收.md)、[提问](21-面向Codex的自动提问与两阶段接线验收.md)、[属性和语言](27-面向Codex的构造语言与对象能力实施计划.md)、[生成器](33-面向Codex的最小基础与递归发明实施计划.md)仅在对应步骤查阅，不依次新开工程。

## 一、先界定“模块自己长出来”究竟要证明什么

完成一项能力不以出现新的文件为准。运行中能在新的适用场合找到它，给它合法实参，让它交付原来拿不到的结果，并在出错时限制使用范围，就是可验收的功能单位。下面的每一步都可能单独失败。

| 能力层次 | 系统真正新增什么 | 本轮应采用的独立检验 |
|---|---|---|
| 实例 | 新的一次发生或新参数 | 换名字后调用路径和定义相同。只算新实例 |
| 重建 | 给定旧判断的输入输出，重新得到等价程序 | 不向生成器提供具名实现。在后续材料中逐项等价，并让实际调用者切换到它 |
| 新用途 | 原来没有这个问题。实际使用发生不可替换的分歧后，产生新要求 | 拿掉该问题的答案列与固定路由，仍能给出原件上的失败见证、问题和独立检查依据 |
| 新组合能力 | 在已有基础上组合出可交付的新程序，使一个未解需求得到解决 | 冻结旧库，去掉新定义与全部等价发布路径，旧调用重新失效。恢复后可再次使用 |
| 新表示或方法 | 新的接口、状态、关系类型，或产生新程序的规则 | 指出旧表示不能保持哪一对必要区别，或新方法怎样在另一类问题上产生原先没有的结果 |

**有意保留的人为基础**是有时间顺序的公开交互、可区分的发生、有限类型和映射、可解释的基本计算、接收反例与撤回的规则、外部行动权限、至少一个可评价的用途方向。纯计算可以组合、复用和重写。未知领域的最终偏好、不可观测的真值、未经授权的动作都不能从范畴公理自动推出。

### 同一套程序怎样承载不同模块

每项新能力只需回答下表的六个问题。尽量引用已有证据和程序，不复制原始画面或新建平行数据库。

| 要恢复的事实 | 为什么缺一不可 | 复用位置 |
|---|---|---|
| 谁在何时需要什么结果 | 判定输入时点、所需精度、能否不答，识别真正使用者 | [ComputeCapabilities.jl 143–190](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ComputeCapabilities.jl#L143-L190) |
| 哪两个旧例或哪一项真实调用暴露不足 | 把问题绑定到原始发生，避免从预置目录选题 | [OnlineSession.jl 784–788](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineSession.jl#L784-L788) |
| 允许读取哪些发生、类型、范围 | 阻止后见输入、失效来源和越权副作用 | [TypedRelationConstruction.jl 55–84](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/TypedRelationConstruction.jl#L55-L84) |
| 怎样构造和执行 | 有类型的输入、生成步骤、引用、输出以及终止条件，可独立解释 | [TypedRelationConstruction.jl 358–409](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/TypedRelationConstruction.jl#L358-L409) |
| 谁能推翻它 | 正反例、数学检查、独立回执、未确定的问题与适用范围 | [ConceptConstruction.jl 3661–3674](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ConceptConstruction.jl#L3661-L3674)、[ConceptConstruction.jl 3718–3748](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ConceptConstruction.jl#L3718-L3748) |
| 谁真正用了它，撤掉会损失什么 | 跟踪第一次使用、再用、收益、独立证明和撤证 | [ScopedPrograms.jl 154–181](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ScopedPrograms.jl#L154-L181)、[KnowledgeDependencies.jl 387–428](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/KnowledgeDependencies.jl#L387-L428) |

```mermaid
flowchart TD
    Demand["真实使用失败或未覆盖后果"] --> Check{"现有证据能回答吗"}
    Check -->|已有程序| Bind["重绑并核现有作用域"]
    Check -->|缺计算| Build["组合纯程序与数学见证"]
    Check -->|缺证据| Ask["提出可被区分的观察"]
    Build --> Verify{"数学与来源检查"}
    Verify -->|失败见证| Demand
    Verify -->|通过| Bind
    Bind --> Freeze["在调用前冻结定义和输入"]
    Ask --> Freeze
    Freeze --> Use["经许可实际使用"]
    Use --> Receipt["真实结果独立核验"]
    Receipt -->|保留| Again["在新前缀再次调用"]
    Receipt -->|反驳| Repair["撤受影响用途并重开问题"]
    Again -->|发生新分歧| Demand
    Repair --> Demand
    Repair -->|多次同类修订| Method["学习改变构造方法"]
    Method --> Build
    classDef demand fill:#ffefc6,stroke:#996300,color:#553300
    classDef pure fill:#d9eafe,stroke:#2064a6,color:#123354
    classDef used fill:#dcf6e7,stroke:#167651,color:#0c3b2a
    classDef failure fill:#ffe4ec,stroke:#b43765,color:#66142f
    class Demand,Check,Ask,Verify demand
    class Bind,Build,Freeze,Method pure
    class Use,Receipt,Again used
    class Repair failure
```

## 二、里程碑一　建立一个真正可调用和可撤回的生成结果

### 当前断点与最小修改

| 问题与代码位置 | 当前逻辑及后果 | 直接修改 |
|---|---|---|
| [ConceptConstruction.jl 3813–3857](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ConceptConstruction.jl#L3813-L3857) 的普通输出入口 | 已会登记兴趣和证据，但该入口限制为同族变色或平移，至少两例且期望有区别。新的结算用途进不了这条路径 | 抽出按输入型、输出型和使用时点登记任务的公共部分。已有类型走同一入口。首次事实允许登记，是否足以归纳另判 |
| [TypedRelationConstruction.jl 285–354](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/TypedRelationConstruction.jl#L285-L354)、[TypedRelationConstruction.jl 358–409](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/TypedRelationConstruction.jl#L358-L409) | 已有任务库、推导、续算和替代证明。未展开生成路径受追踪开关影响，评分函数由外部传入 | 继续用 `RelationConstructionBank`。对可能发布的候选强制保留未展开推导和来源，独立检验由实际调用要求导出。关闭诊断不得丢撤证依据 |
| [Programs.gi 1–31](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Programs.gi#L1-L31)、[Programs.gi 152–198](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Programs.gi#L152-L198) | 现有一个原生读取语言有七种类型和十七种操作，接收给定的答案。成功枚举现有项无法说明已经找到新用途 | 保留受检类型与无副作用边界。把有限域和操作签名作为可组合输入。算法按类型匹配，拒绝由问题名称选择专用程序 |
| [ScopedPrograms.jl 59–152](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ScopedPrograms.jl#L59-L152)、[v21_scoped_claims.py 94–106](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/scripts/v21_scoped_claims.py#L94-L106)、[v21_scoped_claims.py 240–254](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/scripts/v21_scoped_claims.py#L240-L254) | 线上和独立审计都从具名程序恢复绑定，新增使用若只写一侧会漏记或无法恢复 | 共同升级调用凭据。独立审计重算最终使用集合，不信任生成器自报。拒绝缺项、多项、错位、旧版本和重复收款 |
| [OnlineDriver.jl 1740–1752](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L1740-L1752)、[ActionAgenda.jl 1539–1552](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ActionAgenda.jl#L1539-L1552)、[UnclaimedObservations.jl 307–335](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/UnclaimedObservations.jl#L307-L335) | 被动预测只找第一项，伴随问题和恢复都有数量限制 | 按最终完整命令一次冻结所有符合时点的独立用途。保持服务集合与投票集合分离。身份相同的重复调用可共算，各用途保留自己的验收 |

### 实施顺序

1. 先照第 46 篇做一个完全可核的窄例。只给生成器相同类型的输入、已结算的去名输出与可用操作。旧公式只存在于隔离采集和独立审计。不要把第 46 篇的三个根编号或答案式注册进生产。
2. 在 [NativeActionCategory.jl 1–19](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/NativeActionCategory.jl#L1-L19) 的现有常驻原生进程内，复用 [FiniteActions.gi 437–451](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/FiniteActions.gi#L437-L451) 的像与因子回代。按真实消费要求取联合像，找同像异答。可分解才生成纯程序。有限闭包能算完就保留等价类代表与所有独立推导。未穷尽的语言保留续算位置，不能因暂时没找到就发明新原语。
3. 以相同任务库分别登记事前预测和回执后核验。事前端口永不允许读取实收。回执后程序可以用实际输入。对后验程序固定事前可见值，改变尚未到达的合法回执，按实际调用输出分组，自动导出事前必读条件。已知值只对应一类时可以预计算常值，保留判定范围。比较谁更好和检查双方都错必须产生不同的需求。
4. 将生成结果按原依赖登记、原知识准入和消费检查发布，见 [KnowledgeAdmission.jl 37–81](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/KnowledgeAdmission.jl#L37-L81) 与 [KnowledgeDependencies.jl 163–199](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/KnowledgeDependencies.jl#L163-L199)。实现可复用定义和本次调用两层身份。同一任务或两位调用者共享定义。每次实参、证据、时点、作用域和用途独立。不同根可证明同一结果，撤最后一条有效证明时才停用所有依赖该证明的用途。
5. 在 [OnlineSession.jl 784–788](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineSession.jl#L784-L788) 只用预先冻结的调用匹配本次结算。此时新增的样本和生成结果须标记生效时点，禁止参与刚收到的那一笔的预测与签发。核对 [OnlineSession.jl 1653–1684](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineSession.jl#L1653-L1684) 现有结算记录后再开放给下一次调用。中断恢复重放同一证据不增加调用或信用。

```text
以真实调用申请程序(允许输入, 需要的输出, 用途, 已结算材料)
    查询同一时点和语义下已有的有效定义及独立证明
    有可重绑的定义就恢复并复核，不重复生成
    从原调用的允许结果和已反驳结果形成约束
    在旧读数的每个纤维内，检查同答或可共同满足的答案
    发现异答，交给下一里程碑的区别生成并保存原问题
    对可行输出，按输入型与输出型匹配合法产生步骤
    每次加入新项，保存未展开来源，核原件、适用域及效应
    等价定义共享物化，保留可独立撤回的生成路径
    对已合格项生成下一次调用所需读取，用前绑定，使用后独立结算
```

**第一项退出试验。** 去名重建、由另一个调用者实际使用、失效后重新生成三项都要通过。先撤一条替代证明，仍有独立证据时继续。撤最后一条后不可调用。补回原始材料从空生成缓存重新构造，证明同一语义可以恢复。两名读者共用一次派发，票数不变。关闭追踪、交换输入角色、篡改一条原始回执、令一种相等结构缺席，都应得到预定的保持或拒绝。失去必要结果时报告缺口，不能暗调旧实现兜底。

## 三、里程碑二　从未被命名的失败产生新属性、对象与预测

本次要比第一项多走一步。**不给新问题现成的答案列。** 只保留公开动作、已有计算和一个能被独立检验的实际用途。例如，原程序承诺整段过程可由端点恢复，却遇到同端点异过程。系统应自行提出“哪次已知发生能区别这两条过程”，不能由测试器把相位、次数或位移作为问题类型送进去。

| 问题与代码位置 | 当前逻辑及后果 | 直接修改 |
|---|---|---|
| [Discovery.gi 1019–1067](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Discovery.gi#L1019-L1067)、[UnclaimedObservations.jl 369–437](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/UnclaimedObservations.jl#L369-L437) | 已有四种遗漏判定及部分首代表选择。未登记的损失不会因名称匹配被发现 | 从真实承诺、原始后果、未覆盖成员和实际调用差异推导一项需要保持的区别。现有四种名称作为回归说明，保留所有原件引用 |
| [UnclaimedObservations.jl 199–231](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/UnclaimedObservations.jl#L199-L231)、[UnclaimedObservations.jl 234–262](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/UnclaimedObservations.jl#L234-L262) | 给定若干接触读数，未完成或未命中可能返回空，主动路径限于重复观察 | 把不适用、无样本、同读异答、多个解释异答分开。记录无法区分的旧例及什么新证据能唤醒它 |
| [ProcessConditions.jl 4–34](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ProcessConditions.jl#L4-L34)、[ProcessConditions.jl 58–121](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ProcessConditions.jl#L58-L121) | 原有七项历史提要分别分离标签位再合并。无法保证联合最小，也没有自行提供遗漏端口 | 用同答纤维的失败沿时序反查，先求当前可用读数，再加确有必要的前驱。求删项见证并比较不同删序 |
| [OrderDomains.jl 113–136](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OrderDomains.jl#L113-L136)、[RolePushout.jl 4–63](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/RolePushout.jl#L4-L63) | 能表达联合范围和核给定角色拼合，尚需从实际冲突提出成员和接口 | 将新读法与已知读法按可恢复性接入偏序。角色从共同作用及同一绑定限制中产生，保存跨相位、重边与未解释残差 |

### 首笔动作到第一次提出新问题

1. 以 [ActionFrameDiff.jl 8–81](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ActionFrameDiff.jl#L8-L81) 为唯一变化来源，保留 `Action Frame Difference`（动作画面差分）的有序相邻窗及净差。初始没有类别名。按发生身份保留每个位置。空编辑不强行分物。把旧类与每次刚结算的编辑配对取像，共享历史相同的读取计算。
2. 让一个实际调用在完整原件上运行，再让它在当前摘要上运行。沿其真实依赖反查最早一个原本不同、现在被合并且会改变输出的位置。部分用途可能容许多个答案，此时比较允许集的共同交集。若每条旧例单独都可满足而共同交集为空，求一个逐项不可再删的冲突集，允许超过两条。若某一条独自无解，先修前提，不盲目细分。
3. 以冲突发生、当前前缀、调用结果类型、允许时点和保持要求登记问题。无须先有“存在”“计数”“相对位移”之类的题名。新候选由原位置值、前驱引用、端口组合、相等比较、关系交和投影构造。只有真实输出保持失败，才扩到有序历史、成员重数或联合角色。事后的相位可用于定义待预测的结果，不可当成发令前特征。
4. 对每条候选读数，先计算能排除的异答旧例对。每一旧类所有无序对数减各同答子类无序对数之和是当前异答数。加入读数前后的差就是消去数。按能否覆盖缺口、真实新增读取和重算成本保留不被其他方案全面压倒者。单项无效但联合才足够时，保留不同的未解集合继续组合。删除一项仍可保持原用途时尝试简化，最终逐项反查删除见证。不同但可互相替代的极小方案都保留。
5. 同一作用的成员候选必须共享一套能回代的变换，保持方向、角色、全部成员和必要外部关系。多个绑定若对当前用途同答，允许保留匿名共同作用，不强行命名对象。若对未来用途不同，构造能分开它们的下一次读取或实验。单一位置、同色、相邻、共变均不能单独取得因果身份。
6. 对预测冲突生成有定义域的条件作用。等待输入资格和合法上下文第一次一起恢复，比较完整与精简程序。一个作用跨场合失效，先撤迁移范围，原来有效的原件仍保留。新反例若只能由前一窗口区别，构造一项最小历史状态和增量更新，并与重算原始历史逐步对照。

```text
由失败提问(使用者, 原件, 当前摘要)
    重做原使用，定位首次影响所需结果的合并、遗漏或错误更新
    若现有证明在别处有效但此处找不到，修复索引并复测
    若某个已允许的组合能解决，生成程序及保持证书
    若两个旧例的所有事前读数相同，回溯它们实际可见的前驱差
    若仍相同且后继不同，保留多种后继，生成区分实验或等待条件
    若完整有限语言的闭包仍不能区分，回报最少缺失端口或新状态
    若可解释，求联合像、执行条件、反例和对早先读法的恢复映射
    把会改变答案的依赖登记在原任务，记录下一次重新结算的条件
```

### 怎样自动长出依赖与反馈

读法登记在原依赖索引。独立重算一次去掉某项输入的程序，允许用仍有效的其他证明。若适用域、读数、选择、开销或资格不同，登记相应依赖和首次不同的见证。真实失败到来时，沿受影响项目追到最早损失处，撤该用途、重做、验证后来是否再次使用。运行时实际收到反馈和处理完反馈分开记。重复发给同一版本、同一证据且同一待办的相同消息只合并来源。

**第二项退出试验。** 使用[第 39 篇](39-从后果分歧生成事前读法和验证程序.md)长档 cd82 第 14 与 18 步、dc22 第 166 与 171 步作为相反结局，不能把“始终删命令”或“始终保留命令”写成真理。至少需要一个先前库里没有的真实问题、一个原始未列出的读数或联合条件、一个同端点异窗口见证、一个同图不同后继的状态区别、一次错误撤回和下一次实际再用。删掉新结构后恢复原失败。若其他结构可替代，诚实登记替代集。无真实机会的部分单列待验。

## 四、里程碑三　让新程序主动选择实验、产生子目标并参与控制

### 在选令之前接入

| 问题与代码位置 | 当前逻辑及后果 | 直接修改 |
|---|---|---|
| [OnlineDriver.jl 878–952](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L878-L952)、[OnlineDriver.jl 1135–1195](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L1135-L1195) | 仲裁在最终预测之前完成，若只在最终预测处装入新模块，选令不会改变 | 在 `task_arbitration` 之前把有依据的竞争后果、可裁决问题、目标原像送入原有提案和排序。选令结束后重新绑定最终命令 |
| [InterventionLearning.jl 143–202](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/InterventionLearning.jl#L143-L202)、[InterventionLearning.jl 272–283](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/InterventionLearning.jl#L272-L283) | 部分实验仍依赖奇偶、模七和重复间隔 | 用实际可用性、可辨结果和后续需求决定实验价值。消融原步序规则，保留覆盖检查和未见命令的用途 |
| [InformationRoutes.jl 108–167](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/InformationRoutes.jl#L108-L167)、[GoalLearning.jl 45–62](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/GoalLearning.jl#L45-L62) | 已能拆部分路由贡献，且同轨进度检验不授独立干预权 | 利用既有删除式重算核影响，另以真实后继和独立干预验证收益。不得混算 |
| [ControlQualifications.jl 461–545](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ControlQualifications.jl#L461-L545)、[Transactions.gi 291–321](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Transactions.gi#L291-L321) | 有作用域和授权核销。候选可达结果尚需证明是否适合真实控制 | 接入完整成员、目标外影响、中间相位、失效条件与后继绑定。任何数学结果不得绕过授权 |

### 统一计算实验与控制的路由

**第一条计算固定命令、改变解释。** 在各自可答的共同域上，比较每个解释对位置、成员、相位和下游判断的不同预期。合并只因语法不同的重复解释。对每个可能的观察结果在临时副本上更新，计算会影响哪些仍有实际用途的决定。仅同一画面不同输出而后续不变时，先随既定命令观察。

**第二条计算固定解释、改变命令。** 从完整命令到后果取像，求每个目标结果的全部原像。调用方需要的下一作用前提没有满足时，沿定义域反推准备动作。与受保护成员、可用命令和真实权限在共同前缀下联立，保留共同可执行命令或不可同时满足的最小条件。若多个后继都有可能，分别核可能达成与所有后继都安全。没有覆盖时保留未知。多步只执行当前一步，再依据真实回执重绑下一步。

**第三条计算相对价值。** 在同一后续决定上，当前风险取各可行决策期望损失的最小值。假设取得一项新观察，按每种可能观察的条件分布重算这个最小值，再按出现概率求和。前者减后者是该决定的预期信息收益。用已关闭的同范围待办中真实再用频率估计调用机会，尚未到期者另列。多项问题指向同一决定时联合重算一次。加上行动本身的预期任务收益，并扣除实验机会损失和实际维护代价，前提是量纲可比。量纲不同就分别保留目标、风险和成本，不伪造总分。缺少概率依据时只报告可以分开多少组解释、历史接续与未知项，不伪称已得到收益概率。

```text
一次实际选令(冻结前缀, 合法菜单, 当前用途)
    从已准入的程序和未决问题构造每条命令的预测与支持范围
    对齐成员及相位，把能够区分解释的后果交实验选择
    从下游所缺前提反求候选命令，并核共同身份与保护要求
    合并同一完整命令的全部合法服务，投票来源按独立依据去重
    在原仲裁器内选择，并用移除新结构的只读副本复算区别
    若最终命令有新证据失效，只归档未发出并重新仲裁
    先冻结各个用途的独立承诺，由唯一公开入口发出一次
    先对齐实际命令与回执，再按用途结算，未执行命令保留未知
    跟踪下一次真实使用的收益及保护违例，回传到方法来源
```

发前冻结过程执行于 [OnlineDriver.jl 2233–2275](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L2233-L2275)，再经 [OnlineSession.jl 2195–2249](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineSession.jl#L2195-L2249) 的 `authorize_and_issue!` 核权限，复用 [OnlineSession.jl 2145–2174](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineSession.jl#L2145-L2174) 的唯一派发通道。ACTION1 至 ACTION5 逐项报菜单、尝试、缺答、因果对照和再用。ACTION6 绑定真实横纵坐标及 `grid_to_screen` 变换，核命令回显。ACTION7 独立隔离。重置、终局、跨关单独入账。关卡推进从正式公开的 `levels_completed` 读取。

**第三项退出试验。** 至少一项新生成的实验确实改变了最终命令，一项由真实作用前提产生的子目标被调用，再由真实结果核是否交给下一动作。对固定前缀记录原选择、删去新增能力的选择、实际发出命令、当时依据、回执、后继及范围撤证。对未执行的另一边不作事实声明。按[双命令实证](40-原生范畴生成实验与控制请求的双命令实证.md)分别报告请求覆盖、单请求双向成功、保护违例、两臂整图、首次再用和公开进度。没有独立进度证据不能勾选通关控制。若有换令但未改善，记录已影响决策，拒绝升级为更优控制。

## 五、里程碑四　从真实修订生成新方法，再改进生成方法

| 问题与代码位置 | 当前逻辑及后果 | 直接修改 |
|---|---|---|
| [DiscoveryMethods.jl 242–275](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/DiscoveryMethods.jl#L242-L275) | 当前覆盖方法要求两个特定来源族，选择八种文法组合，再限制到指定的可执行情况 | 对真实修订的类型、共享关系、量词和输入来源做结构匹配，保持原限制作为回归对照，增加不依赖来源名的归纳 |
| [GeneratorEdits.jl 1–8](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/GeneratorEdits.jl#L1-L8)、[GeneratorEdits.jl 639–704](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/GeneratorEdits.jl#L639-L704)、[MethodGeneration.gi 40–87](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/MethodGeneration.gi#L40-L87) | 已经能改读数生成图、对比父子搜索，也有只允许两个纯映射位置的改写 | 记录一般化改动的源接口、保留接口、替换子图。仅节省行数或挑选旧位点的结果只登记为优化 |
| [GeneratorLineage.jl 10–18](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/GeneratorLineage.jl#L10-L18)、[ReadGenerationLearning.jl 144–199](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ReadGenerationLearning.jl#L144-L199) | 部分程序谱系有既定版本转移，另有两批生成两批验证的来源顺序 | 保留训练与验证不重叠原则，让代际由真实父本和修订理由确定。增加在验证以后才出现的新用途 |
| [GeneratorPublication.jl 136–153](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/GeneratorPublication.jl#L136-L153)、[GeneratorExtension.jl 32–86](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/GeneratorExtension.jl#L32-L86) | 已检查父本、撤回、复算和共同赋值 | 新方法沿用这条发布链。无法绑定输出参数、不能还原旧修订或产生权限扩大时，不接管 |

### 从已有步骤长出一种新方法

1. 保存失败前的程序、实际原件、失败见证、修订后的程序以及后来的独立成绩。先选至少两份独立来源的成功修订，不以同一回执的不同位置冒充两个独立来源。失败修订也要保存，供反证。
2. 在入口类型、输出、用途、时点、角色顺序和效应相容的情况下，按有序端口对齐两份修改前后的程序图。相同子图原样保留。成对变化的项先作为参数。相同引用必须共用同一个绑定，只有类型相同不够。将删除、保留和新增部分分别标明，查悬空引用和重复副作用。
3. 对每个参数从修订开始时可见的输入反查来源。能由一条投影恢复就直接绑定。若单项不能恢复，沿第二项的联合区别算法寻找可复算的表达式。需要后见结果或只能由人手填的参数，登记新缺口，拒绝推广。
4. 重新实例化每份旧修订，核输入、改动、保留子图、拒绝情形、输出以及撤证。把生成规则展开为有限、无任意外部执行能力的程序。在原任务库登记它可生成的结果类型和前提，不按本次问题名注册。
5. 用生成阶段从未接触的第三类真实失败调用它，封存产生的新子程序。用后续另一份实际材料测试这个子程序，区分“能造出来”“真被调用”“有用或有害”。再将这轮生成的失败交给同一修订过程。若只能改参数，则按参数调整计数。
6. 撤掉一个祖先的支持，沿证据登记逐级重证。具有独立活证明的用途继续使用，其余取消资格和未发出的绑定。再给新证据后允许重新构造，旧授权绝不自动复活。

**建议的首个跨用途任务。** 先观察两类独立真实修订，一类从画面预测中分开同读异答，另一类从计算缓存中分开同键但后续撤证不同的使用。只有两者都存在真实修订和独立复验时才归纳。抽取“按后继结果检验可合并性，失败时回推区分读数”的参数程序。第三类改为角色迁移后保护条件失效。只提供第三类的可读证据与实际约束，隐藏专用题名、原修补方法和标准答案。若新程序只会在前两类复现，不能报跨用途成功。

```text
改进产生程序的方法(独立修订, 未见失败, 当前父本)
    冻结学习来源、父本和原验收条件
    对齐实际改动的端口、共享、顺序与作用范围
    为每项变动生成参数，追查其在修订开始前的真实来源
    无法绑定时，生成所欠读数的问题，保留原方法的有效范围
    逐例恢复旧修订，核语义和副作用，保留可独立执行的生成规则
    对未见失败生成新程序，封存，交给后来的独立调用
    若失去保护或既有证书，撤销受影响范围，保留完整反例
    若只减少代价，登记为等价专算，若新增可交付结果，登记新用途
    对本次发明活动本身记录失败与修订，满足新证据条件才重新启动
```

**终止和晋升规则。** 在有限域上按语义结果和适用域去重，直到闭包不变。同一问题、同一证据、同一版本和同一待解条件不重复创建。开放语法必须给出结构递减、有限前沿、可恢复的未决计算或其他可检查的终止理由。禁止方法以自己的输出作唯一验收。对同义优化须计入构造、原生通信、重绑、维护、撤证及重算的总成本。对跨任务效果报告每款改善和退化、无机会及去掉主要贡献游戏后的结果。没有证据证明净收益时保留为候选。

**第四项退出试验。** 交出方法如何从两份修订中生成、怎样处理第三类未见失败、其子程序如何在后来实际使用、一次反例如何改变方法本身、祖先撤回后何处失效及如何再次生成。去掉新规则并禁止命中现成同义宏后，原功能应有可证实的缺口或成本差。有限完整闭包才能作相对不可表达判断。未找到解不能登记为“已证明旧语言不可能”。

## 六、把四项交付接回原有测试与发布

### 先补失败测试，再改原入口

| 交付点 | 应扩展的现有测试 | 重点验收 |
|---|---|---|
| 第一次纯程序发布 | [typed_construction.jl 2129–2166](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/typed_construction.jl#L2129-L2166)、[v22_scoped_programs.jl 3–45](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v22_scoped_programs.jl#L3-L45)、[test_v22_scoped_programs.py](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/python/test_v22_scoped_programs.py)、[v21_dependency_reproof.jl 51–77](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v21_dependency_reproof.jl#L51-L77) | 去名、重绑、另一消费者、来源可撤、多证明、未使用不得记功，跨语言恢复集合相等 |
| 新问题与新表示 | [v22_unclaimed.jl 5–26](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v22_unclaimed.jl#L5-L26)、[v21_process_conditions.jl 38–79](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v21_process_conditions.jl#L38-L79)、[v22_role_pushout.jl 202–236](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v22_role_pushout.jl#L202-L236)、[test_v22_constructions.py 10–30](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/python/test_v22_constructions.py#L10-L30) | 隐藏问题名与答案列，给出原件反例、联合限制、部分域、保持方向和多重边，无法区分时留下请求 |
| 真实决策参与 | [v21_information_routes.jl 65–110](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v21_information_routes.jl#L65-L110)、[test_v22_feedback_effects.py 159–201](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/python/test_v22_feedback_effects.py#L159-L201)、[test_v21_control_preimages.py](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/python/test_v21_control_preimages.py)、[v22_forks.py 337–350](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/scripts/v22_forks.py#L337-L350) | 同前缀去除来源重算，先冻结整份分叉安排，拒绝后见改目标，实际使用与未执行命令分开 |
| 方法学习 | [v21_discovery_evidence.jl 3–72](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v21_discovery_evidence.jl#L3-L72)、[v21_read_generation.jl 139–213](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v21_read_generation.jl#L139-L213)、[v21_generator_lineage.jl 3–140](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/tests/julia/v21_generator_lineage.jl#L3-L140)、[generators.g 134–188](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/tst/generators.g#L134-L188) | 旧代、新代、未见族、后续使用相互隔离。无外部证据的循环、等价换名、越权和撤回均有反例 |

### 给接手 Codex 的运行顺序

工程入口沿用 [v22_acceptance.py 322–376](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/scripts/v22_acceptance.py#L322-L376)。按实际实现日期建立独立中文变更记录。生产配置使用 [v22_public25.toml 1–38](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/config/v22_public25.toml#L1-L38)，按 [v22_acceptance.py 71–135](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/scripts/v22_acceptance.py#L71-L135) 的校验使用共享原生解释器、正式数据包、完整求解参数及可核验的干净提交。证据目录由入口在源码树和数据包之外创建。每次运行记录输出目录，后续按同一构建明确绑定，不取其他分支的同名结果。

**版本差异必须处理。** 第 46 篇研究实际使用 CAP 2026.12-27 和 FinSetsForCAP 2026.12-07。当前正式配置固定为 2026.12-24 与 2026.12-05，GAP 都是 4.16.1。先在项目固定组合上重跑同一结构用例和回代，不以新版本研究成绩抵正式结果。若缺运算，先核原生推导及可用版本，再单独评审版本变更。禁止关闭版本校验。

- 若增加原生传输操作，在 [protocol.tsv 1–4](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/protocol.tsv#L1-L4) 维护协议，按 [serve.g 379–394](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/bin/serve.g#L379-L394) 增加输入检查和处理，使用 `python -m scripts.v22_protocol --write` 生成绑定，再执行下列核对。只变更现有组合时不增加具名业务操作。求解器协议、原生传输协议和作用域使用凭据分别校验，不能混用版本号。配置沿用项目文件，不加环境变量。
- 在仓库根目录执行。下面的 `python` 指已经通过项目路径检查的共享原生解释器。带来源的命令中，把引号内的中文说明换成前置步骤实际输出的绝对目录。实现修改后重建相应前置批次。正式运行入口先校验构建，所以应先提交每个可复验的实现节点。

```bash
python -m scripts.v22_protocol --check
python -m scripts.v22_acceptance --stage regression
python -m scripts.v22_acceptance --stage replay
python -m scripts.v22_acceptance --stage readers
python -m scripts.v22_acceptance --stage derived
python -m scripts.v22_acceptance --stage constructions --source "已封存的派生批次目录"
python -m scripts.v22_acceptance --stage refine --source "同一派生批次目录"
python -m scripts.v22_acceptance --stage methods
python -m scripts.v22_acceptance --stage public50
python -m scripts.v22_acceptance --stage intervention --source "本次五十步公开批次目录"
python -m scripts.v22_acceptance --stage public300
python -m scripts.v22_acceptance --stage transfer --source "本次三百步公开批次目录"
```

将第 46 篇的有限任务加入 [v22_regression.py 161–181](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/scripts/v22_regression.py#L161-L181) 现有原生与独立审计回归。第 2 项沿 [v22_fresh_readers.py 127–142](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/scripts/v22_fresh_readers.py#L127-L142) 的时间隔离与 [v22_scope_trials.py 54–62](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/scripts/v22_scope_trials.py#L54-L62) 的来源封存接入。第 3 项用 [v22_forks.py 288–299](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/scripts/v22_forks.py#L288-L299) 校验来自 50 步批次的干预。第 4 项扩展 [v22_method_trials.py 130–142](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/scripts/v22_method_trials.py#L130-L142)，按 [v22_transfer.py 32–50](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/scripts/v22_transfer.py#L32-L50) 绑定同一实现的 300 步批次。上述命令是后续实施的正式验收顺序，已有阶段名称不意味着新检查已经接入。

### 独立的完成判据

- **研究回归。** 先让当前方案重现第 46 篇的 198 种训练三元组、五种相等结构、32 个布尔函数、三项重建和 5,786 笔后续可比动作。第 39、40 篇作为固定程序对照。新算法使用同一机会分母，不以复刻旧成绩为优化目标。
- **在线闭环。** 25 款统一参数，按项目正式配置先 50 步，再 300 步。每款每五步及尾窗交出新问题、输入来源、生成路径、删除影响、实际选令、实收、修订、后继使用和净计算成本。按游戏、动作、上下文分别记录未试、缺答、冲突、不可比及失效，避免只报成功例。
- **因果与控制。** 对每个候选最小作用单元记录命令及坐标、必要上下文、完整目标成员、方向和有序变化、保护域、替代解释与独立对照。逐项去条件或换适用场合检查。若目标各自能达而不能同时达，保留联合冲突。报告重复来源、有效比较次数、跨前缀稳定性、方向颠倒、置信估计及未测范围。样本相关时按游戏与前缀成组报告，缺独立对照不宣称因果。
- **关闭一条任务。** 同一链上有原始失败、独立需求、形成功能、实际绑定、结算、撤回或保留、后续再用才算完整闭环。结构正确、恢复旧功能、发现新功能、节省计算、改善预测、提升控制、改进生成方法分别登记。只有指标未变的重建，可以交工程基础，不能交能力提升。
- **提交。** 每项可验证节点完成后就提交并推送到前述实现分支。持续开发中约二十分钟保存一次阶段结果。说明实际修改位置、测试、未完成项和下一次验证需要的事实。文档分支只放计划与研究记录，不在这里执行生产接管。

**第一次实现就从第 46 篇的两种用途开始。** 同一个生成程序能够主动判断，比较两个预测时哪些额外回执不用读，检查共同错误时哪些绝对不能省。证明它能在生产主路被不同用途调用和撤回，再把给定的教师结果逐步替换成由真实失败产生的约束。这是从内核原型走向自主构建的第一条可执行路径。
