# SageMath 与原生 CAP 的范畴塔逐层复核

[选型总览](00-CAP的生态地位与两年核心选型.md) · [原横向比较](05-范畴计算与数学算法编程生态横向比较.md) · [原生 GAP 选型](03-原生GAP版CAP的核心选型与源码核验.md) · [真实控制验收](07-从公开动作证据到两年选型裁决.md)

台北时间 2026 年 12 月 24 日，星期四。研究对象为 SageMath 主仓，以及 Groups, Algorithms, Programming（群、算法与编程，GAP）原生的 Categories, Algorithms, Programming（范畴、算法与编程，CAP）和 CategoricalTowers（范畴塔）。Julia 转译包不计入原生能力。

**结论**　撤回把 SageMath 列为原生 CAP 在通用范畴塔方向的同级候选。双方能在特定数学问题上做同一件事，最清楚的例子是求线性箭图表示间的全部态射。对 V21 更有区分力的要求是，改变取值范畴、加入关系或给定基对象后，系统能否构造下一层范畴，重建可用运算，并在上层继续求解。原生 CAP 对这条递归构造链有具体实例。SageMath 在具体代数、拓扑及公理驱动的方法复用上有很强的实例。本次未找到 Sage 主仓独立完成上述整条链的证据。

## 上次究竟比较了多少

