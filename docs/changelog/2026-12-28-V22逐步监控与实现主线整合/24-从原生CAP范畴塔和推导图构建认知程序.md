# 从原生 CAP 范畴塔和推导图构建认知程序

台北时间 2026 年 12 月 28 日，星期一。[统一总图](23-七层架构与八类范畴运算的统一实施总图.md) · [独立复算](25-从公开轨迹生成有限范畴与新运算的复算.md) · [本地实施](26-由反例扩展结构与运算的两项实施验收.md)。本文把实现 [50cef03e](https://github.com/zdx3578/TddESCat/commit/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415)、上游实际可用机制与下一轮拟新增工作分开。全部 GAP 片段为按源码核对的待运行试验，不能计为原生测试通过。

## 一、版本与原生能力边界

- [v22_public25.toml 13–17](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/config/v22_public25.toml#L13-L17) 固定 GAP 4.16.1、CAP 2026.12-24、FinSetsForCAP 2026.12-05。上游同版本源码见 [PackageInfo.g 11–14](https://github.com/homalg-project/CAP_project/blob/aacacb903e1cf3ac56b36027dfcf90d50a9db945/CAP/PackageInfo.g#L11-L14) 和 [PackageInfo.g 11–15](https://github.com/homalg-project/CAP_project/blob/aacacb903e1cf3ac56b36027dfcf90d50a9db945/FinSetsForCAP/PackageInfo.g#L11-L15)。本次也对照了[上游 CAP 2026.12-26](https://github.com/homalg-project/CAP_project/blob/ce6597e8fdf7a4713a97cf2d52b12bc9e7ff871a/CAP/PackageInfo.g#L13)。两快照的推导引擎、手写推导、编译器用法、有限集复合示例、关系范畴这五份文件逐字相同。版本号相符不能代替对实际运行制品的核验。
- [v22_cap_extensions.json 1–61](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/config/v22_cap_extensions.json#L1-L61) 有 12 个扩展包记录，含 CompilerForCAP、LazyCategories、ToolsForCategoricalTowers。没有列入 FunctorCategories 的完整闭包。参照 [PackageInfo.g 86–107](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FunctorCategories/PackageInfo.g#L86-L107) 核 FpCategories、PresheafCategories、FiniteCocompletions、SubcategoriesForCAP 等及传递依赖。按 [v22_cap_extensions.py 43–94](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/scripts/v22_cap_extensions.py#L43-L94) 在配置文件固定制品与目录摘要，纳入构建身份。新依赖先在独立进程加载，失败就记录缺口，不能把本地仿制结果登记成原生结果。
- [CAP 生态包目录](https://homalg-project.github.io/docs/CAP_project-based/)和 [2026 年计算范畴论专题](https://github.com/homalg-project/cct-icms-2026/blob/gh-pages/program.md) 包括范畴重建模和 Julia 转译探索。工程上保留一个数学判定来源，Julia 管理公开事务，GAP 组织有限搜索与构造，CAP 交付实际范畴上的态射与见证。选择 Julia 生成代码或原生专算须通过同一对照，不建立第二套真值系统。

## 二、哪些东西能够自动推出

| 问题 | 已有机制和边界 | 交给下一步的东西 |
|---|---|---|
| 有了这些输入，项目里哪个生产者能产出结果 | [ComputeCapabilities.jl 61–89](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ComputeCapabilities.jl#L61-L89)、[ComputeCapabilities.jl 143–225](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ComputeCapabilities.jl#L143-L225) 和 [Transactions.gi 820–859](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Transactions.gi#L820-L859)。从所求结果逆向切片，原生按输入可得性启用生产者，同一输出先到者占位，可固定替代后重求。它不负责证明所有路径同义或成本最优 | 可执行步骤、依赖、选中与未选原因。强用途须先通过语义匹配 |
| 给定一个范畴性质，应提供哪些运算 | [ConstructiveCategoriesRecord.gi 8–14](https://github.com/homalg-project/CAP_project/blob/aacacb903e1cf3ac56b36027dfcf90d50a9db945/CAP/gap/ConstructiveCategoriesRecord.gi#L8-L14)、[ConstructiveCategoriesRecord.gi 113–120](https://github.com/homalg-project/CAP_project/blob/aacacb903e1cf3ac56b36027dfcf90d50a9db945/CAP/gap/ConstructiveCategoriesRecord.gi#L113-L120) 与 [CAP.gi 658–777](https://github.com/homalg-project/CAP_project/blob/aacacb903e1cf3ac56b36027dfcf90d50a9db945/CAP/gap/CAP.gi#L658-L777)。以有等化子的范畴为例，需要五种基本运算和等化子、嵌入、泛态射 | 调 `ListOfDefiningOperations` 展开清单，再查 `MissingOperationsForConstructivenessOfCategory`。仅对已登记性质调用。缺项为空只证明接口已装 |
| 已登记运算能否从其他运算实现 | [Derivations.gi 29–130](https://github.com/homalg-project/CAP_project/blob/aacacb903e1cf3ac56b36027dfcf90d50a9db945/CAP/gap/Derivations.gi#L29-L130)、[Derivations.gi 201–328](https://github.com/homalg-project/CAP_project/blob/aacacb903e1cf3ac56b36027dfcf90d50a9db945/CAP/gap/Derivations.gi#L201-L328)。检查操作签名、函数元数、前提及跨范畴依赖。推导必须有算法体。自动分析依赖的警告不能充当定理 | 依据目标、适用范畴、前提和具体函数建推导图。保留原始依赖与最后所选推导 |
| 怎样从另一个算法生成新算法 | [DerivedMethods.gi 696–704](https://github.com/homalg-project/CAP_project/blob/aacacb903e1cf3ac56b36027dfcf90d50a9db945/CAP/gap/DerivedMethods.gi#L696-L704) 的拉回算法经 [generate_opposite_derivations.tst 124–304](https://github.com/homalg-project/CAP_project/blob/aacacb903e1cf3ac56b36027dfcf90d50a9db945/CAP/tst/generate_opposite_derivations.tst#L124-L304) 与 [generate_opposite_derivations.tst 307–498](https://github.com/homalg-project/CAP_project/blob/aacacb903e1cf3ac56b36027dfcf90d50a9db945/CAP/tst/generate_opposite_derivations.tst#L307-L498) 的对偶处理产生 [DerivedMethods.autogen.gi 1196–1206](https://github.com/homalg-project/CAP_project/blob/aacacb903e1cf3ac56b36027dfcf90d50a9db945/CAP/gap/DerivedMethods.autogen.gi#L1196-L1206) 中的推出算法 | 自动生成的是已声明目标的实现。需要对偶数据、输入顺序和范畴条件。没有对偶、跨范畴依赖、安装回调等情况要按生成器的适用条件筛掉 |
| 使用者没说、生产者也没读的一条关系是否必需 | 以上入口没有独立的世界真值来源。关系来自构建原件、用途、合法上下文及真实反例 | 由[需求反传与反例搜索](26-由反例扩展结构与运算的两项实施验收.md)提出候选，CAP 求可保持性、联立解、因子和反例。观察不够时请求辨识 |
| 能否发现尚未登记的新结构 | 可以用已知构造器生成新的有限实例、图式、合成表和归纳程序。更高一层须另写以构造器为搜索对象的生成算法 | 先交出可独立否证的构造、定律、适用域、反向解释与新消费者。不得把表中一个新名字当作发现 |

### 按用途联接三张图

```mermaid
flowchart TD
  Goal["认知要求 · 结果、域、量词、时点"] --> Supply["项目生产者图"]
  Supply -->|数学子目标| Native["实例上的 CAP 推导图"]
  Supply -->|无可分读法| Generate["从冲突与构建过程生成候选"]
  Native -->|无推导或不适用| Generate
  Generate -->|检验后登记候选定义| Supply
  Native -->|具体态射和证明程序| Witness["原件上的实际求值与见证"]
  Witness --> Dependencies["证据依赖图 · 条件、替代、撤证"]
  Dependencies -->|许可或待定| Consumer["使用、实发与结算"]
  Consumer -->|反例及失效通知| Generate
  classDef goal fill:#dbeafe,stroke:#2563eb
  classDef proof fill:#dcfce7,stroke:#16a34a
  classDef change fill:#ffedd5,stroke:#ea580c
  class Goal,Supply,Native goal
  class Witness,Dependencies,Consumer proof
  class Generate change
```

生产者图回答能生成哪些值，CAP 推导图回答在这个范畴上怎样求某个操作，证据图回答这个结果如今是否还可用。一个生产者可以使用多个推导，一个推导会服务许多原件。新证据撤销通常只影响实例和下游资格。原生包、语义版本或算法前提变更可能要求重建推导和实例。不要按同一个操作名批量删除全部独立证据。

### 权重、替代与核验

[Derivations.gi 342–529](https://github.com/homalg-project/CAP_project/blob/aacacb903e1cf3ac56b36027dfcf90d50a9db945/CAP/gap/Derivations.gi#L342-L529) 的推导代价为附加权重加上每项前提的权重乘调用倍数之和。跨范畴前提从对应实例取值。不可用为无穷，范畴过滤器不适用则跳过。等权时已有原语优先，两个推导取登记顺序在前者。反复松弛到稳定。使用正附加权重，未获外部原语支撑的循环不能自举。撤销或调高代价时从有效原语重建受影响的权重表，不能只运行降权松弛。

1. 对实际范畴分别采集 `ListInstalledOperationsOfCategory`、`ListPrimitivelyInstalledOperationsOfCategory`、`CanCompute` 与 `OperationWeight`。项目现有 [FiniteActions.gi 540–573](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/FiniteActions.gi#L540-L573) 检查 16 个有限集入口。新增目标要检查它真正需要的完整构造，不能仅检查对象名。
2. 对输入使用明确的有序端口、定义域和用途。先淘汰无权限、缺必要见证和语义不一致的路径。对剩余同义方案，比较基于实测的去重工作量、关键路径和维护开销。推导权重只给计算路径的结构估计，不能当经验置信度、不可比用途间的价值或共享图全局最优证明。
3. 记录本次使用的实际执行、缓存取回、原语与派生实现。[InstallAdds.gi 255–343](https://github.com/homalg-project/CAP_project/blob/aacacb903e1cf3ac56b36027dfcf90d50a9db945/CAP/gap/InstallAdds.gi#L255-L343) 的直接调用、重定向和缓存可能绕开某些计时和检查。义务在发起请求时记，结论在消费时核，物理执行另计。
4. `Saturate` 只更新推导权重。实际方法安装还要经历 [Derivations.gi 782–924](https://github.com/homalg-project/CAP_project/blob/aacacb903e1cf3ac56b36027dfcf90d50a9db945/CAP/gap/Derivations.gi#L782-L924) 中的普通与最终推导、回调等。[Finalize.gi 17–33](https://github.com/homalg-project/CAP_project/blob/aacacb903e1cf3ac56b36027dfcf90d50a9db945/CAP/gap/Finalize.gi#L17-L33) 对已定型的范畴有提前返回。实验用私有图，新版生产实例从已审查的定义创建，在独立进程定型后逐项对照，禁止原地修改正在授权的实例。

### 可交给本地原生测试的最小探针

[推导手册](https://homalg-project.github.io/CAP_project/CAP/doc/chap8_mj.html) 的 `AddDerivation` 展示十个参数，锁版 [Derivations.gi 251–299](https://github.com/homalg-project/CAP_project/blob/aacacb903e1cf3ac56b36027dfcf90d50a9db945/CAP/gap/Derivations.gi#L251-L299) 实现接收十二个。以下按源码传递。依次传私图、目标、说明、操作与倍数、实现、附加权重、适用范畴、循环估计倍数、跨实例取法、安装前回调、是否已给定构造、是否编译器自动生成。比较端点的函数体依据 [DerivedMethods.gi 1121–1129](https://github.com/homalg-project/CAP_project/blob/aacacb903e1cf3ac56b36027dfcf90d50a9db945/CAP/gap/DerivedMethods.gi#L1121-L1129)，有限集构造参照 [PreCompose.g 4–18](https://github.com/homalg-project/CAP_project/blob/aacacb903e1cf3ac56b36027dfcf90d50a9db945/FinSetsForCAP/examples/PreCompose.g#L4-L18)。单独 GAP 进程执行，期望缺原语时权重无穷，加入权重 3 后变为 4，恒等通过，跨对象映射拒绝。

```gap
if LoadPackage("FinSetsForCAP",false) <> true then Error("FinSetsForCAP missing"); fi;
CallFuncList(function()
  local domain, singleton, category, graph, weights, derived, collapse;
  domain := FinSet([1,2]);
  singleton := FinSet([1]);
  category := CapCategory(domain);
  Assert(0, CanCompute(category,"IsEqualForObjects"));
  graph := MakeDerivationGraph(["IsEqualForObjects","IsEndomorphism"]);
  AddDerivation(graph,IsEndomorphism,"compare endpoints",[[IsEqualForObjects,1]],
    function(category,morphism)
      return IsEqualForObjects(category,Source(morphism),Range(morphism));
    end,1,IsCapCategory,2,Immutable(rec()),false,false,false);
  weights := MakeOperationWeightList(category,graph);
  Saturate(weights);
  Assert(0, CurrentOperationWeight(weights,"IsEndomorphism")=infinity);
  AddPrimitiveOperation(weights,"IsEqualForObjects",3);
  Saturate(weights);
  Assert(0, CurrentOperationWeight(weights,"IsEndomorphism")=4);
  derived := DerivationFunction(DerivationOfOperation(weights,"IsEndomorphism"));
  collapse := MapOfFinSets(domain,[[1,1],[2,1]],singleton);
  Assert(0, IsWellDefined(collapse));
  Assert(0, derived(category,IdentityMorphism(domain)));
  Assert(0, not derived(category,collapse));
end,[]);
```

这里直接调用取出的函数，未改全局推导图。再新建一张没有原语的权重表，旧实现不能凭上张表的结果获得新授权。生产试验还需核对实际激活的方法、证明版本和使用位置。

## 三、以范畴塔构造四种可以被反驳的对象

### 真实发生变成多重图和预层

1. 以“顶点、边发生”为两种对象，在索引范畴设两条从顶点到边发生的生成箭头。Presheaf（预层）逆变，求值给出每条边发生到源、靶顶点的两个函数。加上时刻、角色、动作端口与值域时，另加类型与映射，只有来自定义或独立验证的路径相等才能加为关系。一个新字段要说明由哪个构建步骤产生、如何从原件重算以及删掉它会破坏哪个问题。
2. [CategoryOfQuivers.gi 121–145](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FunctorCategories/gap/CategoryOfQuivers.gi#L121-L145) 的实际塔先从 `PathCategory` 到 `CategoryFromDataTables`、`FiniteCocompletion`，用建模范畴实现具体有向多重图。一般签名参照 [PreSheavesOfPathCategories.g 11–43](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FunctorCategories/examples/PreSheavesOfPathCategories.g#L11-L43)，构造 `PreSheaves(signature,SkeletalFinSets)`，按实际对象及生成箭头顺序给 `CreatePreSheafByValues` 传有限集和映射。不能用字典迭代次序代替签名次序。
3. 对应关系用 [PreSheaves.gi 187–198](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FunctorCategories/gap/PreSheaves.gi#L187-L198) 的 `CreatePreSheafMorphismByValues`，逐对象交分量，逐生成箭头核自然性。检查 [PreSheaves.gi 407–442](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FunctorCategories/gap/PreSheaves.gi#L407-L442) 和 [PreSheaves.gi 478–535](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FunctorCategories/gap/PreSheaves.gi#L478-L535) 所需的定义关系是否可计算。有合法性方法仍须独立核分量双射、同一成员、完整发生与负域。只有在签名包含必要关系时才解释为该范围的同构。
4. 当前 `FinSet1` 用一基，示例 `SkeletalFinSets` 用零基。保留从原始身份到局部索引及其逆，索引仅在适配处转换，首末、空集、重复端点、平行边和排序变动都要测。普通位置和动作坐标另按原协议转换。

按 [CategoryOfQuivers.gi 22–61](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FunctorCategories/gap/CategoryOfQuivers.gi#L22-L61)、[CategoryOfQuivers.gi 265–279](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FunctorCategories/gap/CategoryOfQuivers.gi#L265-L279)、[benchmark_FinQuivers_MorphismsOfExternalHom.g 1–13](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FunctorCategories/examples/benchmark_FinQuivers_MorphismsOfExternalHom.g#L1-L13)，本地可在加载扩展后与独立枚举对照。四行分别是完整链、少一条、全空、反转首边。每行后两个数分别是自态射数和自同构数。

```gap
if LoadPackage("FunctorCategories",false) <> true then Error("FunctorCategories missing"); fi;
CallFuncList(function()
  local example, diagram, maps;
  for example in [[[0,1,1,2],1,1],[[0,1],3,1],[[],27,6],[[1,0,1,2],4,2]] do
    diagram := CreateQuiver(3,example[1]);
    Assert(0, IsWellDefined(diagram));
    maps := MorphismsOfExternalHom(FinQuivers,diagram,diagram);
    Assert(0, Length(maps)=example[2]);
    Assert(0, ForAll(maps,map->IsWellDefined(map)));
    Assert(0, Number(maps,map->IsIsomorphism(map))=example[3]);
  od;
end,[]);
```

再枚举完整链的六个顶点排列和两个边排列，用 `CreateQuiverMorphism` 交顶点与边的像，十二对中应有一对满足源靶方块。若使用者允许同时反转方向，应改为明确的反向运输或无向结构，不能放宽原有向图的判定。

### 由一次关系生成另一次可调用关系

在已核的角色边上取第一条边的靶与第二条边的源的拉回。每个匹配保留两条原边的发生身份。复合两侧投影至外端点再取像，得到两跳可达。完整三角色情形只得首至末，删掉第二条则无两跳。若删除缘于缺测，结果是下界，不能签发“不存在”。将该候选用作下一次角色重绑或反求前像的输入，需要它真的排除一个冲突或恢复一条合法路径。

[CategoryOfRelations.gi 291–351](https://github.com/homalg-project/CAP_project/blob/aacacb903e1cf3ac56b36027dfcf90d50a9db945/Toposes/gap/CategoryOfRelations.gi#L291-L351) 的 `IsEqualForMorphisms` 比较跨度图的表示，`IsCongruentForMorphisms` 比较积中的子对象，复合使用拉回。由两条平行边得到同一端点对时，可达性相同，见证数和撤证行为不同。外延只保留一对，证明仍要保留两条替代路径。撤一路后另一条仍成立，撤共同端点后全部失效。

### 由作用或证明生成更高一层的对象

把具体作用与抽象作用放进箭头范畴。两侧投影形成的方块成立时得到一条作用之间的态射。再将多条方块按共同界面接续，逐条检查外框。若覆盖整个索引图，再核所有生成箭头的自然性。仅抽查一个方块不能升级为整族自然变换。

对[实验](25-从公开轨迹生成有限范畴与新运算的复算.md)的四态机，把两种原始后帧读数表示为两个有限集自映射。按 `PreCompose` 的发生顺序闭包，得到六种不同变换。由其在状态上的作用形成具体范畴。对每个变换，通过与目标子集嵌入的拉回求前像。再将四态投到三态，逐变换检查方块。若想从细域的计算直接回答粗域问题，查询也必须由粗投影因子化。细域中“恢复后又异色”不能从三态投影读出。

### 由候选合成表发现并验证有限范畴

Category of Internal Categories（内部范畴的范畴）使“候选本身是否为范畴”变成可执行问题。关键源码为 [SimplicialCategory.gi 44–66](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FpCategories/gap/SimplicialCategory.gi#L44-L66)、[PreSheaves.gi 2775–2852](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FunctorCategories/gap/PreSheaves.gi#L2775-L2852)、[FullSubcategory.gi 288–330](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/SubcategoriesForCAP/gap/FullSubcategory.gi#L288-L330)，另有[官方构造示例](https://homalg-project.github.io/CategoricalTowers/FunctorCategories/doc/chap2_mj.html)。按下列顺序实现。

1. 用 `CategoryOfInternalCategories(SkeletalFinSets)` 取内部范畴的范畴。从其 `AmbientCategory` 取得同实例的预层范畴。二截断神经的三个对象分别表示状态、箭头、可合成有序对。按实际生成元名称和顺序组装映射。
2. 给状态分配恒等箭头，给箭头分配源与靶。每个箭头对应“原箭头后接靶单位”和“源单位后接原箭头”两对。每个有序对提供左右投影和唯一合成。方向核对按源文件列出的单位、端点和配对方程。
3. 先核预层合法性，再用 `AsSubcategoryCell` 将候选放入内部范畴类，执行 `IsWellDefined`。源码用拉回求全部可合成对，核候选配对至该对象是同构，再构造三元组比较两种括号的结果。独立验收器直接枚举单位、每对恰一合成、源靶和结合。失败须返回具体输入，不能只剩一个否。
4. [三箭头夹具](25-从公开轨迹生成有限范畴与新运算的复算.md) 一对象、三箭头、九对。按“首箭头编号乘三加次箭头编号”从零编号。单位给零，源靶都给零。两条插入分别取 0、3、6 与 0、1、2。首投影为每个编号连续三次，次投影为零一二循环三次。最后传按行展开的合成表。两张表应分别被拒绝和接受。再删一对、重复一对、只改某一端点，须分别返回有见证的失败。
5. 对学习得到的作用范畴，分别复核 3、15、75 和 4、24、144 三个对象的大小。留出轨迹用于验证读法，范畴公理独立验证。任意合法的抽象合成并不表示世界上发生过那条动作序列。

**可终止边界。** [PathCategories.gi 287–304](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FpCategories/gap/PathCategories.gi#L287-L304) 中相关有限路径算法有无环条件。有限生成图有环时可能有无限多条路径。若观察有限，可先在完整有限状态上的变换闭包里求有限商。若只有部分转移，保留待辨识的路径并限制可声明的范围。不能直接宣布路径范畴有限，不能把观察同答无条件写成全局关系式。

## 四、程序生成、惰性求值和计算自省

- Lazy Categories（惰性范畴）。[LazyCategory.gd 50–83](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/LazyCategories/gap/LazyCategory.gd#L50-L83) 的 `GenesisOfCellOperation`、`GenesisOfCellArguments` 和 `EvaluatedCell` 可关联构造来源与实际求值。[read.g 7–12](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/LazyCategories/read.g#L7-L12) 的求值图依赖 Digraphs 加载条件。惰性构造不涵盖原始事件、未执行义务和全部外部读取。把求值节点连接到实际读者，分别计提案、物化、共享和失效。
- Compiler for CAP（范畴算法编译器）。[博士论文](https://dspace.ub.uni-siegen.de/entities/publication/6d99ba27-e6eb-485d-8eed-dc61a04afcfc)、[官方使用说明](https://homalg-project.github.io/CAP_project/CompilerForCAP/doc/chap1_mj.html)及 [Usage.autodoc 32–103](https://github.com/homalg-project/CAP_project/blob/aacacb903e1cf3ac56b36027dfcf90d50a9db945/CompilerForCAP/doc/Usage.autodoc#L32-L103)。只编译已验证的纯、无递归展开风险、绑定具体范畴实例的运算。编译可能绕过缓存与检查、提前求值或消去未使用结果，不能将发布、证据写入、撤权、时钟和外部动作放入。对空域、跨实例、负例、缺读和变更后输入逐项对照，类别、参数或版本改变时原编译件失效。
- Category Constructor（范畴构造器）。[CategoryConstructor.gi 148–157](https://github.com/homalg-project/CAP_project/blob/aacacb903e1cf3ac56b36027dfcf90d50a9db945/CAP/gap/CategoryConstructor.gi#L148-L157) 和 [CategoryConstructor.gi 510–528](https://github.com/homalg-project/CAP_project/blob/aacacb903e1cf3ac56b36027dfcf90d50a9db945/CAP/gap/CategoryConstructor.gi#L510-L528) 会处理声明属性并求值生成的代码。生成器只产生经过类型检查的有限语法树、表和证明需求，通过已审核的解释器及构造器执行，不能直接执行新生成的字符串或让生成器自行声明公理为真。
- Computational Introspection（计算自省）。把构造、实际求值、读者、代价和失效按同一实例对齐。若多个用途复用了同一纯构造，预测下一批重复浪费时用“各自展开工作的合计减去共享后唯一工作的合计，再减去绑定与维护”估计。比较实测与预测，按首次偏差回到调用次数、局部数据大小或撤证频率。没有可靠估计时保留实际读数。只有语义对齐后才能把少算归因于优化。

**最重要的接管检验。** 取一个使用者，向上追到它消费的数学见证，向下追到构造器、实际实例和具体输入，再改变一个必要条件。若原生运算失败但同一强用途仍可依赖该失效路径获得许可，即使总调用次数上升也判失败。有独立替代路径时须证明该路径真实可用且已被选中。

## 五、直接接到本项目现有细化器的原生对照

把这段放在加载 `ActionCognition` 后的专项测试中，和 [generators.g 161–174](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/tst/generators.g#L161-L174) 并列。未在当前环境运行。这里显式给出的是[公开实验](25-从公开轨迹生成有限范畴与新运算的复算.md)归纳所得的确定表，用作**已知输入的原生回归目标**。生产生成器另从原始材料产生候选，禁止读取回归预期。两列输入分别表示见原色和见异色。四个入口、两列转移和预期投影的顺序与复算一致，仅把编号改为一基。细读法对四态全区分，粗读法只关心是否恢复。

```gap
CallFuncList(function()
    local steps, coarse, fine, domain, letters, signatures, cursor,
          current, letter, after, first, second, composed, state;
    steps := [[1,3,3,3],[2,2,4,4]];
    coarse := ACGenerateFold([1,1,2,2],steps,1);
    fine := ACGenerateFold([1,2,3,4],steps,1);
    Assert(0, coarse.projection=[1,2,3,3] and not IsEmpty(coarse.splits));
    Assert(0, fine.projection=[1,2,3,4]);
    domain := FinSet1(4);
    letters := List(fine.program.letters,
        index -> MapOfFinSets(domain,fine.program.successors[index],domain));
    signatures := [AsList(IdentityMorphism(domain))];
    cursor := 1;
    while cursor <= Length(signatures) do
        current := MapOfFinSets(domain,signatures[cursor],domain);
        for letter in letters do
            after := AsList(PreCompose(current,letter));
            if not after in signatures then Add(signatures,after); fi;
        od;
        cursor := cursor+1;
    od;
    Assert(0, Length(signatures)=6);
    for first in signatures do
        for second in signatures do
            composed := AsList(PreCompose(MapOfFinSets(domain,first,domain),
                                          MapOfFinSets(domain,second,domain)));
            Assert(0, composed in signatures);
            for state in [1..4] do
                Assert(0, composed[state]=second[first[state]]);
            od;
        od;
    od;
end,[]);
```

随后在另一函数只给不透明编号、单位和从完整训练动作切分的等式。按[第三节的补表试验](25-从公开轨迹生成有限范畴与新运算的复算.md)做独立填表，不能把 `PreCompose` 的输出作为求解输入。原生枚举器对已知乘积建反向索引，每条新等式触发相关三元组检查，父等式记录为合取，重复推导记录为替代。确定传播停下后选候选最少的未知对分支，拒绝已知两侧不同的结合式，保留所有可行表。撤回基础等式时清除无根的相互支持，按剩余等式冷算对照。最后才用上述实际映射逐入口核验。若某张合法表仅凭作用检验被否决，其反例交回新一轮必要关系发现。
