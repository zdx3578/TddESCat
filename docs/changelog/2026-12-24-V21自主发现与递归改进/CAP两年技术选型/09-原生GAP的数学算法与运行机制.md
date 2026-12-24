# 原生 GAP 的数学算法与运行机制

台北时间 2026 年 12 月 24 日，星期四　·　[专题总览](00-CAP的生态地位与两年核心选型.md)　·　[CAP 源码](10-CAP推导范畴塔编译拓扑斯与惰性求值.md)　·　[里程碑](11-V21两套四里程碑与生产源码逐项核验.md)　·　[四层构造](12-世界认知方法与生成器的可计算构造.md)　·　[选型裁决](13-两年选型与同题验证方案.md)

Groups, Algorithms, Programming（群、算法与编程，GAP）值得优先试用的两项能力是按数学对象已知性质选择算法，以及对有限作用做精确计算。两项都能用于现有 V21。把整套在线学习搬入 GAP，还要自行实现公开证据、非单调修订、作用验证和生成器治理。

本文区分 GAP 内核与标准库、独立 GAP 扩展包、Categories, Algorithms, Programming（范畴、算法与编程，CAP）三层。下文的直接复用指上游已有相应数学运算，输入要满足约束。未声明 V21 已加载任何新增包。

## 一个请求进入 GAP 之后发生什么

