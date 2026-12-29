# 以原生范畴运算接入现有认知控制系统

台北时间 2026 年 12 月 29 日，星期二。源码核对以 [impl/2026-12-26-v22-cap-gap-cognition 的 50cef03e](https://github.com/zdx3578/TddESCat/tree/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415) 为准。本文提供实施计划、代码定位、原生检查程序和验收条件。本轮未改动程序、配置、实验数据及既有文档。本次定点核验了决定统一骨架能否执行的关键路径，没有重新逐项跑完 78 项生产验收。

## 一、接入原则与必须保留的职责边界

Groups, Algorithms, Programming（群、算法与编程系统，GAP）承载有限构造及程序推导。Categories, Algorithms, Programming（范畴、算法与编程，CAP）给出具体范畴、带类型的对象和态射、可计算的泛构造以及推导机制。Julia 接续当前公开运行、版本管理、批量执行和实际消费者。专算可以加速图像、关系匹配和约束求解，但输出必须回到相同的构造和独立读者中核验。生成一条候选数学箭头不赋予它真实派发权。

[v22_workplan.json 6–19](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/config/v22_workplan.json#L6-L19) 的两项里程碑分别有 44 与 34 项任务。按配置中每项的计算承担者统计，CAP 构造 11、GAP 程序 49、专算 11、独立边界 7。它们回答谁承担具体计算。[六类职责](https://github.com/zdx3578/TddESCat/blob/0a88e170b1227c179e01bdcfc816cc6ea1f76bed/docs/changelog/2026-12-27-V22统一认知架构/六类职责与统一递归发现的运行时闭环/00-六类职责如何形成连续运行的认知闭环.md)回答谁拥有结论，[逐项上下游验收](https://github.com/zdx3578/TddESCat/blob/0a88e170b1227c179e01bdcfc816cc6ea1f76bed/docs/changelog/2026-12-28-V22逐步监控与实现主线整合/17-七十八项能力的上游依赖与下游影响逐项验收.md)回答谁真正使用过。不能用任何一组数量推断部署率。

## 二、从具体实现定位下一次改动

### 从公开回执到表示与知识

| 具体问题 | 源码位置 | 当前逻辑 | 对统一系统的后果 | 接入与反例 |
|---|---|---|---|---|
| 相同画面是否可以接续成一条真实路径 | [ActionCategory.jl 5–31](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ActionCategory.jl#L5-L31)、[ActionCategory.jl 82–95](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ActionCategory.jl#L82-L95) | 以确认位置为对象，按前后身份复合，对重复回执和隔离动作另处置 | 已有真实路径底座，抽象路径不能直接充当实际路径 | 对预测路径保留指回原事件的部分映射。交换相同画面的两份身份或跨隔离边界时必须拒绝 |
| 端点与完整过程需要不同读者 | [ActionFrameDiff.jl 8–73](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ActionFrameDiff.jl#L8-L73)、[OperatorMonitor.jl 26–63](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OperatorMonitor.jl#L26-L63) | 保存原画面、窗口与端点。此监控路径的损失主要比较有无变化，另记编辑及静止判断 | 过程有无共同再现和准确位置不能由这一项损失替代 | 将端点、相位、格对、整图和决策逐项冻结。相同端点但先变后恢复必须在过程层分开 |
| 相同输入有多个输出时能否找全见证 | [EffectConstruction.jl 219–265](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/EffectConstruction.jl#L219-L265) | 相同列合并，保留首个位置，各结果按来源行编号集合登记 | 只读这一摘要无法找回同一来源行内全部同值位置，尤其无法证明同一成员对应 | 保留到原件的索引或可按原顺序重算全部位置的程序。测试同一行两个同色成员仅一个发生变化 |
| 对象解释被撤回后哪个用途失效 | [ActionObjectEvidence.jl 166–236](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ActionObjectEvidence.jl#L166-L236)、[ActionObjectEvidence.jl 406–483](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ActionObjectEvidence.jl#L406-L483) | 保留不可变原件，按设置支持相位及角色的分域修订、失效和使用稳定性统计 | 这是新构造应该复用的版本入口。一个解释失效不必否认原始差分 | 给新维度、机制、验证器和计划登记同样的版本依赖。撤掉角色时保留可独立恢复的相位判断 |
| 概念闭包是否等于任务充分 | [ConceptAlgebra.jl 5–41](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ConceptAlgebra.jl#L5-L41)、[ConceptAlgebra.jl 58–88](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ConceptAlgebra.jl#L58-L88) | 原生分支读取确定与可能外延，概念单列。只在矩形展开数大于两边之和时纳入压缩因子，其余有残项 | 压缩无收益的小概念仍可能决定动作 | 对概念和残项都允许反向用途查询。构造罕见而决定一条保护条件的单一发生，检查不会因未压缩而消失 |
| 投影能否支持下一次更新 | [OrderDomains.jl 113–183](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OrderDomains.jl#L113-L183) | 可联立定义域并读上下界。`projection_proof` 在给定读者上检查纤维和开放范围 | 当前读者列表若不含未来更新，不能推出后继充分 | 为声明的生成操作求诱导更新。前置、撤回、换基失败都交回具体原件和读者，按第 04 篇复算 |

### 从自动发现到选择、执行与方法修订

| 具体问题 | 源码位置 | 当前逻辑 | 对统一系统的后果 | 接入与反例 |
|---|---|---|---|---|
| 新的认知端口从哪里来 | [HandlerSynthesis.jl 64–108](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/HandlerSynthesis.jl#L64-L108)、[RecursiveDiscovery.jl 151–216](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/RecursiveDiscovery.jl#L151-L216) | 在 `HANDLER_FIELDS` 范围内选可变操作数，联合求解区分缺读、固定冲突和搜索未结束 | 已能从现有字段发现最小读法。这条路径独自无法提出词表外的端口 | 用冲突组回查原件，沿现有投影与关系生成新读者，证明时点与来源，再产生新签名。搜索中止保持未决 |
| 能否在扩张输出后仍保持动作前合法性 | [TypedRelationConstruction.jl 55–88](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/TypedRelationConstruction.jl#L55-L88) | 观测侧只允许事前与无时态列，原子还须通过允许集。预测结果另外处理 | 预测可以生成新图，但不能重新注入本轮事实 | 新运输和拼合输出进入预测域。故意把本轮回执接到候选输入，类型或时间检查必须拒绝 |
| 纯程序如何接管而不产生重复控制链 | [ComputeCapabilities.jl 143–190](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ComputeCapabilities.jl#L143-L190)、[Transactions.gi 820–859](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Transactions.gi#L820-L859) | 从目标反查相关生产者，过滤已撤回和非纯节点，按执行授权选择原生或离线求解。候选替代需重查整体可生成 | 可直接承载类型化子问题。不能把局部可达当成整条程序有据 | 将构造、回代和独立检查作为有输入来源的生产者。切断外部根，循环依赖不得继续交付 |
| 目标是否真的受新特征影响 | [GoalLearning.jl 28–58](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/GoalLearning.jl#L28-L58)、[OnlineDriver.jl 626–701](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L626-L701) | 已从进入样本拟合推进关系，汇合多类目标与作用提案 | 仅有拟合或提案不能证明影响最后行动 | 加入共同命令与辨别问题。冻结有无新读者时同前缀的合法集合、排序、保护及最终提案 |
| 何时才能说影响选择 | [OnlineDriver.jl 1099–1189](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L1099-L1189)、[OnlineDriver.jl 1737–1747](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L1737-L1747)、[OnlineDriver.jl 2224–2255](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/OnlineDriver.jl#L2224-L2255) | 先形成提案并仲裁，再冻结问题、记录效果任务和派发依据 | `record_effect_task!` 本身发生在选择之后，单独计数会误认影响方向 | 能改变选择的构造必须在 `choose_round` 前交付。记录有条件复核及重新选择，唯一实发，结算后再次调用 |
| 撤回是否连带到已保存的否定和替代证明 | [KnowledgeDependencies.jl 12–40](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/KnowledgeDependencies.jl#L12-L40)、[KnowledgeDependencies.jl 78–110](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/KnowledgeDependencies.jl#L78-L110)、[KnowledgeDependencies.jl 157–203](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/KnowledgeDependencies.jl#L157-L203) | 已存在读者登记、受影响范围、外部支持与失效重查 | 未登记的生成器或缓存无法仅靠该图收回 | 新读者登记完整正反读取范围。删除一个根与删除最后一个根分别测，改一个未命中的行也须触发相关否定的复核 |
| 新方法能否跨用途复用 | [KnowledgeAdmission.jl 37–81](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/KnowledgeAdmission.jl#L37-L81)、[KnowledgeAdmission.jl 84–116](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/KnowledgeAdmission.jl#L84-L116)、[GeneratorPublication.jl 134–201](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/GeneratorPublication.jl#L134-L201) | 检查来源、版本、截止时间、重合确认组及发布修订 | 搬运方法时旧的行动资格不能继承 | 冻结来源语法和原证明，从新任务单独实例化绑定。旧目标成绩、旧点击和当前任务答案不得作为新输入 |
| 方法本身也遇到不可分反例时怎么办 | [GeneratorEdits.jl 436–470](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/GeneratorEdits.jl#L436-L470)、[GeneratorEdits.jl 525–555](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/GeneratorEdits.jl#L525-L555) | 这条修订收集路径只取已解轨迹，同特征异答会触发错误。后续可从反例提条件并检查删项见证 | 已具备部分自改进能力。未解轨迹或词表不足未在这一步变成新的认知问题 | 在聚合前保存双边轨迹。确认为表示不足时生成新读数任务，仍禁止发布不一致规则。来源损坏、证明错误继续硬拒绝，不能吞异常 |

以上局限限定于列出的函数和证据范围。其他调用者可能已有补充。实际修改时先以原消费者的具体反例复现缺口，有等价路径则复用并接上缺失的映射，避免增加重复实现。

## 三、优先让 CAP 交付实物

[v22_public25.toml 13–17](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/config/v22_public25.toml#L13-L17) 指向 GAP 4.16.1、CAP 2026.12-24、FinSetsForCAP 2026.12-05。[v22_cap_extensions.json 1–61](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/config/v22_cap_extensions.json#L1-L61) 含 CompilerForCAP、LazyCategories 和 ToolsForCategoricalTowers 等。清单本身不能证明完整的 FunctorCategories 或 SliceCategories 已装入当前生产进程。核对时分别登记可加载包、当前范畴实际有的操作、可推导操作及确实被调用的构造。

| 所要构造的能力 | 已核对的原生实现 | 本次应怎样使用 |
|---|---|---|
| 缺行、冲突、稳定局部作用 | [FiniteActions.gi 395–478](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/FiniteActions.gi#L395-L478) | `ACFiniteAction` 先分已知和缺行，找到冲突见证。在稳定部分用 `CoastrictionToImage` 取到像的满射，`IsColiftable` 判断能否下降，`Colift` 取诱导箭头，`PreCompose` 回代。`ACFactor` 把后继置常量，只适合静态答案 |
| 按结果产生与共享读者 | [Programs.gi 152–181](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Programs.gi#L152-L181) | `ACGrowReaders` 按允许的操作生成读数，以划分共享静态检验，仍保留不同程序根。需继续组合时把更新义务也纳入等价检查 |
| 观察等价与可更新等价 | [MethodGeneration.gi 870–938](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/MethodGeneration.gi#L870-L938) | `ACGenerateFold` 在给定有限总转移上逐轮细化，返回分裂与投影并用有限集合态射检查。`ACGenerateSetFold` 只提供可重复增加元素的转移，指名撤回要改用前者并供给删除转移 |
| 发布与复用界限 | [MethodGeneration.gi 940–984](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/MethodGeneration.gi#L940-L984)、[MethodGeneration.gi 986–1024](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/MethodGeneration.gi#L986-L1024) | 当前目标折叠发布重建指定三项观察，有限截面分类保留发生。复用一般构造算法，避免把特定目标实例当作所有认知类型的发布器 |
| 推导现有方法 | [Derivations.gi 251–299](https://github.com/homalg-project/CAP_project/blob/aacacb903e1cf3ac56b36027dfcf90d50a9db945/CAP/gap/Derivations.gi#L251-L299)、[Derivations.gi 384–427](https://github.com/homalg-project/CAP_project/blob/aacacb903e1cf3ac56b36027dfcf90d50a9db945/CAP/gap/Derivations.gi#L384-L427)、[Derivations.gi 506–519](https://github.com/homalg-project/CAP_project/blob/aacacb903e1cf3ac56b36027dfcf90d50a9db945/CAP/gap/Derivations.gi#L506-L519)、[Derivations.gi 782–808](https://github.com/homalg-project/CAP_project/blob/aacacb903e1cf3ac56b36027dfcf90d50a9db945/CAP/gap/Derivations.gi#L782-L808) | `AddDerivation` 登记带前提的方法，依赖权重含重数。`Saturate` 可迭代重估权重，`InstallDerivations` 负责范畴上的安装。推导权重只反映运算选择，不能解释为信息量、置信度或已节省的执行时间 |
| 更高层对象 | [PreSheaves.gi 2775–2852](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FunctorCategories/gap/PreSheaves.gi#L2775-L2852)、[PreSheaves.gi 2862–2936](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FunctorCategories/gap/PreSheaves.gi#L2862-L2936) | 上游内部范畴成员检查涉及可合成对与拉回的同构、三重复合的一致性。米田嵌入有底层同态结构等要求。检查前提和单位后再使用，不能把有限抽样读者当作完整可表对象 |

进一步查看[CAP 的派生方法管理](https://homalg-project.github.io/CAP_project/CAP/doc/chap8_mj.html)、[FunctorCategories 的预层操作](https://homalg-project.github.io/CategoricalTowers/FunctorCategories/doc/chap2_mj.html)及[原生范畴塔、编译与惰性求值的项目核对](https://github.com/zdx3578/TddESCat/blob/0a88e170b1227c179e01bdcfc816cc6ea1f76bed/docs/changelog/2026-12-28-V22逐步监控与实现主线整合/24-从原生CAP范畴塔和推导图构建认知程序.md)。上游两份源码按链接内的提交定位，和项目配置的具体运行版本分列。对同一个求解目标，在一次实例内优先使用已经有的原生泛构造，构造成功交付箭头及回代，失败返回可读原因。缺少范畴结构时应记录需要的公理和操作。不能重复计算一遍同义手写答案来遮盖失败。

## 四、原生检查程序

下面是交给实现分支的最小原生验证程序，放在文档内供独立验收。当前执行机未检出 GAP 和 Julia，本轮**没有运行这段 GAP 程序**。第 04 篇用独立实现跑过公开原件和任意二值词的有限核验。本轮另用独立的有限转移穷举复核本节的输入域大小为 10，四项预期依次为 4、7、4、8。前两项是顺序与双向接入，后两项是只添加与可撤回。不能据此填写原生通过。

使用已经正确安装该项目包及其依赖的原生 GAP 进程。[read.g 1–5](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/read.g#L1-L5) 加载程序定义，[Programs.gi 586–588](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Programs.gi#L586-L588) 引入方法生成。`shape` 的三个分量是首符号、末符号、截到二的连续正区段数。空串的首末符号为 0，负与正的符号分别编码为 1 和 2。`extend` 描述一端接入的独立数学定义。`carriers` 保存可达的具体签名，四态和七态均未输入。`answer` 是原始真假读者。`post` 与 `pre` 各含两种符号的接入表。`support` 是三份具名来源的一个子集，第一份答否，另外两份答是。最后的数字只用于验收。

```gap
if LoadPackage("ActionCognition") <> true then
    Error("ActionCognition package unavailable");
fi;

CheckCognitiveConstructions := function()
    local extend, carriers, cursor, bit, candidate, answer, post, pre,
          forward, fragment, projection, nextmap, desired, induced,
          sources, observations, addmaps, removemaps, growing, revocable,
          result, carrier;
    extend := function(shape, symbol, atfront)
        local boundary, runs;
        if shape[1] = 0 then
            return [symbol, symbol, symbol-1];
        fi;
        if atfront then boundary := shape[1]; else boundary := shape[2]; fi;
        runs := shape[3];
        if boundary = 1 and symbol = 2 then runs := Minimum(2,runs+1); fi;
        if atfront then return [symbol,shape[2],runs]; fi;
        return [shape[1],symbol,runs];
    end;
    carriers := [[0,0,0]];
    cursor := 1;
    while cursor <= Length(carriers) do
        for bit in [1,2] do
            candidate := extend(carriers[cursor],bit,false);
            if not candidate in carriers then Add(carriers,candidate); fi;
        od;
        cursor := cursor+1;
    od;
    answer := List(carriers,shape -> Position([false,true],shape[3]=2));
    post := List([1,2],symbol -> List(carriers,shape ->
        Position(carriers,extend(shape,symbol,false))));
    pre := List([1,2],symbol -> List(carriers,shape ->
        Position(carriers,extend(shape,symbol,true))));
    forward := ACGenerateFold(answer,post,1);
    fragment := ACGenerateFold(answer,Concatenation(post,pre),1);
    carrier := FinSet1(Length(carriers));
    projection := MapOfFinSets(carrier,forward.projection,
                              FinSet1(Length(forward.program.read)));
    for nextmap in post do
        desired := PreCompose(MapOfFinSets(carrier,nextmap,carrier),projection);
        if not IsColiftable(projection,desired) then Error("post failed"); fi;
        induced := Colift(projection,desired);
        if PreCompose(projection,induced) <> desired then Error("square failed"); fi;
    od;
    desired := PreCompose(MapOfFinSets(carrier,pre[2],carrier),projection);
    if IsColiftable(projection,desired) then Error("invalid prefix descent"); fi;

    sources := Set(Combinations([1..3]));
    observations := List(sources,support ->
        Position([[false,false],[true,false],[false,true],[true,true]],
                 [1 in support,2 in support or 3 in support]));
    addmaps := List([1..3],root -> List(sources,support ->
        PositionSorted(sources,Union(support,[root]))));
    removemaps := List([1..3],root -> List(sources,support ->
        PositionSorted(sources,Difference(support,[root]))));
    growing := ACGenerateFold(observations,addmaps,PositionSorted(sources,[]));
    revocable := ACGenerateFold(observations,Concatenation(addmaps,removemaps),
                                PositionSorted(sources,[]));
    result := List([forward,fragment,growing,revocable],
                   report -> Length(report.program.read));
    if Length(carriers) <> 10 or result <> [4,7,4,8] then
        Error("unexpected quotient");
    fi;
    return result;
end;
CheckCognitiveConstructions();
```

负例的关键是先前置一个正符号。空串与单个负符号在四态中同类，前置后分别成为正符号和正负串，随后再接正符号就能区分。故 `IsColiftable` 必须失败。若用左侧入口有别的片段状态，不能硬套顺序读者。

生产端要返回真实投影与分裂见证，根据原始代表回读每条等式。此程序只验两个封闭的纯数学实例。缺行、相位残缺、接口不一致、未结算、概率后继和真实控制另设测试。最大证据组有 43 份来源，不能枚举所有子集，生产使用具名活跃集、结果计数和失效索引，对照原件重建。

## 五、如何把 12 种构造和六类职责接到同一个求解过程

沿用[前六种](https://github.com/zdx3578/TddESCat/blob/0a88e170b1227c179e01bdcfc816cc6ea1f76bed/docs/changelog/2026-12-29-认知障碍与十二种范畴构造的递归发现/02-从遗忘到可表预层的六种构造.md)与[后六种](https://github.com/zdx3578/TddESCat/blob/0a88e170b1227c179e01bdcfc816cc6ea1f76bed/docs/changelog/2026-12-29-认知障碍与十二种范畴构造的递归发现/03-从接口拼合到内部函子的六种构造.md)的详细定义，下表按一个实际用户请求的先后列出。调用条件来自类型、方程和验收义务。同一次求解允许分支与回退到反例。

| 求解节点 | 需要哪些构造 | 交付的可执行内容 | 缺少什么就不能接续 |
|---|---|---|---|
| 限制到本次入口 | Slice Category（切片范畴）、Base Change（换基） | 带共同参照的实例和重绑程序 | 缺少比较基底、旧身份无法追溯 |
| 找到实例并展开关系 | Representable Presheaf（可表预层）、Category of Elements（元素范畴） | 可沿端口复合的查询、具体发生及其投影 | 签名方向错误、遗漏具体发生、把样本相似当完全可表 |
| 先产生合法表达式 | Free Construction（自由构造）、Forgetful Functor（遗忘函子） | 路径、表达式、底层发生和被遗忘的结构清单 | 无合法接线或没有说明遗忘后能否恢复原用途 |
| 合并可复用部分 | Quotient Construction（商构造）、Coproduct and Pushout（余积与推出） | 代表、到类的投影和沿共同接口合成的候选 | 合并不尊重复合或两侧接口不相容 |
| 推演与编辑 | Category of Relations（关系范畴）、Double Pushout Rewriting（双推出重写） | 多后继、目标前像、保留边界和合法删除重建 | 未知当否定、全称保证只算存在、删除造成悬空关系 |
| 比较方法和机制 | Natural Transformation（自然变换）、Internal Functor（内部函子） | 固定签名上逐生成元比较，或内部对象与箭头结构的保单位保复合翻译 | 入口出口不同步、内部复合缺失或单位不能保持 |

实现上复用原有证据边界、知识凭据和仲裁器。把来自一个消费者的用途转为问题图式，产出构造定义、实例映射和验证器，再交回原消费者。以下名称表示算法中的工作，非新增目录名。

```text
接入一次用途(公开前缀, 原消费者, 问题):
    冻结原件版本和允许时点，列出期望答案与允许的后续操作
    解析每个义务需要的对象、箭头、方程、量词和真实证据
    用现有能力反查从目标到已知原件的生产路径，消去无根循环
    若发现缺失端口，先沿来源构造候选读者并重验旧用途
    在实际像上交给原生范畴程序求解，独立回放原件
    记录输入不足、输出闭包外、候选歧义或执行失败的具体见证
    将有效结果放入本轮原消费者的提案及保护计算
    在冻结的同一前缀上移除新结果复算，记录选择前的差异
    仅真实仲裁路径可以签发命令，诊断复算保持纯计算
    收到公开回执后独立结算，修订相应范围并追踪第二次使用
```

### 第一个里程碑　让新构造真正影响下一次决定

1. 先为每个实际用途生成独立基准读者。必须从完整原件核端点、相位、角色和指定成员。拆除一条边、交换同色成员、替换端口、插入一次恢复，验证能够定位最早损失。
2. 在原生有限计算中加入上述允许操作的逐项检验。失败返回实际发生、同类见证、区分操作、丢失的读者和一致域。对部分输入分别交付可用、冲突、未知。全局完备声明单独核验。
3. 用第 05 篇的旧答案并集封闭性作为负例。在构造路径中实际产生一个不在旧并集中的输出。要求能把目标实例重建成旧图和新增图的组合，记录多重解释。禁止把游戏名、位置常量或第几步作为生成前提。
4. 用第 03 篇公共命令条件接入目标前像和实验。对同一前缀比较采用与移除构造的结果。若只有结果数量增加，记生成成功。只有选择前的约束、预测、提案、排序或命令发生可追溯改变，才能登记相应使用程度。
5. 在原公开接口完整覆盖当前合法命令及点击绑定。按每款逐步记录，在第五步及其倍数与最后不足五步的尾段汇总。先在同一批公开历史逐次复算，后续再使用独立的新公开交互验证。第一阶段结束至少应看到一条新义务被提前提出、独立结算、修订并在后续机会中由原消费者再次读取的完整链。无机会时保留未验证。

### 第二个里程碑　让产生新结构的方法也能学习

1. 把反复出现的对齐、拉回、诱导作用和反例求解按纯依赖共享。共享前核读者、有效域、所有合法入口和副作用。来源、绑定、发布及撤权继续独立。用第 04 篇的前置反例阻止四态缓存被误用于任意片段。
2. 从成功与失败的构造记录反统一得到有参数的方法。先保留端口与重复变量的共同绑定，替换不同的常量、读者和作用。把“在允许更新后继续核同答”从片段推广到新知识任务。新任务的撤证输入只提供允许操作，不能硬编码要分成八种状态。
3. 从原先未解的案例提出新的候选操作，例如运输关系或引入一个新发生端口。通过已有组合语言重建，实现可撤销的方法版本。将借用现有原语、自动组合已有原语、扩张签名、发明新生成规则分别记录。
4. 独立任务冻结前不得看到其答案。要求新方法实际提出旧方法遗漏的问题并修复至少一例，同时通过原先所有要求保持的数学回归。统计同机会上的新增正确、退化、误拒、未知、失效响应与实测代价，不能只报告减少了多少候选。
5. 再交给第三个未用于生成与筛选的用途，追踪读者、反证、修订及下一次使用。未能迁移就收窄方法适用域。若错误集中在同一个生成步骤，将该步骤的输入签名、操作和验收义务重新送入相同的构造过程。

## 六、闭环验收按使用结果分别结算

| 声明 | 必须能重建 | 典型不通过 |
|---|---|---|
| 数学结构已构成 | 原对象、箭头、必要域、方程、单位复合及独立原件比较 | 同一个错误投影在两条路径上被重复使用 |
| 认知问题已解决 | 原问题及全部量词，旧结构失败证据，新结构唯一或充分的答案 | 用有无代替位置，用可达代替保证 |
| 算子已被使用 | 动作前输入、被选择的版本、真实消费者和无该算子的对照 | 选完后补写登记 |
| 控制有改进 | 可比机会、真实绑定与回执、进展、保护、失败、未知和确认组 | 仅预测集合扩大、同轨多次读数冒充独立干预 |
| 压缩与计算有改进 | 同输入逐项等价、更新及撤证、恢复、实际求值次数、耗时和峰值占用 | 只计算缓存命中，忽略失效维护和额外调用 |
| 方法有改进 | 父本、失败点、抽象编辑、生成时未见任务、自动调用、独立反证和再使用 | 研究者已给出专用解，运行时只重放步骤 |

每个窗口从原始可比机会开始，分别列出已解决、错误、未知、不适用和漏评。再标出新增的可读义务以及旧版本没有的适用域。数学反例应能逐条解释，经验结果要以确认组为单位报告样本和不确定性。继续按[前期两项实施验收](https://github.com/zdx3578/TddESCat/blob/0a88e170b1227c179e01bdcfc816cc6ea1f76bed/docs/changelog/2026-12-28-V22逐步监控与实现主线整合/26-由反例扩展结构与运算的两项实施验收.md)和[认知压力接入位置](https://github.com/zdx3578/TddESCat/blob/0a88e170b1227c179e01bdcfc816cc6ea1f76bed/docs/changelog/2026-12-29-V22认知压力与自主成长控制/02-原生GAP与CAP接入位置和两项闭环验收.md)核对主循环。第 03 至 05 篇提供了可重复的局部基准，生产闭环仍待实施和实跑。
