# CAP 与 Proarrow 怎样把方法变成新的推导

[回总览](00-从必要区别到发现方法的递归生长.md) · [上一章](01-最新代码与两代读者的证据边界.md) · [下一章](03-拓扑斯的局部证据与方法拼合.md)

**Categories, Algorithms, Programming（范畴、算法与编程，CAP）**把一项运算的不同实现及它们需要的前件显式化。**Proarrow（广义箭头范畴工具库）**把有类型的组合程序表达为可检查的图，并能在特定重写系统中从分歧生成新等式。两者共同给出一个可操作的研究问题。能否让已有方法推出候选，找到候选之间失去等价的最小上下文，再据此修改产生候选的方法？

## 1　从可计算的范畴到可替换的生产者

**Derivation Graph（推导图）**可以看作有向超图。一项操作允许多种实现，每一种实现同时需要若干前件。先由当前可用的原语扎根，禁止两个没有原始输入的规则互为唯一依据。

| CAP 实际位置 | 实际算法 | V21 所需的变化 |
| --- | --- | --- |
| [Derivations.gi 63-130](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/gap/Derivations.gi#L63-L130)、[Derivations.gi 284-309](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/gap/Derivations.gi#L284-L309) | 检直接同范畴自依赖，声明依赖和自动发现不一致能发出警告。按目标和所用前件建索引，通常给额外权 1 | 目标反查可用方法，材料变化正查受影响者。静态可能读集、实际读集与证明必需集分别保管 |
| [Derivations.gi 384-474](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/gap/Derivations.gi#L384-L474) | 先检查范畴适用性，代价为本规则附加权加各前件权乘使用次数，缺失为无穷。平权时原语优先，派生间较早登记优先。权改变触发下游 | 即使代价一样，来源、适用域和授权变动仍须重验。未测成本不能当成零，也不能当成无法构造 |
| [Derivations.gi 506-519](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/gap/Derivations.gi#L506-L519)、[Derivations.gi 782-924](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/gap/Derivations.gi#L782-L924) | 辅助过程检查权表稳定。安装机制分普通派生与最终规则组，有延后安装和再次传播 | 适合构造候选空间。世界资料会撤回、代价会上升，受影响的循环依赖组须从存活外部根重新求解 |
| [Derivations.gi.autogen.jl 95-121](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/CAP/src/gap/Derivations.gi.autogen.jl#L95-L121)、[Derivations.gi.autogen.jl 384-474](https://github.com/homalg-project/CAP_project.jl/blob/7f2d3d240e2c787eb649be0668d038c46f0ffb61/CAP/src/gap/Derivations.gi.autogen.jl#L384-L474) | Julia 转译保留权重核心，依赖检查中的一段在块注释内 | 可以用 Julia 对照小图输入输出，不能认为转译已经继承 GAP 的所有诊断与验证 |

**共享为何改变最优解。** 假定两位读者各自独算要 5 个单位，共用一次建表要 7 个单位，每位读者另花 1 个。逐题最低是 5，联合计划是 9，相比分开共 10 更省。若只执行一位，共享方案要 8，反而更贵。这是手算示例。对每条可行路径按物理同一性取并，建表只计一次，另加逐用途验证、监测、撤证、储存及失配恢复。时间、分配量、峰值和动作风险分别保留。预先分别求局部最优可能删去正确答案。

```text
更新方法集合(目标读者, 已冻结的输入, 本次事实变化)
    从目标逆向求可达的有类型前件，同一个子目标可有多条来源
    撤掉受影响的派生证明，查仍有效的独立证明
    在受影响的强连通分量中从剩余外部根重新正向求闭包
    对每条前件齐备的规则
        按接口和守卫连接前件方案，冲突则保留最小冲突证据
        合并可共享计算，按真实路径记录效应次序和独立来源
        同一可观察语义、适用域不窄、所有延续下不增成本才做支配删除
        对尚未证明的条件保留备选，不凭本次局部低价删除
    返回可构造的计划、独立基线、未解前件，以及可重新激活的证明
```

局部支配若要安全，摘要中必须保留未来可共享的边界、依赖版本与可撤回的证明。实作先限于相同边界和相同效应，保留独立证明。循环部分只有在有限规范项、单调增长和可判等前提下能保证饱和。新符号持续产生时，分代排队并记录尚未完成的义务。

## 2　CAP 真正可借鉴的自动生成

[筛选可对偶的派生](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/tst/generate_opposite_derivations.tst#L124-L200)、[构造占位范畴并编译](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/tst/generate_opposite_derivations.tst#L313-L415)、[生成代码](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/tst/generate_opposite_derivations.tst#L431-L499) 展示了 Opposite Category（对偶范畴）怎样产生算法。原语对偶必须已知，缺对偶和若干跨范畴、随机、定制安装、二胞等情形被筛掉，不向已经生成的对偶无限再生。把运算放进对应的对偶环境，转换输入输出，消去可证明的双重对偶，得到普通实现。[由等化嵌入取源](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/gap/DerivedMethods.gi#L2774-L2782) 对应 [由余等化投影取靶](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CAP/gap/DerivedMethods.autogen.gi#L57-L67)。这是生成了可读代码的实例。

V21 的布尔全称与存在互换更接近 De Morgan Duality（德摩根对偶），并不等于把每条物理动作取逆。把 [布尔双射](https://github.com/zdx3578/TddESCat/blob/29d83103b894f10623ea7d70664db305b7dee3e2/julia/TddESCat/src/ReaderDerivation.jl#L6-L21) 推广为有限代数变换搜索，需明确以下条件。

1. 取候选读者的单位元、合并操作和最终读出。检查输入变换后空输入的状态等于目标单位元。
2. 对每一对可达状态核“先合并再变换”和“先分别变换再合并”相等。再核输入原子及最终的可观察读出。有限且封闭时可穷举，由结构归纳延伸到任意有限列表。仅观察几条样本不构成归纳。
3. 需要可逆运输时再验双射及其逆。仅保留某用途时可允许同态压缩，需证明该用途读出通过压缩结果分解。空输入、异常、未知和未完成不得偷换为布尔值。
4. 验证变换还保留相同作用域、可撤销见证和效应顺序。布尔重复合并满足幂等，整数加法不满足。数值求和只能保留重数再重建，按不同对象计数还要保留对象键。

**可自动寻找的非布尔例子。** 需求为“至少两项成立”。候选状态从未满、已有一项、已达阈值三类开始，合并为相加后截到二。可从后续追加的可区别性自动得到这三个类。零与一用追加一个真值区分，一与二无需追加即可区分，二及以上在任意只追加的未来都相同。若允许撤掉一项，原先的二与三立即可区分。把撤证也纳入未来查询，生成器就必须保留可恢复的重数或来源。这是读者改变最小充分状态的一个可证例子。对无界删除，三状态摘要不再充分。

## 3　从图重写到新规则

**Double Pushout Rewriting（双推出重写）**将旧图案、保留接口与新图案分开。先求推出补以删除允许移除的部分，再沿接口粘上新图。[推出补存在条件和构造](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/Toposes/examples/precompile_derivations_pushout_complement.g#L4-L129) 与 [重写入口](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/Toposes/gap/DPO.gi#L8-L33) 分开，入口直接调用补构造，返回四个态射，调用前应核存在条件和接口。[Proarrow 补构造](https://github.com/sjoerdvisscher/proarrow/blob/141c78cee6fd302fe658de46bb544e1406625a39/proarrow/src/Proarrow/Tools/DPO.hs#L90-L129) 检查余下元素对结构箭头封闭，保留映像不与删除映像冲突，被删映像不重复。V21 中若移除一个中间结果却留下依赖它的空读证明，改写应被拒绝或把证明一起重建。

**Critical Pair（临界对）**是同一局部程序上两条可实施重写相互干扰形成的最小分叉。两条已证等式能给出新等式。两套仅受样本支持的假说分歧时，产生一项新实验。

| 处理环节 | 可复核出处 | 必须保留的边界 |
| --- | --- | --- |
| 找干扰 | [线与端口干扰](https://github.com/sjoerdvisscher/proarrow/blob/141c78cee6fd302fe658de46bb544e1406625a39/proarrow/src/Proarrow/Tools/HypergraphRewrite/Completion.hs#L1635-L1721) | 即使计算盒不重叠，删除线或合并端口也可能相互妨碍。不能仅查同名节点 |
| 两边能否归到同一图 | [Completion.hs 466-482](https://github.com/sjoerdvisscher/proarrow/blob/141c78cee6fd302fe658de46bb544e1406625a39/proarrow/src/Proarrow/Tools/HypergraphRewrite/Completion.hs#L466-L482)、[Completion.hs 2101-2138](https://github.com/sjoerdvisscher/proarrow/blob/141c78cee6fd302fe658de46bb544e1406625a39/proarrow/src/Proarrow/Tools/HypergraphRewrite/Completion.hs#L2101-L2138) | 两边扩展，按同构去重，相遇为可汇合。穷尽仍未相交才可据此说不可汇合，搜索中断保留未决 |
| 新方向能否下降 | [Completion.hs 517-531](https://github.com/sjoerdvisscher/proarrow/blob/141c78cee6fd302fe658de46bb544e1406625a39/proarrow/src/Proarrow/Tools/HypergraphRewrite/Completion.hs#L517-L531) | 字面计算盒严格变少，每种捕获子图的使用次数不得增加，所以代入后仍下降。仅对当前小样本更短不够 |
| 新规则引发新问题 | [Completion.hs 563-588](https://github.com/sjoerdvisscher/proarrow/blob/141c78cee6fd302fe658de46bb544e1406625a39/proarrow/src/Proarrow/Tools/HypergraphRewrite/Completion.hs#L563-L588)、[Completion.hs 1890-1949](https://github.com/sjoerdvisscher/proarrow/blob/141c78cee6fd302fe658de46bb544e1406625a39/proarrow/src/Proarrow/Tools/HypergraphRewrite/Completion.hs#L1890-L1949) | 一次增加一条，重新编译再查重叠。成功相对于所用查找器，固定字面图另有删冗与重查过程。单个程序归约完成不代表整个系统完备 |
| 连续两次发现 | [两轮学习和简化旧规则的测试](https://github.com/sjoerdvisscher/proarrow/blob/141c78cee6fd302fe658de46bb544e1406625a39/proarrow/test/Props/HypergraphRewrite/Completion.hs#L942-L988) | 三条种子生成第四条。下一冲突涉及第四条和旧规则，产生第五条。无法定向、深度不够另判未完成。生成算法本身并未变化 |

[弦图重写第三篇](https://arxiv.org/abs/2109.06049) 和 [2026 年临界对枚举算法](https://arxiv.org/abs/2603.09433) 对重写的图类与条件有明确限制。特别是后者的无弗罗贝尼乌斯结构、左连通等前提，不能直接推及含缓存、失败或状态更新的程序。V21 只有纯子图和已证明可交换的受控部分可以采用等式补全。实发动作始终保留身份和执行次序。

## 4　怎样发明“何时可以改写”

CHOMPY 的 [2026 年论文](https://repositum.tuwien.at/handle/20.500.12708/230508) 与 [ruleset.rs 349-408](https://github.com/ninehusky/chompy/blob/560e11c7f9b918bbdde04bdccdce14b865c2b347/src/enumo/ruleset.rs#L349-L408)、[ruleset.rs 540-592](https://github.com/ninehusky/chompy/blob/560e11c7f9b918bbdde04bdccdce14b865c2b347/src/enumo/ruleset.rs#L540-L592)、[halide.rs 481-527](https://github.com/ninehusky/chompy/blob/560e11c7f9b918bbdde04bdccdce14b865c2b347/src/halide.rs#L481-L527)、[ruleset.rs 892-948](https://github.com/ninehusky/chompy/blob/560e11c7f9b918bbdde04bdccdce14b865c2b347/src/enumo/ruleset.rs#L892-L948) 提供补足环节。将两种程序在同一组输入上的读出对齐，寻找适用条件为真的见证集合完全落在同答集合内的候选。再查条件确实有解，并独立查“条件成立而结论不同”是否有模型。每采纳一条后用蕴含关系和已有等式去冗。[rule.rs 308-318](https://github.com/ninehusky/chompy/blob/560e11c7f9b918bbdde04bdccdce14b865c2b347/src/enumo/rule.rs#L308-L318)、[ruleset.rs 727-740](https://github.com/ninehusky/chompy/blob/560e11c7f9b918bbdde04bdccdce14b865c2b347/src/enumo/ruleset.rs#L727-L740) 提醒我们将求解未决与已获反例分开。

具体到空答复，两个程序在当前帧同为空。撤去中间证明后，一个答未知，一个仍答确定空。只用当前帧会把后者误归为等价。把撤证后的差别作为负例，反向提取能排除负例的共同条件，例如“所有必要范围仍完整，实际中间生产者仍有效”。对每个负例列能排除它的条件集合，求击中所有集合的包含极小条件组，再核它不排除要求保留的正例。若某个负例没有任何现有条件能排除，返回这一对不可分问题，要求上游生成新维度。最后逐个删项寻找反例，禁止把这个实验中的颜色或坐标写成通用常量。

**效率上的转折。** [IHSModify.jl 62-126](https://github.com/AlgebraicJulia/AlgebraicRewriting.jl/blob/f110b52e067ae653ee373056594401f114e4049b/src/incremental/IHSModify.jl#L62-L126)、[IHSRewrite.jl 94-129](https://github.com/AlgebraicJulia/AlgebraicRewriting.jl/blob/f110b52e067ae653ee373056594401f114e4049b/src/incremental/IHSRewrite.jl#L94-L129)、[IHSRewrite.jl 215-265](https://github.com/AlgebraicJulia/AlgebraicRewriting.jl/blob/f110b52e067ae653ee373056594401f114e4049b/src/incremental/IHSRewrite.jl#L215-L265) 和 [IHS.jl 197-223](https://github.com/AlgebraicJulia/AlgebraicRewriting.jl/blob/f110b52e067ae653ee373056594401f114e4049b/test/incremental/IHS.jl#L197-L223) 展示能把新匹配按本次新增部分与旧图的交界分解，预先计算相互作用。V21 可对新规则和受影响边界增量寻找新冲突，旧匹配的删除沿依赖撤回，否定依赖另行重验。第一次应以独立全枚举同题对照漏检。

**直接关联自省的研究边界。** [CompilerForCAP.gi 280-370](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CompilerForCAP/gap/CompilerForCAP.gi#L280-L370)、[CompilerForCAP.gi 538-629](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CompilerForCAP/gap/CompilerForCAP.gi#L538-L629) 包含编译、规则和优化步骤，[结合律证明例](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CompilerForCAP/tst/300_proof_RingAsCategory_has_associative_composition.tst#L19-L74) 要给出相应代数律。[生成物检查](https://github.com/homalg-project/CAP_project/blob/2f323c6eb8c5bae991467601207bd97ac3cdf074/CompilerForCAP/gap/PrecompileCategory.gi#L371-L405) 的文本一致性不能单独证明语义正确。[Zickgraf 博论第八章](https://dspace-backend.ub.uni-siegen.de/server/api/core/bitstreams/e73a3b7d-05e3-48ef-9c7d-3247cc05ed03/content#page=181) 将编译器本身用图重写表达、再优化自身列为后续方向。V21 可以先把“生成守卫的过程”纳入可改写范围。发布权限、原始事实与独立验收器留在范围之外。
