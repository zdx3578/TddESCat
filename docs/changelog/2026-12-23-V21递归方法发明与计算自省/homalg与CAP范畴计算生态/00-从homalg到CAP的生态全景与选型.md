# CAP 能排第一吗？从一个可计算的范畴到数学软件生态

> **[Codex 统一实施计划](../动作效果算子自主发明与递归改进/08-从动作差分到算子发明与生成器递归改进的Codex统一实施计划.md)** 汇总当日研究的四个里程碑、源码接入顺序和验收条件。

**总览** · [软件目录](01-八十三项软件包与源码目录.md) · [推导与编译](02-CAP从运算规范到推导和编译.md) · [数学实例](03-拓扑斯与同调代数的可计算实例.md) · [Julia](04-Julia转译桥接与逐包发布核验.md) · [V21 与论文](05-递归方法发明的对照实验与研究原文.md)

台北时间 2026 年 12 月 23 日，星期三。以当日检出的 Git 提交、包清单和上游测试记录为准。本文给出研究结论和可复核的对照方案，未改动求解器。

**若只选一个系统研究“怎样让计算机从已实现的范畴运算推导出更多可执行算法”，我在本次比较中首选 Categories, Algorithms, Programming（范畴、算法与编程，CAP）。** 它把范畴结构的前提、可替换的实现、从一个范畴构造另一个范畴、运行前选择方法和程序简化接在一起。它值得和 AlgebraicJulia 并列作为 V21 的长期研究对象。

**若问题扩展到所有范畴论软件，证据不足以授予全球第一。** 数学上的一般性、精确计算、数据重写、形式证明、部署成本是不同目标。此处的首选是按任务、按源码能力作的判断，没有跨语言统一基准或全球排名依据。

## 1　先认清四种名字

