# V16｜Codex 逐函数施工规格：从真实最小模式到递归构造和实际控制

台北日期：2026-12-02，星期三，23:30 起复核。本文是交给实现者的施工约束，**不是 V16 功能完成或 M1/M2 签收报告**。文档起点为 [afb4cfea](https://github.com/zdx3578/TddESCat/commit/afb4cfea5630f04c7ab40a55465b01612db6a668)，本次源码固定为 [0933f026737f63a850f4965eac75788020527bcc](https://github.com/zdx3578/TddESCat/commit/0933f026737f63a850f4965eac75788020527bcc)，实现分支为 impl/2026-11-30-v14-integration。

[01](01-V16递归认知生长与双向因果校准完整架构.md)说明架构与数学边界；[02](02-BACG九类反馈与V13冷启动继承及V16落实计划.md)保留历史证据和责任来源；**本文定义具体算法与接线**；[04](04-原生验收与Codex交接顺序.md)定义提交顺序和独立验收。原 V15 的证据、真实超时、单次结算、M1/M2 与全部 P/I 门槛继续有效。旧文档的抽象伪代码按本文展开，不另建平行模型或兼容路径。

本文明确标“现有”的名称已在固定源码核对；标“拟新增”的名称是待实现辅助函数，不冒充已有 API。伪代码中的集合与字段逐项解释；它们应进入现有所有者的状态和检查点，不据此新建通用事实数据库。实现开始时先比较最新目标分支与本基线，仅实施仍未满足的责任。

## 1. 原计划还缺什么，当前代码究竟做到哪里

两份旧文档给出了完整责任方向，但“生成候选、执行必要修订、挂接消费者、按依赖重开”等步骤仍需要实现者自行决定。以下是本次需要补齐的施工问题；“缺少一般接线”不等于相邻专门能力不存在。

下表源码均固定在 [0933f026 的 Julia 源目录](https://github.com/zdx3578/TddESCat/tree/0933f026737f63a850f4965eac75788020527bcc/julia/TddESCat/src)。

| 具体问题 | 代码位置 | 当前逻辑 | 后果 | 本次确定的改法 |
|---|---|---|---|---|
| 最小模式与构造语料之间还有入口限制 | Grounding.jl：receipt_pattern；RelationQueries.jl：consume_receipt_pattern；LocalEffects.jl：relation_corpus | 已保留真实相邻窗口及查询；普通作用语料仍会跳过空效果、未绑定接口，并按 term.name 分组 | 已读保持、中间变化或未识别效果不一定成为一般构造材料 | 从同一 ReceiptPattern 生成带相位和完备性证明的源关系；已有作用族也由该共同材料构造；未知留在同一问题中 |
| 递归调用存在，一般关系生成未完全开放 | LocalEffects.jl：relation_corpus；ConceptConstruction.jl：construct_relation | 已学 lib_* 可参与后续作用与 pair 反统一；construct_relation 仍从预定邻接/计数/路径生成 | “有递归库”不能证明新谓词可继续扩展谓词语言 | 让原构造器接收当前可调用定义，按类型、绑定列和相位召回；新增定义发布时进入真实生成前沿 |
| 一般构造还没有明确可恢复枚举 | ConceptConstruction.jl；Grounding.jl：correspondence | 有多种现成前沿，但 correspondence 在工作上限中断后没有完整枚举游标 | 大支持或多部件可能反复从头开始；文档的开放搜索没有运行合同 | 保存候选域身份、枚举位置、已证结果与剩余工作；按有限语法层公平展开，暂停不宣称搜索完毕 |
| 开放输出仍有固定语义入口 | ConceptConstruction.jl：compile_open_effect_relation；OnlineSession.jl：activate_constructed_schemas! | 普通开放效果编译重点是 pigment/translation；支持关系另有实际 AU、copy/lookup/joint_lookup 等能力 | 新派生关系可能停在库中，不能形成普通输出查询 | 统一为事前绑定、守卫、期望输出关系及联合约束；从同一解释器生成普通预测端口和缺口，不按新游戏增加 EffectFamily |
| 因子、闭包、反统一之间缺通用组合算法 | ConceptConstruction.jl：factored_support_offers!、compile_support_transfer；FactorRankAdapter.jl：rational_cut | 支持关系已把有理枢轴用于候选排序，并有类型反统一及来源回代 | 不能重做为“秩只有日志”；但任意残差还缺通用可执行连接 | 明确三值事件×谓词表、已证/可能外延、前提/输出分栏、精确切分资格、类型替换及全来源回代 |
| 动态维度容易被误写成新增固定轴 | AssociationIndex.jl：ASSOCIATION_AXES、order_value、query_orders | 已有六种偏序语义和动态 domain、读取版本、可恢复查询 | 随意加字符串轴会失去比较意义；固定第七轴也不能表达新概念 | 新维度首先是新派生定义及其列/范围的 domain；沿六种已有偏序，只有新比较语义才新增受验证算子 |
| 修复标签未定义完整可执行责任 | InterventionClosure.jl：adjudicate_intervention!；各条件/表示/历史 owner | 已有 endpoint/open/program 必需修订、当前 circuit 收益及恢复 | D 类新增任务怎样加入、何时阻止 L/R、何时进入真实实验仍不明确 | 从原票据、实际用途、完整窗口和真实依赖重建责任；具体修复去重，保留不同竞争解释和等待证明 |
| 具体等待已有证明，下一步仍需一般接线 | OnlineSession.jl：repair_open_effect_condition!；scripts/v14_public_validation.py：checked_open_effect_fits | awaiting_joint_binding、awaiting_supporting_response 已有独立检查 | 等待记录不自动产生表示修订、准备路径或真实区别命令 | 分离已完成的有限计算、未取得的证据、仍欠的可计算工作；等待必须指向原议程中的具体后续问题 |
| 多层指标已有消费者，泛化范围仍需明确 | CircuitLearning.jl：evaluate_circuit_designs、response_conflict_revision；PublicFrontier.jl：frontier_input_information | 定向冲突、输出细化及历史后缀损失已有实际消费 | 固定四类公共输出或特定后缀上的零损失不能说明所有有价值信息已保留 | 固定同一模型、输入/输出域和比较分布；让一般事前谓词/映射进入原消费者，保留可比域以外未知 |
| 同命令多问题结算已有新进展 | AssociationScheduler.jl：freeze_prefix_responses、prefix_response_readings；RelationTasks.jl：public_relation_answer | 新增两份真实有序响应、相同历史及 same_public_input 的冻结和独立结算 | 两个问题可共用命令，但观察齐全不等于因果区别完成 | 保留各自原问题、读集和完成含义；前态不同时不签同前态对照，不能重复计事件证据 |
| 通用输出上线时独立检查器可能漏认 | scripts/v14_public_validation.py：required_open_refutations | 部分应有开放反例检查按已有两种表达种类识别 | 生产新增表达而检查器静默跳过，会出现假闭合 | 独立解释声明的输出合同；未支持的表达必须判未覆盖/错误，不能返回空义务 |
| 递归生长与正式验收之间缺强证据 | Library.jl：verify_constructed_sources；原 construction/computation/public 检查器 | 有类型、依赖和来源展开验证；P/I 已有部分深度和复用检查 | 重命名、恒等包装、库深度和候选数可以造成误判 | 检查先后发布、实际生成读取、非包装语义、源外实际用途、反例后撤回；沿原检查器增加子证明 |

### 1.1 必须保留的最新增量

3172010b 到本基线只有两个提交：3cb7e971 的共用命令前缀响应结算，0933f026 的等价约束守卫查询复用。后者在 GuardRepair.jl 的 shared_guard_cover / relaxed_guard_cover 和 TransitionConditions.jl 中保留精确结果核对，属于相同数学问题共享计算。V16 不能把不同语义、作用域、未知证据或读依赖混入同一缓存。文中不重述作者性能数字为本轮实测。

受控历史模型已经由 controlled_history_domains / controlled_history_state 被普通预测和 history_experiment 读取；输出投影细化已经有 published_* 消费。把它们写成“尚无消费者”是过时结论。本次要扩大共同语义的接入面，并取得一般闭环证据。

## 2. 开工前必须统一的语义决定

### 2.1 一套已有表达，两种使用相位，三种不同资格

沿用 ConceptTerm 的 Literal、Slot、Parameter、Call 与现有 signature、Library、RelationTable、RelationEvaluation。不要新增另一个效果语言来旁路类型检查。

- Literal 是明确类型的常量；Slot 是本次公开场景或实际输入绑定；Parameter 是待在不同实例中一致代入的变量；Call 是已注册基础算子或派生定义的调用。它们都已有实现。
- 事前求值只可读取当前公开前态、合法动作参数和截止此刻的历史。源回代求值可读取已经确认的 before/after 窗口，但要使用现有 transition / receipt-source 语义。不能把源回代关系直接当作可事前调用的谓词。
- 可执行候选资格表示类型/范围/读取正确，允许预测和设计实验；学得定义发布还须满足原 Library 的全部来源证明；稳定控制资格由真实源外验证、必要输出、当前适用域、读依赖和反例责任决定；本次 R 还须实际采用且真实反馈支持必要输出。三者不能互相代签。

每个真实事件必须保留最小模式；根据证据更新既有解释、产生可执行候选或保留具体不足，不要求每步都产生新候选。现有 verify_constructed_sources 这条构造发布通路要求至少两个不同事件，继续保留。E-Stitch 对同一事件不同表达位置的合法压缩仍可进行，但不能冒充多个独立现实来源。不同事件并不自动代表统计独立；概率/因果置信还需比较域和历史说明。首例若形成真实可执行语义并被当前必要消费者使用，能否判 L 按原动作闭合规则独立判断，不能为凑 L 放宽发布或控制门槛。

### 2.2 统一局部作用合同的具体解释

继续使用原架构中的
$$T(x,y)=G(x)\land\exists u\,[F(x,u)\land H(u,y)].$$

x 包含事前公开输入、动作及历史；u 是在事前可生成或约束的共享角色、参数及必要隐变量，可有多个合法绑定；G 是适用条件；F 产生绑定；H 生成期望输出关系及其联合限制；y 是随后用真实回执读取的输出。H 能写出“将来某位置应是什么”的约束，不能读取将来真实值后再把它放回预测。

每个一般输出合同必须解释六项内容：**输出域**说明哪些角色/位置/相位是所声明的影响范围；**逐项查询**说明实际读取方式；**联合约束**保留同一绑定造成的相关性；**完整性**说明哪些必要输出已枚举；**未知范围**说明哪些端口或绑定仍不确定；**读依赖**列出这次求值实际用到的事实和语义版本。均扩展现有合同，不能另外创建一套输出账本。

独立端口可在联合反例后保留其独立证明；联合合同失效须撤回。只有所有实际用途所需端口和联合条件成立，才允许该用途的可靠控制。对多个绑定结果取共同可证明部分时，同时保留分歧和未知，不能把候选的平均输出当作确定事实。

### 2.3 当次闭合与开放搜索的边界

当次必须完成的责任由三类可重建事实确定：原冻结预测/实际采用的用途，当前完整已读窗口产生的明确语义与反例，以及本次修订影响到的真实当前读依赖。不能临时缩小这些集合以获得 L/R。

每项责任的结果至少要区分：

| 结果含义 | 需要的证据 | 后续处理 |
|---|---|---|
| 当前声明任务完成 | 该必要根所声明的有限语义域及全部当前依赖已完成、具体产物、逐项校验与实际消费者；阶段性产物不单独结清 | 原裁决器判断 L/R；不据此宣称开放语言穷尽 |
| 需要新的真实证据 | 已完成当前可解比较；列出缺失查询、竞争解释、当前不能区分的理由 | 原议程生成可达区别/准备问题；不可达也保留原因 |
| 仍有当前可计算工作 | 枚举/求解前沿、已处理范围、读依赖和继续位置 | 继续原 owner；不能改称科学未知 |
| 真失败 | 生产合同已承诺的必需接口缺失、证据损坏、求解异常或不合规产物 | 撤回相关资格并保留 F 的真实原因 |
| 真实优化超时 | 原时钟、冻结工作、前沿与原超时记录 | 保留 T 事实和早期未完根，按原严格条件决定独立派发 |

真实机制超出当前语言属于 D3 的表达缺口，须保存已完成范围和持续前沿，不一律判作工程故障。这些是语义说明，不新增另一组顶层裁决字母。L/R/T/F/O 仍由原 InterventionClosure 与独立检查器按原优先规则给出。普通轮转不等于超时，缺接口不等于环境不确定。开放语言没有全局穷尽保证，但当前有限声明不能只做到 attempted。

## 3. 统一计算的边界及最低接线要求

现有 Julia 保持语义所有权；Rust factor-kernel 做声明域内精确计算；Python compute 做已有受约束求解和概率计算。当前 ComputeBridge.jl 使用 compute/v2，已区分 execution_status、semantic_status、completeness、remaining_work 和 read_dependencies。不要再发明“成功但未知等于假”的接口。

| 已有位置 | 本轮实现要求 |
|---|---|
| ComputeBridge.jl：decode_compute_result、compute_request! | 所有新请求沿原协议核验输入摘要、后端身份、配置身份、证据截止及读集；unsupported/failed/invalidated 不能伪造数值 |
| FactorRankAdapter.jl：rational_cut | 只在已知整数/有理数矩形上做精确切分；非法域显式保留 legality；合法未知不填 0 |
| FactorRankAdapter.jl：lower_finite_relation | 内核可按数学语义给空真并标明空域，消费者不得据此授有效学习、适用性或控制资格；反例解码后用原表达再核对 |
| RelationQueries.jl：evaluate_relation / apply_relation_operator | 复用 Atom、Join、Project、Rename、SelectEqual、Union、SafeNegate、CountDistinct；派生 lib_* 在同一解释器展开 |
| Library.jl：registry_from / check_register! | 新定义必须是已注册语义的有类型组合；不从数据拼接宿主语言代码，不允许缺失定义或未证循环引用 |
| protocol/compute/v2 与后端 capabilities | 只有确实新增跨进程算子时才一起扩请求/结果、后端声明、Julia 解码和独立校验；不能文档写了一个函数就认为内核已支持 |

其中“统一”指共同域、类型、证据和消费者，不要求把所有数学运算变成同一种数值或搬进一个进程。保存命中缓存的完整数学问题及实际依赖；不得以全局版本变化废掉所有无关结果，也不得凭同名操作重用不同相位结果。

后续各节把这些接口展开为事件材料、候选构造、修订、发布、实验和验收的实际算法。

## 4. 每次真实反馈怎样成为共同构造材料

拟新增 receipt_relation_material 放在 RelationQueries.jl，入口仍由原 source_semantics 阶段调用。参数 pattern 是已有 ReceiptPattern；prior 和 entry 是其原公开前态与确认回执；requested 是当前实际查询的列、窗口和角色范围。返回已有 RelationEvaluation/RelationTable 中的可读关系、相应表达与不足证明，不复制一个独立事实库。

~~~text
receipt_relation_material(pattern, prior, entry, requested):
    核对原 event、before_ref、帧数与边界；使用已有 verify_receipt_window
    for 每个原有序相邻窗口 w:
        若尺寸/场景/前态使此窗口不可对齐:
            保留该窗口具体未知范围和原因，不能声称没有变化
        否则:
            edits 直接用原稀疏变化及原帧核对
            unchanged 由已读完整域减去 edits 得到，保留闭域证明
            根据 requested 懒求值颜色/位置/成员/相位关系
            每行引用原窗口与真实读；未请求区域不为节省空间丢事实
    单独保留原前态到各末相位的净关系
    将中间改变后恢复与全程保持区分；两者末帧 delta 都可能为0
    为 source 模式注册 before/after/transition 关系
    为未来候选只提供可事前执行的输入部分；输出关系供回代而非偷读
    交给原 relation_corpus、构造前沿、条件/作用 owner
~~~

“全部已读”通过原帧、稀疏差分、域证明与可重建查询覆盖，不要求每步复制全帧的笛卡尔积。关系分页中断保存原范围、游标和闭域证明；SafeNegate 和 CountDistinct 只有在其输入及声明域完整时才给否定或精确计数。部分输入可以保留已证行，不能补出默认空集或 0。

RESET、关卡切换、尺寸改变、运输未确认和正常确认的含义由真实公开接口及原边界判断决定。首次缺前态仍保存公开当前观察及未知的转移部分；不能把它当普通零变化样本。来源身份可用于去重和回代，不得当作未来机制的条件。

## 5. 统一生成器：明确语法、类型及执行语义

### 5.1 只用一个项表示和一个执行语义

继续使用 `ConceptTerm`/`wire`/`registry_from`。不要新建第二种通用表达树和第二个世界模型。

候选项由以下构造递归形成：

```text
term(sort) :=
    declared_input(sort)
  | public_or_derived_constant(sort)
  | Call(operator_id, term(input_1), ..., term(input_n))

relation :=
    observed_atom | learned_relation_call
  | Join(relation, relation, typed_shared_columns, selected_columns)
  | Project(relation, selected_columns)
  | SelectEqual(relation, column, typed_constant_or_column)
  | Union(same_header_relations)
  | SafeNegate(relation, explicitly_closed_domain)
  | CountDistinct(relation, closed_group_domain, group_columns, member_columns)
```

这些不是游戏类型清单。第一行的operator来自当前已验证基础注册表和已学定义；第二段是当前实际已有关系解释器能执行的操作。若需要新通用原语，应先补其类型、纯计算语义、合法域、完备性及读依赖规则，再接入同一registry；不能生成解释器不认识的名字。

- `declared_input` 是当前查询已声明的事前场景、绑定角色、合法动作参数或截至当前的公开历史输入。
- 常量来自当前公开有限域、已学表达或可续通用整数枚举；事件ID、guid、来源SHA只能作证据身份，不得作为解释游戏机制的选择条件。
- operator_id是语义标识，不是显示名字。不同定义即使在当前样本相同，也保持独立候选。
- 一次真实after读与一个未知的after输出变量不同。预测允许对输出变量施加约束，禁止读取未来真实后态。
- 关系列继续携带类型与相位；例如两个 `RoleBefore` 列可以同一变量，`RoleBefore` 与 `RoleAfter` 不能因坐标相同被直接判为同一实体。
- 缺输入、部分域、歧义绑定和执行未完成，都返回具体未知及必要范围，不制造默认false或默认0。

### 5.2 三值闭包怎样生成条件、作用和新概念

Formal Concept Analysis（形式概念分析，FCA）使用“可比较实例×可执行属性”的三值关系：

- 行是一个真正比较范围内的事件、绑定、相位及查询端口组合。一个事件可有多个端口，但置信证据不能因此重复算多个独立事件。
- 列是一个具有类型/相位/真实读依赖的属性表达，而非一串不知如何执行的标签。
- 单元格为 proven、disproven、unknown；未测/不可读/当前绑定未定全部保留unknown。
- 给定候选实例集E，其内涵是对E全部已证为真的属性；已知外延是所有内涵属性都已证真的实例；可能外延是没有任一内涵属性被实际证假的实例。
- 用“公共正例集合、各实际正例、当前残差/反例相关范围”作为现有种子起点；原生前沿继续枚举需要的种子，不将只考察一个种子说成完整概念格。

必须把闭包内涵拆为三部分：

1. 事前表达：可进入条件G和输入绑定F。
2. 输出/跨相位关系：可进入H与源回代，但不能读真实后态去决定事前G。
3. 来源专用属性：事件及窗口身份、具体已观察输出散列，只进入证明和去重，不能进入未来可执行条件。

### 5.3 有理秩、布尔因子与反统一怎样实际连接

```text
输入：同一范围的真实实例、已类型化属性、三值单元格。
1. 用已证真值求共同矩形和残差；所有未知仍保存。
2. 选取每个单元格均已读、域固定的矩形切片M；
   以精确有理数计算 M = L R 并校验重构。
3. 枢轴指出值得优先展开的独立属性/实例；用它排序待生成项。
   保留其他当前相同/依赖列，不能用秩直接删除机制候选。
4. 从共同属性/接口构造实际typed source terms；
   同类型、相位、自由变量约束下调用已有anti_unify。
5. 检查反统一结果对全部声明来源可回代。
   若两项模式不能涵盖第三项，不把第三项硬塞进来源：
   继续生成更一般候选，或保留不同竞争概念。
6. 将前态部分编译为guard，输出部分编译为可执行关系约束；
   保留原型候选、负例、未知以及来源证书。
7. 未来独立事件按原票据检验该候选，普通消费者实际使用；
   只有这些验证才能扩充相应范围的预测/控制资格。
```

有理秩是特定矩阵在有理域的线性维度，不是布尔因子数、环境机制数或因果变量数。矩形选择本身有范围；不能对稀疏未知填零后宣布低秩。反统一也不能单独识别因果：它构造能解释已表示来源的共同类型项，未来验证另行负责。

现有 `compile_support_transfer` 为一个可直接保留的特例。向一般语义拓展时应去除“必须降低为固定copy/lookup/joint_lookup才可拥有可执行语义”的唯一入口，而保留这些表达为可共享优化实现。等价优化必须有同一实际输入输出查询的保持证书。

### 5.4 有界步骤、开放前沿，避免伪完备与饥饿

这里的每步有限指计算任务可以保存和继续，并非减少正常配置或删候选。

建议在现有构造前沿保存以下语义，每项都有用途：

| 前沿内容 | 为什么必须保存 |
|---|---|
| 当前原始证据及解释版本 | 恢复时确认没有把新数据强塞到旧已完成证明中 |
| 当前可调用定义集合的语义标识 | 区分语言扩展，不以无关全局库版本使全部重算 |
| 当前项长度层与算子/参数组合的确切位置 | 恢复不从0重新枚举，有限候选最终能被访问 |
| 已生成项的语法键、已证等价类及测量缓存 | 去重复计算，保留尚无等价证明的竞争表达 |
| 悬而未决的输入、绑定、输出范围 | 区分搜索尚未算完与确实缺新公开证据 |
| 消费者需要的有限查询集合 | 当前必要修订优先完成；不要求每个动作穷尽无限语言 |

公平枚举可采用可续交错遍历：

```text
每轮按最旧未处理任务取一个构造范围：
    固定本次证据与读语义快照。
    遍历项长度层d；列举输入长度之和为d-1的所有分配。
    遍历类型匹配的operator及其参数笛卡尔积。
    先检查类型、相位、自由变量、闭域与定义终止资格。
    对合法项规范化，已有“证明等价”才合并。
    已测量同值项共享评价，但保留原表达。
    对具体源查询逐项求值，三值判定不确定范围。
    一个可用候选立即进入普通验证/必要消费者，不等待全层结束。
    将精确游标及真实剩余义务写回原前沿。
    轮换到下一个范围，保留本范围尚未遍历位置。
新定义/证据到达：
    入独立增量任务；旧快照前沿不反复重置。
    有实际关联的旧模式按新解释身份重开。
```

项长度层在固定有限词汇及有限基础常量集合下是有限的；若通用整数常量也逐步扩展，常量级数、项长度和任务范围必须交错，不能先枚举完全部整数再组合。现有高优先级必要修订可抢占，但不能永久饥饿其他可构造候选。

循环结束只能是“本次已声明有限比较域遍历完成”，不能声称“没有更多可学习机制”。探索性无限前沿不是每次L/R的全局完成条件；当前实际反例牵连的资格与有限必要责任仍必须闭合，不能借无限搜索推迟撤回。


## 6. 对象/多部件构造与三方向竞争

`Grounding.support_candidates` 当前只是一个可见候选源，不应把它当最终对象真值。建议接入原动态角色/支持前沿的生成规则：

- 拆分：对当前支持S及可执行成员谓词P，生成S∩P与S∖P。P来自公开结构、已学关系或合法历史；输出未读部分保持未知。允许对一个连通块内部拆分。
- 组合：对同一事前范围中的k个候选支持生成类型合法组合；k按可续层递增，不以“相邻两块”作永久限制。不因两部分同时变化就宣告同一对象。
- 对应：在当前公开相位内生成一对多、多对一及竞争对应，保留每条支持/身份的来源。当前Grounding匹配中断必须保存shape索引、候选锚点索引、已检查量与已产生候选；恢复不重头开始。
- 角色：对象成员与功能角色分开。两个不同对象可共享功能角色，同一对象可有多个功能角色。
- 对同一异常至少允许对象绑定、作用条件、历史状态、作用结构这些可表达方向共同竞争；方向未搜完不是已证错误。
- 只有所有当前合格、完整且适用解释在某必要查询上同意，且已有独立验证支持该合同，才可复用该局部查询的控制资格；不要求整世界模型唯一，也不能忽视未完成解释域。
- 新对象版本交由既有G/U/W及实际依赖失效线路处理。反向修订不改写旧票据；需要重新绑定/重新拟合的范围和不可达对照必须留下。

BACG中“高层问题要求对象重分解”要有真实入口：原任务中的必要输出或可区分预测→调用该成员/组合搜索→候选变化影响原作用绑定→原任务获得可执行实验或明确缺证据。只向对象列表增加一个新候选没有形成双向校准。


## 7. 新定义如何真正成为下一个定义的构造输入

### 7.1 发布同时更新消费入口，而不是只更新文件

`publish_constructed_definitions!` 和 `publish_stitch!` 保持原单写者。定义发布的同一检查点同时持久化语言增量解释任务身份，或足以确定性重建这些任务的增量依据；具体重解释计算随后执行。不要求发布同步执行全部重解释，也不允许恢复后出现“已发布但旧模式永不重开”。沿原调度器按实际依赖执行：

1. 将新定义的输入/输出类型、相位、具体body及资格接到原构造registry。已有源码已具备库注册，不需要第二张“V16语言表”。
2. 根据结果类型和实际读关系索引召回可能使用它的旧模式/待解决问题。不能只查询已有readers，因为首次出现的新定义以前不可能有reader；须同时有“能生成/回答哪些类型的查询”的用途索引。
3. 将“旧事件+新解释类型+具体范围+新定义语义读集合”作为解释身份；真实事件ID与原冻结预测不变。
4. 在共同项语言中真实构造 `Call(DefA,args)` 参与投影、连接、作用约束或程序组合，形成DefB源项。DefB可与其他定义竞争，不能只给DefB贴depends_on。
5. DefB的发布检查重建其完整body依赖，验证不存在未定义引用或不合格循环；源项回代与源外预测分别记录。
6. DefA若被修订，只使真正读取其相关语义/资格的DefB用途重新验证；同源原事实保留。DefA新版本语义不同应是新ID；不能覆盖旧定义body。

### 7.2 四种资格不合并

| 资格 | 可以做什么 | 不能推出什么 |
|---|---|---|
| 类型/执行合法 | 在声明输入域执行、参加候选构造 | 没有实际证据就不能叫已学机制 |
| 来源回代成立 | 解释所声明来源；可成为待验证候选 | 不自动取得源外预测或因果稳定性 |
| 前瞻预测得到支持 | 该绑定/条件/必要输出范围内已有真实验证 | 不能给其他对象、端口、条件自动背书 |
| 可靠控制合同成立 | 原仲裁可在该范围实际采用 | 子表达可靠不自动使任意组合可靠 |

用于探索的新定义可以尚未取得稳定控制资格，不能要求所有父定义都先通关才允许构造；但这种资格必须传递到整个候选，不能从父定义的稳定部分借来子定义的控制标签。

### 7.3 不要求自引用代码才算递归生长

V16主要验收是DefA发布后参与DefB构造，再参与DefC等开放扩展。定义依赖通常保持可展开的有向无环关系。真正循环关系仅在有限域、单调算子及明确最小不动点语义下执行；带否定的递归必须另给分层语义，未落实前保持不可执行候选。程序循环须有具体退出、失败和状态进展义务；不能以while无界执行表达智能。


## 8. 补充：通用输出关系如何真的进入既有作用、预测与反馈

### 8.1 最新代码中的接线边界

最新读取 `JointMechanisms.jl`：

- `EffectModel:1–30` 是固定视觉/计量字段；`JointMechanism:50–65` 的effects是EffectModel向量。
- `motion_fragment:588–598` 与 `result_model:660–716` 读取open_effect_value；后者只认识translation/count/measurement/pigment/selection，其他family直接error。
- `evaluate_joint_rule:748–843` 逐已有族绑定；`scope_key:848–853` 与 `plan_channels:856–863` 把固定族转换为单值通道。
- `measure_joint:893–983` 逐族读取真实后态，部分端点未知已有逐项处理。
- `OnlineSession.activate_constructed_schemas!:1470–1535` 先识别count_shift/display_shift/pair/selection，再通过observed_joint_model构造和fit_joint_condition激活。

因此，在Library存body或让RelationQueries能解释body都还没有完成普通控制接线。这是现有V16计划必须明确补足的工程工作。

### 8.2 明确采用现有owner内的类型分派

建议施工选择是：在 `JointMechanisms.jl` 内为一般关系输出补一个类型化作用实现，和现有EffectModel服从同一作用端口协议；`JointMechanism` 仍是唯一共同机制owner。不要把颜色/形状字段填假值来塞入现有视觉EffectModel，也不要创建另一组“V16规则”集合与控制器。现有五类作用继续作为有明确语义的作用实现，不是在一般作用失败后尝试的fallback。

在文档中可将新实现暂称 `RelationalEffect`（拟新增类型，具体名称可按项目命名），需要存的不是另一份事实库，而是：

- `definition`：实际可执行派生定义的语义ID，方便冻结与失效；不是显示名。
- `input_query`：从当前事前公开帧、合法动作、可用历史求共享输入绑定的已有typed wire表达。
- `output_query`：用上一步输入生成预期输出约束关系的已有typed wire表达；读取的原子全为before/合法history，after只作为预期输出列的类型，不能读真实after Atom。
- `ports`：要被验证的有限输出查询声明，每项说明输出列、当前绑定、相位/窗口、必要性及与其他端口的共享变量。它们可以是像素、成员、计数、关系或公开结果查询，不需要新的游戏族。
- `reads`：上述表达实际读取的定义语义和资格；具体当前帧读在每次求值返回，不能在静态定义中缓存未来实例。

这些项分别直接服务冻结、事前求值、预期输出、真实验证和局部失效。按同一 JointMechanism owner 的通用作用协议落实这些语义；如复用等价的已有表示，必须逐项给出对应关系，不能只加 family=:relation 标签。

原代码凡直接访问family/template/measurement的地方要按“输入绑定、输出生成、范围键、公开后态观察”四项语义分派，不能仅改Vector元素类型而漏掉旧消费者。保留原数值、视觉、联合资格的正确检查，不用通用路径静默跳过它们。

### 8.3 编译、激活、预测、反馈的具体算法

拟新增辅助函数均放现有 `ConceptConstruction.jl` / `JointMechanisms.jl`，原入口调用：

```text
ConceptConstruction.compile_relation_effect(schema, signature, used_library):
    1. 从schema真实body获得参数/列类型，遍历实际Call依赖并验证可展开。
    2. 对源关系分解出输入列X、输出列Y及其共享变量。
       来源ID只在证书；真实after读取只用于来源验证。
    3. 枚举类型合法的 input_query 和 output_query 组合：
       input_query 只读before和当前已有历史；
       output_query 从已绑定输入构造候选输出值/关系；
       根据源Y回代逐项检查，不能把Y值当作运行输入。
    4. 为每个声明Y投影构造可读的公开验证query；
       无法编译成真实公开验证query的输出保留表达缺口，不发布控制接口。
    5. 返回可执行作用候选、来源证明及剩余前沿。
       不要求源内已唯一；多个候选全部保留。

OnlineSession.activate_constructed_schemas!:
    1. 从schema类型/实际body能力进入对应编译器，不再仅按语法头决定可激活性。
    2. 对一般关系作用调用compile_relation_effect，使用原JointMechanism装配。
    3. 用原fit_joint_condition/active队列拟合条件和资格；
       即使编译成功也没有自动confirmed/control标志。
    4. 为合格候选注册普通预测与区别实验所需的真实query/依赖。
       缺输入、不可验证输出、未闭绑定域分别保留具体义务。

JointMechanisms.evaluate_relation_effect(effect, before_context, action, history):
    1. evaluate_relation(input_query)得到共享绑定关系B及真实read_set。
    2. 对B中的每个合法绑定求output_query，返回联合输出关系J。
       用Join/Project保持共享变量；不能先把每个输出边缘化再任意组合。
    3. 若B部分或存在未决定变量，保留J的known/possible及缺失范围。
    4. 根据ports从J产生各端口投影，生成完整的联合关系标识与完备性。
       必要端口在所有合格绑定中同值且已有该范围验证，才可产生确定控制投影。
       多后继若已有消费者能对完整关系规划则传完整关系；否则交区别实验。
    5. 返回原预测冻结需要的实际读、必要查询、逐端口状态及联合合同。
       不能为了配合旧expected字段，任取第一个绑定或第一个输出。

JointMechanisms.measure_relation_effect(frozen_contract, original_receipt):
    1. 对每个原冻结port先检查原窗口/相位/连续性/公开可读域。
    2. 只用该port公开验证query读取真实回执，并保存原来源。
    3. 有确定冲突则refuted；完整验证满足则supported；缺读/未定绑定则unknown。
    4. 将同一真实共享绑定下的联合结果与原J比较。
       各边缘分别存在不能证明联合tuple存在。
    5. 返回原measure_joint形状的actual/assessments/reasons/unresolved_ports；
       联合合同与逐端口资格分别进入原结算/撤回。
```

`scope_key` 对一般关系端口使用“定义语义+输出query语义+绑定+窗口/相位+必要投影”的稳定键；不能仅用颜色、坐标或family。冻结后键不随新对象定义改写。旧支撑身份变更只影响下一轮绑定与读资格。

`plan_channels` 不应通过构造各边缘的笛卡尔积伪造控制后继。确定投影保留原单值模式；有多个可能后继的通用关系必须携带原联合合同，只有具备相应语义的现有规划消费者才能使用，其余明确保持unknown/需实验。

必须同步审查 `EffectConditions`、`OnlineSession`、`ProgramSemantics`、`RelationTasks` 中直接读EffectModel字段和fragment.family的调用点；同一提交给出数据从compile到真实measure的完整链。缺任一端不能宣布一般作用已完成。

### 8.4 通用输出构造不能偷读未来

对于例如“用两个事前输入关系计算某输出关系”，运行时只实例化前态已知行；输出值从类型化运算、现有学得定义或候选关系约束产生。源观察的after只参与搜索时判定某表达是否重建来源。不存在可执行事前表达时，就只有来源关系事实与待解决构造问题，不能靠把观察到的after值塞进闭包参数取得未来控制。

这保留了原关系解释器的强相位检查：不新增任意phase字符串，不在prediction模式给after Atom伪造SceneAfter上下文，不把receipt-source可读性扩展到未发生事件。


Relational Image（关系像）是把一组合法输入绑定，通过一个纯函数或有限约束映射成输出关系。这里确定只新增一个通用关系算子 `ExpectedRows`，继续使用原 wire、registry、RelationEvaluation 和读依赖机制。它不读取真实未来，不建立第二种表达树，也不产生已观察事实。

### 8.5. 确定的算子签名和 descriptor

`ExpectedRows(B, D1, ..., Dk)` 的参数全部是现有关系表达。B是当前事前共享绑定关系；Di是可选的有限输出候选变量域，同样从事前公开输入、已有语义或明确的有限合法域构造。确定输出时k=0。Di不是未来答案，不能从after Atom取得。

在 `RelationQueries.jl` 新增 `expected_rows_operator!` 和 `validate_expected_rows_descriptor!`；沿 `relation_operator!` 注册，其output仍用现有 `query_sort!` 声明列类型与相位。沿现有 descriptor 的 kind/layout 结构：kind 为 ExpectedRows，下表其余项放入 layout（不另建一份顶层平行配置）。所有内容进入原 operator digest。

| descriptor项 | 确定含义 |
|---|---|
| `kind = "ExpectedRows"` | 原 apply_relation_operator 的一个新分派；不按游戏分派 |
| `version = 1` | 此纯计算语义的版本，进入原operator digest |
| `parameter_sorts` | 按 B 的列、D1 的列……依次展平后的参数类型；编译器从各输入header推导并核对，调用者不能谎报 |
| `head` | 与输出header等长的wire表达列表；第j项计算第j输出列的候选值。使用既有Param/Call/Const节点，Param仅指本行展平参数 |
| `constraint` | 返回Boolean（运行值为Bool）的同一wire表达；对本输入及候选变量判断该联合输出是否允许。无额外限制时调用已注册零参true算子 |
| `scalar_dependencies` | head/constraint实际Call引用的派生定义闭包；由body遍历生成、检查并计入语义ID，不接受仅由日志声明的依赖 |
| `result_role = "prediction"` | 结果是期望输出约束；禁止以observe_relation!写入真实原子事实；进入原冻结预测及端口合同 |

输出header、输入sort和read_rule沿现有operator定义，不重复放另一份可能冲突的header。每项head输出必须与输出列的基础值类型完全相符；相位是声明的预测目标相位，不是对真实观测的改名。已有Rename继续只重排列，不能承担此功能。

head/constraint在注册时以相应parameter_sorts按现有wire定义检查器验证；其中不得出现Slot、Atom、场景读取、任意宿主语言调用或未定义递归。它们只能读取上述传入的参数，调用白名单中已实现的纯标量语义及其可展开派生组合。无需新增一种表达语言。

最小纯标量语义在同一registry明确定义：类型保持的参数/常量引用、Integer的加减乘、同类型相等、Integer大小比较、Boolean的与或非、两分支同型的条件选择。可以复用项目已有同义实现，但必须逐项核对实际语义后注册。除法、颜色/整数转换、求最值等不是默认可用；确需使用时补清楚合法域/边界/非总函数处理。不得依靠Julia eval执行生成文本。一个算子在声明域内出现实现异常是F，不能当unknown掩盖；缺失真实输入或未完成域才是unknown。

### 8.6. 执行算法

在 `RelationQueries.jl` 的 `evaluate_relation` 增加受调用点控制的 `purpose=:observation|:prediction` 语义参数；不是用户运行配置。默认真实查询仍执行既有相位合同。事前预测或构造时对原前态重放的预测求值可以传 prediction；来源回代之后另读真实 after 验证，不能在这个预测求值内部读取它；普通source/observed原子注册拒绝把ExpectedRows结果当观测。

拟新增 `exact_expected_rows` 放在 `apply_relation_operator` 相邻位置；拟新增 `evaluate_pure_scalar_wire` 在同文件内解释上述白名单/已学纯定义。二者不建新owner。

```text
exact_expected_rows(evaluation, B, domains, descriptor, purpose):
    require purpose == prediction
    require 输入RelationScope一致，且所有原子读取仍满足before/合法history
    require descriptor与已注册输入/输出类型、实际依赖完全一致
    rows = 原RelationTable格式的去重联合输出行
    undecided = 空的具体剩余范围

    以原可续枚举器遍历 B × D1 × ... × Dk：
        保存B行及各域行的联合索引；不先把输出分解为独立边缘
        params = 按声明顺序展平各行
        allowed = evaluate_pure_scalar_wire(constraint, params)
        若allowed为false：跳过这一候选联合行
        若输入不完整而该行仍不能判定：
            保存具体未知绑定/域；不输出伪false
        若allowed为true：
            output = 逐head表达计算值
            校验全部值与输出header、合法域
            把完整output tuple加入rows
            相同tuple合并替代来源证明，不累加独立现实证据

    完整性 = 所有输入枚举和声明域都完整
              且当前乘积前沿已结束
              且所有必要值计算完成
    未完整：返回known rows + 实际剩余范围/游标，不能宣称排除其他后继
    完整且0行：对当前候选合同判无可行后继，不给控制资格
    返回与原预测合同绑定的联合关系、read_set、完备性和未完范围
```

输入域为空且不完整时，输出是未知，不是证明没有作用。完整空域证明的是该候选在当前输入无可行输出，不能被解释成“任意必要输出均真”。多个输入绑定产生多个输出时，保留整组联合行；不能任选第一行，不计算各列边缘笛卡尔积。

返回的来源见证说明“由哪些事前事实和候选语义计算出该预期”，并不证明真实未来已经符合。原RelationTable没有充分表达未完组合游标时，将游标放回原构造/预测工作owner；不可通过设domain_complete=true隐藏未完范围。

### 8.7. 与当前函数的唯一接线

1. `ConceptConstruction.compile_relation_effect`（拟新增）：编译B、可选Di、head/constraint及原公共验证query；源验证允许读取已确认after，但运行时签名只有事前关系和候选域。若只得到真实after表，无法找到合法ExpectedRows表达，则留下表达缺口，不能激活预测。
2. `OnlineSession.activate_constructed_schemas!`：把通过类型与来源验证的关系作用接到原JointMechanism和fit_joint_condition；声明普通冻结端口，并保留尚无源外支持的候选资格。
3. `JointMechanisms.evaluate_relation_effect`（拟新增）：调用同一evaluate_relation(...,purpose=:prediction)，取得联合行J。每个必要端口是J的一个已声明投影；共同单值或完整多后继按原消费者能力处理。scope_key包含具体输出query、绑定、相位和定义语义。
4. `JointMechanisms.measure_relation_effect`（拟新增，由measure_joint调用）：对原冻结端口从真实回执执行独立公开验证query，再比较观察tuple与原J。若必要相位缺失则unknown；实际完整tuple不在完整J中则refuted；完整被包含且其余必要条件成立才supported。
5. `EffectConditions`、原预测结算、程序接口与独立验收器：读取同一联合合同和逐端口结果；不以边缘各自supported代替联合关系成立。

冻结后的输出域、候选关系和必要端口保持原样；新的对象定义、语言或模型不能回填原预测。

### 8.8. 端口、变量与未知的最后边界

ExpectedRows的输出可以是坐标/颜色/计数/成员等已有类型关系，前提是有真实公开验证query。不能凭生成字符串构造一个未经身份校准的RoleAfter对象并宣称对象连续性；对象身份未知时，输出先落到可公开验证的像素/成员关系，身份对应另保留竞争义务。

一个必要端口的投影虽单值，若当前联合关系不完整且尚有其他合法绑定可能改变该投影，仍然unknown。只有通过实际完备范围证明或者已证该投影不依赖未完变量，才能使用局部确定结果。这样的局部证明不能给整个联合控制合同背书。



本批坐标、位移和像素输出用当前已支持的 Integer 列及 Color 列，例如 x、y、color 分列。relation_value 当前不能凭 Coord/Delta 类型名接纳元组；若采用复合单元格，必须同批扩展值检查、编解码、行规范化和独立检查。布尔注册类型统一用已有 Boolean，运行值为 Julia Bool，不再注册一个同义 Bool 关系列类型。

### 8.9 嵌入表达的依赖与预测角色必须真实传播

ExpectedRows 的 head/constraint 仍是原 wire 节点，但位于算子描述内。必须扩展现有语义遍历：同时遍历定义 body 与已注册描述中的嵌入表达，重建实际纯标量 Call 的依赖闭包。constructed_definition、definition_semantics、check_register!、scoped_search_library 和独立来源检查都须识别这些实际依赖；只填 scalar_dependencies 列表而不重建不能通过。缺失或有未证环的依赖拒绝注册，不能把它藏成一个不透明原语。


注册顺序须一并调整：先收集全部已声明类型、算子与定义的签名，此时只是待验证签名视图，不赋执行资格；再对“定义 body＋ExpectedRows head/constraint”构成的联合依赖图拓扑核验，最后按依赖顺序建立可执行 registry。所有引用存在、类型/相位正确、无未证环才允许发布。不能在 primitive 注册阶段因 DefA 尚未装入执行表便跳过校验，也不能把待验证签名当已成立定义调用。

生成器保存逻辑表达及真实构造输入；优化执行器可内联，但须保留能回放的内联/替换证明。递归生长检查读取逻辑调用与原生成证据，不能只看优化后名字或一张依赖列表。

预测角色属于结果的可核验来源属性，由关系运算传播：任何操作用了预测关系，结果仍为预测关系。不能靠改 purpose 字符串或重新包装 rows 将其写成 observed；原公开材料化入口独立核验真实回执。相位保持原 before/after/transition 语义，prediction 只是用途/来源标记，不是放宽读未来的第四相位。

完整值的纯算子求值中，“false”是该候选联合行不满足约束；尚未枚举的绑定不调用标量求值器，而留在输入未知/前沿。采用无溢出精确整数语义，或按已有严格整数合同显式拒绝越界；不得以宿主整数溢出产生新的“规律”。Boolean 常量沿现有可注册零参布尔语义，不伪装为整数常量。

## 9. 九类修复的触发、操作、消费者与结束条件

这里使用 Object BACG Repair（对象双向主动因果扎根修复，OBR）的责任含义；保留原文历史两版对照，不再建一个平行枚举解释世界。每行是实现责任索引，不是新模块。

| 责任 | 具体触发见证 | 原 owner 与实际算法 | 必须到达的消费者 | 当前结束/等待条件 |
|---|---|---|---|---|
| D1 证据完整性 | event/predecessor/action/hash 不一致；重复确认；窗口未对齐；查询引用缺失 | Recorder/现有 ingestion/receipt_pattern/check_receipt_contracts：核对身份与序列；原来源逐帧读；区分非法、不可比、未读 | U、原冻结查询结算、工作根 | 身份非法为 F/隔离，不能进入置信更新；合法但不可读只保留 unknown 和具体原因。可读但尚未解释的值不能漏记 |
| D2 竞争覆盖 | 原数据有多个等价解释；某候选仅因名称/排序/某次轮转未被保留；生成前沿出现新语义 | 原 ConceptConstruction/条件/历史 owner：取同域候选；逐原正反未知重验；只按真实矛盾或已证明等价合并；保存不同 future semantics | 普通 forecast、区别提案、后续构造 | 当前候选重验已完成且每个排除有见证；未生成语法仍为持续前沿。候选一致不等于世界唯一 |
| D3 表达缺口 | 可读残差；逻辑联合不相容；合格模型结构零；实际输出无现成定义 | 共同关系解释器及构造 owner：typed relation→共享因子/反统一→guard/output 候选→全部来源重建；结构零不做概率平滑修补 | 普通开放输出查询、作用假设与实验议程 | 当前有限构造范围检完并保留剩余前沿；新定义需实际可执行，不能只注册名字 |
| D4 区别实验 | 两个合格候选在某可读输出不同，或某当前必要端口缺真实证据 | RelationTasks/原实验 owner：同域对齐→求合法命令→若当前未就绪，用 GoalRegression/程序准备→原 task_arbitration→冻结同一通道的竞争预测→原回执结算 | 候选保留/排除或条件/对象/历史修订 | 运输、访问、可读响应不是自动区分。因真实输出排除至少一个原竞争解释或明确所需未知仍存在；不可达要保存理由和唤醒依赖 |
| D5 抽象合并/留出 | 多定义在声明域共享真实接口；信息损失低；共同查询或目标实现可合并 | QueryAbstraction/现有代数：同合法域上计算候选商；检必要查询、动作细化、后继和源外留出；未知不作为相等；保留反例 | 普通 query、abstract action、目标回归、构造语言 | 有声明范围的保持证明与实际用途；低平均损失不能覆盖单个必要控制反例；尚缺源外观测则仅候选资格 |
| D6 守卫/上下文分区 | 同一当前语义类出现可比正反输出；输入抽象损失；原采用端口被反驳 | GuardRepair/fit_joint_condition/fit_revised_endpoint!/program_interface_guards：正样本 must true；反例须 witnessed false；unknown 不排除；保留并列 guards 与有限前沿 | 原 candidate_evaluation/transition_trials/program_interface_view | 当前有限 scope complete；无支持或条件无法区分时输出具体新增证据/词汇需求。不能靠 event_id、未来 after 值切分 |
| D7 对象/角色表示 | 非唯一绑定；真实差异响应与旧成员分区矛盾；跨相位身份不确定 | Grounding/支持搜索/role_language：保留分离、复合、集合、共享条件、历史等竞争；根据实际响应生成拆合/重绑候选；逐原源回代 | 新对象/角色 query、原作用/程序重绑、区别实验 | 新成员/角色有前态可执行定义及旧源对应；真实未区分时只发布候选/歧义，不能 hard merge；受影响控制重验 |
| D8 时间/模式 | 同图不同历史给出不同响应；相位延迟；顺序、重复或未来测试不同 | CircuitLearning/原 history owner：原有序回执→固定锚点/前瞻协议→缺格测试/准备→后续真实观测→qualified history state | guard/response_schema/freeze_history_prediction/普通控制或实验 | 当前可算估计完毕，未来测试必须真实完成；RESET/边界中断不伪造负样本；机制变化、绑定变化与历史欠缺继续竞争 |
| D9 生命周期/依赖 | 上述修订改变被读取定义、角色、条件、地图、程序接口或资格 | 原 Library/AssociationIndex/各 owner：实际 reads 反向闭包；撤回失效证明；保留无关/替代有效证明；重绑/重算消费者；原 CognitiveStore 原子保存 | 当前预测、任务、程序、抽象、后续构造与未完根 | 每个受影响当前消费者有重验证书或具体等待；不改旧事件/票据；因版本变更触发无需新环境惊奇 |

D1 和 D9 的同一事实可以给 D3/D6/D7 等多个竞争方向提供来源；事实计一次，不妨碍分别执行不同科学问题。去重键不能只用 D 标签或 event_id。


## 10. 具体接线：沿原函数改，不重建流程

以下辅助函数为**拟新增**，名称可在本批实现中固定；它们所在文件及职责已限定。现有三类专用求解器直接作为 owner 的实现，不保留两套永久驱动入口。

| 现有位置 | 要增加或调整的行为 | 输入各项及输出含义 |
|---|---|---|
| OnlineSession.ingest_confirmed_intervention! | 在原 query_checks、原 relation feedback 与 source pattern 完成后形成一次本事件必要事实；不得再次 ingest | event 为唯一确认身份；ticket 为不可变事前票据；pattern 为全部公开窗口；checks 为每个原声明裁决；这些均复用原数据 |
| InterventionClosure.required_* 与新 required_repair_obligations | 由原必要查询、真实用途、可读反例与当前语义变化派生 owner 工作；现有 endpoint/open/program 逻辑原封保留其资格检验 | 返回工作引用及具体根见证；owner 指现存语义所有者；scope 是原查询适用范围；reads 是实际事实/定义版本，不是全库版本 |
| InterventionClosure.adjudicate_intervention! 与新 finish_required_repairs! | 从三类顺序完成扩为“有限当前责任+动态依赖”的单一驱动；动态新责任先去重再续算；不以队列空代替结果有效 | 既有 work 保留 event/before/response/ticket 和原超时事实；owner result 带具体完成证明或缺证据问题，解释见下节 |
| OnlineSession.repair_open_effect_condition! | awaiting 结果明确区分尚未算完、缺绑定证据、缺支持响应；接原角色/实验 owner | missing 必须定位到冻结端口和所需可读关系；consumer 为后续实际问题/绑定查询引用；不能只有分类字符串 |
| TransitionExperiments.sync_support_language!；AssociationScheduler.interpretation_work_id | 扩展新语义版本/真实资格变化的局部唤醒；保留既有 support_role_interpretation | 新 reads 记录实际引用的 definition semantic digest 和 source；同身份重复恢复不入账第二次 |
| RelationTasks.freeze_question_contracts/settle_service!/task_arbitration | 接收 D4 的区别/准备问题，沿现有 source owner 交付；保持科学问题与访问服务两层结果 | contract 包含原假设/预测/通道/域、合法动作、准备链和未知；settlement 记录实际区别依据或未决原因 |
| CognitiveStore.cognitive_progress/checkpoint_cognition!/recover_cognitive_watermarks! | 将增量必要根与 owner 结果写入同一快照，重建所有根/状态和原票据 | 继续现有计数和完成水位；open 请求不能被移出总分母；后续 new definition 重读不新增真实 action |
| scripts/v14_public_validation.py 原 checked_event_closure、required_open_refutations、checked_open_effect_fits | 独立从原公开事实/定义/用途重建应有责任与每项结束证明 | 验收读取语义表达并独立求值；新语法不识别要显式失败/未覆盖，禁止跳过新增 owner |


## 11. 必要工作的有限闭包及恢复伪代码

伪代码中的 owner_step 使用原具体求解器，含义由下列映射固定，不留下一个万能“优化”黑箱：
- endpoint → fit_revised_endpoint!，保存原 condition frontier 和排除域；
- open effect → repair_open_effect_condition!，保存原 joint/association/guard frontier；
- program → finish_required_program_condition!，必须经 program_interface_view 实读；
- binding/representation → 原支持/角色搜索，对当前已读窗口和必要角色查询生成可比较绑定；
- history → 原 response/history model collect 与冻结 protocol，不启动第二历史库；
- dependency → 实际受影响消费者的原查询、forecast、interface 或 abstract-map 检查。

~~~text
在原 ingest 仅执行一次并持久化后：

roots := 由原采用用途、全部已读窗口和原查询结果独立派生的必要根
current := 冻结此次任务实际读取的源事实、定义、合法域
work := 原 intervention_closure.unfinished[event]

先撤回被真实反例/失效读取否定的当前资格
把 roots 写入 work；先存快照再进行可中断计算

循环选择一个尚有当前有限计算的 owner 工作：
    校验工作仍对应同一 event / ticket / receipt / 语义读取
    使用保存的 frontier 续算该 owner，禁止重新 ingest/settle 原预测
    对返回结果逐项判断：
        还存在当前可计算未完任务 → 保存 cursor，仍未完成
        发生实际异常 → 保存 F 与原错误，不能当 missing evidence
        达到真实必要优化时限 → 保存 T 与 first_timeout，不清原事实
        当前 scope 完成 → 校验证书与实际当前消费者
        当前 scope 完成但还缺真实观测/词汇 →
            保存明确缺口、后续原任务身份、唤醒条件及保留的开放前沿

    如果出现实际新语义/资格变化：
        查询真正读取旧语义的消费者，不扫描全库强行失效
        对受影响当前已采用用途/必要查询追加重验工作
        对纯未来新组合追加持续构造工作
        相同工作身份去重；不同 owner/不同科学问题保留
    原子写入 owner 状态、工作进度、当前资格与所有未完根

当每个必要根及其新增当前依赖都：
    有当前计算完成证明与消费者；
    或有已完成当前计算的具体缺证据交接证明；
才按原规则从实际学习/可靠应用生成最终 L/R。
否则保持 O/T/F，不依赖队列长度或 attempted 字段。

下一动作只从原 task_arbitration 派发：
    读取当前资格和绑定；
    正常控制不能读未完成必要语义；
    已有端点独立派发例外必须满足原真实 T/隔离 F 证据与完整读隔离。
~~~

“缺证据交接证明”不豁免本次必要的撤回、事实解释、源回代及已有有限拟合。它只说明已具体识别并保留了当前不能凭已有观测决定的科学问题。若后续新增词汇使该问题可计算，按语义 work ID 唤醒，不改写原票据或新增确认事件。


## 12. 双向校准时的依赖与原子发布

### 12.1 两张图必须区分

**Executable Definition Dependency（可执行定义依赖）**描述表达式引用哪些定义。普通派生定义必须有已注册输入/输出类型、相位、合法域和可展开依赖。递归关系必须有明确有限域上的单调不动点，递归程序有可检查终止/退出语义；未证循环不能发布。

**Repair Influence Dependency（修复影响依赖）**描述一个定义/绑定/资格变化会使哪些当前用途需要重验。对象与作用可双向影响，因此这张图可以有环。对其 Strongly Connected Component（强连通分量，SCC）做局部批处理：
1. 冻结该分量本次实际来源和外部已知接口。
2. 将直接失效资格置为不可用，但保留竞争解释和原始证据。
3. 在暂存视图内完成有限的成员、角色、条件和输出一致性检验；相同候选和证据只处理一次。
4. 对每条引用检查是必须同时成立的依赖，还是有另一个仍有效证明可支撑的替代依赖；不能因一条旧证明失效撤回全部无关用途。
5. 若仍需新观测，保存联合竞争问题及当前不合格资格；不能来回改名/版本直到“看似稳定”。
6. 经当前普通消费者重验后一次发布 coherent 视图，旧冻结预测仍按旧版本结算。

这里的“分量完成”是本次有限依赖任务结束，不是证明所有可能对象/模型达到了全局科学不动点。

### 12.2 一次对象后继的确切行为

假设原对象 O 的成员支持被真实差异作用反驳。新候选可以是 O 的两个成员子集、多个物体的集合或同一公共条件支配的两个对象；不在这一步预定哪个正确。

- 保存原 O 的可读支持、来源与旧版本；后继候选携带事前可执行成员条件、相位/历史范围和原像素对应。
- 查实际读取 O 成员/角色的已用作用端口、条件、抽象、程序步骤和任务；先撤回不能在新候选下成立的当前资格。
- 重新解释原来源只能使用原真实帧；源回代可以读 after，未来 guard/参数绑定只能读 before 与合法历史。
- 对各竞争后继求当前必要端口；一致部分可保留已独立证明资格，歧义部分保留 unknown。
- 各候选在可达命令上的预测若不同，形成原议程的区别实验；预测不异就继续保存竞争，不能共动硬合并。
- 新定义被普通 query/constructor 消费后可以构成学习证据；控制资格仍需其自身实际适用域证据，不能继承父对象/父定义的置信。

### 12.3 最小事务边界，避免把求解变成全局锁

沿既有唯一前台写者和不可变后台产物实施三步：

1. 先将反例导致的资格撤回、受影响工作根、原票据和旧语义引用写入同一认知快照，原子切换现有 current 指针。旧控制立即不可用。
2. 昂贵拟合、对象重绑和历史识别在 owner 暂存视图/不可变任务快照执行；边算边保存 frontier，不持有发布锁等待求解或跨进程返回。
3. 提交时重验真实当前前提，写包含受影响新版本、资格、消费者检查和未完根的一个 manifest，再切 current 指针。无关 owner 复用旧内容，不全库重写。

原票据和来源按原冻结身份校验；新产物的当前适用前提按当前真实读取校验。被此次修复故意撤回的旧资格不要求仍有效，否则修复会自我否决。发布前中断恢复“已撤回资格+原前沿”，发布后恢复完整新 manifest，禁止混合“新对象+旧程序资格”。

强连通分量只作用于本次有限影响图；不等待全库、全部未来词汇或无限搜索达到不动点。分量缺证据时可保存明确不可用资格及后续问题；仍有当前计算时保留原 O/T/F。无关知识保持有效，不代表可绕过原行动闭合/独立派发条件。


## 13. 独立派发、恢复与不可达实验的边界

### 13.1 端点独立派发

当前 independent_of_endpoint_fit / independent_action_scope 已校验原阶段、其他必要拟合完成、真实端点超时或合格隔离故障、隔离快照、原始实验来源及禁止读取认知声明。不同 action ID 或同场景不相交点击支持是现有原始派发资格的一部分。其含义是**不读取未完成认知结果**，不是断言两个动作在真实隐藏环境因果上独立。

V16 新增对象/历史/程序必要责任后，不能沿用“required_other_fits_complete 只数 open/program”而忘记新 owner。应由同一当前必要责任集合重建全部未完成写集合、已撤回资格及当前新动作的实际读集合；全部新 owner 的必要安全/语义处理已闭合才允许原例外。不能将缺少观测、轮转未到或未知误标为 T 来争取派发。

### 13.2 恢复顺序

原票据/确认事件→原 source_semantics 阶段→当前所有未完根→各 owner frontier→旧资格撤回/新资格待验→当前消费者→最后裁决。确认已经落盘的命令绝不重发。任何中断点恢复后：

- event、before、response、decision hash 和原实际 reads 不变；
- 重新计算不增加相同事件的训练次数；
- 原 first_timeout 保留，即使当前状态由 T 变 O 再变 L；
- 任意较早未完根都阻断连续完成水位；
- 新词汇对旧源的重解释只增加 interpretation 工作，不增加 N；
- 新后台结果若原真实读取已被改变，则重验/继续原前沿，不直接发布过期成果。

### 13.3 真实不可达与暂时未就绪

区别问题至少区分三类情况：
1. **已有合法直接动作：**冻结所测通道及竞争模型，参加原仲裁。
2. **需要准备：**从现有合格作用/程序/历史转移回归所需事前条件，形成可执行准备链；每步验证真实必要输出，准备失败本身成为反例。
3. **当前无可证明准备：**保留具体缺失条件、被阻断域/边界、真实依赖和唤醒条件，不能把候选判假，也不能不断重复同一无信息动作。

同一状态新定义/新绑定/新公开动作/新合格准备出现时，唤醒相应 blocked 问题。判断“同一问题”必须包括语义/历史/输出域；同坐标和同 action ID 不足以判为已试过。


## 14. 多层惊奇、抽象损失与实际修订

### 14.1 统一冻结比较域

F 已冻结的原预测定义域是唯一来源。每次指标计算必须绑定：原事件前态、真实动作参数、相关模型及参数样本、输入条件、输出变量/类型/排列、各映射的可执行定义与版本、真实读取、计算资格。复用原 prediction/job/read_scope 等现有字段；缺哪项才扩展对应 owner 的合同，不另建指标数据库。

模型潜变量使用 Ξ=(M,θ)：M 是候选结构；θ 是该结构内经资格检查的有限后验参数抽样。模型混合权重和条件参数样本权重都必须按原随机证据条件化；固定设计变量不再次作为随机证据重加权。所有统计只声称是所声明结构集合及有限后验近似内的计算，不声称真实环境的完整贝叶斯后验。

共享同一数值结果的缓存键必须含“模型读范围、输出载体、输入条件、投影定义实际版本”，不能只用当前 epoch 或标签名。修订任何实际读取项，就重算受影响部分。

### 14.2 多层惊奇：先求冻结质量，再作分解

Surprisal（自信息/预测惊奇）采用自然对数，单位 nats。对于同一冻结预测 q 和实际观察定义的嵌套事件：

E0=Ω ⊇ E1 ⊇ ... ⊇ Ek，
qj = Σξ wξ Σy∈Ej qξ(y | x,a)，
Sj = -log(qj/q(j-1))。

完整、严格正质量时 Σj Sj = -log qk；先混合各模型质量，再求条件比值。不能平均各模型的条件惊奇来冒充混合分布惊奇。

共同细化由映射的原像交集构造。例如两个视图 α、β 对同一 y，先构造 Z=(α(y),β(y))；不能把 -log q(α(y)) 与 -log q(β(y)) 直接相加。事件集对未知端口保留“没有施加该坐标约束”，而非施加值0/false。

拟扩展函数 `frozen_projection_layers` 放在 `CircuitLearning.jl`、靠近 `nested_circuit_mass`。其输入分别是：原冻结成员及权重、完整输出类型域、当前真实可读值、当前已冻结映射及偏序关系。输出仍复用现有 layered_mass，增加真正被编译的一般映射身份与原像关系；返回每层质量、质量资格、条件界/点值与定位反例。

算法应做到：

```text
冻结输入 -> 校验所有映射引用同一输出域
对各映射在当前观测上求值：
    若不可读/绑定歧义：保留未解映射，不创建虚假的观察值
    否则用映射值的原像构造事件关系
对每一条父子细化边：
    验证 child_relation ⊆ parent_relation；不成立则构造共同细化
对同一组原冻结成员分别求所有事件质量：
    已排除成员按原证据排除；未完成成员保留其原非负质量上界
    不把剩余完成子集的权重重新归一化为全模型
对每条有效边：
    完整且 parent>0、child>0 -> 条件惊奇点值
    完整且 parent>0、child结构零 -> 结构反例及∞，不作普通参数平滑
    parent结构零 -> 条件未定义，定位更粗层的第一个拒绝；不算∞-∞
    质量未完成 -> 条件上下界，点值不存在
    log质量有限但exp下溢 -> 数值下溢，仍用log域运算；不伪称结构反例
将首个真实拒绝/联合冲突传给原 response_conflict_revision 与相关语义 owner
```

现有函数的 status 名称已经存在，直接沿用，不建立第二套含义。计算超时/后端失败也不是低概率观测；必要工作进入原 F/T/O 处理。

### 14.3 输出抽象丢失的信息与动态映射的生成

对于固定 x,a、冻结联合 q(Ξ,Y)，输出映射 Z=α(Y) 的损失为：

Dout(α)=I(Ξ;Y)-I(Ξ;Z)=I(Ξ;Y|Z)。

候选细化 α'=(α,ψ) 恢复的量：

Gout(ψ|α)=Dout(α)-Dout(α')=I(Ξ;ψ(Y)|α(Y)) ≥ 0。

当前代码将结构信息和给定结构的参数信息分别计算后相加，这是上述链式分解的有限后验实现。参数部分资格不足时只报告结构部分；不得把 structure-only 与 joint 数值混作同一实验比较域。

具体修改：

1. `public_response_quotient/public_response_splits/effect_projection_positions` 的已验证映射继续作为同一生成器内可生成的语义，不另设旧分支兜底。拟新增 `declared_output_partitions` 位于现有这些函数附近。
2. 生成器只收集两类当前可执行输出关系：已有任务必要查询对应的分区；本轮构造器提供的、有类型/域/源回代证明的输出派生定义。对同一分区按等价证据去重，不按“名字相同”去重。
3. 对每个候选 ψ，用 α' 的共同细化分区映射完整输出赋值，调用现有 `output_information_loss`。同一 q 同一权重同一目标，不重训练后再相减。
4. 正增益只生成细化候选及需要测量的具体输出端口，不直接授予稳定控制。
5. `evaluate_circuit_designs` 冻结候选映射及其读依赖；`confirm_output_projection/confirm_effect_projection` 仅依据真实后态验证这张原票据，不能动作后换一个更漂亮的 ψ。
6. 复用 `published_output_projection/published_effect_projection` 的普通预测读取。新通用映射经当前消费者使用，产出实际新语义；源外验证、控制采纳、可靠性继续分别取证。
7. 若目标要求合并而非细分，使用同域等价商候选并交 `control_mapping_witness`；Dout 小或等于0只证明该冻结模型内的区分信息保持，不能替代全部必要控制端口的等价检查。

### 14.4 输入信息损失：避免“换了细域就宣布零损失”

X 为声明可读的细事前变量，Z=f(X) 为已有粗分区，A 为完整动作参数，Y 为固定输出。μ 为固定比较域和权重：

Din(f)=Iμ(Y;X|Z,A)=Hμ(Y|Z,A)-Hμ(Y|X,A)。

新事前谓词 φ(X) 形成 Z'=(Z,φ(X))：

Gin(φ)=Iμ(Y;φ(X)|Z,A)=Din(f)-Din(f')。

条件：
- f、φ 对冻结 X 都是确定可执行函数；不能读取动作后值。
- 相同事件集、相同 μ、相同 Y 和同一细变量域 X。
- 数值不可来自更换之后的不同预测模型；若要比较模型改进，应另报预测评分变化，不叫该抽象损失恢复。
- 使用当前经验联合分布时，μ 可以是已确认事件等权，含每个完整动作参数。它是该观测样本分布的诊断，不是假定未执行干预的结果。
- 已读真实恒等属于观察；缺读、歧义、不可达属于未知。不能删除某候选的困难样本后与另一个候选比较。
- 如果细域 X 只是 old/candidate 的共同细化，明确标“局部相对细域”，after=0 不证明系统已保留全部有价值信息。

拟抽取 `input_partition_information` 到 `PublicFrontier.jl` 的当前 `history_conditional_entropy` 邻近位置。参数含义逐项为：固定来源事件列表及权重；固定输出读取；固定细变量求值；旧分区求值；新候选谓词求值。它只计算三张同域列联表与损失，不修改模型。

```text
rows = 原有唯一事件身份、已确认且在冻结cutoff以内的比较域
for e in rows:
    x = 从e.before及其合法前缀按固定细定义求值
    y = 从真实声明输出窗口读取
    a = 完整公开动作及参数
    z = old_partition(x); u = candidate_phi(x)
    求x/z/u的观测读取不得越过e.before；y只从e原声明的真实回执/窗口读取且不越过本轮比较cutoff
    当前新定义可重解释旧前态，但须标为历史重解释，不回填原预测或计为前瞻验证
    若任一必需读取未知：登记具体缺口，本轮不输出完整数值排序
    否则对同一weight累加 C[x,a,y], C[z,a,y], C[(z,u),a,y]
用三表分别算 H(Y|X,A), H(Y|Z,A), H(Y|Z,φ,A)
验证嵌套关系、相同总质量和非负差（仅容许已声明浮点容差）
返回旧损失、新损失、恢复量、比较域/定义实际读依赖
```

随后由调用者而非指标函数改变语义：历史定义交现有 history_scopes/PSR；对象/角色谓词交原 G owner；条件交 GuardRepair/TransitionConditions；映射交 QueryAbstraction。所有候选仍保留并列竞争，不能“熵最低”就认定真实原因。实际消费者必须读新版定义，不是只保存 recover_information 字段。


已读取原文完整§7，固定来源为：
[原V15架构§7](https://github.com/zdx3578/TddESCat/blob/afb4cfea5630f04c7ab40a55465b01612db6a668/docs/changelog/2026-12-01-V15多层惊奇与代数认知闭环/01-V15多层惊奇与统一代数认知演化架构.md#L269-L297)，blob `09e951f07ee47bdb980b7e972d602901ed7fd7e1`。

**结论：原表在定义数量、方向和基本资格上足够保留，不重写18个新公式。V16需补的是逐项计算资格、原字段到实际消费者及未计算原因。** 原文为10组、18种；本文没有将EIG、输入/输出信息损失或logBF派生差值加进18的数量。

### 14.5. 共享输入不变

原文记号：π为原信念，π0为事前变化先验，c为合格变化先验概率，π⁻=(1−c)π+cπ0，π⁺为对本次真实似然更新后的信念；q_o/q_r分别为旧模型、变化假设的同域预测，q_m=(1−c)q_o+cq_r，q_+为更新后在原事前输入上的预测。两种期望μ_i分别对应q_m与q_o。

“同域”必须包括原前态、完整动作、输出类型/值域、观察映射、模型/参数支持及实际条件。原事件的实测y来自原冻结票据所声明窗口。新定义生成之后只能产生新预测，不回写旧q。数值指标输出绑定原模型/定义/票据/真实读取；复用既有prediction和feedback，不建第二指标事实库。

### 14.6. 18种逐项接线（按原10组列出）

| 原定义与个数 | 直接输入与共用量 | 实际启用资格 | 现有位置及V16消费者 | 不可计算时必须明确 |
|---|---|---|---|---|
| Absolute Error Surprise（绝对误差惊奇）×2 | 实际y、q_m/q_o各自期望μ_i | y有真实数值含义或显式固定的有效向量编码；单位、维度、映射不变 | 原局部数值/端口残差接D3/D6/D7竞争修订；沿原作用owner使用，不能只写标量日志 | 非数值类型/未声明编码/μ所需模型未完成；不能给颜色编号或状态类别任意排序再求距离 |
| Squared Error Surprise（平方误差惊奇）×2 | 同上，共用μ_i和残差 | 同上，平方单位要清楚；明确one-hot编码时可以对应平方向量误差 | CircuitLearning:2109–2116已有Brier预测校准；一般数值残差进入原模型/条件修订 | 已有baseline_brier并非自动等于论文另一变体；缺q_m时只计算q_o变体，不重复命名凑数 |
| Unsigned Reward Prediction Error（无符号奖励预测误差）×2 | 原奖励r、折扣λ、冻结价值V(s')及Q_i(s,a) | 必须有真实奖励/价值合同、原可观察奖励、同一价值定义 | 若项目确有此合同，进入已有目标/价值用途修订；ARC公开必要目标输出依然独立核验 | 当前无此合同就“not_applicable/no_reward_value_contract”；不得以画面变化、通关标签或临时分数伪造r |
| Shannon Surprise（香农惊奇）×2 | q_m(y)、q_o(y)及log质量 | 同一声明概率域、完整成员/参数资格、原观察；多层按同一q分解 | CircuitLearning:nested_circuit_mass/frozen_event_layer及settle_circuit_prediction!已有基础；进入原scope冲突/必要修复 | 缺合格c或变化模型时q_m变体不可算；未知质量给界，结构零与数值下溢分开 |
| State Prediction Error（状态预测误差）×2 | 复用同一q_m(y)、q_o(y)，按原表1−q | 明确离散事件且概率资格完整 | 同一原事件的预测错误诊断进入原P层；与Shannon共享似然及同一修复身份 | 缺混合合同/未完成概率质量则相应变体未知；不另算一份独立证据或加权一次压力 |
| Bayes Factor Surprise（贝叶斯因子惊奇）×1 | 原冻结同域q_r(y)/q_o(y)，实际存log比更稳定 | H0/H1在行动前定义；相同输入、输出及随机条件；有可计算似然 | CircuitLearning:1872–1925冻结具体结构重置参考，1942–1972计算logBF及层增量；进入变化假设比较，与对象/条件/历史解释竞争 | 当前实现明确change_probability=null、no_qualified_change_rate；没有c不能报告γ。两假设结构零不等于变化概率100% |
| Confidence-Corrected Surprise（置信度修正惊奇）×2 | 原π与从flat/reset参考对本次似然更新后的分布，复用同一原似然与归一化 | flat参考必须正规化；同一支持与参数测度；明确只平坦结构还是整个参数联合 | CircuitLearning:circuit_confidence_references/circuit_confidence_comparison已有uniform/reset；用于原信念冲击/条件或表示重审 | 现有uniform_structures_with_shared_parameters只表示有限结构平坦且参数保持，不能称连续全参数均匀先验；缺支持或参考则不可算 |
| Bayesian Surprise（贝叶斯惊奇）×2 | 原π⁻→π⁺、原π→π⁺的KL，方向沿原表旧到新 | 同一变量/支持/密度；参数后验对同一真实似然合法；结构扩展后的不同维HMC点不能直接相减 | CircuitLearning:circuit_postdictive_update/observed_parameter_update/circuit_bayesian_update已有结构与参数旧到新计算；实际收益需原新权重/参数进入普通消费者 | 不存在π⁻的变化混合资格就不计算该变体；有限样本未合格与支持排除单列，不把正KL直接签L |
| Postdictive Surprise（后验预测惊奇）×2 | q_m→q_+、q_o→q_+的KL，共用原事前输入上的预测分布 | 同一输出载体；更新后预测仍针对原前态/动作；明确更新了结构权重还是参数联合 | CircuitLearning:circuit_postdictive_update当前scope是structure_update_with_frozen_parameter_estimates；进一步参数更新必须沿实际合格模型重算；消费者为原预测修订/跨层定位 | 当前结构权重更新范围不能冒称完整参数联合后验预测变化；缺q_m或support合法性则相应变体不可算 |
| Minimized Free Energy（最小化变分自由能）×1 | 原文规定的正规生成模型及实际变分分布/优化目标 | 存在真正变分模型和可核验优化结果；目标、域、证据与当前查询一致 | 仅相应现有变分学习owner存在时进入其拟合责任；不为凑指标新增平行学习器 | 当前没有此合同就not_applicable/no_variational_model；HMC诊断、E-Stitch代价、普通损失不改名自由能 |

数量复核：2+2+2+2+2+1+2+2+2+1=18。两个ΔSh派生差值和γ仍不另计，EIG及抽象信息损失也不挤占这18种。

### 14.7. 现有源码与原文之间必须明确的差异

当前固定实现 `0933f026737f63a850f4965eac75788020527bcc` 的 `CircuitLearning.jl`：

- `freeze_circuit_prediction:1908–1925` 已冻结 `change_hypothesis/confidence_references`；参考含义是重置前瞻结构分数或有限结构均匀、共享已有参数。它们是明确受限的比较假设，不是任意全世界模型变化先验。
- `circuit_change_comparison:1942–1972` 已计算同域logBF，明确没有合格change_rate。因此不能把已有q_r硬套一个新默认c然后声称已完成两个混合变体。
- `circuit_postdictive_update:1602–1638` 的范围明确为“结构更新、参数预测冻结”，不能与完整q_+混称；`circuit_bayesian_update:1657–1667` 则另算旧到新结构+条件参数KL。
- `settle_circuit_prediction!:2124–2135` 已将 postdictive_update、bayesian_update、confidence_comparison、change_comparison 放进同一原事件反馈。V16需要把对应原scope与真实修复/消费接通，不再造“18个诊断器”。
- accuracy中的Brier及baseline不能分别自动当作原论文q_m/q_o两变体。只有已声明的概率载体/向量编码与对应q存在才可建立该等价。
- 本次未声称对全仓库18种计算逐项作完运行验证。正文应标为原18定义全部继承、按资格启用；哪些实际值/消费者已核验和哪些未覆盖分别报告。

### 14.8. 给Codex的明确工作项与最小字段增补

1. 在原 `freeze_circuit_prediction` 阶段保留/校验已存在的 `change_hypothesis/confidence_references`；只有来源中存在事前定义、合法可校准的c才增加相应变化先验引用与q_m。没有c就保留不可计算原因，不能配置随手常数补齐。
2. 原numeric或effect查询若要启用误差，补充该查询自己的输出数值意义/单位或显式向量编码引用。该引用解释“为何可减、怎么求期望”；不是全系统重新编码颜色/对象类型。
3. 在现有feedback指标子项里保留或补齐必要的几个语义：**definition**标原18中的哪一定义及变体；**scope**标全结构参数联合或有限子范围；**qualification/reason**说明可算、界、未知、不适用及原因；**input_refs**指原票据、同域模型与实际读取；**consumer_ref**指原修复/普通查询/实际用途。已有字段可表达就复用，不要求另起统一结构。
4. 各指标共享事件似然、条件归一化、原预测/更新后预测、结构/参数权重和同域投影；按真实读依赖缓存。不能为每个指标反复跑同一后验，不把多指标数量算成多份证据。
5. 指标接线按任务含义：误差/结构零定位原scope修复；BF/置信冲击只产生有范围的变化竞争问题；Bayesian/Postdictive的实际改变交当前消费者检验；EIG保持事前实验选择。任何正数本身不授控制资格、不直接签L。
6. 在既有 `tests/bench/v14_computation_process.py` 的 `checked_change_comparison/checked_confidence_comparison/checked_postdictive_update/checked_mixed_bayesian_update` 扩展一般映射和scope核验。奖励/变分不适用场景需证明未伪造合同；未来真的引入这些合同再补对应独立核验。
7. 独立检查同时覆盖“原18定义保留且正确注明资格”和“符合资格的真实调用确有原事件来源与消费者”。不能要求每一步都输出18个数值，也不能只留下3类公共数学量而不记录其他定义为何不可用。

本补充为源文及当前源码的静态落实规范，未新建任何概率先验、运行指标或签收功能。


## 15. 历史状态和真实实验的资格链

Predictive State Representation（预测状态表示，PSR）只能在声明、真实测量和核验过的动作/输出载体中解释。现有 `controlled_history_domains` 已限定前瞻测量域，这个边界应继续保留。

三层验收分别记录：

1. 前瞻实验执行：协议在第一个受控动作前已登记，连续真实动作按原 steps 执行，原始回执与已确认窗口齐全。协议被后续模型替换后仍按原票据结算。
2. 区分资格：同一公开前态/角色/完整动作参数、相同声明输出域，对比不同合法历史时出现真实可区分后续输出。若 `same_public_input=false`，只能证明两段过程不同，不能签“仅历史不同导致结果不同”或单因子因果。若用户关心真正因果，仍需声明已控变量与未观测混杂，而非称数学上唯一机制。
3. 状态模型消费：训练与后续验证票据不重复、不重叠；当前合法前缀可回到原锚点；实际后缀逐步运算每一步质量合法；普通冻结预测/实验/控制确实读取了该状态与其真实读依赖。只能使用有覆盖的受控动作；未闭合算子保持未知并生成原缺测实验。

不同 event_id 不保证统计独立；“后续不重叠票据”只证明数据身份/时序不泄漏，概率置信报告还需声明采样方式。源外重新绑定、时间上的后续测试、独立会话与统计独立是四种不同证据，不互相替代。

在 `tests/bench/v14_computation_process.py` 扩展现有 `check_frozen_future_tests/check_prospective_history/checked_controlled_history_read`，不要另建“V16历史成功”旁路。新词汇导致输出域改变时，旧模型不能直接沿用新编码；沿原 scopes 与模型版本保持原票据；按真实读依赖产生重建/重新识别义务。


## 16. 函数级施工映射

下面是建议的最小接口分工，不要求照搬新名字。每个接口都应由既有owner调用；不是另建流水线。

| 现有位置/拟新增辅助函数 | 输入各项含义 | 结果各项含义 | 实际消费者 |
|---|---|---|---|
| RelationQueries内新增 `receipt_relation_material`；复用receipt_pixel_query/observe_relation! | pattern=原窗口与范围；prior/entry=原公开来源；requested=真实需解释的列/端口 | 类型化关系表达、逐行三值/完备范围、原证据读取；不缓存另一份真值库 | relation_corpus及构造前沿 |
| ConceptConstruction内新增 `next_typed_term!` | frontier=确切游标；registry=已验证语义；target=待回答的类型化查询；source_scope=声明比较域 | 一个合法候选项或当前有限层结束；更新游标；具体类型/相位拒绝原因 | 原作用/条件构造者 |
| 扩展 `construct_relation` | examples=既有真实正反未知；index=原偏序；library/signature=当前可用学得语言；frontier=续算 | 原RelationPredicate及实际依赖库、候选来源、剩余构造义务 | GuardRepair/TransitionConditions及原关系预测 |
| ConceptConstruction内新增 `compile_relation_effect` | term=新表达；input_bindings=事前可求输入；output_contract=声明必要端口；scope=合法域 | 可执行约束/多后继关系、实际读集、未求解输出；不存在唯一值时不强行输出 | 原预测/端口结算/作用模型激活 |
| 扩展 `relation_corpus` | 仍用pairs/observations/library；额外读原模式解释工作 | 包含既有作用及开放关系的统一类型语料，分别标来源成立/待验证，不丢未知 | 原E-Stitch/构造发布及后续递归 |
| 扩展 `constructed_definition` / `relation_definition` | body=真正执行体；types=参数与输出；registry=实际已读定义 | 正确自由参数、Call依赖、稳定语义ID及可验证来源 | 原publish与普通解释器 |
| Grounding原候选函数及原角色前沿 | 公共帧、已学成员谓词、旧对应游标、相关作用见证 | 分解/组合/对应候选及具体剩余范围 | 原对象绑定与反事实/条件竞争 |
| AssociationIndex原域注册/召回 | query_definition=学得语义；columns=绑定类型；scope=范围；axis=原比较语义 | 动态domain及上下界，实际读依赖；相关旧问题召回 | 原解释调度、条件/对象/模型构造 |

禁止只改生产者不接上述消费者。新增通用关系作用后，必须同提交给出既有激活、预测、端口反馈、真实实验、失效及恢复的接线；若仍只能存证，则进度写“构造候选已存证”，不能写开放作用已完成。


## 17. 补充：关系库学习的再进入与不错误失效

最新 `RelationLearning.jl:1–29 selected_relation_corpus` 用 `registry_from(signature,[])`；`prepare_relation_learning!:38–43` 遇到已有relation_publications键或非空macro_refs即跳过；`collect_relation_learning!:105–118` 可把已穷尽且无收益记录为key=>nothing。这些对当前有限语料压缩有意义，但在V16新语言/新查询出现后不能成为永久“学过不用再学”标记。

明确改法：

1. `selected_relation_corpus` 接入predicate实际使用的library依赖闭包；解码时保留lib_*调用与来源，不先无条件展开为原语丢失真正复用痕迹。
2. 用AST替换SceneBefore slot绑定；不要在扩展表达后继续靠 `replace(source,"$0"=>"$i")` 一类字符串操作，避免参数/多位slot文本误替换。当前源码是 `replace(source,render_term(Slot(0))=>render_term(Slot(i-1)))`，新语法须使用现有wire节点重绑。
3. 原certificate识别来源与查询语义，解释工作身份再加入“本次相关新词汇/实际已读定义语义”，不能直接用完整library_version使无关新增全部重跑。
4. 仅macro_refs非空不表示该表达以后不再可复合；新复合输入、相关语义定义、真实反例或来源增量到达时进入新解释任务。
5. no_reusable_relation_root只说明在当时的语料/语言/来源快照内没有获益；保留其证书，在相关增量到达时重开，不抹掉旧结论，也不把旧事实重新计为新环境证据。
6. 与当前 `activate_relation_publications!` 合并：已有压缩发布与新关系构造必须进入同一predicate/library解释，不并列另一组活跃谓词。
7. 防止空轮转：相同证据、同一语义body、相同相关词汇与查询集合不重复排队。新调用若展开后等价且没有新的用途，只记语义保持压缩，不计新认知概念。

注意：`Library.verify_constructed_sources` 的>=2 distinct event门槛针对该构造发布通路；`selected_relation_corpus` 明确允许同一事件不同源码位置的重复子表达进入库压缩。后者不能作为两个独立现实来源，更不能因此签源外泛化，但无需错误禁止合法代码压缩。

### 17.1 预测输出构造的原语缺口也须承认

当前 `evaluate_relation` 只执行已有关系算子，不能直接执行任意typed_motion_signature运算；`Rename` 只是列顺序重排，并不改变真实读相位。一般输出编译要补一个明确的“由输入值产生期望输出行/约束”的纯算子实现，或采用项目已经验证的等价语义；在实现前不能假定任意表达均能执行。

拟新增的期望输出构造辅助放 `RelationQueries.jl` 的同一算子分派中，必须规定：

- 输入只能是当前合法事前/历史关系及显式参数。
- 每个期望输出列来自一个类型匹配的输入列、纯算术/集合表达或有限合法域变量；输出候选域未枚举完则不完整，不能取首项。
- 输出行是冻结预测的约束，不是observe_relation!确认的事实；不得写入当前真实after原子表。
- 相位标记继续使用原before/after/transition概念，不用字符串改名越过Atom强校验。after列的值来自纯构造，不是after观测。
- 实际后态验证独立执行原公共查询；同一因果候选的预测关系与观测关系比较按声明列/绑定，而非把不同RelationScope强行Join。
- 若需算术、集合构造或存在变量求解，应逐算子写明精确有限语义、取值域、未知和读依赖；宿主语言eval不属于构造语言。





## 18. 普通消费者、工程耦合与实现边界

### 18.1 新定义必须有真正的普通消费者

把新增关系作用接进当前生产时，同时检查以下链路，不能将“后续可接”留到验收：

| 实际用途 | 现有位置 | 必须保持的行为 |
|---|---|---|
| 下一步预测 | JointMechanisms、TransitionExperiments、CircuitLearning、OnlineSession 原冻结入口 | 真实当前绑定、完整命令参数、必要输出与联合关系、原事前版本和读取 |
| 区别与熟悉对象探索 | RelationTasks、AssociationScheduler、原 experiment / history proposals | 明确要分开什么、已试过哪个语义问题、准备路径与可达性；同命令多问题各自按原合同结算 |
| 条件和对象反向修订 | Grounding、GuardRepair、TransitionConditions、EffectConditions | 原可读反例与绑定竞争；不能仅向库加名字却不改变角色或条件 |
| 目标推进 | GoalRegression 的 goal_needs / program_establishes_goal / public_goal_offers | 公开目标缺口回归到所需作用与准备；新局部效果不自动等同达成目标，必要前提未知时形成真实问题 |
| 程序和高层复用 | ProgramSemantics、RelationPolicies、SequenceCorpus、原 E-Stitch 发布 | 共享角色/跨步值传递、入口/每步/出口接口、失败与终止；源外重绑和每步真实回执不可省略 |
| 持续生成 | ConceptConstruction、LocalEffects、RelationLearning、AssociationIndex/Scheduler | 新定义作为实际项与查询输入参与下一次生成；不仅被执行，也进入构造；发布/撤回后的相关历史重解释 |
| 最终闭合 | InterventionClosure、CognitiveStore、独立 public_validation | 原真实事件一次入账、当前应有责任完整、实际收益/用途、所有早期未完根和原 T 事实 |

如果新效果只接通纯求值和源回代，进度应写“可执行候选”；如果有原未来票据与真实支持，写明预测验证范围；只有实际控制使用及必要输出成立，才写该次控制有效。不得用“代码已接通”宣布全部动作和对象都有高置信因果。

### 18.2 必须一并消除的具体耦合

- 以 family/term.name 决定是否有学习资格，改为由共同类型、输入/输出合同和真实证据决定；同头索引可优化召回，不能是唯一入口。已有专门语义保留为同一协议的实现，不是在一般路径失败后的兼容兜底。
- 将输出生成、范围键、逐项测量统一到同一作用端口协议；凡直接读取 template、measurement、fragment.family 的消费者一并核对，不能只把向量元素类型放宽。
- 求值器不修改事实；生成器不自己派发动作；指标函数不自己发布模型；后台计算不直接覆盖当前知识；发布器不自己赋稳定控制；独立检查器不直接信任生产 qualified 标志。
- 读依赖区分原事实、语义定义、当前资格与证明替代。对 AND 依赖要求各前提成立，对 OR 证明保留仍有效支撑；不要把任一旧引用失效扩大成全库失效。
- 类型注册、wire 编解码、构造来源、compute/v2 能力、保存/恢复及独立解释有变化时，同批完成对应双方。未知协议/必需接口不支持要显式报错，不能默默使用旧格式或默认输出。
- 配置写入现有配置文件，路径仍按现有 host/runtime 配置解析。不得加入环境变量、按游戏名特判、硬编码解题轨迹，或减少正常默认资源、历史覆盖、候选语义来换速度。

### 18.3 退出本批修改前的功能闭环核对

对每项改变必须能用具体来源回答：从哪里进入、哪个函数产生、谁实际读取、遇到反例怎样撤回、未知怎样保留、当前不足交给谁、保存在哪里、恢复从哪一点继续、哪个独立检查能重建。没有对应真实场景的验收标未覆盖；已经出现触发却没有消费者属于实现遗漏。

本文确定实施算法和责任，不保证任意开放语言在有限时间找到唯一真实模型，也不保证尚未运行的真实游戏出现全部验收场景。按04在原 M1/M2 内落实、逐提交推送并记录仍未完成的链段。
