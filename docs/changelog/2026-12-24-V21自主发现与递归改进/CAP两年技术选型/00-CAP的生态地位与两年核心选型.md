# CAP 在范畴软件中的位置与未来两年的选择

**选型结论** · [Julia 源码](01-Julia注册表与上游源码核验.md) · [通用验收](02-从方法生成到真实控制的对照算法.md) · [原生 GAP 选型](03-原生GAP版CAP的核心选型与源码核验.md) · [结构与动作实验](04-原生GAP的结构验证与动作发现实验.md)

台北时间 2026 年 12 月 24 日，星期四。决策期至 2028 年 12 月 24 日。实现核对点为 [a50a4c24](https://github.com/zdx3578/TddESCat/commit/a50a4c24d91fb6d93398788126792974341c1a30)，分支 `impl/2026-12-18-v21-unified-cognition`。本文补充[四个里程碑](../20-从元能力开始的V21统一实施与算子提升验收计划.md)和[具体模式原则](../22-每次动作差分已经是具体模式与逐维抽象起点.md)，不另设实施主线。

## 扩大比较后的决策入口

本轮对两年技术选型的裁决见[第 13 篇](13-两年选型与同题验证方案.md)。优先验证原生 GAP CAP 能否从已有错误泛化中提取必要区别。整体更换运行语言要另行证明收益。

本次把方法构造、数学计算、实际执行和证据责任分别比较。原生 GAP 上的 CAP 优先用于范畴构造、方法生成与独立核验。V21 在线继续使用 Julia 及已接入的图关系、约束与动作机制。整体迁移须另有同题和真实控制证据。

| 延伸核查 | 主要内容 |
|---|---|
| [05　范畴计算与数学算法编程生态横向比较](05-范畴计算与数学算法编程生态横向比较.md) | GAP、Julia、SageMath 及其他生态到底能提供什么，哪些入口调用同一底层算法 |
| [06　同一数学问题在不同生态中的实现与反例](06-同一数学问题在不同生态中的实现与反例.md) | 读数能否决定答案、所需角色能否覆盖、共享计算和方法生成的具体检验 |
| [07　从公开动作证据到两年选型裁决](07-从公开动作证据到两年选型裁决.md) | 七种动作的覆盖缺口、既有生成器实验的代价与两次复核 |
| [08　SageMath 与原生 CAP 的范畴塔逐层复核](08-SageMath与原生CAP的范畴塔逐层复核.md) | 纠正原横查的证据范围。对照箭图表示的同态计算，逐层核实装饰图分类器，区分范畴构造与对象构造 |
| [09　原生GAP的数学算法与运行机制](09-原生GAP的数学算法与运行机制.md) | 过滤器、属性、方法选择、数学算法包、解释器、底层扩展与 Julia 调用原生 GAP 的边界 |
| [10　CAP推导范畴塔编译拓扑斯与惰性求值](10-CAP推导范畴塔编译拓扑斯与惰性求值.md) | 原生 CAP 五条路径的实际调用链、前置条件、拒绝条件与反例 |
| [11　V21两套四里程碑与生产源码逐项核验](11-V21两套四里程碑与生产源码逐项核验.md) | 把 12 月 23 日与 24 日两套四里程碑对齐，追踪从差分到正式控制、从学习到生成器修订的调用链 |
| [12　世界认知方法与生成器的可计算构造](12-世界认知方法与生成器的可计算构造.md) | 哪些部分能递归构造，哪些等价能判定，何时能使用函子与自然变换 |
| [13　两年选型与同题验证方案](13-两年选型与同题验证方案.md) | 复核已有公开实验，分开测算法、引擎与宿主的净收益，列出改变选型的证据 |

## 决策

**把 Categories, Algorithms, Programming（范畴、算法与编程，CAP）列为方法生成和构造性范畴算法的首选研究系统。优先使用 Groups, Algorithms, Programming（群、算法与编程，GAP）上的原生 CAP，先做独立数学对照与程序生成。暂不迁移 ARC-AGI-3 的世界表示、证据账本、在线学习或动作仲裁。**

未来两年最有价值的变化，是让同一份结构说明既能给出可执行算法，又能说明算法在哪些前提下可以替换、如何用反例否决。建议 V21 掌握这个接口的定义权。CAP 和 AlgebraicJulia 都通过这个接口交付可核对的结果。只有一个生产决策版本，比较用程序不参与发令。

| “以 CAP 为核心”的具体含义 | 决定 | 理由与改变决定的证据 |
|---|---|---|
| 以可构造的范畴、带前提的推导、对偶生成、等价重表示为方法研究主线 | 现在采用 | 已能从一个实现系统地生成另一个实现。先复现其生成和拒绝条件 |
| 选择哪一版 CAP 作为方法生成参照 | 原生 GAP 优先 | 独立 GAP 与 Julia 通过 GAP.jl 调用原生包都能保留这条路线。转译版只在运算适配且有比较价值时参加，无须同时引入两套 CAP |
| 让 CAP 成为可执行方法的主要供应者 | 有条件推进 | 在多个不同任务中持续新增可独立验收的方法，或实质减少手写适配和维护负担。只有权重排序改进时保留较简单的 Julia 实现 |
| 将对象关系、动作、假设及证据都迁成 CAP 原生对象 | 当前不做 | 现有图计算已被真实消费者使用。只有适配层本身成为主要成本，且迁移保留来源与控制，才重开此项 |
| 将逐步发现、撤证、事务与决策整体交给 CAP | 两年计划不以此为目标 | 普通推导的成立依赖已知数学前件。真实动作的可控性依赖未来实收、竞争解释与外部评价 |

优先顺序由当前任务决定。若目标改为开发一套可复用的算法范畴论系统，或大量项目的核心工作是递归构造新范畴，直接以 CAP 为数学底座更有吸引力。ARC-AGI-3 当前的首要问题是从公开交互发现可控变化并把它们组合成关卡进展。两者有重叠，所需的正确性证据不同。

## 在什么标准下可以排第一

以同一条任务判断生态深度。一套软件能否从基础可计算范畴出发，递归构造新范畴，利用已给前件获得缺失运算，再按结构规律批量产生算法并编译消除构造开销。在本次核对的工具中，**CAP 在这个组合问题上是首选，优势集中于整条流程**。若把通用范畴表达、证明、数据迁移、图重写或领域编译单独列为目标，排序会改变。未发现统一、独立且覆盖这些目标的性能榜单。

| 技术问题 | 值得优先研究的生态 | 证据与适用范围 |
|---|---|---|
| 递归构造、通用推导、跨层专门化 | CAP 与 homalg | [构造器目录](https://homalg-project.github.io/docs/CAP_project-based/constructors)、[方法推导](https://homalg-project.github.io/CAP_project/CAP/doc/chap8_mj.html)、[2026 年有限群双集实现](https://arxiv.org/abs/2604.18346) 展示了从通用构造到专用表示的途径。特殊表示仍需研究者发现 |
| 可执行拓扑斯与局部结构逻辑 | CAP Toposes 和 FunctorCategories | [有限箭图的子对象分类器](https://github.com/homalg-project/CategoricalTowers.jl/blob/56b7c1ad1dc416a66c77849660eda354dc5c0485/FunctorCategories/docs/src/FinQuivers.g.autogen.md#L217-L231) 与 [双推出](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/Toposes/src/gap/DPO.gi.autogen.jl#L8-L35) 可作独立参照。五种边归属无法解释证据可靠性 |
| 带属性结构、局部匹配与重写 | AlgebraicJulia | [重叠与最大公共子对象](https://github.com/AlgebraicJulia/Catlab.jl/blob/v0.17.6/src/categorical_algebra/pointwise/homsearch/MCO.jl#L246-L279)、[受限的原地重写编译](https://github.com/AlgebraicJulia/AlgebraicRewriting.jl/blob/23f444de687d3926cbd0c8e7fd2fc574b40af8e6/src/rewrite/Inplace.jl#L213-L300)、[新版增量匹配](https://github.com/AlgebraicJulia/AlgebraicRewriting.jl/blob/f110b52e067ae653ee373056594401f114e4049b/src/incremental/IHSRewrite.jl#L148-L191) 对逐步编辑有直接价值 |
| 已给理论之间的模型迁移、领域程序生成 | Generalized Algebraic Theories（广义代数理论）工具 GATlab 与 Decapodes | [对偶和预序模型](https://github.com/AlgebraicJulia/GATlab.jl/blob/0944af7765b404c97f92b9909a56bb2535146caf/src/stdlib/derivedmodels/DerivedModels.jl#L8-L15)、[GATlab 论文](https://arxiv.org/abs/2404.04837)与[从图式生成方程求解器](https://arxiv.org/abs/2401.17432)。AlgebraicJulia 已具备生成能力，其方法与 CAP 的运算推导可以同题比较 |
| 有限展示、路径等式及跨语言计算 | CatColab | [Rust 中按范畴公理饱和后检查路径等式](https://github.com/ToposInstitute/CatColab/blob/b3c8ebd0ac6654075a69ad29b709588f18407fea/packages/catlog/src/one/fp_category.rs#L291-L309)、[Julia 模式转换](https://github.com/ToposInstitute/CatColab/blob/b3c8ebd0ac6654075a69ad29b709588f18407fea/packages/algjulia-interop/src/CatlabInterop.jl#L11-L42)。适合借鉴分工，不能直接判定两个动作的经验等价 |
| 形式证明、弦图运算、数据库迁移 | 各有专长 | [Lean Mathlib 的相干性证明](https://leanprover-community.github.io/mathlib4_docs/Mathlib/Tactic/CategoryTheory/Coherence.html)、[DisCoPy 的弦图组合与求值](https://docs.discopy.org/en/main/)、[Categorical Query Language（范畴查询语言）](https://categoricaldata.net/CQL/)。另有 [Categorica](https://arxiv.org/abs/2403.16269) 提供 Wolfram Language 中的图式和函子计算 |

### 改变判断的正面证据

昨天的 183 条推导、125 个目标准确描述第一份文件。实际还加载第二份自动生成文件，其中有 99 条登记，两份共 282 条、190 个不同目标。最重要的是生成过程本身。[已知等化子规则](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/CAP/src/gap/DerivedMethods.gi.autogen.jl#L2774-L2782) 可通过[对偶生成器](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CAP/tst/generate_opposite_derivations.tst#L125-L181)得到[余等化子规则](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/CAP/src/gap/DerivedMethods.autogen.gi.autogen.jl#L57-L67)。这说明已给结构规律可以产生可执行的新规则。规则适用前提仍需明确给出，生成器并未从游戏反例中自行发现对偶律。

### 阻止全面迁移的反面证据

1. **同一数学问题有不同的优化层次。** Fiber Product（纤维积，也称拉回）把映到同一值的输入配成组。[CAP 的投影推导](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/CAP/src/gap/DerivedMethods.gi.autogen.jl#L707-L729) 声明依赖和估计倍数。[Catlab 0.17.6 的有限集实现](https://github.com/AlgebraicJulia/Catlab.jl/blob/v0.17.6/src/categorical_algebra/setcats/skelfinsetcat/Limits.jl#L110-L174) 遇到单元素定义域时取原像，一般情况按已有索引与输入规模做哈希连接。前者解释一种方法如何成立，后者优化具体执行。两段源码不足以判断速度胜负。
2. **持续学习会让原有结论失效。** 新证据能够提高某个方法的成本、取消旧支持或使原先未知的问题变得可答。CAP 普通推导重评偏向更低权重，定型后常规安装路径拒绝追加。每帧重新建造整个范畴的成本尚未验证。固定运算内传入新证据，规则集改变时才重建受影响的方法，能把这个问题缩小。
3. **目前 Julia 版和 GAP 版的工程条件不同。** Julia 有独立的运行价值，能加载自动生成规则。普通方法缓存、转译过滤、完整编译器可用性和上游版本协同均需逐项检查。[版本与源码证据](01-Julia注册表与上游源码核验.md)给出代码、统计方法和全部 42 份直接依赖记录。

## 对 ARC-AGI-3 而言，最该优先缩小的差距

### 第三轮更新了结论，局部控制已有实证

在 [第三轮记录](https://github.com/zdx3578/TddESCat/blob/a50a4c24d91fb6d93398788126792974341c1a30/docs/changelog/2026-12-24-V21相邻动作差分与算子验证/03-从相邻变化到实际改令与同前缀因果检验.md) 中，[命令属性抽象](https://github.com/zdx3578/TddESCat/blob/a50a4c24d91fb6d93398788126792974341c1a30/julia/TddESCat/src/AdjacentEffects.jl#L167-L227)已能用两个不同命令上下文的见证放松一个属性，[目标选择](https://github.com/zdx3578/TddESCat/blob/a50a4c24d91fb6d93398788126792974341c1a30/julia/TddESCat/src/AdjacentEffects.jl#L442-L471)开始排除竞争命令也能产生的变化。以下是截至本次核对点判断优先级的主要依据。

| 在同一批证据上改变什么 | 核对结果 | 能支持的判断 |
|---|---|---|
| 保持公开前缀和实发命令，改变是否允许更宽的规则 | [同前缀消融](https://github.com/zdx3578/TddESCat/blob/a50a4c24d91fb6d93398788126792974341c1a30/docs/changelog/2026-12-24-V21相邻动作差分与算子验证/evidence/third-same-prefix.json) 中，5,753 次非空末帧变化的完整命中由 456 变为 576，新增 132 次，破坏 12 次。新增预报 11,134 格，其中正确 4,481 格 | 有用的抽象与过度泛化同时存在。先找出 6,653 个新增未命中的写入以及 12 次整步受损的最小条件 |
| 复现相同公开前缀，最后一次真实发令改回原候选 | [替换实验](https://github.com/zdx3578/TddESCat/blob/a50a4c24d91fb6d93398788126792974341c1a30/docs/changelog/2026-12-24-V21相邻动作差分与算子验证/evidence/interventions/summary.json)中 1,014 次分叉，21 次至少一侧到达边界，993 次两侧均可比。915 次仅改令全部达标，30 次共同达标，2 次仅原令达标，46 次均未全部达标 | 在这些具体前缀和命令对上存在可区分的局部作用。不能推到所有动作、全部对象或总体因果概率 |
| 分开看局部目标、整体变化与公开进度 | [独立复核](https://github.com/zdx3578/TddESCat/blob/a50a4c24d91fb6d93398788126792974341c1a30/docs/changelog/2026-12-24-V21相邻动作差分与算子验证/evidence/intervention-check.json)中两次改选点击均为双方达标。[第三轮汇总](https://github.com/zdx3578/TddESCat/blob/a50a4c24d91fb6d93398788126792974341c1a30/docs/changelog/2026-12-24-V21相邻动作差分与算子验证/evidence/third/summary.json)为 7,500 步，完整非空命中 576 / 5,753，各款最高完成关数合计 1，整款通过 0 | 完整动作效果、点击独立贡献和目标推进仍需验收。没有证据把上述成绩归给 CAP |

已读[同前缀消融程序](https://github.com/zdx3578/TddESCat/blob/a50a4c24d91fb6d93398788126792974341c1a30/tests/bench/v21_adjacent_readout.jl#L10-L45)、[公开前缀回放](https://github.com/zdx3578/TddESCat/blob/a50a4c24d91fb6d93398788126792974341c1a30/scripts/v21_adjacent_interventions.py#L69-L117)、[真实换令](https://github.com/zdx3578/TddESCat/blob/a50a4c24d91fb6d93398788126792974341c1a30/scripts/v21_adjacent_interventions.py#L139-L171)和[独立分类](https://github.com/zdx3578/TddESCat/blob/a50a4c24d91fb6d93398788126792974341c1a30/scripts/v21_adjacent_outcomes.py#L65-L90)。按 25 款汇总重新加总各结果与总表一致。第三轮仅看所选命令有 994 次可结算，946 次达到目标。双侧口径另排除 1 次，达标数为 915 加 30。按归档键去重后仅改令达标为 904 次，时序相关仍在。不得混用第二轮的 27 次近似对照与第三轮的真实替换。

### 第二轮保留为历史对照

[第二轮逐动作汇总](https://github.com/zdx3578/TddESCat/blob/34e475ccd2c5d49d083ecb82332e38eaad58ed8a/docs/changelog/2026-12-24-V21相邻动作差分与算子验证/evidence/second/summary.json)、[独立审计](https://github.com/zdx3578/TddESCat/blob/34e475ccd2c5d49d083ecb82332e38eaad58ed8a/docs/changelog/2026-12-24-V21相邻动作差分与算子验证/evidence/second-audit.json)与[实验说明](https://github.com/zdx3578/TddESCat/blob/34e475ccd2c5d49d083ecb82332e38eaad58ed8a/docs/changelog/2026-12-24-V21相邻动作差分与算子验证/02-公开动作前冻结与采纳核验.md)来自独立运行器。重新按游戏、按动作两种汇总分别相加，实令、可比较步、改令、改令命中、完整命中、预报格和命中格七项均与总计相符。未逐帧重放原件。

| 证据 | 能回答什么 | 不能推出什么 |
|---|---|---|
| 第二轮 25 款各 300 步，7,500 次实令。1,282 次改令，19 次中断，1,263 次可结算，其中 1,194 次达到全部已选局部目标，约 94.54% | 已有预报可影响实际选择，局部目标常兑现 | 改令优于原命令的概率或通关率 |
| 更早历史中，27 次改令能找到进度、画幅、公开画面、动作菜单相同的原命令记录。21 次仅改令命中，4 次两边都命中，2 次仅原命令命中 | 这种可比较记录只覆盖可结算改令约 2.14%，且有共同变化和受损案例 | 同画面依然可能有不同历史。未执行的同一时点反事实仍然未知 |
| 5,752 次末帧确有变化，完整命中 451 次，约 7.84%。2,620 次可比点击中仅 4 次有非空末帧预报 | 应优先检验参数重绑、共同变化、预测范围与遗漏 | 没有证据把瓶颈归因于某个范畴库，不能推断点击机制的总体置信度 |

同屏对照的 21 次由 25 次实令命中减去 4 次双方都命中得到。2 次由 6 次原命令命中减去 4 次得到。原命令只要在合格历史中至少成功一次就算命中，见 [审计筛选](https://github.com/zdx3578/TddESCat/blob/34e475ccd2c5d49d083ecb82332e38eaad58ed8a/scripts/v21_adjacent_audit.py#L361-L395)。这不是随机配对实验。上述第二轮反映早期阶段，后续第三轮已有更强的对照。三批采样均未经过完整生产仲裁。[正式入口](https://github.com/zdx3578/TddESCat/blob/34e475ccd2c5d49d083ecb82332e38eaad58ed8a/julia/TddESCat/src/OnlineDriver.jl#L521-L524)、[最终绑定](https://github.com/zdx3578/TddESCat/blob/34e475ccd2c5d49d083ecb82332e38eaad58ed8a/julia/TddESCat/src/AdjacentIntake.jl#L70-L79)与[后验结算](https://github.com/zdx3578/TddESCat/blob/34e475ccd2c5d49d083ecb82332e38eaad58ed8a/julia/TddESCat/src/OnlineSession.jl#L585-L591)已接线，仍需新的生产实跑验收。

## 两年怎么投入

| 时间 | 做什么 | 到期怎样决定 |
|---|---|---|
| 前三个月 | 保持游戏主线。将一项冻结计数、一项对象关系拼合交给独立对照，连同撤证和失败样本核验 | 若连结果、来源及失效语义都不能一致，只保留数学研究用途 |
| 第四至第十二个月 | 先从一条经验证的结构对应生成新程序。逐项记录哪些代码由规则产生、哪些仍需人工适配、多少在新输入上通过 | 若同一规则在原生 Julia 中同样有效且维护更省，只引入算法。若 CAP 独有构造反复产生新增能力，扩大原生 CAP 离线生成的范围 |
| 第十三至第二十四个月 | 只让已证实有优势的任务竞争生产实现。一次改变一个组件，核算真实运行与两年维护总成本 | 离线产物已能交付全部增益时，保持在线架构。只有逐输入动态调用另有收益且能过生产验收，才考虑局部运行时迁移 |

**什么会推翻当前建议。** 如果未来新增任务普遍可由同一组 CAP 构造自动导出，V21 大量工作转为反复手写相同的构造和翻译，而且移除该翻译层经实测能降低总成本并完整保留控制语义，那么把 CAP 升为主要计算底座有充分理由。即使到那时，真实证据的采集、行动许可和效果归因仍须独立核验。
