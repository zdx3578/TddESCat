# 给本地 Codex 的两项实施与关系完整性验收

台北时间 2026 年 12 月 28 日，星期一。源码基线 [17a3587f](https://github.com/zdx3578/TddESCat/commit/17a3587fd0130aac4afc945c905117038058eb7c)，接回[第 01 篇](01-五十七项能力清单与本地Codex实施顺序.md)的两个里程碑。先读[断点与当前逻辑](11-从像素构建到机制使用的必要关系溯源.md)，按[必要关系推导算法](12-从遗漏反例到原生CAP证明与验证方法生长.md)实现，使用[公开反例](13-公开轨迹的关系发现反证与后续复算.md)核对。这里给出改动、验收与提交顺序。**本次提交是计划与复算材料，以下改动尚待本地完成。**

**整合更新**　已在 [a281f00b](https://github.com/zdx3578/TddESCat/commit/a281f00b12f1786bd2fded3bb063b4dcebb18a67) 复核[结构发现与整个认知主循环](15-结构发现如何改变多维偏序与整个认知主循环.md)。本篇是[原有两个里程碑](16-从一次结构变化到跨模块重算和独立再用.md)的两条首批贯通路径。按[逐项影响表](17-七十八项能力的上游依赖与下游影响逐项验收.md)补验所有真实消费者，特别是同令未采用者、替代证明、跨域取回、压缩与方法代次。[同一历史的追加与撤回复算](18-偏序合并后保留不同读法的公开回放与反例.md)可用于核对别名拆分。旧读法按同一划分共享计算时也要保留各自程序和证据。

## 里程碑一　从构造时的依据到唯一实发，先堵住共同漏项

先交付两条真实纵向路径。其一从 ACTION6 选择解释到对应机制或候选。其二从同读异答的位置问题到新增读法、再次预测和反驳。若某次证据没有产生控制用途，就停在其实际用途并另找有控制机会的前缀，禁止人为赋权。

### 先把判断依据放回实际运算

1. 在 [OnlineSession.jl 第 602–626 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/OnlineSession.jl#L602-L626) 取得不可变前驱、回执与原始窗口的引用。接 [ReceiptRelations.jl 第 331–354 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/ReceiptRelations.jl#L331-L354) 逐窗核对。把“第几次处理同一原件”和“独立事件”分开。来源层保留原件，不把后继写进动作前读法。
2. 在 [LocalEffects.jl 第 96–134 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/LocalEffects.jl#L96-L134)、[LocalEffects.jl 第 296–329 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/LocalEffects.jl#L296-L329) 的构造点把枚举、过滤、唯一、相等、排除、存在读数登记到既有来源和依赖机制。接 [RelationQueries.jl 第 156–171 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/RelationQueries.jl#L156-L171) 的时点检查，证据使用先后有独立截止点。来源父集会去重，端口有序发生及平行边必须另外保留在明细中。
3. 在 [LocalEffects.jl 第 826–855 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/LocalEffects.jl#L826-L855) 的投影**之前**独立构建应有域。对每个受影响作用，分别核验投影与编译。禁止参考实现调用 `each_effect_interface`、待测选择器、推理后的候选列表或其缓存来构造分母。对原件上不能独立判定的对象语义，保留并列解释。
4. 优先复用现有 `matches`、`incidence`、`projection`、`finite`、`minima`、`joint_search`、`role_pushout` 与 `preimage`。名称依次用于等化匹配、关联细化、投影细分、带缺读的有限作用、极小区别、共同选择、角色粘合及目标原像。若现有传输无法表达出现位置和同一映射，新增一个面向带类型发生项的核对操作，在 [FiniteActions.gi 第 741–784 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/gap/ActionCognition/gap/FiniteActions.gi#L741-L784) 附近实现，交由 [serve.g 第 197–237 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/gap/ActionCognition/bin/serve.g#L197-L237) 的服务分派。修改 `gap/ActionCognition/protocol.tsv` 后用 [v22_protocol.py 第 103–128 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/scripts/v22_protocol.py#L103-L128) 生成并校验三端声明，协议同步升版，更新绑定版本的独立测试。禁止在 Julia 或 Python 增设替代线上裁判。
5. 在 [OpenRelationPrograms.jl 第 286–329 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/OpenRelationPrograms.jl#L286-L329) 使用同一个联合绑定核全部必要谓词。原有项、解释器、图回验继续保留。仅被合法投影掉的条件需提供“当前用途可从投影恢复”的证据。若必要条件仍可由封存原件重新构造，应显式补证后再准入，原先不完整的声明不能记成已交齐。

### 第一条路径怎样独立重建

选择的参考枚举从动作前和回执的公开像素开始，独立重建同色连通成员。查明生产实际使用的背景、仪表和候选过滤范围。将“是否应该排除某一类”单列为可验证前提，不能先照抄筛后列表。按边框距离及内部位置条件枚举所有符合该构造定义的包围候选。若独立枚举与构造器对合法形状定义不同，先输出最小失配图样和两种规则，不把差异当游戏错误。

```text
参考集合 ← 原件中全部适用的外框成员与潜在内部成员
每个相位分别计算符合框带、严格内含的所有有序对
点击候选 ← 动作前含公开点击位置的所有可选成员
若举证“此次选择”
    核对前后均唯一、前后目标不同、点击唯一且命中后目标
    用同一目标成员映射回查信号、受影响像素和曾被排除的平移解释
若断言“以后可以选择”
    只允许从动作前条件产生预测，等待真实回执核对信号及目标
若仅查询末帧某位置
    只核该位置及帧域，不索取选择机制的整套授权
```

选择、计数两条路径分别使用唯一和存在。计数应能说明旧、新组如何对应，消失和出现是否完整，哪一处足迹外邻格未改色且仍可见。删除一处见证但仍有独立见证时可换证。删除最后一处时旧解释失去依据。新竞争成员进入负读范围会推翻唯一性，即使旧命中点不变。

### 第二条路径怎样让缺口重新进入发现

- 先改 [UnclaimedObservations.jl 第 84–106 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/UnclaimedObservations.jl#L84-L106) 与 [Discovery.gi 第 1019–1049 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/gap/ActionCognition/gap/Discovery.gi#L1019-L1049) 之间的交接，保留代表到原始发生项的可恢复逆像。继续复用 [UnclaimedObservations.jl 第 170–196 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/UnclaimedObservations.jl#L170-L196) 的事实登记。对首次变化按原条件开题，后次读取沿用最初定义，不把两个初开且属性不同的问题假装成同一个。
- 将 [UnclaimedObservations.jl 第 199–252 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/UnclaimedObservations.jl#L199-L252) 的空结果拆为明确原因。原色或可见角色已变则等待新适用域。`limited` 表示搜索未完，保存同域游标。`missing_read`、`missing_output` 分别要补输入或等待结果。`inconsistent_row` 表示单行本身无可行值，先审原件。`inseparable` 才以反例扩列。完成搜索但当前组合未见时送至未见域，多个可用读法预言不同则送辨识任务。
- 复用 [Programs.gi 第 434–505 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/gap/ActionCognition/gap/Programs.gi#L434-L505) 的按冲突扩读与别名思路、[RecursiveQuotients.jl 第 302–366 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/RecursiveQuotients.jl#L302-L366) 的分区入口、[JointRefinements.jl 第 159–223 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/JointRefinements.jl#L159-L223) 的原生联合求解。新读数从原问题的首个混淆点生成。先在读者所属的完整问题上回代，随后验证生效的所有原始行。不得只对刚刚冲突的两行拟合。
- 对 [ResponseIncidence.jl 第 217–264 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/ResponseIncidence.jl#L217-L264) 增加用途触发的先细化后压缩。不能只在 `response_diagram` 调用末尾补边。应把所有待区分成员、未改成员、必要外端点及关系带入，再按结果建立子块。外部端点应有独立类型或另建关系域，不可当作已观察的保持格。动态边若依赖某次事件，按事件、相位分别建图或显式类型化，禁止把互斥时刻拼成一图。撤源走 [ResponseIncidence.jl 第 344–409 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/ResponseIncidence.jl#L344-L409) 时同步撤边、撤行和重新查合并。
- 接回 [OnlineDriver.jl 第 1033–1044 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/OnlineDriver.jl#L1033-L1044) 的待办与 [OnlineDriver.jl 第 1740–1752 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/OnlineDriver.jl#L1740-L1752) 的签前冻结。目前同令被动读者用首次匹配。所有实际用来影响判断的读者必须各有冻结记录。需要登记多位读者时复用 [UnclaimedObservations.jl 第 264–302 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/UnclaimedObservations.jl#L264-L302) 的向量结算能力，核对持久化、恢复与所有读取该字段的调用者。未签、未读和同令旁观各自分开。

### 最后接入使用、撤证及再次实发

在 [MechanismPrediction.jl 第 1472–1495 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/MechanismPrediction.jl#L1472-L1495) 之前把独立需求同逐提议预期对齐。目标消费者按 [RoleProposals.jl 第 319–386 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/RoleProposals.jl#L319-L386) 复原每个所有者的目标，再查相位、保护和后继。约束输入必须在计算提议布尔摘要之前闭合。给 [ActionAgenda.jl 第 923–943 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/ActionAgenda.jl#L923-L943) 与 [ControlQualifications.jl 第 838–870 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/ControlQualifications.jl#L838-L870) 传递当前用途的有效证明。所有可能影响仲裁的强用途都须覆盖，包括其他会绕过局部预检的入口。以 [OnlineDriver.jl 第 2167–2180 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/OnlineDriver.jl#L2167-L2180) 和 [ActionAuthority.jl 第 284–315 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/ActionAuthority.jl#L284-L315) 的冻结与最后复核作兜底检查，不新增派发者。

```text
每次使用前
    冻结问题、消费者、提议发生、完整命令、前缀、绑定和必验范围
    应有要求不明 → 暂停该强用途，保留缺读任务
    已证冲突 → 撤相关使用资格，定位最早失配并重开
    仍有必要未知 → 仅保留不依赖这项的弱结论或合法实验
    全部成立 → 另核对象、因果、交接和控制的真实资格
    排序或冻结后若输入、目标或许可变化 → 作废未发票，重新计算
    实发后按原承诺一次结算，先判旧解释，再生成修订版
```

沿 [KnowledgeDependencies.jl 第 151–195 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/KnowledgeDependencies.jl#L151-L195) 登记共同必需根。真正的完整替代证明各自登记，范围监听绑定到对应路径，不能让无关路径共同失效。`:interest` 只唤醒任务，`:range` 用于影响许可的新增、删除和变化。[ControlQualifications.jl 第 10–36 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/ControlQualifications.jl#L10-L36) 对新增结构根核所有者、证明版本、原件、时点及适用范围。[v22_proof_replay.py 第 13–30 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/scripts/v22_proof_replay.py#L13-L30) 从外根独立重算。失效前已发出的动作保留原票和实际后果，禁止事后重写。新解释用新版本，旧证据重放不计新确认。

**提交条件**　选择和位置问题各给一条从原件、构建、缺口、原生核对到真实消费的链。至少一项同时删掉声明和证明仍被拦下。展示一次合法正例、一次同令不同用途分离、一次冻结后撤票、一次修订后独立确认和再一次实际使用。若无真实机会，标明停在哪一步并保留待办。实现提交注明实际分支与原件位置。

## 里程碑二　让反例生成新的验证方法，并在不同用途上重用

**先实现一次可否证的迁移。** 用选择的唯一目标案例产生验证方法。训练时封存角色目的地和计数两族。方法从“在父域选择一项，下一步按唯一身份使用”提取共同需要的证据。迁到角色目的地时必须自己提出未选候选和外部匹配域，抓到新增竞争目标。迁到计数存在性时不得强求唯一。若方法需要手写目的地特例，标为人工新增检查，不能列作自主发现。

- 在 [TypedRelationConstruction.jl 第 55–149 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/TypedRelationConstruction.jl#L55-L149) 扩展带类型的验证项，沿 [TypedRelationConstruction.jl 第 358–390 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/TypedRelationConstruction.jl#L358-L390) 保存展开前生成路径并绑定原始输入。核验器必须同时输出判定、失败原行、适用范围和失效读取。新方法产生的候选仍通过原生构造、独立参考与既有裁决。方法无权自行缩小分母。
- 在 [ReadGenerationLearning.jl 第 144–226 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/ReadGenerationLearning.jl#L144-L226) 划分合成、留出复核和后续使用。按原始事件或确认组隔离，同一回执的多个位置、重放、改名和变异不能跨组充作新证。新方法在别的问题生成新检查，先独立确认，再新前缀实际使用，并保存阻止了哪个错误或恢复了哪项合法用途。
- 逐个比较从旧验证器到修订版的漏检、误拒、未知、实际影响和新增工作。相同输入与相同结论下统计新读格数、扩列数、原生构造次数、传输量、重算受影响行数、墙钟时间及峰值内存。将重算范围超出首次改动所需的原因回送现有诊断。试验同一范围测量，不能用少验资格或减少机会制造加速。

### 哪些问题会自动唤起二十组检查

按 [v22_workplan.json 第 1–10 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/config/v22_workplan.json#L1-L10) 所在文件原序对应[第 09 篇](09-二十组范畴能力的结构证明与反例验收.md)。触发条件来自消费者和实际运算，表格供逐项验收。它不限制今后产生的新关系，未归类的义务照常核验。有限探针不能给出完整米田刻画，扩张回代也不能代替普遍性质的证明。

| 序号 | 数学能力 | 动态触发 | 独立反查 | 破坏试验 |
|---:|---|---|---|---|
| 1 | Free Category（自由范畴）与 Path Composition（路径复合） | 窗口或程序要跨步复合 | 相邻端口和所有有序发生 | 删中间恢复窗 |
| 2 | Product（积）、Pullback（拉回）与 Equalizer（等化子） | 多个要求约束同一绑定 | 公共键、等式及全部因子 | 各自有解但共同解为空 |
| 3 | Image（像）、Kernel Pair（核对关系）与 Coequalizer（余等化子） | 投影合并了两个原始实例 | 纤维内用途答案和已证实像 | 用同键异后继替换 |
| 4 | Subobject（子对象）与 Characteristic Morphism（特征态射） | 以未出现支持否定 | 域封闭及被排除项 | 从枚举范围中删一项 |
| 5 | Category of Relations（关系范畴）与 Relational Residuation（关系剩余） | 从目标反推许可 | 非空、后继全称与覆盖 | 保留成功路，添加违规路 |
| 6 | Slice Category（切片范畴）与 Base Change（基变换） | 参照、角色或作用域发生重绑 | 局部读取的定义域及前缀 | 同外观改进度或参照 |
| 7 | Presheaf（预层）、Compatible Family（相容族）与 Gluing（拼合） | 多份局部结果拼合 | 共同区域同值及联合覆盖 | 交叠相同但留空洞 |
| 8 | Functor Category（函子范畴）与 Natural Transformation（自然变换） | 多个关系沿同一对应变换 | 每个生成映射与同一成员对应交换 | 分别换用不同成员映射 |
| 9 | Decorated Quiver（带标记有向多重图） | 内部、外部、跨时关系并存 | 标签、方向、重数、参数槽 | 同端点换谓词或删重边 |
| 10 | Yoneda Embedding（米田嵌入）与 Representable Functor（可表函子） | 按可组合行为识别角色 | 已测且可复合的探针范围 | 留出一个能分开的新探针 |
| 11 | Galois Connection（伽罗瓦连接）与 Formal Concept Analysis（形式概念分析） | 属性闭包推出共同概念 | 对象与属性双向推导的已知域 | 把未知属性计为否定 |
| 12 | Thin Category（薄范畴）与 Partial Order（偏序） | 抽象新增父节点或合并 | 细到粗有映射，反向可否恢复 | 同一粗类被映成两个不同粗值 |
| 13 | Groupoid（群胚）、Orbit（轨道）与 Stabilizer（稳定子） | 对称性减少候选 | 允许变换、轨道和保留的外部锚 | 反射时偷偷固定方向 |
| 14 | Span（跨度图）、Cospan（余跨度图）与 Pushout（推出） | 开放接口组合 | 共同端口、注入和两侧回代 | 双方同时漏接一端口 |
| 15 | Symmetric Monoidal Category（对称幺半范畴）与 String Diagram（弦图） | 声称顺序可交换或并行 | 读写冲突、共享资源和守卫 | 加入被忽略的读后写 |
| 16 | Exponential Object（指数对象）与 Currying（柯里化） | 固定参数复用作用程序 | 部分应用后剩余域与原调用同值 | 把外部参数写死为旧值 |
| 17 | Arrow Category（箭头范畴）与 Commutative Square（交换方块） | 迁移一个变化算子 | 先重绑再作用与先作用再重绑同值 | 只改后继相位 |
| 18 | Coalgebra（余代数）与 Bisimulation（互模拟） | 当前同答还要继续控制 | 每个合法命令的后继类与双向覆盖 | 增加两步后才分叉的后继 |
| 19 | Kan Extension（卡恩扩张） | 从局部向新域扩张 | 已知限制回代、选择唯一依据和未定域 | 两种扩张在新域异答 |
| 20 | Derivation Graph（推导图）与 Effectful Recursion Schemes（带效应递归模式） | 生成器、递归方法或检查器改版 | 生成父项、效应顺序及独立使用 | 撤父证据后从缓存重用旧许可 |

### 防止同源漏项的必跑对照

| 试验入口 | 具体破坏与对照 | 必须观察到的结果 |
|---|---|---|
| [local_effects.jl 第 27–46 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/tests/julia/local_effects.jl#L27-L46)、[v22_role_pushout.jl 第 245–270 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/tests/julia/v22_role_pushout.jl#L245-L270) | 用现有公开选择、计数样本，只改派生副本，清空信号或可见邻格，重建接口、映射、图与摘要。另测只删单侧 | 双侧一致仍能识别缺失的语义依据，补回独立证据后可用。单侧改动由现有检查抓住 |
| [v22_role_pushout.jl 第 43–53 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/tests/julia/v22_role_pushout.jl#L43-L53)、[六置换](10-结构验证的源码试验与公开回放复算.md) | 合法无边、三组同形角色、重复同向边、同端点不同谓词、整体合法改名 | 合法空域保留。内部形状六种都可，全局固定方向仅一种。改名通过，删一次平行边被识别 |
| [v22_response_incidence.jl 第 78–93 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/tests/julia/v22_response_incidence.jl#L78-L93)、[v22_response_audit.py 第 18–56 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/tests/bench/v22_response_audit.py#L18-L56) | 同效异邻、全组同值但外端改变、桥接格合并又分裂、六环和双三环、撤源及恢复 | 增量与全量分区相等，给出首次分裂原边。六环案例不允许把邻类稳定提升为同构 |
| [v22_scope_audit.py 第 252–271 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/tests/bench/v22_scope_audit.py#L252-L271)、第 13 篇 | 冻结旧问题后再读，新增列取代双列，变更列序、缺值与零、三个读法先同后异 | 保留同划分别名。不可分交扩列，缺读交补读，未完成交续算。未见联合键拒绝确定预言 |
| [v22_joint_audit.py 第 22–39 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/tests/bench/v22_joint_audit.py#L22-L39)、[JointRefinements.jl 第 140–176 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/julia/TddESCat/src/JointRefinements.jl#L140-L176) | 同时删目标与证明中的禁写列，三行两两可行但全交为空，空后继、可行与违规并存 | 独立目标要求仍在。不给强许可，返回原始联合阻碍及逐项移除后的恢复选择 |
| [v21_dependency_reproof.jl 第 51–120 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/tests/julia/v21_dependency_reproof.jl#L51-L120)、[v22_authority.jl 第 65–106 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/tests/julia/v22_authority.jl#L65-L106) | 增加与唯一性冲突的新行，撤一条替代、撤最后外根、撤源后恢复检查点、冻结到实发之间撤证 | 只撤受影响用途，无根环不复活，独立替代保留。实发前失效的票不得产生任何请求 |
| [v22_public_sources.jl 第 6–47 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/tests/bench/v22_public_sources.jl#L6-L47)、[v22_settled_effects.py 第 30–49 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/scripts/v22_settled_effects.py#L30-L49) | 对同前缀全部合法命令重复计算，包含未选、未签和被拒者。删去一个消费者或替换同令供应者 | 从独立锚发现缺项，逐次核对实际排序、采用、冻结、实发与到期回执，不从最终赢家反推全部义务 |
| [v22_health_catalog.py 第 156–173 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/scripts/v22_health_catalog.py#L156-L173)、[v22_proof_replay.py 第 13–30 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/scripts/v22_proof_replay.py#L13-L30) | 计划不变，依次输入成功、共同删项、撤源、修订、独立再用，另关掉诊断跟踪 | 固定分类保持稳定，运行结果随输入变化。关跟踪不能增加任何授权，原生构造和消费次数可不同 |

每项同时保留正确原版、改变无关项的正例、确定破坏、未读四种输入。独立检查不调用被测枚举器。先冻结无损原件和用途，然后改派生副本。对合法关系的数学变异只测试验证程序，不充当新增游戏样本。

### 逐步指标与退出判据

1. **应验分母**取独立锚点产生的问题，按尝试、前驱、消费者、发生、用途、版本、关系和量词去重。锚点包括原件处理、构造运算、目标使用、排序与签发。这些锚点与实际执行记录做全外连接。若连构造或消费记录都缺，标明责任断点。多组共享同一事实时上层按原问题去重。
2. **状态互斥**分为已证、冲突、必要输入未知、计算未完成、应验未执行。证据不足与确定冲突并存时主状态取冲突，缺口明细仍保存。只有独立推导不适用才排出分母。零机会列为无机会，禁止记满分。报告“得到确定判定的义务数除以应验数”和“强许可中所有必要证明都有效的次数除以强许可次数”。
3. **完整性验收**对声明有限域内的正反例、逐发生回代及可判变异要求完全一致。确定冲突放行、未知取得强许可、被撤证明继续使用、同令借证、未来读数泄漏、重复发令均为零。报告可判正例接受数、应接受却被拒数、仍未知数量和最长等待。全拒或全未知不能通过。
4. **自主扩展验收**分别计出现新反例、成功定位、产生新读法、产生新验证程序、保留样本通过、另一构造路径采纳、独立确认、下一次真实再用和到期兑现。仅在旧程序漏过、独立参考确认、修订版正确识别且正例不退化时计新增检出。由手写规则、同程序换名或只多写日志导致的变化另列。
5. **实际交互验收**按 [v22_public25.toml 第 13–38 行](https://github.com/zdx3578/TddESCat/blob/17a3587fd0130aac4afc945c905117038058eb7c/config/v22_public25.toml#L13-L38) 与原批次规则执行 25 款同参 50 步复核，再推进 25 款每款 300 步。逐步记过程，每 5 步与尾窗汇总。ACTION1 至 ACTION7 分别报合法机会、提议、拒绝、实际使用、可比回执与独立再用。ACTION6 逐点核 `grid_to_screen` 和命令回显，ACTION7 隔离。对象、因果、交接、控制、公开进度各自核对。可比干预不足就保留未定。不得以总分或位置对数替代独立事件。
6. **交付**两个里程碑各自提交和推送到本地实际实现分支，记录构建、配置、原生版本、原件定位、正反例、首次失效与恢复使用的完整路径。保留实际没跑、无机会和未通过的条目。无权修改正在使用的验收数据以消除失败。