| 名称 | 实际层次 | 第一个应读的地方 |
| --- | --- | --- |
| [homalg-project](https://github.com/homalg-project) | GitHub 组织，容纳源码、文档、教程、构建工具和转译后的分包 | [官网同时列出的两条主线](https://homalg-project.github.io/) |
| [homalg_project](https://github.com/homalg-project/homalg_project/tree/eb4de454468b9ae722261044c586fcd568520ca6) 与其中的 [homalg 包](https://github.com/homalg-project/homalg_project/blob/eb4de454468b9ae722261044c586fcd568520ca6/homalg/PackageInfo.g) | 同调代数及计算代数工具族。homalg 包把可计算阿贝尔范畴中的复形、函子和同调组织起来 | [从基本函子构造扩张和挠积](https://github.com/homalg-project/homalg_project/blob/eb4de454468b9ae722261044c586fcd568520ca6/Modules/gap/BasicFunctors.gi#L1724-L1803) |
| [CAP_project](https://github.com/homalg-project/CAP_project/tree/2f323c6eb8c5bae991467601207bd97ac3cdf074) 与其中的 [CAP 核心包](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/PackageInfo.g) | Groups, Algorithms, Programming（群、算法与编程，GAP）上的构造性范畴论软件。核心定义通用接口，主仓另有 21 个包 | [核心手册 2026.12-23](https://homalg-project.github.io/CAP_project/CAP/doc/chap0_mj.html) |
| [CAP_project.jl](https://github.com/homalg-project/CAP_project.jl/tree/7f2d3d240e2c787eb649be0668d038c46f0ffb61) 与 [CAP.jl](https://github.com/homalg-project/CAP.jl) | 前者是多个 Julia 包的开发仓，后者是核心子包的拆分发布仓。另有直接调用 GAP 的桥接方案 | [两种执行路径、28 个项目和依赖冲突](04-Julia转译桥接与逐包发布核验.md) |

## 2　这套软件到底有多大

| 边界 | 计数 | 数学职责 |
| --- | ---: | --- |
| [CAP_project](https://github.com/homalg-project/CAP_project/tree/2f323c6eb8c5bae991467601207bd97ac3cdf074) | 22 | 通用操作协议、张量及笛卡尔结构、初等拓扑斯、有限集、矩阵、模、编译器 |
| [CategoricalTowers](https://github.com/homalg-project/CategoricalTowers/tree/6e7e1c902bcd75efe63cad092bd37198bbde2456) | 21 | 从箭图和关系造范畴，再构造函子、预层、商、切片、余完备化、惰性计算等 |
| [HigherHomologicalAlgebra](https://github.com/homalg-project/HigherHomologicalAlgebra/tree/aa3635b29f78e61e948ab6489352246820e624ea) | 7 | 复形、同伦、导出、稳定、三角化等高阶同调结构 |
| CAP 官网另列的独立专题 | 5 | 群作用集合、赫克范畴、梯度学习、箭图与路径代数、量子图示 |
| [homalg_project](https://github.com/homalg-project/homalg_project/tree/eb4de454468b9ae722261044c586fcd568520ca6) | 15 | 矩阵、环、模、函子、谱序列和外部计算机代数接口 |
| homalg 官网另列的独立专题 | 13 | 层、微分算子模、计算几何、组合、数据库和并行工具等 |

**最保守的主体规模是 CAP 三个多包仓 50 项。** 补入独立专题后是 55 项，再计另一条 homalg 主线得到本报告的 83 项。两个英文官网索引分别列 53 和 28 项，两个新目录已从源码补齐。[逐项清单、去重和版本依据](01-八十三项软件包与源码目录.md)。Julia 翻译、历史分仓和同一个软件的不同发行方式不重复相加。官网对某包的收录也不保证它已经稳定发布。

## 3　从 2012 年的设计图读到今天

用户提供的《The homalg project and its related packages》共 29 页，封面标注 2007—2012。很多页是逐步显现的同一幅图。按 PDF 阅读器的物理页码，演变有以下几段。

| 页码 | 当时要解决的计算问题 | 在今天的源码里怎样追踪 |
| --- | --- | --- |
| 2–4 | 让高层同调算法跨具体表示复用，把有限展示模的计算降到矩阵问题 | [函子安装的说明](https://github.com/homalg-project/homalg_project/blob/eb4de454468b9ae722261044c586fcd568520ca6/homalg/gap/HomalgFunctor.gi#L20-L40)、[模上的同态函子](https://github.com/homalg-project/homalg_project/blob/eb4de454468b9ae722261044c586fcd568520ca6/Modules/gap/BasicFunctors.gi#L1370-L1395) |
| 5–9 | 考察不同代数计算系统，以 GAP 组织控制逻辑 | [今天的入口](https://github.com/homalg-project/homalg_project/blob/eb4de454468b9ae722261044c586fcd568520ca6/homalg/PackageInfo.g)。演示列出的候选系统不能照搬成当前支持矩阵 |
| 10–17 | 以环字典、外部矩阵引用、通信协议分配工作。第 14 页强调尽量减少跨进程传输 | [阻塞式通信](https://github.com/homalg-project/homalg_project/blob/eb4de454468b9ae722261044c586fcd568520ca6/HomalgToCAS/gap/homalgSendBlocking.gi#L431-L500)、[外部环和运算表](https://github.com/homalg-project/homalg_project/blob/eb4de454468b9ae722261044c586fcd568520ca6/RingsForHomalg/gap/Singular.gi#L1139-L1192)。其中远程计算等设想仍需逐项核验 |
| 18–20 | 随商和局部化改变计算对象与可用运算 | [环的局部化](https://github.com/homalg-project/homalg_project/blob/eb4de454468b9ae722261044c586fcd568520ca6/LocalizeRingForHomalg/PackageInfo.g)、[局部环上的模](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/ModulesOverLocalRingsForCAP/PackageInfo.g)。两者抽象层次不同 |
| 21–26 | 将示例、单纯结构、轨形上同调、稀疏消元接入 | [轨形计算](https://github.com/homalg-project/homalg_project/blob/eb4de454468b9ae722261044c586fcd568520ca6/SCO/PackageInfo.g)、[消元适配](https://github.com/homalg-project/homalg_project/blob/eb4de454468b9ae722261044c586fcd568520ca6/GaussForHomalg/PackageInfo.g) |
| 27–29 | 分次环、分次模、凝聚层逐层生长 | [分次模](https://github.com/homalg-project/homalg_project/blob/eb4de454468b9ae722261044c586fcd568520ca6/GradedModules/PackageInfo.g)、[层算法](https://github.com/homalg-project/Sheaves/blob/60692f0f11c9fa470477541d63d4396f64f4c63f/PackageInfo.g)、[环面簇上的层](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/ToricSheaves/PackageInfo.g) |

这里有两种可复用性。homalg 展示了怎样把高层任务与矩阵引擎分开。CAP 还把“给定哪些原语，哪个通用实现可以在这个范畴成立”做成运行前可询问的对象。两个项目交叉使用底层工具，现有源码不支持将它们画成简单的新旧替代关系。

```mermaid
flowchart TD
    Rings["环、矩阵和外部代数引擎"] --> Modules["有限展示模"]
    Modules --> Homology["homalg 函子和同调"]
    Rings --> Linear["CAP 线性代数与模展示"]
    Data["集合、箭图、关系、群作用"] --> Concrete["具体可计算范畴"]
    Linear --> Operations["操作、适用条件和推导"]
    Concrete --> Operations
    Operations --> Towers["函子、预层、商和切片"]
    Towers --> Logic["图、内部逻辑与重写"]
    Towers --> Complex["复形、同伦和导出"]
    Operations --> Compile["惰性求值与编译简化"]
    Towers --> Compile
    classDef algebra fill:#fef3c7,stroke:#b45309,color:#431407
    classDef core fill:#dbeafe,stroke:#2563eb,color:#172554
    classDef use fill:#dcfce7,stroke:#15803d,color:#052e16
    class Rings,Modules,Homology,Linear algebra
    class Data,Concrete,Operations,Towers core
    class Logic,Complex,Compile use
```

图中箭头表示可沿用的构造思路。实际安装依赖须读包清单。例如，进入复形构造前要满足具体加性条件，只给出一个集合范畴并不够。

## 4　同一道问题交给谁

选择判据是能否直接表达目标、是否已有可执行构造、正确性如何核查，以及迁移需要什么。以下只比较列出的工具，未按人气打分。

| 希望交付的结果 | 首选研究对象 | 选择依据与边界 |
| --- | --- | --- |
| 只给出若干原语，让系统推导新的可执行泛构造，并解释使用了哪些前件 | CAP、CategoricalTowers、CompilerForCAP | [推导图和权重](https://homalg-project.github.io/CAP_project/CAP/doc/chap8_mj.html) 与 [范畴构造器](https://homalg-project.github.io/CAP_project/CAP/doc/chap11_mj.html) 均有源码和实例。仍需人给出有效规则 |
| 把观测变成带属性关系数据，执行匹配、迁移和图重写 | [AlgebraicJulia](https://www.algebraicjulia.org/)、[Catlab.jl](https://github.com/AlgebraicJulia/Catlab.jl/tree/d1ea121e76d39c323c60a8a8fa9da5fa813f2988)、[ACSets.jl](https://github.com/AlgebraicJulia/ACSets.jl/tree/aac441e1bf6e9813ba6da51a97d5d3738c3e549c)、[AlgebraicRewriting.jl](https://github.com/AlgebraicJulia/AlgebraicRewriting.jl/tree/f110b52e067ae653ee373056594401f114e4049b) | 有直接的带属性范畴集合和重写实现。V21 已依赖这一族，CAP 适合做独立语义对照 |
| 证明某个范畴论命题在公理下成立，要求内核检查证明 | [Lean 与 mathlib](https://leanprover-community.github.io/mathlib4_docs/Mathlib/CategoryTheory/Category/Basic.html) | 证明检查是交付物。CAP 的可执行算法、例测与编译器引理不能统一冒充这样的证明 |
| 编写和可视化幺半范畴中的过程与弦图 | [DisCoPy](https://docs.discopy.org/en/main/) | 以图示编程为主。CAP 也有张量结构与 ZX 图专包，选择取决于要画图、解释图，还是推导运算 |
| 让大量数学对象按共同结构共享操作 | [SageMath 范畴框架](https://doc.sagemath.org/html/en/reference/categories/index.html) | 广泛数学对象对接是优势。若要按操作前件自动合成并编译塔式计算，优先研究 CAP |
| 在环、矩阵、模、复形上实际算同调 | homalg 与 CAP 的同调分支共同考察 | 具体环决定可解性、后端和代价。先固定任务和表示，再决定使用哪一条路线 |

**对 V21 的结论**　保留现有 Julia 图与关系执行路径。优先移植 CAP 的“列清前件、推导候选、保留构造见证、比较等价表示”四个计算步骤。第一项验证应当用真实公开轨迹核对一次关系连接在投影、撤证和复用之后是否仍成立，不宜把 83 个包同时加进主循环。

## 5　建议阅读顺序

1. [看有限图为何有五种边归属，再看一次重写怎样算出七个元素](03-拓扑斯与同调代数的可计算实例.md)。
2. [沿源码读懂推导图、范畴塔和编译器怎样消除无用构造](02-CAP从运算规范到推导和编译.md)。
3. [决定使用 Julia 转译、GAP 桥接或原版 GAP](04-Julia转译桥接与逐包发布核验.md)。
4. [定位 V21 的实际接入点、反例和验证方法，查阅论文](05-递归方法发明的对照实验与研究原文.md)。
