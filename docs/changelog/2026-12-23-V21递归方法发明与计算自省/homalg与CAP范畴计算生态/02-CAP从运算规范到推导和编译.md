# CAP 的核心算法如何从少量原语长出来

[总览](00-从homalg到CAP的生态全景与选型.md) · [软件目录](01-八十三项软件包与源码目录.md) · **推导与编译** · [数学实例](03-拓扑斯与同调代数的可计算实例.md) · [Julia](04-Julia转译桥接与逐包发布核验.md) · [V21 与论文](05-递归方法发明的对照实验与研究原文.md)

**Constructive Category Theory（构造性范畴论）**在这里要求能给出实际对象、态射和所需的计算程序。以两个映射的等化子为例，给出满足条件的元素有多少，只回答了规模问题。要继续组合，还需知道元素怎样嵌回原集合，以及其他满足条件的映射怎样唯一地经过它。

## 1　如何读 17 章手册

[核心手册](https://homalg-project.github.io/CAP_project/CAP/doc/chap0_mj.html) 的版本是 2026.12-23，页头日期是 2026 年 12 月 22 日。包版本末尾数字不能直接解释为公历日期。

| 章节 | 数学含义和可检查的实现 |
| --- | --- |
| 1–3 范畴、对象、态射 | 对象属于某个范畴，态射有明确来源和目标。复合必须检查中间对象是否一致。[构造器](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/gap/CategoryConstructor.gi#L166-L214)把底层数据与对象包装、态射包装和运算清单接起来 |
| 4–5 二胞和范畴的范畴 | Functor（函子）同时作用于对象和态射。Natural Transformation（自然变换）按对象给出两个平行函子间相容的态射。[函子求值](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/gap/CategoriesCategory.gi#L326-L365)、[自然变换的纵向与横向复合](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/gap/CategoriesCategory.gi#L603-L649)。可以表示高阶变换，不能据此假定会自动证明任一用户函子的全部定律 |
| 6、10 泛对象、极限与余极限 | [泛对象接口](https://homalg-project.github.io/CAP_project/CAP/doc/chap6_mj.html)区分对象、结构映射和满足普遍性质的因子分解。[极限便捷接口生成](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/gap/LimitConvenience.gi#L7-L78)复用同一协议 |
| 7–9 运算登记、方法推导和技术细节 | [添加实现](https://homalg-project.github.io/CAP_project/CAP/doc/chap7_mj.html) 与 [选择推导](https://homalg-project.github.io/CAP_project/CAP/doc/chap8_mj.html) 分开。原语、预编译实现和派生规则按类别处理 |
| 11–13 构造、重解释和包装 | 新范畴可以复用下层范畴的表示。重解释、包装和形成商有不同要求。前两者需要明确数据如何互转，商还要核对组合与等价关系相容 |
| 14–17 占位实现、终范畴、有限骨架离散范畴、示例与测试 | 用最简单实例检查接口。占位实现可用于技术验证，不能当成目标范畴已完成真实计算的证据 |

## 2　怎样把数学前提编进实现

**Categorical Doctrine（范畴结构规范）**概括一类范畴具备的结构及相应定律。**Category Constructor（范畴构造器）**接受某些数据或已有范畴，造出具体的新范畴。前者决定一条算法何时合法，后者提供可以运行的实例。参见[官方区分](https://homalg-project.github.io/docs/CAP_project-based/)。

一个最小例子是 [核对象和核嵌入的两条运算记录](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/gap/MethodRecord.gi#L318-L336)。

| 记录中的项目 | 为什么需要 |
| --- | --- |
| `filter_list`、`input_arguments_names` | 规定传入范畴和一条态射，以及生成代码怎样引用它们 |
| `return_type` | 核对象返回对象，核嵌入返回态射。误混会让下游组合接错输入 |
| `output_range_getter_string`、`output_range_getter_preconditions` | 核嵌入的目标是原态射的源。前置条件表说明推断这一端还需什么 |
| `with_given_object_position` | 已给出核对象时，它位于核嵌入的源端。可以复用同一个选定代表 |
| `dual_operation` | 对偶地对应余核对象、余核投影。[反范畴](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/gap/OppositeCategory.gi)还要处理参数次序、源和目标等变化 |
| `functorial` | 标出核对象怎样随相应交换图变化，避免只剩一堆互不相连的对象 |
| `compatible_with_congruence_of_morphisms` | 此处标成假，因而不能仅凭输入态射同余就擅自复用完全相同的具体表示 |

[逻辑蕴含](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/gap/LogicForCAP.gi#L80-L95)还会传播性质。例如已知同构的态射可以推出它是分裂单态和分裂满态。**逻辑蕴含传播性质，方法推导生成可调用程序**，两种产物要分开记账。

另一个容易误读的例子是 [由余核的核构造像嵌入](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/gap/DerivedMethods.gi#L911-L926)。源码过滤条件是预阿贝尔范畴，同时还要求从所选像对象到相应核对象的同构等前件。官网讨论的“可用像嵌入是否为同构来判定满态”涉及更强的结构条件。一个构造可做，不意味着围绕该构造的每条判定规则都成立。

## 3　Derivation Graph（推导图）的精确语义

一条普通规则有一个目标运算、若干同时需要的前件、各前件的使用次数、前件所在范畴的取得方式、范畴过滤条件、额外权重和实现函数。同一个目标允许多个规则。把它画成有向超图很自然，源端是需要同时齐备的一组能力。源码用索引和权重表实现。

- [登记](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/gap/Derivations.gi#L63-L130)会检查若干非法依赖，并比较显式依赖和自动分析。产生警告不等于证明依赖表完整。
- [候选权重](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/gap/Derivations.gi#L384-L425)等于额外权重加上各前件的当前权重乘预计使用次数之和。前件可来自下层范畴。没有可用实现时，该候选权重为无穷。
- [普通规则比较](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/gap/Derivations.gi#L433-L487)先检查适用条件。较小者优先。同权时已有原语优先，普通派生之间按较早登记的规则优先。同权换来源不会再次传播数值变化。
- [Finalize](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/gap/Finalize.gi#L6-L53) 默认触发推导。[安装算法](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/gap/Derivations.gi#L782-L924)先从原语和预编译操作出发，延后写入普通规则，再处理有额外限制的最终规则组，最后安装选出的普通派生。
- 最终规则组会检查须尚不可算的运算集合，按顺序挑第一个满足条件的组。组内实现使用“小于或等于”判断。它和普通规则的同权处理有别。不能把整套流程说成一个无条件的全局最短路径求解器。

### 一次可复核的手算

[纤维积投影的一个实现](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/gap/DerivedMethods.gi#L707-L733)列出六种前件。直积投影算两次、复合算三次、等化子嵌入一次、直积一次、取直积分量一次、纤维积与等化子之间的同构一次。假设每个前件权重为 1，规则额外权重也是 1，则总权重为 **10**。若复合权重改为 3，其余保持不变，总权重是 **16**。若缺同构，只有此候选不可用，仍可检查其他候选。

这些是说明公式的假设值。没有采集运行时间。它们也没有扣除多次使用同一缓存对象所节省的开销。

```text
过程 选择可用实现（当前范畴，操作清单，规则索引）
    用原语与预编译实现初始化当前权重，其他目标标为尚不可算
    对无前件规则和已有原语触发普通推导
    每当普通候选适用且所有前件可用
        按所在范畴查权重，乘使用次数，再加规则自身权重
        按普通规则的比较次序更新当前赢家
        只在数值改变时触发使用这个目标的下游规则
    反复寻找满足正前提和缺失条件的首个最终规则组
        安装符合该组权重条件的实现，并传播数值变化
        没有可安装的组时结束
    安装选中的普通实现，留下推导树供检查
```

[打印推导树](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/gap/Derivations.gi#L530-L605)能解释选用哪条规则。它记录的是结构性来源，无法替代某次执行中实际读到的证据和耗时。

## 4　从具体例子看为什么需要返回映射

**Equalizer（等化子）**。设来源集合为红、绿、蓝、黄四个对象。第一种读数依次是 0、1、1、0，第二种是 0、0、1、1。两种读数相同的只有红和蓝。以从 0 开始的位置编码，骨架有限集只需返回基数 2，嵌入映射还要保留原位置 0 和 2。若另一张表按“蓝、红、蓝”指向来源，唯一的因子映射按“1、0、1”指向等化子。把它接回嵌入，便恢复“2、0、2”。

[实现](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/FinSetsForCAP/gap/SkeletalFinSets.gi#L874-L920)分别求对象、嵌入和泛态射。三个函数中均可见筛选相等位置的逻辑。静态上存在共享中间结果的机会，是否值得缓存仍须计入保留映射、内存与失效成本。

**Pullback（拉回，又称纤维积）**。两边的记录各有一个共同键。先做全部记录的直积，再将两条取键映射送入等化子，就保留了键相同的记录对。两个投影会告诉我们每一对由哪两条记录产生。[通用派生](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/gap/DerivedMethods.gi#L696-L758)还处理选定代表之间的同构和泛态射。工程上可用散列索引直接生成相同记录对，随后必须核对投影、重数及撤证。只比较输出行数不足以证明等价。

## 5　计算规模应当怎样统计

| 固定文件 | 静态计数 | 计数的准确含义 |
| --- | ---: | --- |
| [核心记录](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/gap/MethodRecord.gi) | 301 | 行首具名记录定义 301 处，另核得 301 处输入过滤表 |
| [核心普通推导](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/gap/DerivedMethods.gi) | 183 → 125 | 183 处行首普通登记，按第一个目标操作名去重得到 125 种 |
| [拓扑斯普通推导](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/Toposes/gap/ToposDerivedMethods.gi) | 60 → 53 | 同一计法，有些目标存在多种构造路径 |
| [幺半范畴的一个推导文件](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/MonoidalCategories/gap/MonoidalCategoriesDerivedMethods.gi) | 15 → 9 | 只取这个文件，同包还有其他结构分支 |

可复核的文本计数表达式分别是 `^(\w+) := rec\(` 和 `^AddDerivationToCAP\(\s*(\w+),`，逐行匹配。没有把生成文件、最终规则组、具体范畴安装的原语合在一起。不能把此表相加当成应用程序接口总数，也不能把某条登记当成任意范畴上均可调用的方法。

## 6　惰性求值和编译各解决什么

**Lazy Evaluation（惰性求值）**。[求值入口](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/LazyCategories/gap/LazyCategory.gi#L11-L63)保存一个胞如何由参数生成，需要实值时递归求参数，再调用原运算，同时可以累计求值次数。计数器不包含首次编译、缓存损失、跨进程搬运和撤证的全部成本。

**CompilerForCAP（范畴算法编译器）**。[控制编译边界](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CompilerForCAP/gap/CompilerForCAP.gi#L7-L47)允许停在某范畴或原语，[编译流程](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CompilerForCAP/gap/CompilerForCAP.gi#L235-L370)解析增强语法树，做类型推断、逻辑重写、参数和函数内联、去掉无用绑定、把不变量提到循环外等。[引理入口](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CompilerForCAP/gap/ProofAssistant.gi#L434-L503)支持特定条件下的交互论证。

Fabian Zickgraf 的[博士论文第 6 章](https://dspace-backend.ub.uni-siegen.de/server/api/core/bitstreams/e73a3b7d-05e3-48ef-9c7d-3247cc05ed03/content#page=150)给出一个值得复现的优化。若只需两个重复序列拼接后的长度，可以从“生成序列、拼接、取长度”改成两个整数相加。论文实验中两侧规模各为一亿时，显式元组法 2801 毫秒，整数法记录为 0 毫秒，表示低于当时计时分辨率。各为四亿时，元组法内存不足。该实验排除了包装开销，不能推导出整个 CAP 的加速倍数。

[同一论文备注 6.1.4](https://dspace-backend.ub.uni-siegen.de/server/api/core/bitstreams/e73a3b7d-05e3-48ef-9c7d-3247cc05ed03/content#page=137)明确讨论一般情形下无法保证终止与合流。对持续改进系统而言，新增重写应提供适用域、检查过程、停止条件和反例。若下一步还要查第几个元素来自原序列何处，仅保留长度会丢掉必要区别。[如何在 V21 里验证这种损失](05-递归方法发明的对照实验与研究原文.md)。
