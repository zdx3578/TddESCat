# 以原生 GAP 的 CAP 为核心，具体应当切换哪一层

[两年选型总览](00-CAP的生态地位与两年核心选型.md) · [Julia 源码核验](01-Julia注册表与上游源码核验.md) · [原生接入实验](04-原生GAP的结构验证与动作发现实验.md)

台北时间 2026 年 12 月 24 日，星期四。决策期至 2028 年 12 月 24 日。此次独立比较原生实现、宿主语言与任务分工，补充前篇偏重 Julia 配套包的问题。证据包括固定提交源码、发行清单、上游测试日志及论文。没有在本次会话运行数学引擎或游戏。

## 先定职责，再选进程

**Groups, Algorithms, Programming（群、算法与编程，GAP）上的 Categories, Algorithms, Programming（范畴、算法与编程，CAP）应成为 V21 范畴算法研究、生成与验证的首选实现。** 把重建生成器、检查前件、编译范畴塔作为关键能力时，直接采用上游原生实现最有依据。两年内保留 Julia 对真实交互、证据版本和动作裁决的所有权。若只准新增一套 CAP，先选原生 GAP 版。

| 选择 | 真正执行什么 | 适合的工作 | 应承担的代价和限制 |
|---|---|---|---|
| 原生 GAP 独立运行 | GAP 解释器和原生 CAP 软件包 | 复现上游、重建生成器、预编译、批量数学对照。建议作为首套环境 | 冷启动和数据转换要计时。若转为服务，复用常驻进程，并显式隔离不同证据版本 |
| Julia 通过 GAP.jl 嵌入 | [同进程的 libgap](https://github.com/oscar-system/GAP.jl/blob/v0.17.12/src/GAP.jl#L73-L109) 执行原生 GAP 包 | 数学能力原则上由实际加载的原生包决定。适合比较频繁的小批调用 | Julia 和 GAP 共享进程。先按单实例串行设计，独立核验错误传播、垃圾回收和并发。[上游线程测试](https://github.com/oscar-system/GAP.jl/blob/v0.17.12/test/gc_threads_script.jl#L35-L42)刻意避开并发进入 |
| CAP_project.jl 及配套转译包 | GAP 源码先被转换为 Julia 源码 | Julia 内直接使用已转译的运算与已有生成结果 | [转译程序](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/gap_to_julia/gap_to_julia#L224-L270)过滤部分编译器规则及测试。已生成的算法可用，不代表能在 Julia 重建其生成过程 |
| 整个 V21 迁入 GAP | 将世界表示、证据撤销、调度和控制一并改写 | 目前不列为两年目标 | 必须先证明上述职责在新实现中逐项闭环，并证明相较局部接入存在额外净收益 |

[官方 GAP.jl 说明](https://oscar-system.github.io/GAP.jl/stable/)将它定义为低层接口。CapAndHomalg.jl 是更高层的便利接口，[构建脚本](https://github.com/homalg-project/CapAndHomalg.jl/blob/332d7c6fa6870d17551db6dc9c52630aa621f789/deps/homalg-project.jl#L28-L46)有直接获取上游仓库的路径，[包加载](https://github.com/homalg-project/CapAndHomalg.jl/blob/332d7c6fa6870d17551db6dc9c52630aa621f789/src/CapAndHomalg.jl#L157-L201)涉及多包。单独固定 Julia 的项目清单无法证明每份原生源码一致。进程内实验先用 GAP.jl 的明确入口，按固定目录加载，禁止运行期自动安装。

## 原生版能多做什么

| 问题 | 上游机制与位置 | 对 V21 的含义 |
|---|---|---|
| 能否发现写漏的前件 | [原生登记检查](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CAP/gap/Derivations.gi#L99-L118)扫描函数中已知运算的出现情况，对照声明和倍数，发现不符发出警告。[转译处](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/CAP/src/gap/Derivations.gi.autogen.jl#L99-L118)注释了该段 | 原生适合核查新推导。静态扫描可能误报或漏报，动态实参、来源与条件依赖仍须执行记录 |
| 能否生成新方法 | [对偶生成程序](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CAP/tst/generate_opposite_derivations.tst#L272-L414)把运算、对象和态射方向等信息转为对偶推导。第 01 篇核对核心两个文件中直接登记 183 条、自动生成 99 条，合计 282 条覆盖 190 个不同目标 | 生成规则及适用前提可检查。转译版也含这些产物。由反例自己猜到有效的对偶或等价表示仍需另做 |
| 新证据能否直接重配方法 | [权重传播](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CAP/gap/Derivations.gi#L384-L518)按前件汇总，较低权重优先，同权按规则处理。[定型](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CAP/gap/Finalize.gi#L17-L53)后[普通安装入口](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CAP/gap/InstallAdds.gi#L30-L35)拒绝再加方法 | 同一范畴可反复接收新输入。方法集合或数学前提改变时构造新版本，真实证据失效另行传播 |
| 惰性求值能否解释浪费 | [生成来历与求值计数](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/LazyCategories/gap/LazyCategory.gi#L11-L63)记录所求运算并递归求实参。[原生方法安装](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CAP/gap/InstallAdds.gi#L305-L343)的该段计时排除普通和最终推导。[惰性构造器](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/LazyCategories/gap/LazyCategory.gi#L817-L820)在相应选项下调用停用缓存 | 求值次数、方法计时和端到端成本分开记。不能简单相加，也不能假定同时享受每种缓存 |
| 能否核验关系重写 | [Double Pushout Rewriting（双推出重写）](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/Toposes/gap/DPO.gi#L8-L35)计算推出补、提升、推出并返回四个态射。[有限箭图示例](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/examples/FinQuivers.g#L170-L180)给出分类器的两顶点五箭头 | 对照端点、保留接口、新旧来源和见证。五种相容关系不提供五档置信度，动作控制另验 |
| 局部逻辑能否直接学习 | [Lawvere–Tierney Topology（劳维尔–蒂尔尼拓扑）](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/Toposes/gap/ToposDerivedMethods.gi#L1429-L1467)从分类器的自映射中检查幂等、真与合取 | 可对小结构求符合逻辑的闭包。哪些合乎游戏实际须由公开干预区分，未观测不能记作已证伪 |

### 编译器能消除哪一类计算

[CompilerForCAP（CAP 专用编译器）](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CompilerForCAP/doc/Usage.autodoc#L30-L55)先在已知范畴实例上解析运算，再内联、删除冗余计算并应用逻辑规则。[预编译入口](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CompilerForCAP/gap/PrecompileCategory.gi#L367-L401)可生成供后续加载的 GAP 源文件，对照程序也会检查生成文件。[特定线性代数路径](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CompilerForCAP/README.md#L49-L53)还能生成 OSCAR 代码，不能据此假定任意范畴都能自动生成 Julia 生产程序。

- **成功消去中间对象。** [有限集生成代码](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/FinSetsForCAP/gap/precompiled_categories/SkeletalCategoryOfFiniteSetsWithMorphismsGivenByLists_precompiled.gi#L347-L366)在骨架表示中直接对基数求和或求积，得到余积、直积对象。若消费者需要每个成员的来源，还要提供对应的注入、投影或其他见证。
- **保留了组合爆炸。** [有限箭图构造器](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/gap/CategoryOfQuivers.gi#L121-L176)从路径范畴和有限余完备化出发，[默认安装预编译运算](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/gap/CategoryOfQuivers.gi#L226-L258)。[预编译同态运算](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/gap/precompiled_categories/FinQuiversPrecompiled.gi#L129-L172)先构造顶点映射与边映射的联合候选范围，[再做相容性过滤并计数](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/gap/precompiled_categories/FinQuiversPrecompiled.gi#L240-L248)。四顶点三边映到十顶点十边，筛选前范围为 10⁴ × 10³，即一千万项。这是该代码路径的候选规模推算，不能当作耗时、内存或所有图算法的复杂度。
- **编译后需要重新测量。** [预编译器保留旧运算权重](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CompilerForCAP/gap/PrecompileCategory.gi#L272-L283)，源码明确讨论过优化后的偏差。另有[直接返回原函数的路径](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CompilerForCAP/gap/CompilerForCAP.gi#L77-L85)。验收时须检查[具体运算的编译树](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CompilerForCAP/gap/CompileCAPOperation.gi#L6-L49)、实际调用和同题结果。

[官方编译约束](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CompilerForCAP/doc/Usage.autodoc#L58-L99)对递归方法发明影响很大。代码须满足受限的纯函数形式，运算解析可绕过部分缓存和前置函数。外提表达式甚至可能触发原本不会取值的空表索引。递归调用解析缺少自动检测，可能无限展开。编译结果原则上只对解析时的具体范畴成立，跨参数复用需要另验。应在[指定范畴或原语处停止展开](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CompilerForCAP/gap/ResolveOperations.gi#L147-L156)，由外层调度递归、记录证据、发令和承担错误。反复使用范畴构造器与编译任意递归程序是两项独立能力。

### 哪些性能证据成立

[Fabian Zickgraf 2024 年博士论文](https://dspace-backend.ub.uni-siegen.de/server/api/core/bitstreams/e73a3b7d-05e3-48ef-9c7d-3247cc05ed03/content#page=137)备注 6.1.5 和例 6.2.1 给出两面证据。论文中的范畴编译用时为分钟量级，较复杂的塔和运算可能需要数小时或数天。ZX 图演算的特定组合运算在规模 1000 时，三次均值由 36,899 毫秒变为 3,939 毫秒，按论文的基线校正后为 34,630 对 3,939 毫秒，约 8.8 倍。全表校正后的倍数在 6.3 到 9.8 之间。此处比较同一 GAP 范畴有无专用代码。没有 Julia 的对照，也无游戏的端到端计时。

前文提及的拼接列表取长度是另一项展示。[仓库中的实验脚本](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CompilerForCAP/benchmarks/algorithms.g#L6-L24)显式写出了两个函数，能说明消去中间结构的潜力，单看该脚本不能证明自动编译路线或总成本。2026 年的 [Implementing the biset category of finite groups（有限群双集范畴的实现）](https://arxiv.org/pdf/2604.18346#page=8)仍将特定原始实现的编译替换写为后续工作。建议把通用构造、手写专用算法、编译生成算法分列。

## 原生生态的可得性

本次逐包读取四个固定提交的 `PackageInfo.g`。只数实际包目录，剔除转译副本、文档、同名历史分仓。独立项目 FinGSetsForCAP 另查，不计入下表。与原来 83 包的全生态清单口径不同。

| 仓库和固定提交 | 包数 | 直接要求 CAP | 在本次 GAP 发行目录主分支按名查到 |
|---|---:|---:|---:|
| [homalg-project/CAP_project](https://github.com/homalg-project/CAP_project/tree/a6563adbd400912e4ab29ad100403e350639f9f4) · a6563adb | 22 | 17 | 5 |
| [homalg-project/CategoricalTowers](https://github.com/homalg-project/CategoricalTowers/tree/6e7e1c902bcd75efe63cad092bd37198bbde2456) · 6e7e1c90 | 21 | 21 | 0 |
| [homalg-project/HigherHomologicalAlgebra](https://github.com/homalg-project/HigherHomologicalAlgebra/tree/79fa5bbac4ae77c6c1486e698db27d4eceaa1f46) · 79fa5bba | 7 | 6 | 0 |
| [homalg-project/homalg_project](https://github.com/homalg-project/homalg_project/tree/eb4de454468b9ae722261044c586fcd568520ca6) · eb4de454 | 15 | 0 | 15 |

前三库的 50 个包里，除去 CAP 自身，49 个扩展中 44 个直接声明依赖 CAP。[gap-system/PackageDistro](https://github.com/gap-system/PackageDistro/tree/cb30b09a2da00ea632e754960432c1f9540add55) 的 `packages` 在 cb30b09a 只匹配其中五个名字，包括 CAP、GeneralizedMorphismsForCAP、LinearAlgebraForCAP、ModulePresentationsForCAP 和 MonoidalCategories。目录外的包仍可单独获取。匹配到名称也不保证版本或额外依赖满足。发行目录主分支、正式发行版和已安装的运行环境分开看。

| 观测点 | 原生 CAP 版本 | 对此次实验的含义 |
|---|---|---|
| [2024 年 12 月快照](https://github.com/gap-system/PackageDistro/blob/35c6ee0f972a502ca916d5e7937deae557622d55/packages/cap/meta.json)、[2025 年 12 月快照](https://github.com/gap-system/PackageDistro/blob/2920cc70b0254cc7381578e82a7fabe89a57e71d/packages/cap/meta.json) | 2024.11-02、2025.11-03 | 连续两年可查到发行记录。不能据此推断未来支持承诺 |
| [GAP 4.16.1 发行清单](https://github.com/gap-system/PackageDistro/blob/v4.16.1/packages/cap/meta.json)、[GAP.jl 0.17.12 打包目录](https://github.com/oscar-system/GAP.jl/blob/v0.17.12/Artifacts.toml#L131-L139) | 2026.07-04 | 两条路径使用各自所列版本都低于本轮编译器要求 |
| [GAP 4.17.0-beta1 清单](https://github.com/gap-system/PackageDistro/blob/v4.17.0-beta1/packages/cap/meta.json) | 2026.12-16 | 仍低于要求。无需为此专门改用测试版解释器 |
| [发行目录主分支](https://github.com/gap-system/PackageDistro/blob/cb30b09a2da00ea632e754960432c1f9540add55/packages/cap/meta.json)、[CAP 源码](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CAP/PackageInfo.g#L11-L15) | 2026.12-24 | [CAP 要求](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CAP/PackageInfo.g#L112-L118)为 GAP 至少 4.13.0 和 ToolsForHomalg 至少 2026.04-01。CompilerForCAP 只列为建议项 |
| [CompilerForCAP 2026.12-04](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CompilerForCAP/PackageInfo.g#L69-L76) | 要求 CAP 至少 2026.12-23 | 包的版本分别递增，须以依赖声明决定组合 |

### 上游运行证据

- [固定 CAP 提交的整次测试](https://github.com/homalg-project/CAP_project/actions/runs/51356621591) 18 个作业成功。[编译器稳定版作业](https://github.com/homalg-project/CAP_project/actions/runs/51356621591/job/158668064721) 报 53 个测试文件零失败，[有限集稳定版作业](https://github.com/homalg-project/CAP_project/actions/runs/51356621591/job/158668064545) 两轮各报 104 个文件零失败。
- 相同范畴塔提交曾有[成功记录](https://github.com/homalg-project/CategoricalTowers/actions/runs/51042846979)，也有[24 项中 2 项失败的记录](https://github.com/homalg-project/CategoricalTowers/actions/runs/51317247764)。[稳定版](https://github.com/homalg-project/CategoricalTowers/actions/runs/51317247764/job/158535056316)和[开发版](https://github.com/homalg-project/CategoricalTowers/actions/runs/51317247764/job/158535056278)均在 `intrinsicmodules21.tst:22` 检测到 `FpModulesByFreyd.autogen.gd` 与重新生成的文档不同。[有限箭图等预编译作业](https://github.com/homalg-project/CategoricalTowers/actions/runs/51317247764/job/158535056205)成功。日志不足以断言是某一具体依赖导致差异，也不足以证明所有算法都正确。
- [原生高阶同调代数的一次通过记录](https://github.com/homalg-project/HigherHomologicalAlgebra/actions/runs/51487600297)、[有限群作用集通过记录](https://github.com/homalg-project/FinGSetsForCAP/actions/runs/51573106239)给出独立证据。第 01 篇所说的 Julia 版本冲突不能外推到 GAP。这些都是所列作业当时的结果，不代替本项目固定版本复验。

## 为什么先从八个包开始

递归读取每个入口在 `NeededOtherPackages` 中的必需包，按包名去重并包含入口自己。GAP 解释器、建议包、测试专用依赖、系统二进制和按条件才触发的运行库不计。对下表中出现的库外依赖另核 [GAPDoc](https://github.com/gap-system/PackageDistro/blob/cb30b09a2da00ea632e754960432c1f9540add55/packages/gapdoc/meta.json) 和 [QPA](https://github.com/homalg-project/QPA2/blob/8ffbde256214f5bcef6e3e86b29ccf0e0acd5afa/PackageInfo.g#L49-L56)。未做安装求解与实机加载，数字是静态声明范围。

| 入口 | 含入口的软件包数 | 用途与边界 |
|---|---:|---|
| [CAP](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CAP/PackageInfo.g) | 2 | 核心和 ToolsForHomalg，先登记自己的范畴 |
| [CompilerForCAP](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CompilerForCAP/PackageInfo.g) | 3 | 增加编译器。尚未选择具体数学对象 |
| [Toposes](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/Toposes/PackageInfo.g) | 6 | 拓扑斯通用方法，需要具体可算的实例 |
| [FinSetsForCAP](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/FinSetsForCAP/PackageInfo.g) | 7 | 可对有限集直接做余积、映射、接口实验 |
| 有限集加编译器 | 8 | 建议最先部署。可对照解释执行与预编译结果 |
| [PresheafCategories](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/PresheafCategories/PackageInfo.g) | 8 | 预层构造工具，不能由这个数字推断已含完整有限箭图例子 |
| [FinGSetsForCAP](https://github.com/homalg-project/FinGSetsForCAP/blob/a958f1119de2d21acc3e154b486af022ca2f2b70/PackageInfo.g#L99-L108) | 10 | 独立的有限群作用集专题，含自身和九项依赖。单用 GAP 的置换群功能无需该包 |
| [FpCategories](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FpCategories/PackageInfo.g) | 11 | 有限展示范畴 |
| [LazyCategories](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/LazyCategories/PackageInfo.g) | 17 | 构造惰性范畴，单独观察实际求值 |
| [FunctorCategories](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/PackageInfo.g) | 34 | 复现原生有限箭图构造与预编译 |
| 函子范畴、惰性范畴与编译器合用 | 35 | 共用依赖只算一次，避免把上面的数字相加 |

有限箭图的一个具体安装风险来自 [FunctorCategories](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/PackageInfo.g#L100-L106) → [Algebroids](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/Algebroids/PackageInfo.g#L145-L149) → QPA 至少 2.0。[发行目录中的 QPA](https://github.com/gap-system/PackageDistro/blob/cb30b09a2da00ea632e754960432c1f9540add55/packages/qpa/meta.json)为 1.38。[上游测试流程](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/.github/workflows/Tests.yml#L44-L54)另取 [QPA2 源码](https://github.com/homalg-project/QPA2/blob/8ffbde256214f5bcef6e3e86b29ccf0e0acd5afa/PackageInfo.g#L1-L5)，包名仍为 QPA，版本 2.0-dev。应锁定具体源码并验加载。这个差异不影响八包的有限集对照。

### 可复核的源码组合

下列为上表 35 项并集的候选源码。标为“首批”者构成八包组。其余按具体任务增加。每个链接指向所读清单，版本来自该清单，未宣称这一组已经联合通过。

| 包与清单 | 版本 | 进入时机 |
|---|---|---|
| [CAP](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CAP/PackageInfo.g) | 2026.12-24 | 首批 |
| [CartesianCategories](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CartesianCategories/PackageInfo.g) | 2026.12-06 | 首批 |
| [CompilerForCAP](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CompilerForCAP/PackageInfo.g) | 2026.12-04 | 首批 |
| [FinSetsForCAP](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/FinSetsForCAP/PackageInfo.g) | 2026.12-05 | 首批 |
| [GAPDoc](https://github.com/gap-system/PackageDistro/blob/cb30b09a2da00ea632e754960432c1f9540add55/packages/gapdoc/meta.json) | 1.6.11 | 首批 |
| [MonoidalCategories](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/MonoidalCategories/PackageInfo.g) | 2026.12-02 | 首批 |
| [ToolsForHomalg](https://github.com/homalg-project/homalg_project/blob/eb4de454468b9ae722261044c586fcd568520ca6/ToolsForHomalg/PackageInfo.g) | 2026.12-02 | 首批 |
| [Toposes](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/Toposes/PackageInfo.g) | 2026.12-03 | 首批 |
| [AdditiveClosuresForCAP](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/AdditiveClosuresForCAP/PackageInfo.g) | 2026.12-02 | 扩展 |
| [Algebroids](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/Algebroids/PackageInfo.g) | 2026.12-07 | 扩展 |
| [FiniteCocompletions](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FiniteCocompletions/PackageInfo.g) | 2026.12-08 | 扩展 |
| [FpCategories](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FpCategories/PackageInfo.g) | 2026.12-10 | 扩展 |
| [FpLinearCategories](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FpLinearCategories/PackageInfo.g) | 2026.12-08 | 扩展 |
| [FreydCategoriesForCAP](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/FreydCategoriesForCAP/PackageInfo.g) | 2026.12-03 | 扩展 |
| [FunctorCategories](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/PackageInfo.g) | 2026.12-18 | 扩展 |
| [Gauss](https://github.com/homalg-project/homalg_project/blob/eb4de454468b9ae722261044c586fcd568520ca6/Gauss/PackageInfo.g) | 2026.12-01 | 扩展 |
| [GaussForHomalg](https://github.com/homalg-project/homalg_project/blob/eb4de454468b9ae722261044c586fcd568520ca6/GaussForHomalg/PackageInfo.g) | 2026.12-02 | 扩展 |
| [GeneralizedMorphismsForCAP](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/GeneralizedMorphismsForCAP/PackageInfo.g) | 2026.12-02 | 扩展 |
| [GradedRingForHomalg](https://github.com/homalg-project/homalg_project/blob/eb4de454468b9ae722261044c586fcd568520ca6/GradedRingForHomalg/PackageInfo.g) | 2026.12-02 | 扩展 |
| [GroupsAsCategoriesForCAP](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/GroupsAsCategoriesForCAP/PackageInfo.g) | 2026.12-04 | 扩展 |
| [HomalgToCAS](https://github.com/homalg-project/homalg_project/blob/eb4de454468b9ae722261044c586fcd568520ca6/HomalgToCAS/PackageInfo.g) | 2026.12-02 | 扩展 |
| [LazyCategories](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/LazyCategories/PackageInfo.g) | 2026.12-04 | 扩展 |
| [LinearAlgebraForCAP](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/LinearAlgebraForCAP/PackageInfo.g) | 2026.12-02 | 扩展 |
| [LinearClosuresForCAP](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/LinearClosuresForCAP/PackageInfo.g) | 2026.12-03 | 扩展 |
| [LocalesForCAP](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/LocalesForCAP/PackageInfo.g) | 2026.12-16 | 扩展 |
| [MatricesForHomalg](https://github.com/homalg-project/homalg_project/blob/eb4de454468b9ae722261044c586fcd568520ca6/MatricesForHomalg/PackageInfo.g) | 2026.12-02 | 扩展 |
| [Modules](https://github.com/homalg-project/homalg_project/blob/eb4de454468b9ae722261044c586fcd568520ca6/Modules/PackageInfo.g) | 2026.12-02 | 扩展 |
| [PresheafCategories](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/PresheafCategories/PackageInfo.g) | 2026.12-06 | 扩展 |
| [QPA](https://github.com/homalg-project/QPA2/blob/8ffbde256214f5bcef6e3e86b29ccf0e0acd5afa/PackageInfo.g#L49-L56) | 2.0-dev | 扩展 |
| [QuotientCategories](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/QuotientCategories/PackageInfo.g) | 2026.12-04 | 扩展 |
| [RingsForHomalg](https://github.com/homalg-project/homalg_project/blob/eb4de454468b9ae722261044c586fcd568520ca6/RingsForHomalg/PackageInfo.g) | 2026.12-02 | 扩展 |
| [SliceCategories](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/SliceCategories/PackageInfo.g) | 2026.12-02 | 扩展 |
| [SubcategoriesForCAP](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/SubcategoriesForCAP/PackageInfo.g) | 2026.12-02 | 扩展 |
| [ToolsForCategoricalTowers](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/ToolsForCategoricalTowers/PackageInfo.g) | 2026.12-14 | 扩展 |
| [homalg](https://github.com/homalg-project/homalg_project/blob/eb4de454468b9ae722261044c586fcd568520ca6/homalg/PackageInfo.g) | 2026.12-01 | 扩展 |

**启动核验。** 把解释器版本、包源目录、版本、提交、生成文件和范畴参数写入项目配置文件。使用干净的进程，禁止隐式换源。先按[精确版本语义](https://github.com/gap-system/gap/blob/v4.16.1/lib/package.gd#L780-L803)执行 `LoadPackage("CAP", "=2026.12-24", false)` 与 `LoadPackage("CompilerForCAP", "=2026.12-04", false)`，均须成功。再读 [GAPInfo.PackagesLoaded](https://github.com/gap-system/gap/blob/v4.16.1/lib/package.gd#L42-L55) 逐个核查实际路径、版本和完成状态，另对照源码提交及生成物。[GAP.jl 的加载路径](https://github.com/oscar-system/GAP.jl/blob/v0.17.12/src/packages.jl#L120-L219)可明确指定目录，关闭自动安装。已载入其他版本就使这次实验无效，换用干净进程重新验证，禁止自动改为其他算法。

**决策变更。** 第 00 篇中对 Julia 配套的独立核验仍然有效。本补充把原生 CAP 前移为方法生成与数学验证的首选，并取消同时接入两套 CAP 的隐含负担。小范围原生验证可以立即开始，生产接入由[同题对照与真实干预](04-原生GAP的结构验证与动作发现实验.md)决定。