按[原始文档快照](https://github.com/zdx3578/TddESCat/tree/b91ce43c1b201ddc7794c2dd2dfc80036b755973/docs/changelog/2026-12-24-V21自主发现与递归改进/CAP两年技术选型)第 05 至 07 篇的 GitHub 固定版本链接去重。下表的文件数只衡量证据可追溯性，同一文件里可以有多个算法。

| 核查口径 | SageMath 主仓 | 原生 CAP 与范畴塔 |
|---|---|---|
| 上轮横向报告可复核的引用 | 2 个范畴实现文件，分别涉及共同结构、公理闭包。另查过 category.py，原报告未引用 | 5 个实现文件和 1 个编译器说明文件，限 CAP_project 与 CategoricalTowers 两仓 |
| 本篇直接定位到代码行的证据 | 28 个不同源码文件，范畴目录 20，结构与转换 2，箭图 3，拓扑 2，表达式编译 1 | 9 个包中 17 个实现文件和 4 个示例文件。按路径去重，预编译产物算实现 |
| 两端在本地执行同一份输入并核对全部输出 | 0 组 | 0 组 |

原报告中的 37 个仓库、89 个文件属于整次横查，含项目本身、说明和清单。不能拿这个数来回答 SageMath 深入比较了多少模块。下文按七个具体问题给证据。**只有第一项追到两边同一数学约束的求解过程**。其余是功能边界对照，各自示例的输入往往不同。第三方工程另计。

## 一　同一张箭图的相容映射，两边求的是什么

Quiver Representation（箭图表示）给每个顶点一个向量空间、每条箭一个线性映射。Natural Transformation（自然变换）在这个例子里给每个顶点一个比较映射。对每条箭，先沿原表示的箭再做终点比较，必须等于先做起点比较再沿目标表示的箭。所有箭共享同一组顶点比较映射。

### 一道能人工验算的题

在有理数域上取两个顶点和两条同向平行箭。原表示在起点维数为零，终点维数为一。目标表示在起点维数为一，终点维数为二，两条箭分别把起点的单位向量送到两个基向量。起点比较只有零映射，终点比较可任取一个二维向量。两条交换方块都自动成立，故**态射空间维数为 2**。这对应 SageMath [示例中的终点单表示到起点投射表示](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/quivers/homspace.py#L51-L59)。[箭图表示说明](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/quivers/representation.py#L229-L245)说明这些对象的构造。

更严格的反例让两端表示的每个顶点都变成一维。原表示的两条箭均为恒等，目标表示的第一条是恒等，第二条是零。第一条约束使两个比较标量相等，第二条强制终点标量为零，所以维数是 **0**。若丢掉第二条箭，或让两条箭各自找一套顶点对应，就会错。将目标第二条也改成恒等，维数应为 **1**。这三个预期值是数学推导，首题另有 Sage 上游示例。这里把两边的算法统一到这三个数学问题上，未声称两边的上游示例输入相同。

| 步骤 | SageMath 的专用算法 | 原生 CAP 的构造路径 |
|---|---|---|
| 输入条件 | [检查箭图和基环一致](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/quivers/homspace.py#L99-L142)，为各顶点分配矩阵未知数 | [FunctorCategory](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/gap/FunctorCategories.gi#L620-L700) 对支持的对象有限源范畴取反范畴，再构造预层。该入口会拒绝不符合条件的源 |
| 汇总所有箭的约束 | [逐箭写入系数矩阵并求核](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/quivers/homspace.py#L142-L173)。同一顶点在不同箭中复用同一块未知数 | [AuxiliaryMorphism](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/gap/HomStructure.gi#L157-L243) 的定义域是逐对象同态对象的直和，余域逐生成箭取直和。两条复合取差，自环的两项落入同一块 |
| 得到解并继续使用 | [逐顶点求核、像和余核](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/quivers/morphism.py#L942-L1023)。[Auslander–Reiten 平移](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/quivers/representation.py#L2578-L2612)组合投射覆盖、核、嵌入、代数对偶、余核与线性对偶，输出仍为箭图表示 | [在阿贝尔同态取值范畴中求核并转换态射](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/gap/HomStructure.gi#L245-L331)。[CatReps 示例](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/CatReps/examples/CategoryOfRepresentations.g#L23-L51)对另一个带关系的具体范畴报告 66 个原始运算、390 个派生运算。这两个数只属于该示例 |

### 改变取值范畴，区别才明显

Homomorphism Structure（同态结构）把一对对象之间的态射组织成另一个范畴里的对象，例如集合或向量空间。[预层构造器检查所需运算](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/gap/PreSheaves.gi#L1865-L1891)。以下三处是源码中的条件安装分支，条件有重叠。未追踪具体运行时的最终分派。

| 条件 | 选择的数学表达 | 为什么适用 |
|---|---|---|
| 已具备同态结构，且其取值范畴能做有限极限 | [构造相容图式](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/gap/HomStructure.gi#L100-L154)，对图式取极限 | 把每个顶点的选择和每条箭的相容条件一起求解 |
| 上述条件下，预层取值与同态取值均为骨架有限集 | [直积和等化子](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/gap/PreSheaves.gi#L2053-L2068)，用[余米田构造](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/gap/HomStructure.gi#L27-L43)组织约束 | 从所有分量组合中保留两种复合相等者，集合映射无需定义减法 |
| 同态取值范畴已知是阿贝尔范畴 | [安装求核实现](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/gap/PreSheaves.gi#L2173-L2178) | 两种复合可以相减，两者相等即差为零 |

同一自然性条件可有不同求法。这是 V21 值得复用的部分。在线性问题上，Sage 的矩阵实现可直接作为独立参照。对任意集合上的作用，先证明线性化保留所问的区别，否则不能直接搬用矩阵算法。

## 二　能否把计算结果当作下一层的构造参数

Subobject Classifier（子对象分类器）把选取子对象的问题变成求一个指向分类器的态射。给定子对象嵌入，有唯一的分类态射。反过来，沿真值态射拉回这个分类态射，就能在同构意义下恢复原来的子对象。检验这一点需要检查映射和交换性，只数顶点、箭头还不够。

### 逐层复原原生 CAP 的官方例子

| 构造 | 实际做了什么 | 可以核对的结果 |
|---|---|---|
| 骨架有限集 | [以二元素集合为分类器](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/FinSetsForCAP/gap/SkeletalFinSets.gi#L1262-L1282)，按是否在单射的像中构造特征映射 | 具体集合的成员归属有两个值 |
| 有限有向多重图 | [两个平行生成箭头](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FiniteCocompletions/gap/PairOfParallelArrowsCategory.gi#L8-L9)定义索引形状。[路径范畴与数据表](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/gap/CategoryOfQuivers.gi#L121-L157)经[有限余完备化](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/gap/FiniteCocompletion.gi#L25-L56)得到有限集值预层。反变后得到源、靶两个函数 | [重解释并完成运算安装](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/gap/CategoryOfQuivers.gi#L225-L268)，顶点集和箭头集成为可直接操作的数据 |
| 预层的分类器 | [核对同态结构的取值和分类器能力](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/gap/PreSheaves.gi#L2202-L2208)。[筛构造](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/gap/PreSheaves.gi#L875-L910)调用[有限索引上的封闭性计算](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FpCategories/gap/Tools.gi#L1015-L1085)。这里的筛是一组指向同一对象、对预复合封闭的态射 | [两顶点、五箭头](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/examples/FinQuivers.g#L170-L181)。对仅有一条非自环箭的标准图，指向分类器的态射数和子对象数均为 5 |
| 装饰图 | 把刚算出的分类器当作装饰基图。[取切片范畴并重解释](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/gap/CategoryOfDecoratedQuivers.gi#L119-L215)。对象带一个到基图的映射，[态射还要与基图映射组成交换三角形](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/SliceCategories/gap/SliceCategory.gi#L258-L297) | [可求终对象、构造子对象、检查装饰图良定义](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/examples/DecoratedFinQuivers.g#L10-L47)。两条平行自环有不同编号，取子对象时均被保留 |
| 再求分类器 | [底层分类器与基图作直积，取投向基图的第二投影](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/SliceCategories/gap/SliceCategory.gi#L672-L722)。这个投影本身正是切片范畴的对象 | [同名运算在上一层给出四个顶点、二十五条箭头](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/examples/DecoratedFinQuivers.g#L48-L60)，每个元素保留装饰和端点 |

顶点位置只有恒等态射，筛分为空和全两种。箭头位置有两个端点生成箭和恒等态射。筛不含恒等时可任选两个端点，得到 4 种。含恒等时必须包含两个端点，增加 1 种。因此分类器有 5 条箭，其中两条拥有相同的两端。它们区分“两端入选但边未入选”和“两端与边均入选”。

装饰基图恰好也是这张分类器图。图的直积逐顶点集与箭头集计算，故得到 2 × 2 个顶点及 5 × 5 条箭。**25 来自装饰和归属的配对，不能解读成 25 份独立证据。** 换成仅有一个顶点和一个自环的终图作基图，预测会恢复两顶点五箭头。换成两个顶点一条箭的基图，预测为四顶点五箭头。后两项是推论，适合作为独立校验。

```mermaid
flowchart TD
  shape["两个平行生成箭"] --> presheaf["有限集值预层"]
  finsets["骨架有限集"] --> presheaf
  presheaf --> quivers["有限箭图范畴"]
  quivers --> classifier["分类器图含两顶点五条箭"]
  quivers --> slice["以基图为参数的切片"]
  classifier -->|用作装饰基图| slice
  slice --> decorated["装饰有限箭图范畴"]
  classifier -->|与基图做直积| projection["投向基图的第二投影"]
  decorated -->|再求分类器| projection
  projection --> answer["四个顶点二十五条箭"]
  classDef input fill:#DBEAFE,stroke:#2563EB,color:#172554
  classDef constructed fill:#EDE9FE,stroke:#7C3AED,color:#4C1D95
  classDef result fill:#DCFCE7,stroke:#16A34A,color:#14532D
  class shape,finsets input
  class presheaf,quivers,slice,decorated constructed
  class classifier,projection,answer result
```

注意三处容易高估 CAP 的地方。

- **新表示不等于新数学层。** [ReinterpretationOfCategory](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CAP/gap/ReinterpretationOfCategory.gi#L129-L155) 能只转装原始运算，换接口后再完成方法安装。本例真正改变对象与态射语义的是预层和切片。包装、重命名及预编译没有增加数学高度。
- **分类器对象与分类态射需要不同前件。** 上述切片实现先检查底层能否计算分类器和积投影。得到分类态射还需要底层能计算给定分类器的分类态射和指向给定直积的泛态射。缺少后者时，前一个检查通过不足以承诺能完成恢复闭环。
- **切片分类器是显式写好的条件安装。** 真正通过普通推导登记的是[子对象枚举](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/Toposes/gap/ToposDerivedMethods.gi#L1410-L1426)，它列出到分类器的态射，再逐个[沿真态射作拉回](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/Toposes/gap/ToposDerivedMethods.gi#L244-L265)。未据此推断 CAP 自动发现了筛、切片公式或新数学定理。

### SageMath 中容易认错的三个入口

| 入口 | 实际输出 | 与上题的距离 |
|---|---|---|
| [Sets().Subobjects()](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/categories/sets_cat.py#L521-L568) | 带指定嵌入的对象所属的范畴，调用者负责核实构造良定义 | 单独调用不返回某张图的全部子对象、分类器或分类态射 |
| [Graphs()](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/categories/graphs.py#L19-L71) | 此处的父范畴是单纯复形，提供顶点、边等方法 | 不能从这个入口推断它就是带平行箭的有限有向图预层范畴。Sage 其他目录另有有向多重图 |
| [箭图表示的同态空间](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/quivers/homspace.py#L99-L110) | 给定同一张箭图，在相同基环上比较两份线性表示 | 第一题的箭图充当索引形状。第二题的箭图本身是变化中的对象。改变角色会改变可接受的态射 |

这里的否定结论限于所核查的原生接口。能在 Sage 中用集合、字典和函数手写这道题，仍需另外说明下一层的对象、态射、分类器和方法推导分别由哪一套通用设施提供。

## 三　SageMath 自身能不能搭建真正的范畴塔

**可以，且有可执行算法。** 要区分以下三件事。

1. **构造新的范畴。** [有理数域上的带基代数先分次，再取带符号张量积范畴](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/categories/graded_algebras.py#L52-L84)。[构造入口](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/categories/covariant_functorial_construction.py#L391-L422)优先找已定义的嵌套范畴，否则[沿父范畴递归收集可用结构](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/categories/covariant_functorial_construction.py#L524-L591)。[动态合成方法类](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/categories/category.py#L1597-L1623)后，[基乘法](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/categories/graded_algebras_with_basis.py#L178-L258)对各因子相乘，再根据需要交换次序的齐次因子的次数积之和确定符号。两个奇次因子交叉就会引入负号。另一个模 3 的 Steenrod 代数示例给出特定元素的余乘积平方为零。此处有明确的高层运算。
2. **在范畴之间反复应用构造函子。** [复合构造函子示例](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/categories/pushout.py#L416-L503)交替作分式域、多项式环、分式域、多项式环，并将环自同态一同提升。[construction_tower](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/categories/pushout.py#L4706-L4742)从对象逆向拆出其构造历史。这是实在的四次构造，不能仅据调用次数推断每次都产生一个新的通用算法环境。
3. **已有结构可以被识别和化简。** [对张量积范畴再取张量积范畴](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/categories/tensor.py#L86-L98)按结合性返回自身。类似地，[商对象范畴的父范畴](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/categories/quotients.py#L24-L63)表达商对象仍具有哪些结构。CAP 的[路径范畴按关系取商](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/examples/PreSheavesOfPathCategories.g#L35-L45)改变允许的路径相等关系。二者对“商”的处理不能按方法名配对。

SageMath 的本领还体现在 Hom-set（态射集）能继续获得代数结构。[所属范畴的推算](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/categories/homsets.py#L94-L120)与[元素和态射方法的合成](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/categories/homset.py#L1039-L1073)配合。[模之间的零态射与自同态代数结构](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/categories/modules.py#L722-L833)在有限维带基情形接上[矩阵的特征多项式和行列式](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/categories/finite_dimensional_modules_with_basis.py#L890-L952)。这条链值得直接借鉴。

## 四　泛性质是否真的给出可复用的态射

Universal Property（泛性质）要求任何相容的输入映射族通过指定对象唯一分解。只构造一个对象或给出一个大小相等的集合，无法验证这个要求。

- **SageMath 有具体的泛构造。** Simplicial Set（单纯集）本身是一类预层。[等化子和余等化子](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/topology/simplicial_set_morphism.py#L974-L1082)分别通过拉回和推出得到。[拉回的泛态射](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/topology/simplicial_set_constructions.py#L653-L706)检查映射个数、共同定义域和复合相容性，再构造诱导映射。[推出的泛态射](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/topology/simplicial_set_constructions.py#L1613-L1677)检查共同余域与相容性，再把数据拼起来。这是特定预层范畴中可实际调用的算法。源码检查相容并构造候选，唯一性来自数学构造。
- **同一软件里 pushout 一词有不同用途。** [共同计算载体的选择](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/categories/pushout.py#L4470-L4516)根据构造顺序、合并、交换规则处理基扩张，无法消歧时可报错。[类型强制系统](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/structure/coerce.pyx#L1705-L1735)再确认两侧都有转换映射。这个入口的调用契约和上面的单纯集推出不同。
- **原生 CAP 把可用前件暴露给其它范畴。** 例如[从直积、等化嵌入及表示同构得到纤维积投影](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CAP/gap/DerivedMethods.gi#L696-L735)。相应运算在新范畴中可用且规则适用时，才有条件重用。此处没有比较两边在同一个单纯集上的速度或算法覆盖。
- **对象成功不能代替态射成功。** Sage 的 [HomologyFunctor（同调函子）](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/categories/chain_complexes.py#L238-L267)要先把同调类提升为代表元，施加链态射，再取同调类。缺少提升或取类能力时，单有同调对象不足以完成这一步。切片分类器也有同样的检查责任。

## 五　加入一个条件后，算法怎样变化

Axiom Closure（公理闭包）处理已登记数学知识的逻辑后果。它很适合 V21 保留共同性质，但观测样本本身不自动构成公理。

| 具体问题 | 从实现能确认的逻辑 | 对 V21 的后果与处理 |
|---|---|---|
| 不同输入能共享哪些计算 | [按输入所属范畴找共同结构](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/categories/covariant_functorial_construction.py#L133-L200)，[示例中两类代数与群的共同结构是幺半群](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/categories/category.py#L1983-L2005) | 只把共同约束声明为可复用。区分未登记、尚未验证、已经反驳 |
| 新性质会不会唤醒旧条件 | [带公理范畴的父范畴构造](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/categories/category_with_axiom.py#L2151-L2195)和[待处理公理集合](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/categories/category_cy_helper.pyx#L156-L210)会传播新条件。[半群同时加入单位与逆](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/categories/category.py#L2154-L2195)会迭代至稳定，单独声明逆不足以得到群 | 条件后来满足时重新检查相关候选。证据撤销需另建反向依赖 |
| 一条性质能否推广到全类 | [Maschke’s Theorem（马施克定理）的两级处理](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/categories/finite_groups.py#L183-L252)在特征零域上给整个有限群代数类半单性。在正特征域上逐个核实特征不整除群阶。四阶循环群分别在特征 5 与 2 上得到不同判断 | 共同移动的若干样本只支持当前对象假设。局部通过不能自动升级为所有同色区域的规律 |
| 新关系是否排除旧模型 | [路径范畴的预层示例](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/examples/PreSheavesOfPathCategories.g#L15-L65)对两个自环增加交换关系。原置换在无此关系时成立，加入后良定义检查失败，换成同一置换及其平方后通过。线性化索引并改用有理数行模后，矩阵例也给出一次失败和一次成功 | 加入关系后重验旧表示并留存反例。换值域时也要说明索引如何变换，不得假设简单更换类型即可 |

Sage 也有从局部原语推出高层算法的实例。[群代数在基上取群逆](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/categories/group_algebras.py#L240-L263)，[Hopf Algebra（霍普夫代数）的对极映射实现](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/categories/hopf_algebras_with_basis.py#L194-L280)将基上的运算线性延拓为态射，并提供反乘法和左右卷积恒等式的样例验证。这里有专门的前件、实现和验证方法。它足以推翻“Sage 只有分类标签”的说法。

## 六　代价到底在选择什么

| 机制 | 代价作用的对象 | 实现边界 |
|---|---|---|
| SageMath Coercion（类型强制转换） | [映射的默认代价](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/categories/map.pyx#L145-L155)在两端均精确时为 10，否则为 10000，[复合映射代价相加](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/categories/map.pyx#L1553-L1570) | [这段注册路径搜索](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/structure/parent.pyx#L2365-L2424)优先处理显式映射，搜索参数为 1，找到首条可用注册路径并与已有候选比较后即可返回。不能外推成全局最低代价 |
| CAP Derivation Graph（方法推导图） | [目标运算的候选方法权重](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CAP/gap/Derivations.gi#L384-L426)等于额外权重加各前件权重与登记使用次数乘积之和。还可通过规则指定的方式取得另一范畴的前件权重 | [检查适用性并比较候选](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CAP/gap/Derivations.gi#L435-L474)，不可用前件会阻断该规则。代价改变时触发下游推导。选择的是实现，权重不等于实测时间 |

直接反例来自第二节。子对象枚举规则把“由分类态射还原子对象”的乘数登记为 2，但方法体对枚举到的每个分类态射逐个还原。标准单箭图有 5 个分类态射。依该方法体展开将做 5 次还原。即使改用具有相同数学结果的预编译方法，也需独立记录实际工作量。

## 七　编译器是否知道正在编译哪一个范畴

SageMath 的 [fast_callable](https://github.com/sagemath/sage/blob/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/ext/fast_callable.pyx#L2014-L2067)能把表达式中的常数、参数和调用编成求值指令。这里只能确认这个编译入口面向表达式。原生 CAP 的 [CapJitPrecompileCategory](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CompilerForCAP/gap/PrecompileCategory.gi#L6-L46)直接取得范畴构造器及参数，先禁用已有预编译代码构造范畴，再[按运算编译增强语法树](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CompilerForCAP/gap/PrecompileCategory.gi#L132-L155)。[编译变换](https://github.com/homalg-project/CAP_project/blob/a6563adbd400912e4ab29ad100403e350639f9f4/CompilerForCAP/gap/CompilerForCAP.gi#L985-L1022)会内联、外提、消除重复表达式并检查类型。该处另一个昂贵循环操作提取调用处于注释状态，故不据函数名声称它在这条路径必然执行。

### 用上游图例检验“能编译就够了”的假设

[上游三顶点五箭图](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/examples/FinQuivers.g#L24-L29)有从顶点 0 指向 1 的两条平行箭，1 与 2 之间各一个方向的箭，还有 2 上的一条自环。[指定的预编译外部态射枚举实现](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/gap/precompiled_categories/FinQuiversPrecompiled.gi#L683-L826)形成分量选择的乘积范围再筛选相容性。把目标设为两顶点五箭头的分类器，初始索引范围大小为 2³ × 5⁵ = 25,000。这个数是该函数在指定输入上的代码推算，不能当作内存中同时存在的对象数或实测耗时。

只求子对象数时，可先选顶点子集，两端都已选的每条箭再独立决定是否保留。每个子图有唯一的顶点子集和箭头编号子集，反过来每个符合端点条件的选择也给出一个子图。因此每组贡献等于 2 的可选箭头数次方。

| 入选顶点 | 空集 | 仅 0 | 仅 1 | 仅 2 | 0 与 1 | 0 与 2 | 1 与 2 | 全部 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 可选箭头 | 0 | 0 | 0 | 1 | 2 | 1 | 3 | 5 |
| 子图数 | 1 | 1 | 1 | 2 | 4 | 2 | 8 | 32 |

合计 **51**。25,000 是候选映射数，51 是相容子对象数，二者之比没有运行时间意义。若需要所有嵌入，仍须生成并保存每个见证。[普通图](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/gap/CategoryOfQuivers.gi#L293-L317)和[装饰图](https://github.com/homalg-project/CategoricalTowers/blob/6e7e1c902bcd75efe63cad092bd37198bbde2456/FunctorCategories/gap/CategoryOfDecoratedQuivers.gi#L266-L307)按箭头编号处理重复并补齐端点。平行箭同源同靶仍是不同元素。不能用端点对替代编号。

```text
按用途求子图（顶点和箭头均有独立编号的有限有向多重图，所需输出）
    依次选择每个顶点子集
        保留两端均在子集中的全部原始箭头编号
        若只请求数量
            累加二的可用箭头数次方
        若请求全部嵌入
            逐个枚举可用箭头编号子集
            返回顶点与箭头的原始编号映射，逐项复核端点和装饰
    汇总所请求的结果以及实际访问、物化和验证次数
```

此优化只对这里的有限有向多重图及相应固定基图装饰成立。若子对象还需满足额外闭包、确定性或因果约束，箭头选择可能相互依赖，独立乘法原理失效。即使只数数量，枚举所有顶点子集仍会指数增长。

## 实现归属和未发现项的证据范围

### 主仓与扩展必须分开

第三方 [sage-categories](https://github.com/dzackgarza/sage-categories/blob/ceedcd85f9977d0bbb5bf872a31d705692b4cedd/README.md#L1-L8) 明示接口尚未稳定。它有[从积与等化子构造极限及其对偶](https://github.com/dzackgarza/sage-categories/blob/ceedcd85f9977d0bbb5bf872a31d705692b4cedd/src/sage_categories/cat/limit_basis.py#L266-L321)和[以逗号范畴和余极限求左 Kan 扩张](https://github.com/dzackgarza/sage-categories/blob/ceedcd85f9977d0bbb5bf872a31d705692b4cedd/src/sage_categories/cat/kan.py#L84-L108)的自身算法，也有跨引擎调用。

- [单箭头形状的箭范畴](https://github.com/dzackgarza/sage-categories/blob/ceedcd85f9977d0bbb5bf872a31d705692b4cedd/src/sage_categories/engines/functor_categories.py#L16-L47)通过 libgap 调用 FunctorCategory 和 MorphismsOfExternalHom。不能将此处扩展为对任意索引的完整实现。
- [有限集合上的极限与余极限](https://github.com/dzackgarza/sage-categories/blob/ceedcd85f9977d0bbb5bf872a31d705692b4cedd/src/sage_categories/engines/category_limits.py#L65-L90)调用 GAP 的 Limit 和 Colimit。
- [从赋值取自然变换分量](https://github.com/dzackgarza/sage-categories/blob/ceedcd85f9977d0bbb5bf872a31d705692b4cedd/src/sage_categories/cat/functors.py#L501-L510)调用 Catlab，再检查分量的所属态射类型。

这个实例说明前端语言、通用算法实现者与底层计算引擎可能不同。评估独立验证时，两个入口若最终调用同一个 CAP 运算，只能证明接口对接，不足以作为两份独立的数学实现。

### 可复查的范围和限制

| 来源 | 取样及核查方式 |
|---|---|
| [SageMath 主仓](https://github.com/sagemath/sage/tree/592a6a7341d3063dfc135deed2946b029a629eb5/src/sage/categories) | 固定提交 `592a6a7341`。递归取 categories 目录下全部 236 个 Python 与 Cython 实现文件（.py 和 .pyx，含 34 个 examples 文件），逐份核对字节数，做文本检索。另查目录外的结构转换、箭图、单纯集和表达式编译。正文引用的 20 个目录内文件已包含在 236 个中 |
| [CAP_project](https://github.com/homalg-project/CAP_project/tree/a6563adbd400912e4ab29ad100403e350639f9f4) | 固定提交 `a6563adbd4`。正文直接引用 CAP、FinSetsForCAP、Toposes、CompilerForCAP 四包 |
| [CategoricalTowers](https://github.com/homalg-project/CategoricalTowers/tree/6e7e1c902bcd75efe63cad092bd37198bbde2456) | 固定提交 `6e7e1c902b`。正文直接引用 FpCategories、FiniteCocompletions、FunctorCategories、SliceCategories、CatReps 五包 |
| [第三方实现](https://github.com/dzackgarza/sage-categories/tree/ceedcd85f9977d0bbb5bf872a31d705692b4cedd) | 固定提交 `ceedcd85f9`。独立列出 5 个源码文件和 1 份说明，不计入双方主仓 |

复核检索时忽略大小写，允许词间有空白或下划线。在上述 236 个文件中，subobject classifier、slice category 或复数、presheaf、natural transformation 四组字面模式均未命中。functor category 或复数命中 18 个文件，匹配文本为 `_functor_category` 或 `functor_category`。它们在所查构造中用于定位结构名称，例如 Homsets。文本检索可能遗漏其它命名、动态拼装和目录外实现。第一节和第四节已有两组目录外成例，故这里不作全生态不存在的断言。

[原生 CAP 装饰图手册](https://homalg-project.github.io/CategoricalTowers/FunctorCategories/doc/chap8_mj.html)列出实值例子。[上游稳定版作业](https://github.com/homalg-project/CategoricalTowers/actions/runs/51317247764/job/158535056231)和[开发版作业](https://github.com/homalg-project/CategoricalTowers/actions/runs/51317247764/job/158535056287)的范畴塔提交与本文一致，结果均成功。日志含装饰图笔记本转换条目，不能单凭条目断言每个 GAP 输出在指定依赖快照下均经逐值比对。本文没有在本机安装、运行两套系统或复现上游持续集成，亦没有据不同项目的测试数量排名。版本间互操作、实际分派与性能仍待同机核验。

## 两年选型要保留的可证伪条件

**当前决定**　对可执行范畴的递归构造、通用方法推导和范畴专门化，首先研究原生 GAP CAP。SageMath 用于独立线性计算、特定拓扑构造和类级与实例级条件的对照。V21 当前在线通路延续既有实现。没有本次证据要求更换主运行时，也没有依据认定这两套软件具备从真实动作反例自主发明新规则的完整能力。

| 验收问题 | 准备什么与检查什么 | 什么结果会改变判断 |
|---|---|---|
| 同题求解能否互证 | 用第一节的三组平行箭输入。核对维数 2、0、1。把每个解代回全部交换方块，并比较两侧解空间是否相等。换基后不要求基向量逐项相同 | 若两侧不一致，先排查箭头方向、基环及行列约定。未解决前不能互作验证器 |
| 构造器能否重用 | 对第二节三种基图再求分类器。逐个核对投影和端点，对小图枚举全部子图，检查分类再拉回能否恢复同一嵌入的像。保留同端点不同编号的平行箭 | 若 Sage 主仓或独立扩展可在替换基图后复用同一实现，且可暴露前件和运算来源，就上调相应方向的优先级。须注明有无调用 CAP |
| 代价与执行能否分开 | 同一份图分别只求数量、请求每个嵌入、请求分类态射。先核对所求输出，再分开记录首次构造与编译时间、重复时间、峰值内存、生成候选、实际还原次数和跨语言转换 | 若只在计数任务获益，只启用计数专用算法。对请求嵌入或证据的任务，不得用相同数值代替完整见证 |
| 对真实控制有无价值 | 在原生环境，按[既有公开动作复核方案](07-从公开动作证据到两年选型裁决.md)使用同一批公开回执，先比较同一输入的预测与关系保持，再独立核验真实干预。每种动作分开统计总尝试、可判定次数、正确预测、反例和撤销后的重算。不可判定单列 | 单独提升数学覆盖不足以切换在线核心。还要看到动作、对象、上下文与效果的追踪成立，且实际控制收益能覆盖构造、编译、转换和维护成本 |

对 V21 的最小算法改动建议为**先明确需要保留的见证，再按结构选择实现**。同一动作差分若当前只用于计数，数量已足够。若要认定两次差分具有同一机制，需要所有相关关系共用一份成员对应，并验证动作后的组合效果。保留原始具体模式，未区分的身份保持未定。新反例出现时只撤销依赖该假设的推论。CAP 提供可尝试的计算构造，SageMath 提供一些独立的专门算法，真实因果证据仍由交互给出。

本次仅更正文档与研究优先级。没有修改生产代码，没有运行游戏，没有新增关于动作覆盖、因果稳定性、控制成功率或通关的结论。
