# 跨格过程的原生 CAP 检验与闭环对接

台北时间 2026 年 12 月 28 日，星期一。[六种构造](27-从一次公开动作逐步构造六种范畴与认知操作.md) · [公开复算](28-两格共同变化的关系发现与跨游戏复算.md) · [问题生成](33-共同时间关系的最小证据与多维偏序生成.md)。核对的是 [实现主分支 50cef03e](https://github.com/zdx3578/TddESCat/commit/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415)，文档接续 [02cc624e](https://github.com/zdx3578/TddESCat/commit/02cc624ed794e411d2875cd5b700bc721ea91e20)。这是面向本地 Codex 的研究与实施说明。没有变更生产程序。本机未提供 GAP 可执行文件，原生片段据上游源码和示例编写，未冒充原生通过。实际运行的 Python 对照见[第 28 篇](28-两格共同变化的关系发现与跨游戏复算.md)。

本篇是[第 30 篇的六种认知构造](30-六种范畴如何逐步构造并交付认知功能.md)与[第 31 篇的本地实施细则](31-原生CAP递归生成运算和验证方法的实施细则.md)中“跨格时间关系”这一个用途的具体验收附录。沿用原有两个里程碑。第 31 篇已给出箭头范畴构造程序，这里补查 [FunctorCategories.gi 352–371](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FunctorCategories/gap/FunctorCategories.gi#L352-L371) 和 [FunctorCategories.gi 517–529](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FunctorCategories/gap/FunctorCategories.gi#L517-L529) 上的对象与态射取值入口，另加“更新方块成功却不能恢复答案”的失败测试。

## 一、从研究语言到原生构造

Groups, Algorithms, Programming（群、算法与编程，GAP）做离散枚举与见证搜索。Categories, Algorithms, Programming（范畴、算法与编程，CAP）在具体范畴实例中交付可再复合的映射与等式。优先复用项目现有原生内核。下面分开已有的通用运算、上游需要另装的范畴和项目必须生成的语义。

| 问题 | 原生入口及源码 | 本地生成器还要交什么 |
|---|---|---|
| 怎么把同帧偏离变成可复算见证 | FinSetsForCAP 的 [Skeletal1Equalizer.g 6–26](https://github.com/homalg-project/CAP_project/blob/ce6597e8fdf7a4713a97cf2d52b12bc9e7ff871a/FinSetsForCAP/examples/Skeletal1Equalizer.g#L6-L26) 与 [Skeletal1FiberProduct.g 6–32](https://github.com/homalg-project/CAP_project/blob/ce6597e8fdf7a4713a97cf2d52b12bc9e7ff871a/FinSetsForCAP/examples/Skeletal1FiberProduct.g#L6-L32)。`EmbeddingOfEqualizer` 取相同采样，`FiberProduct` 和两条投影保存共同帧匹配 | 完整帧域、位置参照、响应阶段的原始身份和两格绑定。否定要核覆盖 |
| 怎么保存平行关系 | [CategoryOfQuivers.gi 121–151](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FunctorCategories/gap/CategoryOfQuivers.gi#L121-L151) 及[有限多重图手册](https://homalg-project.github.io/CategoricalTowers/FunctorCategories/doc/chap5_mj.html)的 `CreateQuiver`、`CreateQuiverMorphism` | 取多重图对象时保留边发生，映射同时给顶点和边的像。单独的端点函数不能代替平行边映射 |
| 如何构造可复合的路径 | [PathCategory.g 18–41](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FpCategories/examples/PathCategory.g#L18-L41)，[PreSheavesOfPathCategories.g 13–43](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FunctorCategories/examples/PreSheavesOfPathCategories.g#L13-L43)。`FinQuiver` 生成类型图，`PathCategory` 生成路径，可按已证明等式取商 | `FinQuiver` 作为签名生成器与 `FinQuivers` 里的具体数据对象用途不同。实际回执路径、符号路径和商后程序分别记录 |
| 怎么检查角色一致 | [PreSheaves.gi 14–35](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FunctorCategories/gap/PreSheaves.gi#L14-L35)、[PreSheaves.gi 187–198](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FunctorCategories/gap/PreSheaves.gi#L187-L198)、[PreSheaves.gi 478–535](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FunctorCategories/gap/PreSheaves.gi#L478-L535)。`CreatePreSheafByValues` 和 `CreatePreSheafMorphismByValues` | 类型顺序、每条生成箭头方向、分量双射要求和独立覆盖。协变作用另见 [CoPreSheaves.gi 179–221](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FunctorCategories/gap/CoPreSheaves.gi#L179-L221) |
| 如何比较变化或迁移 | 将两对象一箭头的索引图解释到目标范畴，或对单个方块直接用 `PreCompose` 比较两条腿。项目 [Constructions.gi 28–82](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Constructions.gi#L28-L82) 已有批处理 | 入口与出口翻译、定义域和命令重绑。再单独核读者答案能否经投影取得。整族比较用 `FunctorCategory` 实例化单箭头索引 |
| 怎样从作用产生带标签的执行图 | [MethodGeneration.gi 874–925](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/MethodGeneration.gi#L874-L925) 已用 `MapOfFinSets` 和 `PreCompose` 对稳定划分验交换。[CategoryFromDataTables.gi 580–602](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FpCategories/gap/CategoryFromDataTables.gi#L580-L602) 说明完整范畴数据向神经表示转换所需的内容 | 闭合有限自映射，生成状态与标签配对及源靶。`LeftActionsCategory` 等名字不能当作已实现该元素范畴的证明。观察部分不全时另用关系 |
| 如何留住多条路径而比较同一个外延 | [CategoryOfRelations.gi 291–355](https://github.com/homalg-project/CAP_project/blob/ce6597e8fdf7a4713a97cf2d52b12bc9e7ff871a/Toposes/gap/CategoryOfRelations.gi#L291-L355) 中 `IsEqualForMorphisms` 比较跨度表示，`IsCongruentForMorphisms` 比较积中子对象，`PreCompose` 使用拉回 | 两个见证只要端点相同即可产生同一可达结论。撤证要保留每个原见证，不能只留可达位 |
| 如何验证候选自身 | [SimplicialCategory.gi 44–63](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FpCategories/gap/SimplicialCategory.gi#L44-L63)、[PreSheaves.gi 2775–2852](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FunctorCategories/gap/PreSheaves.gi#L2775-L2852)、[FullSubcategory.gi 310–320](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/SubcategoriesForCAP/gap/FullSubcategory.gi#L310-L320)。`CategoryOfInternalCategories` 从二阶截断单纯索引上的预层筛内部范畴 | 先核预层和完整配对，再核结合。还要检查它是否正确作用于原数据。[CategoryFromNerveData.gi 52–94](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FpCategories/gap/CategoryFromNerveData.gi#L52-L94) 会接收输入属性，不能把传入的属性当作自证 |
| 怎样产生候选重写 | [DPO_Quivers.g 4–26](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FunctorCategories/examples/DPO_Quivers.g#L4-L26) 展示图的匹配、共同界面两条嵌入和双推出 | 从片段中求保留部分。对不同最大匹配保留歧义，检查外部入射、未受影响域和下次实发 |

**版本边界。** [项目固定版本](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/config/v22_public25.toml#L13-L17) 为 GAP 4.16.1、CAP 2026.12-24、FinSetsForCAP 2026.12-05。本次另查上游 [CAP_project 快照](https://github.com/homalg-project/CAP_project/tree/ce6597e8fdf7a4713a97cf2d52b12bc9e7ff871a) 和 [CategoricalTowers 快照](https://github.com/homalg-project/CategoricalTowers/tree/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8)。前者的 CAP 有比项目固定版本更新的提交。[v22_cap_extensions.json 1–61](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/config/v22_cap_extensions.json#L1-L61) 的 12 个扩展条目中没有 FunctorCategories 的完整依赖。先让已安装的有限集合操作跑通共同帧查询。扩展在配置文件固定制品和依赖闭包，单独加载检验，未通过就明确报该层不可用。两层交付的数学主张不同，不互相代签。

## 二、三个可以当场反驳的原生检验

### 两格时间拉回

以下一基编号就是回执的第一至第五张后帧。每份偏离发生集合在这个例子里都只有一个元素。`firstTime` 与 `secondTime` 返回这两次发生各自的帧，`matches` 保存匹配见证，`commonTime` 是由两边都能读回的共同帧。先验输入覆盖来自第 27 篇的 15 个采样，本片段只验证拉回部分。

```gap
if LoadPackage("FinSetsForCAP",false) <> true then Error("FinSetsForCAP missing"); fi;
CallFuncList(function()
  local phases,singleton,example,firstTime,secondTime,legs,matches,commonTime;
  phases := FinSet1(5);
  singleton := FinSet1(1);
  for example in [[2,2,1],[2,1,0]] do
    firstTime := MapOfFinSets(singleton,[example[1]],phases);
    secondTime := MapOfFinSets(singleton,[example[2]],phases);
    legs := [firstTime,secondTime];
    matches := FiberProduct(legs);
    Assert(0,Cardinality(matches)=example[3]);
    commonTime := PreCompose(ProjectionInFactorOfFiberProduct(legs,1),firstTime);
    Assert(0,commonTime=PreCompose(ProjectionInFactorOfFiberProduct(legs,2),secondTime));
    if example[3]=1 then Assert(0,AsList(commonTime)=[2]); fi;
  od;
end,[]);
```

还要在集成测试中把同一帧的两份相同支持复制一份。它们是不同发生时应保留两个见证，取像后只有一个帧。若复制源于同一回执的重复导入，则先用原件身份去重，不能增加经验数。

### 交换方块全部成立，仍拒绝粗查询

这里取一个比 21 态例子更小的局部限制。两个细状态分别为尚合格、已经失守。都被投向同一个粗状态，所读符号允许保持或导致失守。两个动力学方块都成立。答案仍须区分两态，若能通过粗投影给出，将不得不向同一个值同时赋两个不同答案。`IsColiftable` 的用法同本地 [FiniteActions.gi 438–450](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/FiniteActions.gi#L438-L450)。

```gap
if LoadPackage("FinSetsForCAP",false) <> true then Error("FinSetsForCAP missing"); fi;
CallFuncList(function()
  local detailed,summary,forget,step,answer;
  detailed := FinSet1(2);
  summary := FinSet1(1);
  forget := MapOfFinSets(detailed,[1,1],summary);
  for step in [IdentityMorphism(detailed),MapOfFinSets(detailed,[2,2],detailed)] do
    Assert(0,PreCompose(step,forget)=PreCompose(forget,IdentityMorphism(summary)));
  od;
  answer := IdentityMorphism(detailed);
  Assert(0,not IsColiftable(forget,answer));
end,[]);
```

### 八行齐全仍可能少了一个可接对

改用 `SkeletalFinSets` 的零基。状态依次是合格、失守。箭头依次是合格保持、合格失守、失守保持、失守再失守。配对按首箭头序号排序，每条先接保持再接失守。`unit` 给各状态的单位。`source` 与 `target` 是源与靶。`rightUnit` 与 `leftUnit` 在箭头后面或前面插入对应单位。`first` 与 `second` 从一对读回两段，`combine` 给出合成。顺序依据上述截断索引源文件，换版本须先核实际生成元顺序。

坏例只把最后一项“箭头 3 接箭头 3”替成已有的“箭头 1 接箭头 3”，连同合成值一起替换。行数仍为八。两表的端点和插入单位等式都正确。独立枚举已实算，正常表有八种合法对且十六个三元组全部结合，坏表只有七种不同合法对，漏的是 (3,3)。以下原生验收应在同一实例中识别它。

```gap
if LoadPackage("FunctorCategories",false) <> true then Error("FunctorCategories missing"); fi;
CallFuncList(function()
  local internal,ambient,base,states,arrows,pairs,make,unit,source,target,
        rightUnit,leftUnit,first,second,combine,invalid,nerve,candidate;
  base := SkeletalFinSets;
  internal := CategoryOfInternalCategories(base);
  ambient := AmbientCategory(internal);
  states := FinSet(base,2);
  arrows := FinSet(base,4);
  pairs := FinSet(base,8);
  make := function(domain,values,codomain)
    return MapOfFinSets(base,domain,values,codomain);
  end;
  unit := make(states,[0,2],arrows);
  source := make(arrows,[0,0,1,1],states);
  target := make(arrows,[0,1,1,1],states);
  rightUnit := make(arrows,[0,2,4,6],pairs);
  leftUnit := make(arrows,[0,1,4,5],pairs);
  second := make(pairs,[0,1,2,3,2,3,2,3],arrows);
  for invalid in [false,true] do
    if invalid then
      first := make(pairs,[0,0,1,1,2,2,3,1],arrows);
      combine := make(pairs,[0,1,1,1,2,3,3,1],arrows);
    else
      first := make(pairs,[0,0,1,1,2,2,3,3],arrows);
      combine := make(pairs,[0,1,1,1,2,3,3,3],arrows);
    fi;
    nerve := CreatePreSheafByValues(ambient,[states,arrows,pairs],
      [unit,source,target,rightUnit,leftUnit,first,second,combine]);
    Assert(0,IsWellDefined(nerve));
    candidate := AsSubcategoryCell(internal,nerve);
    Assert(0,IsWellDefined(candidate)<>invalid);
  od;
end,[]);
```

**为何不能直接建表就发布。** [CategoryFromNerveData.gi 847–895](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FpCategories/gap/CategoryFromNerveData.gi#L847-L895) 的数据表把不相接的有序对与有复合值的对分开。数据转换前先由独立源靶枚举验证域，再逐个匹配原生结果。不能把不相接、合法但缺测、已反驳三个状态共用一个默认值。构造二级范畴的正例再按 [CategoryFromNerveData.g 4–23](https://github.com/homalg-project/CategoricalTowers/blob/c1d912a1eff52b9ab2f36edba187dcd2a55dd4b8/FpCategories/examples/CategoryFromNerveData.g#L4-L23) 做往返对照。

## 三、生产源码逐点对接

状态按函数实际做了什么描述。没有从某个函数的名字推断六种结构已经端到端运行。这里的缺口指本次新增的跨角色时间问题在相应接口上还需提供什么。

| 具体问题 | 代码位置 | 当前逻辑 | 后果 | 具体处理 |
|---|---|---|---|---|
| 末帧不变但过程变了 | [ActionFrameDiff.jl 31–81](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ActionFrameDiff.jl#L31-L81) | 窗口按相邻帧记录，另算净差。回放可逐帧访问并核端点 | 数据已在，单读净差会漏掉过程 | 沿已有回放把动作前参照和后帧身份交给同一问题，按需要的格对增量求偏离集合 |
| 回执路径与命令效果易混 | [ActionCategory.jl 5–31](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ActionCategory.jl#L5-L31)、[ActionCategory.jl 69–94](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ActionCategory.jl#L69-L94) | 连续发生按实际前驱拼接，分类用读数与命令，隔离第七动作 | 是可回放的发生路径，不能据此假定一个类上可执行所有命令 | 从已核发生路径生成符号解释，另核命令菜单、后继闭合及具体作用 |
| 一组格子能否作为同一操作对象 | [EffectMotion.jl 16–52](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/EffectMotion.jl#L16-L52)、[EffectMotion.jl 82–112](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/EffectMotion.jl#L82-L112) | 四邻或八邻连通划分，先读像素数再加两轴取值数，仍相撞保留未分 | 这些投影不能单独表达跨成员时间关系。遍历起点保证次序，不足以证明最左格的因果角色 | 保留未分冲突和成员指针。若预测用途需要，反查组内外的相位、相邻及共同变化。已有读法够用就不再分 |
| 公开阶段已有覆盖，但问题不同 | [PhaseOccupation.jl 62–114](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/PhaseOccupation.jl#L62-L114) | 新版按顺序核阶段，并逐帧核相对参照和占用 | 参考物穿越查询的起终条件会排除本例的原地恢复 | 共享阶段域核验。对原地两格直接按用途拉回，不能要求先发生整体穿越 |
| 双方同时遗漏一条边 | [RolePushout.jl 4–63](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/RolePushout.jl#L4-L63)、[FiniteActions.gi 744–784](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/FiniteActions.gi#L744-L784) | 固定已有端口、类型和入射，按同名端口拉回与推出，逐发生反查 | 未提交的端口不会凭空出现 | 从完整采样和独立目标反推应有发生。按类型、两腿、角色、时刻与重数对账后再拼合 |
| 把读数混进预测前提 | [TypedRelationConstruction.jl 55–88](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/TypedRelationConstruction.jl#L55-L88) | 只允许事前或无时态表头进入观察侧关系语法 | 直接加入本次后帧将造成答案泄漏 | 当前后帧只进入到期结算。未来预测只能读先前封存的过程或事前模型生成的候选过程，后者必须保留假设身份 |
| 同一输入多次使用 | [Transactions.gi 820–859](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Transactions.gi#L820-L859) | 以符号等待表启用生产者，拒绝同一生产者重复输入符号，先到的输出占位 | 两条同类型、同来源的独立腿若先按符号去重会丢角色 | 值存一份，保留多条有序使用边。证明端口对应和可复制性后才按唯一值调度，不改变语义核验 |
| 已有读数全部无解 | [Discovery.gi 35–48](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Discovery.gi#L35-L48)、[Programs.gi 152–181](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Programs.gi#L152-L181) | 同键异答返回具体行，按已生成程序的划分复用因子证明 | 新冲突需要新关系时，只遍历旧列可能永远没有解 | 沿冲突两行反传到首次丢失区别的投影，用同域端口生成新图式，再走同一因子判定 |
| 缺测与局部稳定 | [FiniteActions.gi 395–455](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/FiniteActions.gi#L395-L455) | 已观测行检查读数和后继，稳定部分向像余限制再求诱导映射，坏行给同类反例 | 局部可定义不保证全部命令可控制 | 明确支持域、缺测域和被反驳域。只在支持域重用，未知并入观察请求 |
| 集合折叠可能抹去次序 | [MethodGeneration.gi 874–938](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/MethodGeneration.gi#L874-L938) | 通用折叠按输出和所有后继稳定细化，集合版以并集生成转移，要求可交换、可重复 | 先变后恢复与先原后变不能送入无序集合折叠 | 对过程走有序转移。先证读取机器输入全表，才交通用折叠。真实命令未见的转移不得靠它补齐 |
| 时钟、延迟与直接命令竞争 | [TimingEffects.jl 86–117](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/TimingEffects.jl#L86-L117) | 现有机制按历史前缀固定直接、延迟和周期候选及来源 | 仅凭一个共同偏离不能归因给最新动作 | 对每个竞争机制封存同格对、同窗口的读数或未知，在能产生不同预言时提出最小干预 |
| 守卫只核到端点 | [GoalPreimages.jl 339–409](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/GoalPreimages.jl#L339-L409) | 扩展有条件可达后继，记录阻塞，结果注明 `through=:endpoints` | 将到达目标误解为全程保护会放行过程违规 | 将过程读者状态同现有状态联立。没有过程预测就缺读，违规路径按真实用途处置。保留端点用途自己的资格 |
| 目标和保护分别由不同解释满足 | [GoalLearning.jl 668–685](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/GoalLearning.jl#L668-L685)、[FiniteActions.gi 192–218](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/FiniteActions.gi#L192-L218) | 按同一模型读整体目标，有限集合逐列等化和拉回 | 存在一个模型满足仍不等于所有可能后继安全 | 保留同一解释内的联合拉回，再按用途对全部有据后继求反例。分开记录存在、全称和范围未闭合 |
| 点击重绑与实际命令 | [ClickGrid.jl 5–48](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ClickGrid.jl#L5-L48)、[ClickGrid.jl 79–105](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/ClickGrid.jl#L79-L105) | 由公开基点、单位和偏移核屏幕位置，冻结候选与命令 | 只保留动作编号会混淆不同点击 | `ACTION6` 绑定完整坐标与 `grid_to_screen` 证据。派发前重算，结算核回执地址 |
| 换序后未被实际执行 | [GoalSettlements.jl 125–167](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/julia/TddESCat/src/GoalSettlements.jl#L125-L167)、[Transactions.gi 555–599](https://github.com/zdx3578/TddESCat/blob/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415/gap/ActionCognition/gap/Transactions.gi#L555-L599) | 检查主问题与实际选中、命令、目标、后继及进度 | 同命令被另一问题选中不代表本问题得到了验证 | 只给真正被采用的主问题结算决策影响。影子计算可验证读数，不领取控制贡献 |

## 四、生成程序要留下的数学证据

与[原有八类运算](23-七层架构与八类范畴运算的统一实施总图.md)共用入口。项目生产者图寻找值从哪里来，原生推导图决定在具体范畴上用哪些步骤算，证据图负责记录哪次使用依赖哪份原件和哪项资格。[Derivations.gi 384–430](https://github.com/homalg-project/CAP_project/blob/ce6597e8fdf7a4713a97cf2d52b12bc9e7ff871a/CAP/gap/Derivations.gi#L384-L430) 按前提权重、使用次数和附加权重计算候选代价。[官方推导手册](https://homalg-project.github.io/CAP_project/CAP/doc/chap8_mj.html)说明如何选择已登记的方法。它不替项目决定是否值得问全程保护。

```mermaid
flowchart TD
  Need["实际读者提出待证明的主张"] --> Binding["类型、量词、原件和时间"]
  Binding --> Search["生成或复用可计算图式"]
  Search --> Native["原生实例选择已安装的推导"]
  Native --> Proof["映射、两腿投影、回代或反例"]
  Proof --> Independent["按未过滤公开原件独立查漏"]
  Independent -->|通过| Commit["事前冻结候选和预言"]
  Commit --> Dispatch["唯一公开派发"]
  Dispatch --> Receipt["有序后帧和进度分别结算"]
  Independent -->|失败| Edit["定位遗漏、撤销受影响资格"]
  Receipt -->|预言被反驳| Edit
  Edit --> Search
  Receipt -->|另一次确实重用| Reuse["登记使用范围和实际代价"]
  classDef inputs fill:#dbeafe,stroke:#2563eb
  classDef math fill:#ede9fe,stroke:#7c3aed
  classDef used fill:#dcfce7,stroke:#16a34a
  classDef reject fill:#fee2e2,stroke:#dc2626
  class Need,Binding,Commit inputs
  class Search,Native,Proof,Independent math
  class Dispatch,Receipt,Reuse used
  class Edit reject
```

原生路径先对具体实例查 `CanCompute`、实际安装和原语清单，冻结包版本与构造参数。区分请求次数、实际求值、复用结果、消费者采纳和最终结算。若求解结果是一个集合，返回元素如何投回原件。若是商，返回原件到类的映射及读者回代。若是迁移，保留每个分量和失败输入。若是控制，保留全部允许动作、竞争解释、选用前后排序和同一问题的公开结算。不能用一次底层函数调用填满多项经验指标。

## 五、沿用原来的两个里程碑

### 里程碑一，完成公开原件到影响一次真实选择

1. 先取第 27 篇的两款真实反例和[第 33 篇的两份最短证据](33-共同时间关系的最小证据与多维偏序生成.md)。完全从公开窗口重建本次参照、角色及帧身份。与独立读者比对，重放所有有序窗口和净差。两边同时删去同一采样、复制一帧、交换两帧、换命令后复用旧原色，都要定位到原始发生或明确撤销完整覆盖。
2. 让原生有限集合运算构造共同帧见证及两腿，把同键异答交给原有读数生成与因子求解。先不启用新读法，必须重现旧摘要的 19 组冲突。启用后按同一口径重新结算，保留对 723 次最低错误的解释。对当前同帧问题只读两态机，其他使用者要求两格历史时才交共同细化。
3. 原生计算两条投影和三个闭包，重现同键 83 次共同偏离图无误、末帧有 20 次失败，禁止两个用途共用资格。对照 21、16、2 个可达状态及 31、26、2 个变换。删除共同偏离位，更新方块必须仍通过，保护因子判定必须拒绝且返回证据。对第 28 篇的八个未观察转移保持经验未证。
4. 将早先的公开过程读数接入预测和条件控制，分别冻结未启用与启用时的命令、过程预言、保护与来源。`ACTION1` 至 `ACTION5` 保持公开菜单，`ACTION6` 逐坐标核对，`ACTION7` 隔离处理。对重置、终局、过关和缺前驱按已有边界处置。无过程预言时不授全程保护，不能把事后正确回填为预测成功。
5. 按现有共同配置做 25 款每款 50 步过程检查，再按每款 300 步做正式对照，按原规则每五步诊断。要求至少展示一条新读法改变了真实候选资格或排序、原主问题被选中、收到同一命令回执、到期核验、修订并在晚到独立事件再次消费的可重放路径。若无可区分场景，报告未触发，不能拿历史回放充新干预。

### 里程碑二，证明构造方法能递归作用于另一种问题

1. 冻结第一阶段的通用构造规则。改用“多个角色是否由同一后继满足”与“两个计算结果是否仍依赖同一有效版本”。不能为新用途内置正确关系。给不同的类型、端口和独立读者，让系统自行找公共目标和缺失连接。
2. 扩展包完成制品锁定后，按原生预层和内部范畴复核首个阶段生成的有限结构。对缺对、重复对、反向端点、错误单位、非结合、抽象表合法而作用错误分别给最小见证。对相同来源的多条证据和不同来源的同一结论做撤证复算。
3. 进行方法级对照。使用旧生成器与修订生成器处理同一未参与生成的问题，记录哪些冲突消失、哪些资格变化、实际读了多少原件、增加或去掉了哪些计算。独立全量核与增量核对值、顺序、证据及控制资格逐项一致。只压缩运行时间但丢失撤证依赖，拒绝替换。
4. 分别验收结构、预测、干预、控制、计算五类结果。结构要能从充分证据回代。预测按封存且到期的命令报告覆盖与非空精确命中。干预要能区分直接、延迟、时钟和绑定错误。控制按真实选中问题报告成功、反例与未决。计算报告实际构造、命中、失效及节省。按游戏、关卡、上下文和独立干预来源分组，不能用同行格数提升置信度。

**当前结论。** 已获得跨格联合关系遗漏的真实反例、一个有限语法选择实验、共同细化与两个投影的精确复算，以及历史同屏同命令的低覆盖对照。新问题自主提出、原生扩展的实际接管、实时动作改变、真实因果归因、过关改善及生成器跨用途复用均未由本次工作证明。
