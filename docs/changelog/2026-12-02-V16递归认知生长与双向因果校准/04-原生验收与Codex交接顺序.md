# V16｜原生验收与 Codex 交接顺序

台北日期：2026-12-02，星期三。本文件与[03逐函数施工规格](03-Codex逐函数施工规格.md)一起作为直接开工入口。固定源码 [0933f026737f63a850f4965eac75788020527bcc](https://github.com/zdx3578/TddESCat/commit/0933f026737f63a850f4965eac75788020527bcc)；实施分支 impl/2026-11-30-v14-integration；本次文档提交位于 docs/2026-11-26-v13-integration-plan。

本文给出应实施、应取证、应拒绝的具体内容。本轮仅静态阅读和完善文档，没有运行项目、游戏、测试或虚拟化，没有新增正式签收。生产当前是否满足每条要求，应由相应构建和原始公开证据证明。

## 1. Codex 从哪里开始，怎样避免再次做成局部功能

先读03的§1–3及本节，再按正在实施的责任读取03对应算法和现有源文件。01用于架构边界，02用于历史来源；旧源审计的结论不覆盖当前实际源码。开始修改前固定真实最新实现头，比较本规格0933基线；已实现能力保留、改动位置复核，后续源码有实质变化就更新具体处置记录。

只引入本轮所需文档内容，不将文档分支保存的旧代码树当作最新生产实现。保持现有未提交工作，不覆盖其他并行任务的修改。提交和推送要报告实际分支名称；里程碑完成立即提交，持续修改约20分钟内推送可核对的阶段提交。中文 changelog 写入当日以日期开头的目录，跨日新开对应日期日志。

以下只有原 M1/M2 两个里程碑。每一行是其中的施工顺序，不是另设里程碑。一个提交单元包含其输入、实际消费者、关键拒绝情形和必要保存/恢复；接口的生产端与消费者同批完成。

### M1：当次真实闭合、对象作用校准和必要责任

| 施工顺序 | 必须改到的生产位置 | 同批交付的闭环 | 对应规格 |
|---|---|---|---|
| 先统一真实材料 | Grounding、RelationQueries、LocalEffects/原构造入口 | 原确认事件→全部有序窗口的变化/保持/未知→真实可求值源关系→原模型/候选/不足；不以现成 effect 族作唯一资格 | 03§4、§5 |
| 再落实 BACG 当前责任 | 原支持/角色前沿、GuardRepair、TransitionConditions、EffectConditions、InterventionClosure | 具体反例/绑定歧义→对象/条件/历史竞争→必要输出与实际用途重验→真实区别/准备问题；P18–P24仍在M1 | 03§6、§9–11 |
| 接上撤回、恢复和下一动作 | Library/AssociationIndex、OnlineSession、CognitiveStore、RelationTasks | 先撤回再求解；动态新增必要根；完成/缺证据/计算未完分清；原票据、所有根和原T事实恢复；下一行动读取当前资格 | 03§7、§12–13 |
| 同步独立核验 | 原 evidence/program/public 检查器及 required_open_refutations | 从原事实重建应有责任；已触发却不处理要失败；新表达不识别不得静默跳过；真实原生中断与P24连续改令链 | 本文§3、§5–6 |

M1并不等待无限构造搜索完成，但不能把当前必要计算改名为持续搜索后跳过。M1开发完成的证据按当时构建保存；后续M2改了源码，最终签收仍须在最终同一构建重新取得正式M1前置报告。

### M2：递归新语义、跨层精化与源外控制

| 施工顺序 | 必须改到的生产位置 | 同批交付的闭环 | 对应规格 |
|---|---|---|---|
| 完成共同类型生成与输出语义 | ConceptConstruction、ConceptTerms、RelationQueries、JointMechanisms、OnlineSession | 公平可续枚举→三值因子/AU→ExpectedRows纯计算→当前共享绑定/联合输出→普通冻结端口→真实逐项反馈；解释器和测量器同时可用 | 03§5、§8、§16 |
| 完成发布后再次构造 | Library、LocalEffects、RelationLearning、AssociationIndex/Scheduler | DefA真实发布→相关旧模式重解释→构造时实际读DefA→DefB新语义→源外未来验证→普通消费者；有macro_refs或旧无收益记录不永久堵住新语言 | 03§7、§17 |
| 接入动态维度与统一诊断 | CircuitLearning、PublicFrontier、QueryAbstraction、历史状态原owner | 固定同域多层质量/损失→新事前谓词/输出分区→条件/对象/状态/映射真实改变→原消费者；18种定义按资格启用 | 03§14–15 |
| 接入对象熟悉、目标和程序 | RelationTasks、GoalRegression、ProgramSemantics、RelationPolicies、SequenceCorpus | 区别当前未知→获得作用及适用域→回归目标准备→共享变量/多步程序→源外采用→原反例后局部修订再使用 | 03§18 |
| 最终原生验收 | 现有M1/M2套件、construction/computation/public独立检查 | 同一最终构建的全部原P/I及额外门槛；两代定义非包装证据、PSR前瞻实读、P36/P45完整链与P44全量要求 | 本文§4–8 |

研究诊断、候选可执行、预测支持、控制采用、正式签收分开报告。某个新机制子链已闭合，可以单独说明；缺任一正式必需项，M1或M2仍保持未签收。

## 2. 该记录哪些过程，才能回答“各模块是否发挥了责任”

每个确认普通动作都进入原全量事件分母。每个已声明作用域按完整动作参数、对象/角色绑定、适用条件、历史/相位和必要输出查询记录覆盖，不把同一事件的多个窗口当作独立试验次数。尚未枚举的合法参数/对象范围也要留出明确未知义务，不能只统计已经找到模型的部分。

闭环审查按下面几个不同结论分别给证据：

- **作用是否观察到：**原完整回执与变化/保持/未知；不能由“动作发送成功”推出。
- **是否能预测：**原事前绑定、冻结输出、真实逐项支持/反驳/未知；不能用事后拟合回填。
- **是否已区分因果解释：**原竞争预测、受控因素、未控因素、可达对照与结果排除依据；不同前态的不同结果不等于单因素因果。
- **是否稳定及可泛化：**具体适用域内的重复和源外证据、反例、尚未知范围；不同event_id不等于统计独立。
- **是否真实控制：**当前仲裁确实采用该定义及必要输出，真实反馈支持；只发布或只产生offer不算。
- **是否推进目标：**已学作用满足哪个实际目标前提、哪个准备结果被后续使用、公开进度怎样变化；局部画面变化不直接等于推进通关。
- **是否继续生长：**新定义实际进入后续生成，产生更高层可执行语义并被真实验证；库数和深度不能代签。

性能仅在同一语义覆盖下比较：冷启动/编译与热态分开，真实动作间隔、必要拟合、关联/构造、后台收尾、峰值内存与分配分别说明。不能缩减历史、删未知、减少合法候选或下调正常配置制造提速。重点定位长时间没有有效行动、同一无信息实验反复、真实反例后仍使用旧控制等极端流程问题；不根据普通逐游戏得分波动归因。


## 3. 应写进原 M1/M2 的闭环验收

M1 继续证明每动作事实和必要工作闭合，新增 V16 责任证据；M2 证明新表示/定义进入后续构造与源外控制。以下是原责任下的反例场景，不另设新的平行 P 编号。

| 场景 | 必须从原证据重建的事实 | 不接受的代签 |
|---|---|---|
| 零惊奇但仍有两种未来解释 | 同一当前输出支持两候选，未来某可读通道不同；真实区别问题被派发并结算 | 仅当前支持就删掉候选或宣称没有学习任务 |
| D7 与 D6/D8 竞争解释 | 同一反例能由对象边界、条件、历史分别解释；各有源回代与当前绑定 | 强制只修守卫、共动即merge、未知即反例 |
| await 缺口升级 | 原 missing 端口明确；新词汇/新证据后相同科学问题被唤醒并实际消费 | 一条 awaiting 状态长期没有后续消费者 |
| 新表达的独立重建 | 生产新增类型化输出，独立验收能重读原前后态得到应有必要责任 | checker 不认识表达就跳过 |
| 动态新增当前责任 | 本次表示修订使一个已采用程序/抽象前提失效；追加重验并阻止旧资格继续用 | 原三类数组完成即直接 L |
| 缺证据与缺计算区分 | 当前能重读的绑定/守卫尚未检完仍 O/T；已检完且缺真实证据才交接 | 低工作量截断后写 scientific_unknown |
| 真实恢复多根 | 在 source、撤回、条件前沿、发布、当前consumer后分别真实中断；恢复原事件、根、计数和消费者 | 仅序列化往返、伪造中断回执 |
| 依赖局部撤回 | 同一旧定义有实际读取者与无关定义；受影响资格撤回，无关/独立证明仍成立 | 清空全库、只按全库版本拒绝全部 |
| 递归候选不继承控制 | 新 DefB 使用已学 DefA，但 DefB 未获实测资格只能预测/实验；真实反馈后再按自己的合同采用 | 父定义稳定便直接把子定义控制置true |
| 独立派发跨新增owner | 保留旧真实T事实；所有当前新owner已完成或隔离；原始新动作没有读过期认知 | 一个endpoint超时便绕过对象/程序修复 |
| 不可达实验 | 具体准备/阻断、所需真实条件、唤醒依赖；同问题不无意义重试 | 执行过命令即实验resolved或候选已排除 |

P24/P45/P36 的含义必须继续分开，不能因为都涉及“反例后修复”而混用：
- **P24：**曾真实采用的旧端口被实际反驳；紧接的连续下一事件改用不同命令，且其当前合格控制或所选区别实验能追溯原反例/修订依据。单纯撤回没有改令链不够。
- **P45：**原支持来源→源外反例→定义/范围修订→后续真实采用且必要输出受支持，后续读取包含原反例；源事件和反例事件本身不必都属于采用控制。
- **P36：**参数化程序真实绑定、跨步值传递、必要输出及源外接口控制；接口反例后修订并有后续合法采用。数字出现在日志里或只执行实验不代替采用证明。
- **P31：**保留原前瞻协议、独立后续测试的要求；V16 的实际历史状态消费者是进一步闭环证据，不能用事后重新拟合代替前瞻实验。
- **P44/Public25：**保留既有完整责任，不能用 L 比例、单个游戏历史胜局或若干新定义签收整体架构。

这些验收必须由后续 Codex 在用户允许的原生环境通过严格公开 API 取证。本轮未执行验收；静态接线存在不等于真实功能已经通过。



## 4. 递归生长独立检查：证据是语义链，不是深度计数

建议在 `tests/bench/v14_construction_process.py` 内新增 `recursive_definition_evidence(public, definitions, construction_jobs, ledger)`，从现有 publication、原构造job和真实回执读数据，不新开生产日志根。四个参数分别表示：原公开证据目录、按稳定ID索引的定义体、构造原始输入及发布记录、已独立确认的事件链。

它返回详细证据，分别并入 P25/P32/open_definition_reuse；与程序有关的高层消费者再被 P34/P36/I11/I12核验，相关stitch部分仍由既有computation checker负责。不改变原布尔门槛；V16的专门子断言需明确加入现有对应项，不能一个 alias=true 盖过其余缺口。

```text
for DefB in 按真实发布时间排序的构造定义:
    jobB = 读取原始构造输入/生成过程及发布证书
    for DefA in jobB实际读取的学得定义:
        核对 DefA为任务数据学得，非预载正确机制或人工写入
        核对 DefA发布在jobB冻结输入之前；body/版本/类型摘要一致
        在jobB实际输入项或搜索展开中定位DefA调用，不接受“签名表包含DefA”
        对DefB全部来源做类型替换、phase/前态读边界和原数据回代
        若DefB只是恒等包装/改名/已证等价重排：保留为压缩复用，不计递归新语义
        否则提供有限声明域上的新增语义责任见证：
            新守卫/新输出/新组合接口/新的共享参数约束；
            若同接口，可给区别于DefA恒等调用的具体输入输出见证；
            若不同接口，给新的角色/步骤连接及其真实验证
        核对B的首次测试在事前冻结、来源外、当前合法绑定
        从原task_arbitration/adopted_proofs读到B的真正预测/实验/控制消费者
        从真实回执逐必要端口验证；不得用生产“qualified=true”代替计算
        后续反例存在时：核对只撤回受影响依赖，并在下一实际使用读修订版本
```

不要求证明“DefB在原基础语言全局不可表达”，因为派生定义通常可展开；也不要求判定任意程序全局不等价。只拒绝已知等价包装，并给出本次明确有限语义域内的新责任及真实用途。源码深度、library条数、信息量上升、同样源回代均不能独立代签。

仅发布版本变化、而语义及本次实际读范围保持相同，不应拒绝。递归核验读取冻结的逻辑表达与真实构造输入；若执行内联，则核对其可回放等价证明及实际读依赖，不要求优化后的执行体仍保留调用名字。

针对性否定案例应覆盖：把DefA加入签名但job未读；复制DefA更名；B引用未发布、已撤回或无法按当前实际依赖重验的A；B偷读真实后态；只更换event_id重算同源；B源内成立却无未来票据；只记录未被选中的offer；祖先撤回后B继续控制；普通编译inline A但丢实际构造依赖。后者需要保留生成时真实读依赖，即使执行器后来内联也能核验。


## 5. 新指标与新语义的独立验收函数接线

继续扩展已有 `tests/bench/v14_computation_process.py`：

- `checked_response_refinement`：从原事件/完整模型载体重建一般映射原像、共同细化和每层质量；覆盖重叠视图不能相加、零父质量、未知成员、数值下溢。
- `checked_projected_information`、`checked_output_abstraction`、`checked_effect_projection`：改为从原映射体核验任意合法有限分区，保持完整结构与参数样本计算，不直接信任生产输出的gain。
- `frontier_information_observation`：保留历史实例检查，并抽取共同经验域计算供新谓词验证；确认μ/X/Y/A完全一致、各谓词在事前可算；把“局部相对fine”写入报告。
- `checked_output_revision`：新构造仍核对原真实冲突，输出域扩展要由新schema重编码，不能回填旧票据。
- `check_prospective_history`、`checked_controlled_history_read`：维持前瞻资格/锚点/真实后缀/未闭合操作/撤回；新增同公开前态限定的区分断言。

纯数学单元检查允许验证内核计算公式，但不能替代原版公开过程验收。它们的合成输入要明确标“算法单元输入”，不能制造公开回执/伪造真实事件/写入正式P/I证据。本轮只完善计划，没有执行项目检查。

所有新增检查的负面结果必须准确分类：

| 结果 | 判定条件 |
|---|---|
| PASS | 该责任所有必需真实证据、原算式重建及实际消费者均核验成立 |
| FAIL | 证据内容/身份/版本/数学不一致；真实已触发责任却无生产处理；本应撤回却仍控制；用未知冒充成功 |
| UNCOVERED | 实现路径存在，但原版真实运行尚未遇到所需场景；明确列缺哪一段 |
| NOT_RUN | 没有执行该项，或上游中止未进入检查 |
| BLOCKED | 当前外部原生权限/必要运行前提不可得，或正式同构建M1先决报告未合格 |

同批修改 tests/bench/check_v14_process.py 普通 observe 结果的状态汇总：当前 PASS if passed else UNCOVERED 的布尔映射不足以表达已触发责任却未处理。身份、数学、资格或闭环违反须携带每项明确失败详情，或经现有错误路径输出 FAIL；只有未取得必需真实场景才输出 UNCOVERED，不能共用一个 False 掩盖差别。python/src/tddesc_tools/run.py 已支持五种状态和聚合，无需另造状态协议或兼容层。

不能把“没有抛异常”或“搜索队列空”视为PASS；不能把检查器检查不到新语义误当生产功能正确。


## 6. 原 P01–P46 / I01–I16 完整映射

以下表按已有配置、独立检查器的 REQUIRED 集与 observe 返回键整理。I11分两阶段仍是原I11的两个责任片段，不新增第63条原编号。

| 阶段/编号 | 原责任与检查入口 | V16需要加深但不得替代的证据 |
|---|---|---|
| M1 P01 | check_real_public 原版公开命令、事件、回放及来源 | 新构造全程仍只取严格公开证据 |
| M1 P02 | v14_public_boundaries，经check_v14_process接入 | 原生/公开权限及边界不因新功能扩大 |
| M1 P03 | v14_evidence_process 原证据截止、未知、非法关系域 | 新谓词与映射不可读取动作后/未来事件 |
| M1 P04 | 同上，真实反驳、选择性撤回、后续控制 | BACG后继定义撤回真正受影响用途 |
| M1 P05 | 同上，多值后继、精化与后续实验 | 新表示与概率模型不消除真实多后继 |
| M1 P06 | 同上，变更依赖、无关保留、原子版本 | 新定义/对象/映射按实际读依赖传播 |
| M1 P07 | 同上及public_validation，真实原生恢复、运输结果不明不重发 | 多个认知未完根及递归构造前沿同事件继续 |
| M1 P08 | check_v14_process 独立像素分区/边界/全帧 | 不漏无变化或小对象 |
| M1 P09 | program checker 原完整分区、delta、split/merge、多帧/边界 | 新对象后继的真实支持与相位 |
| M1 P10 | 同上 join/project/union/select/safe_difference/closure/共享绑定 | 新派生关系通过共同解释器求值 |
| M1 P11 | 同上布尔存在、计数、有理/边缘化/符号与非法代数 | 输出类型/载体匹配而非统一当概率 |
| M1 P12 | 同上 per-input possible/guaranteed/probability/nonvacuous/cross-time/撤回 | 新功能概念不从单个已支持端口外推联合控制 |
| M1 P13 | 同上 set/attribute/condition/object/mechanism/time 偏序 | 新维度真正被索引、查询与消费 |
| M1 P14 | 同上联合枚举、共享绑定、冲突后选择 | BACG对象分解/组合保留竞争 |
| M1 P15 | 同上规范缓存、域变化、空后新增、并发范围、内容碰撞 | 新语义版本改变只影响实际缓存 |
| M1 P16 | 同上 Boolean ATDD / rational TTN / signed /切分/exists≠sum | 因子与信息统计的代数资格 |
| M1 P17 | 同上大关系、压缩输入、原生构建、无稠密展开、实际成本 | 搜索/映射推广不退化为暴力全量复制 |
| M1 P18 | 同上历史分区、同色拆分、内部响应、成员提议/消费/区分 | 对象作用反向校准有真实见证 |
| M1 P19 | 同上多色/非邻接/有序运动/联合角色/残差/竞争 | 非固定family的新关系仍有完整覆盖 |
| M1 P20 | 同上及numeric checker 点击/远端/竞争角色/选择区分/数值域 | 新角色与作用形成前瞻绑定和逐端口反馈 |
| M1 P21 | 同上首次、延迟、不变未决、多窗口/数值相位 | 新历史语义不丢原真实时间窗 |
| M1 P22 | program checker+public_boundaries 合法动作1–7/坐标/覆盖/阻塞/游标 | 既有作用对象探索及无信息重试仍有覆盖 |
| M1 P23 | program checker 同一frontier/control/experiment仲裁及未选保留 | 新修复/实验只进入原唯一仲裁 |
| M1 P24 | program checker+revision_witnesses 已采纳旧用途反驳后立即改令/重绑 | 必须是连续下一真实事件改令，并采纳修订控制或选择区分实验 |
| M2 P25 | program/numeric checker 新集合/共同表达/共变/冲突/残差/区分/typed绑定 | DefA来自真实数据并进入正常消费者 |
| M2 P26 | construction checker 远端、资源、多对象、条件、历史、注册 | 新语义的不同真实作用类别与消费者 |
| M2 P27 | construction checker 三值因子、矩形、来源和实际使用 | 因子引导新关系构造，未知不补0 |
| M2 P28 | computation checker 真实联合影响、稀有样本、独立评估/后验 | 新谓词引入后仍保持合格联合分布 |
| M2 P29 | computation checker schema重编码、缺失值、后续结构冲突、latent/shared factors | 新动态输出/输入定义进入真实结构修订 |
| M2 P30 | computation checker 同图异历史、反例后修复、真实实验 | same_public_input=false 不代签同输入历史区分 |
| M2 P31 | computation checker 冲突后的原前瞻未来测试及合格状态实际读取 | 新定义之后原协议不丢，源外/后续资格不混用 |
| M2 P32 | construction checker typed共享变量、全部回代、真实类型拒绝 | 两代定义都须类型及phase合法 |
| M2 P33 | program checker 查询等价、空域/非空、历史相似、源外反例、索引修订 | 新一般映射的精化/合并必须保留必要用途 |
| M2 P34 | program checker 两类任务来源、顺序/分支/重复、真实AST、守卫/退出/端口 | DefB真正使用DefA构造不同高层语义 |
| M2 P35 | computation checker 旧异步产物拒绝、正确祖先/独立proof回放 | 发布时复核实际读版本，不能挂到新对象后继 |
| M2 P36 | program+policy_evidence 同一程序的语料、原生搜索、发布、采用、变量、控制、输出、修订后再用 | 参数/共享变量的新范围有真实程序链；不是仅执行一段动作 |
| M2 P37 | control checker 组合的多后继、空/阻塞/未知、三前像/全局赋值 | 新派生算子复合不把存在路径当保证到达 |
| M2 P38 | control checker 目标共享生产者、回归准备、真实准备被目标使用 | 功能概念实际推动目标而非只解释像素 |
| M2 P39 | control checker 局部目标与公开进度分离、未知重绑、重规划 | 不将局部变化误报通关/可靠推进 |
| M2 P40 | construction checker 确定条件完整搜索、随机候选保护、实际反例 | 精确反例修订不得删除尚合法随机竞争 |
| M2 P41 | computation checker 真实反例触发搜索重开 | 新词汇/真实版本导致相关构造继续 |
| M2 P42 | construction checker 七种压缩类别、语义保持、真实消费者/成本 | 两代定义的压缩不能冒充新控制能力 |
| M2 P43 | v14_public_acceptance.run_replay | 同原版前缀和冻结构建的物理回放、语义/工作量保持 |
| M2 P44 | v14_public_acceptance.run_wins + public_validation.audit | 全部指定25款分别独立核验WIN；不是25次同款，也不由短窗胜率代签 |
| M2 P45 | public_validation.revision_witnesses | 原支持来源→源外反例→修订→后续实际采纳且支持，保留原反例读依赖 |
| M2 P46 | public_validation.audit_game/confirmed_resumptions/checked_event_closure | 全量事件分母、原L/R/T/F/O、真实在线中断/恢复、未完根 |
| M1 I01 | program checker 锁定JSON/协议roundtrip、null/false/0/unicode/缺失 | 新扩展字段语义及未知不丢 |
| M1 I02 | program checker pins/locks/source/binary/license/Finch真实消费 | 通用解释器与底层工具真实版本一致 |
| M1 I03 | program checker Galley join/projection/Boolean OR/distinct count/path消费 | 新关系确实使用对应代数 |
| M1 I04 | program checker completed/unsupported/invalid/unknown/failed/incomplete/合法零空值 | 不把部分或错误包装成高层PASS |
| M1 I05 | program checker 原生TDD/合法域/空非空/反例/布尔/有理 | 新投影/分区的真实有限语义 |
| M1 I06 | program checker ATDD布尔/计数/条件/消元/旋转/0和1变量 | 等价变换无语义丢失 |
| M1 I07 | program checker leases/重复释放/generation/过期/迟到批 | 后台构造晚到结果正确拒绝或重验 |
| M2 I08 | computation checker 随机/固定条件、缺失、0分母、后验 | 信息量计算的条件化与数值资格 |
| M2 I09 | computation checker schema重编码、多帧/声明 | 新动态谓词和输出域不泄漏 |
| M2 I10 | computation checker optimizer/posterior同目标续算、真实参数/冲突 | 求解继续不制造新独立样本 |
| M1 I11.constraint_protocol；M2 I11其余 | check_v14_process.constraint_value/check_resource；program checker synthesized_ast/training/heldout/interpreter | M1先保证sat/unsat/unknown/empty合法；M2再验新程序合成与源外执行 |
| M2 I12 | program checker 联合/历史守卫、分支/循环、真实边界、源外/修订 | 新高层概念不绕过真实程序守卫 |
| M2 I13 | computation checker 持续搜索前沿 | 新候选空间可恢复而非重新从零/静默截断 |
| M2 I14 | program checker 枚举状态、开放边、受保护计划、全内容相等、重绑/步骤/自然碰撞 | 新抽象与控制的真实绑定正确 |
| M1 I15 | program checker 相关变更、无关保留、晚到重验、原子版本、原票据保留 | BACG双向修订及派生依赖撤回 |
| M2 I16 | computation checker 修复、同输入不同历史、缺边探测、合并状态预测 | 新时间表示进入普通未来预测与实验 |

额外现有别名责任 `frozen_interventions/public_effect_discrimination/restored_scientific_state/competing_mechanisms/program_query_feedback/inherited_exact_computation/association_kernel/abstract_control/compression_preservation_and_cost/learned_probabilistic_state/public_circuit_choice/public_history_choice/public_program_revision/public_domain_revision/open_definition_reuse/stitch_growth` 全部保留。不能只统计46+16而漏掉现有正式套件的额外门槛。


## 7. 可交给 Codex 的真实原生命令与操作前提

命令来自当前 `python/src/tddesc_tools/run.py:425–465`、`tests/bench/v14_public_acceptance.py:333–346` 与 `scripts/v14_public_validation.py:4053–4081` 的真实CLI。下面是未来在用户原生主机、仓库根目录、既有受控Python环境下执行的操作规格，本轮未执行。

原生验证前：读取既有 runtime/config 文件、固定solver源码/二进制和checker版本；核对机器原生证明及Strict Public API访问策略；配置中的官方bundle路径要在该主机真实存在。路径调整在配置文件内；不加环境变量，不新造调低资源/搜索参数的验收profile。当前P44的`max_public_commands="unlimited"`与完整25款目录保持，P43已有8普通动作前缀是其原固定回放合同，不能冒充P44。

正式 M1：

```bash
python -m tddesc_tools.run --config config/acceptance/v14_m1.toml --run-dir runs/v16-m1-final
```

正式 M2，使用同一最终构建与本次M1报告：

```bash
python -m tddesc_tools.run --config config/acceptance/v14_m2.toml --run-dir runs/v16-m2-final --prerequisite runs/v16-m1-final/public/acceptance.json
```

独立只读审核已有官方campaign（将`runs/actual-public25-campaign`替换为真实已封存原生campaign目录，不能新造目录冒充）：

```bash
python -m scripts.v14_public_validation audit --campaign runs/actual-public25-campaign --output runs/v16-public25-audit.json
```

使用真实campaign作P43独立回放的实际CLI：

```bash
python -m tests.bench.v14_public_acceptance config/acceptance/v14_public_replay.toml runs/v16-p43-replay --campaign runs/actual-public25-campaign
```

这些目录必须是新的交付目录；存在旧状态时查明来源并使用新的日期化目录，不删除旧证据。系统Python命令必须实际对应现有项目已配置环境；此处没有给新安装或凭空路径。

`check_v14_process --existing-only --campaign` 的当前实现主要读取 `recorded_boundaries`，`code=None` 不进入完整 `observe`。因此**不能把这条命令当“完整重审M1所有语义”的捷径**；完整M1仍按原suite。此点是已读源码行为，不要求本轮修改该工具。


## 8. 最终交接给实现者的完成条件与风险处理

### 8.1 提交可以交付的条件

一个功能提交应能给出生产函数、实际消费者与原始证据位置。若只完成数据存储、注册或候选生成，就按该范围提交并说明余项；不能在 changelog 写“整体闭环完成”。每个里程碑推送后回读远端提交并核对分支。所有文档和日志留在相应日期的 docs/changelog 子目录。

正式运行前固定最终源码、二进制、配置、公开数据接口及检查器身份。检查器新增或修改也属于最终构建的一部分。先取得同一最终构建的 M1，再按原 suite 的 prerequisite 执行 M2；保留各原始证据目录，不能拿旧构建M1与新构建M2拼接。

### 8.2 必须处理的中断点

真实原生专项至少覆盖与本次改动相关的中断点：公开命令已确认后；源材料化中；资格撤回后；对象/守卫/构造前沿中；不可变产物写完但current尚未切换；撤回快照的current切换后、当前消费者重验前（相关资格仍不可用）；合格新版本current切换后、最终裁决前（必要消费者重验已通过）。对已经由旧专项覆盖且语义未改变的点，可复用符合最终构建规则的证据；有实际改动的边界重新取证。

恢复核对事件身份、原票据、原源语义、真实读取、计数、水位、未完根、前沿游标和资格版本。已确认命令不重发；当前重新计算不累计新环境样本；原超时事实不能被后来L消除。保存/恢复往返的数学检查不能代替真实在线中断证明。

### 8.3 18指标与全部动作覆盖的报告约束

原18种惊奇的定义和变体按03§14保留。报告可计算值、界、未知、不适用及原因；不得凭空建立变化概率、奖励或变分模型以凑18个数字。期望信息增益与抽象信息损失仍有各自职责，不算进18项。

所有作用和对象的“高置信、稳定、可控制”只对有证据的声明域成立。未观察动作参数、未绑定对象、未完成构造、不可达对照、未验证历史和未知联合端口分别保留。正式报告不能把已覆盖集合的高成功率扩成“全部动作都已理解”。

### 8.4 发现规格外情况时怎样继续

先定位违反了哪个原合同和具体调用点，再给出可复现的公开证据及受影响消费者。优先扩展共同类型/语义/原owner；不能按游戏名写补丁、添加另一控制器、引入兼容fallback或默认伪值。

若确需新增通用原语，补齐其类型、合法域、纯语义、未知/空域、读依赖、可恢复执行和独立解释，再让生成器使用。若属于未取得真实场景，就列清缺失链段及能触发它的合法实验，不能生成假回执或更改验收配置把它变成通过。

用户已有的禁止事项继续有效：严格公开 API；禁止 debug/隐藏元数据；禁止 SSH 访问仓库；禁止虚拟化测试；配置不依赖新增环境变量；运行参数不得低于正常默认。本文命令只允许在真实授权的原生环境中由后续实现任务执行。