| 机制 | 具体实现与后果 | 在 V21 中如何使用 |
|---|---|---|
| Filter（过滤器）与 Property（性质） | [性质有已知位与真值位](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/src/opers.cc#L3000-L3037)。[只对未知值求值](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/src/opers.cc#L2896-L2934)，只接受布尔结果。[常规启发式过滤器](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/doc/ref/types.xml#L647-L718)的默认假值不等于证明了相反命题 | 在已封存的结构上使用“已验证单射”“已经闭合”等数学性质。未观察、相互冲突、证据不足和真正否证由宿主分开管理 |
| Attribute（属性） | [普通属性自动存储](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/src/opers.cc#L2491-L2505)有开关和对象可变性条件。[普通写入和可变属性写入](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/src/opers.cc#L3477-L3499)对已存在的值处理不同。[已知性质直接反写](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/src/opers.cc#L2823-L2874)可能报错 | 以不可变对象承载一个版本内的数学事实。反例到达时建立受影响部分的新版本，旧结果保留用于复核 |
| Logical Implication（逻辑蕴含） | [多条件蕴含反复推进至稳定](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/src/opers.cc#L993-L1045)。[InstallTrueMethod](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/lib/filter.g#L291-L349)安装后不能直接关闭，旧类型也未必同步获得结论。[ResetFilterObj](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/lib/type1.g#L721-L754)不追溯删除隐含性质 | 只登记长期成立的数学定理。用每局新观察安装全局蕴含，会污染后续不相干输入 |
| Immediate Method（即时方法） | [按新增标志唤起尚未得到答案的廉价计算](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/lib/oper1.g#L61-L119)。[标准库示例](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/lib/oper.g#L484-L519)允许从已有稳定子链取群阶，明确不鼓励立即对群阶做昂贵分解 | 事件到达后只更新廉价索引和受影响引用。候选匹配、全图枚举与昂贵验证等出现消费者时再执行 |
| Method Selection（方法选择） | [编排优先级](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/lib/oper1.g#L159-L199)结合方法基础等级与过滤器等级，通常高者先。[内核检查过滤器和对象族条件](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/src/opers.cc#L1848-L1928)。[普通分派不会为匹配主动计算未知性质](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/doc/ref/methsel.xml#L195-L205)。[显式补算再分派](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/lib/oper1.g#L1141-L1161)另有入口 | 明确区分前提尚未尝试、前提已否证、前件不存在。是否值得补算，由问题用途和真实成本决定 |
| Method Cache（方法缓存） | [安装方法更新分派缓存](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/lib/oper1.g#L273-L286)，[内核按参数类型选择已知路径](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/src/opers.cc#L2019-L2067)。[ApplicableMethod](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/lib/methwhy.g#L49-L117)可用于解释候选，方法内部仍可能转交下一项 | 同时保存候选原因与实际执行轨迹。刷新分派缓存不会撤销对象上已记住的值，更不会撤销依赖这些值的控制承诺 |

### 两条重要的正面证据

**算法根据未知和否证的差别选路。** [Stabilizer Chain（稳定子链）构造](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/lib/stbc.gi#L62-L111)先查是否有可复用的链。在启用相关选项且不指定基等条件下，已知可解的群可尝试多循环生成序列路径。移动点不超过 100 且尚未确认为不可解也能进入该尝试。这个阈值属于该实现，V21 无须照搬。真正值得复用的是让前提的知识状态改变可运行计划。

**数学事实可以跨结构传播。** [子结构关系](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/lib/coll.gd#L497-L531)、[同构关系](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/lib/coll.gd#L778-L809)与[因子结构关系](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/lib/coll.gd#L939-L975)可传递各自允许的性质。[置换群实现](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/lib/grpperm.gi#L36-L54)先处理包含与表示关系。只在已给出共同成员对应、角色和端点完整、可逆且作用交换的范围内传递控制相关知识。同构传递接口信任调用方的见证，不能用外形相似替代这个前提。

### 证据撤销应当怎样处理

设两个独立的公开来源都支持同一结论。一个来源撤销后，不能直接删掉结论。一个依赖环中的两个结论也不能互相提供唯一支持。建议把每份支持写成“一组必须同时成立的前件”，多组支持之间取任选其一，版本和有效时间随每份见证保存。

```text
修订来源（撤销项，当前用途）
    以撤销项为起点，沿反向依赖找出受影响结果及消费者
    暂时取消受影响区域内旧推导的有效资格，保留历史
    用仍有效的外部事实和独立支持作为起点
    反复启用全部前件已有独立依据且适用条件成立的推导
    到没有新增结果为止，无外部支撑的循环保持未定
    旧值仍相同但来源改变时也更新证明版本
    撤销失去支持的未来资格，已经派发的命令只追加修订记录
    对确有消费者的失效结果重新求值，核对恢复与全量重算一致
```

这套重建针对正向支持。依赖“没有其它候选”“全集已经读完”的否定条件还必须携带读域完整性证明，域扩大时重开。不把局部缺失当作全局否证。可参考 [homalg 的待办表](https://github.com/homalg-project/homalg_project/blob/eb4de454468b9ae722261044c586fcd568520ca6/ToolsForHomalg/gap/ToDoLists.gi#L132-L225)处理属性就绪和失败的方式。动态撤销仍需 V21 实现。

## 实际数学算法应选哪一种

先检查动作在当前可观察状态上的数学语义。保留同一时刻、同一对象、同一组成员对应。不知道结果时保留未知，不把漏观测写作恒等变换。

| 可验证条件 | 可直接复用的实现 | 需要 V21 提供的计算 |
|---|---|---|
| 对一个封闭有限集合的可逆双射 | [Orbit（轨道）](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/lib/oprt.gi#L1019-L1085)、[RepresentativeAction（迁移见证）](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/lib/oprtperm.gi#L1305-L1345)、[Stabilizer（稳定子）](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/lib/oprtperm.gi#L1592-L1619) | 证明合法性、边界、颜色作用和状态转移在整个候选对称下相容。稳定子仍能交换的对象先保留歧义 |
| 仅在可见子域上是一一对应 | [Partial Permutation（部分置换）](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/lib/pperm.gi#L227-L245)转换检查指定域内的单射性 | 遮挡和失踪在域外，不得据此判断对象已消失。多对一合并不可强转部分置换 |
| 全定义、确定但存在碰撞 | [Transformation（变换）](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/lib/trans.gi#L102-L131)及 [Semigroups 的 Froidure–Pin 枚举](https://github.com/semigroups/Semigroups/blob/8e27b5007452e3bd1aa4d51c478cadb6f1d733ee/gap/main/froidure-pin.gi#L376-L417)。[MinimalFactorization](https://github.com/semigroups/Semigroups/blob/8e27b5007452e3bd1aa4d51c478cadb6f1d733ee/gap/main/froidure-pin.gi#L468-L508)取得生成元表达。部分变换计算可走[原生扩展](https://github.com/semigroups/Semigroups/blob/8e27b5007452e3bd1aa4d51c478cadb6f1d733ee/src/init-froidure-pin-transf.cpp#L26-L42) | 检查域闭合、动作适用性和复合顺序。最短生成元词未必是最优控制路径。若动作有前置条件，保留有类型的路径 |
| 需要一步步恢复已知生成作用 | [orb 追加生成元](https://github.com/gap-packages/orb/blob/5ec543ced318529ccab38b23ae95a04ab211706d/gap/orbits.gi#L1044-L1069)与 [Schreier Tree（施赖尔树）回溯](https://github.com/gap-packages/orb/blob/5ec543ced318529ccab38b23ae95a04ab211706d/gap/orbits.gi#L1522-L1536) | 保存真实命令、参数和边的证据。树返回生成元序列，每次实际复用仍逐步检查合法性 |
| 多解、尚未确定、分裂或合并 | [Digraphs 的带色自同构](https://github.com/digraphs/Digraphs/blob/dad8b5213a7efe7ce42ae1add9785f49eb9cd906/gap/isomorph.gi#L257-L304)、[图同态与代表搜索](https://github.com/digraphs/Digraphs/blob/dad8b5213a7efe7ce42ae1add9785f49eb9cd906/gap/grahom.gi#L216-L269)，以及 CAP 的有限箭图 | 对象、事件、角色和每条关系分开编号。[此变换版同态检查明确拒绝重边](https://github.com/digraphs/Digraphs/blob/dad8b5213a7efe7ce42ae1add9785f49eb9cd906/gap/grahom.gi#L556-L575)。可把每条边变成独立的关系顶点，用有向关联和角色颜色编码端点，最后还原原始边见证 |
| 反复查询纯数学结果 | [datastructures 记忆化](https://github.com/gap-packages/datastructures/blob/145da848af7e535a51ad5f006adbbe53ec03dd0f/gap/memoize.gi#L14-L54)、[二叉堆](https://github.com/gap-packages/datastructures/blob/145da848af7e535a51ad5f006adbbe53ec03dd0f/gap/binaryheap.gi#L25-L56)和 [profiling 逐行测量](https://github.com/gap-packages/profiling/blob/69fb09579a612f7294d885034f4650c9a9634a89/gap/profiling.gi#L952-L976) | 缓存键必须区分问题、绑定、证据版本和用途。应用层另记从提议到消费的等待、跨进程转换、撤证和重算 |

同一动作在不同隐藏状态下产生不同结果时，优先保留“上下文、动作、可能效果”的关系。在给定读数下出现相同输入不同后继，就向维度发现器登记冲突。不能以填充缺失边的方式换取群或半群算法的可用性。

## 对象重绑的可执行选择规则

假定两组对象外形相同，存在多种合法的对应。先让候选对应保持全部必需关系、角色、方向和可观察动作。用一个已验证对应和源结构的自同构群表达剩余候选。已有绑定必须保持时取其稳定子。只有原问题允许全体这些对称时才可以按轨道合并。

1. 将所有候选映射到当前所问的结果，例如同一条命令的具体点击位置。若结果完全一致，共用该结果，继续保留尚未决定的身份。
2. 有分歧时，为每个合法干预分别列出可能出现的公开回执和仍相容的决策组。对未知结果保留所有可能组。
3. 优先选择最坏情况下剩余决策组最少的动作。并列时选能分开更多组对、改变更少条件、已有实测执行成本更低的动作。没有确定性后继模型时，两组可能回执集合不相交才算保证分开。
4. 下一笔真实回执只排除明确冲突的对应。若原结构或有效域改变，则重新验证对称。没有证据的候选保持未定。

[现有动作范畴](https://github.com/zdx3578/TddESCat/blob/a50a4c24d91fb6d93398788126792974341c1a30/julia/TddESCat/src/ActionCategory.jl#L1-L31)已按真实出现位置保留动作路径，并检查中间事件衔接。新算法只提供可检验的重绑候选，不能合并两笔原始事件或绕过已有控制资格。

## 运行时、编译与宿主选择

| 核查项 | 可重复核对的事实 | 对两年维护的影响 |
|---|---|---|
| GAP 编译器 | [原生编译路径](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/src/compiler.c#L84-L99)把 GAP 代码转换为底层语言代码，[生成静态或动态模块初始化信息](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/src/compiler.c#L5349-L5369)，[加载时检查内核接口版本](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/src/modules.c#L329-L361) | 原生扩展、GAP 层算法、CompilerForCAP 的范畴语义优化是三种成本。不能从“已编译”推断某个游戏路径很快 |
| 共享内存 | [标准环境 RunTask](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/lib/hpc/tasks.g#L11-L38)在调用处同步运行。[High Performance Computing GAP（高性能并行 GAP）](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/README.hpcgap.md#L1-L23)在所查版本仍为实验功能且默认关闭 | 先按常驻 GAP 进程串行处理一个封存批次。独立任务可以分进程。尚无证据支持在线共享可变范畴的并发正确性或吞吐 |
| 宿主调用 | [libgap 嵌入接口](https://github.com/gap-system/gap/blob/c1cc3b672ac1d2a8ec206bdf9af3fdaeac1d8205/src/libgap-api.h#L131-L198)涉及对象生命周期和错误边界。[GAP.jl 类型转换](https://github.com/oscar-system/GAP.jl/blob/f7286d0f6b7fcfa71d1267915cb2214e5e2a5356/docs/src/conversion.md#L8-L42)只自动处理部分类型，其余须显式转换 | 只传带类型的批量数值、有限索引、关系和版本，返回可复核见证。每像素、每态射逐一往返只作为比较中的反例 |
| 部署 | [GAP.jl 0.17.12](https://github.com/oscar-system/GAP.jl/blob/f7286d0f6b7fcfa71d1267915cb2214e5e2a5356/Project.toml#L1-L14)直接依赖 GAP 运行库，[该快照的兼容声明](https://github.com/oscar-system/GAP.jl/blob/f7286d0f6b7fcfa71d1267915cb2214e5e2a5356/Project.toml#L65-L108)与 V21 的 Julia 主版本有交集。[CapAndHomalg 初始化](https://github.com/homalg-project/CapAndHomalg.jl/blob/332d7c6fa6870d17551db6dc9c52630aa621f789/src/CapAndHomalg.jl#L157-L196)调用下载函数并在条件满足时尝试补装依赖 | 兼容区间有交集不证明当前锁文件可以解析。独立工程固定源码和包树，运行阶段不依赖临时联网。Julia 调用原生 GAP 的结果应归入原生实现 |

### 部署前核对的实际依赖

复读 CAP_project 的 22 份、CategoricalTowers 的 21 份、homalg_project 的 15 份清单。仅沿需要的包的 NeededOtherPackages 递归，统计包含入口的并集。标准 GAP、系统工具、建议包、按条件加载的后端及本篇额外讨论的数学扩展另列。

| 功能入口 | 上述三个仓库内 | 三仓之外的直接要求 | 含入口合计 |
|---|---:|---|---:|
| [CAP](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CAP/PackageInfo.g#L112-L119) | 2 | 空 | 2 |
| CAP、CompilerForCAP、FinSetsForCAP、Toposes | 7 | GAPDoc | 8 |
| 惰性范畴单独入口 | 16 | GAPDoc | 17 |
| [函子范畴单独入口](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/PackageInfo.g#L87-L107) | 32 | GAPDoc、QPA | 34 |
| 上述入口合并，再显式指定 LocalesForCAP、FpCategories 和 SliceCategories | 33 | GAPDoc、QPA | 35 |

[Algebroids](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/Algebroids/PackageInfo.g#L145-L149)要求 Quivers and Path Algebras（箭图与路径代数，QPA）至少 2.0。[此前已核的发行包和开发版来源](https://github.com/zdx3578/TddESCat/blob/d952118a04fe1f42d4143627a6cf6eb93dbc87d8/docs/changelog/2026-12-24-V21自主发现与递归改进/CAP两年技术选型/03-原生GAP版CAP的核心选型与源码核验.md#L90-L107)指向不同版本。先核对实际加载位置、版本和可用运算。35 是此口径下的清单数，不能证明 35 包已经联合运行，更不能用它估算启动时间。

**建议选型**　先让 GAP 在独立进程中用同一问题批量给出见证，作为可直接替换实现的参照。若稳定测量显示转换主导时间，再单独评估 GAP.jl。任何部署只选一条生产调用路径。对照任务单独启动，不在生产结果里静默切换引擎。

## 数学编程能力的真正复用边界

在固定结构上，由已知事实决定接下来可调用哪种算法，GAP 已有很好的实现。面对变化中的环境，决定该把什么当作结构、哪次观察能成为性质、性质失效会影响哪个控制问题，仍是 V21 必须自主实现的核心。最有价值的第一项集成是为关系匹配候选返回**完整对应、剩余对称和可区分的下一次干预**，并且逐个核验这些输出确实改变了后续行为。
