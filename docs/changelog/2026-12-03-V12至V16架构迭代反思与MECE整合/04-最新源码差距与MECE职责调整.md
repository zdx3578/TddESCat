# 最新源码差距与 MECE 职责调整

**日期：2026 年 12 月 3 日，星期四；本轮审查自台北时间 12:13 开始。**

本次以 [00-核心架构底板](00-核心架构底板.md)及 [03-核心架构文字版与模块交互](03-核心架构文字版与模块交互.md)为规范架构，不另起一套版本总图。本文负责**实际源码差距、证据边界和职责调整**；[05-MECE模块化改造与两里程碑实施计划](05-MECE模块化改造与两里程碑实施计划.md)负责函数接口、算法及实施顺序；[06-逐模块闭环验收与Codex交接](06-逐模块闭环验收与Codex交接.md)负责原生闭环证据、原过程与实现验收事项 对接及交接检查。

设计固定于文档分支 `docs/2026-11-26-v13-integration-plan` 的 [f0875bf1](https://github.com/zdx3578/TddESCat/commit/f0875bf1983cb913974aac71116a552ff55311c1)。实现主审固定于 `impl/2026-11-30-v14-integration` 的 [b65bc7c5](https://github.com/zdx3578/TddESCat/commit/b65bc7c5a7fd7ec03caa6bd90d20e0d7f3d4940c)，再核对到 [c1660dee](https://github.com/zdx3578/TddESCat/commit/c1660dee7f24deaed09a09315a5f79482fa164a7) 的增量。下文默认源码链接及行号固定于 c1660dee；不把移动分支名称当作定位证据。

**主要结论：已有的关系输出、递归片段、可续支持域、联合索引和逐动作事务应继续使用。下一轮应先修好三个明确的合同/裁决缺口，再收敛写入权和公共消费者，最后完成通用生成、共同检索与原版整链验证。** MECE（Mutually Exclusive and Collectively Exhaustive，相互排斥、完全穷尽）约束唯一权威责任和完整覆盖，不要求每个框新建文件，也不要求真实物理因素彼此独立。

## 1. 本轮能确认什么

本轮读取最新架构、实现文件、调用链和检查器，进行了静态核查。没有执行项目、测试、游戏、SSH 或虚拟化，没有核验仅存在开发机 `.runtime` 中而未提供的完整原始材料，没有新增 正式第一阶段与第二阶段验收 签收。

文档中的证据分为三种：

| 状态 | 含义 | 后续处理 |
|---|---|---|
| **代码遗漏** | 在已读生产/检查路径中发现必要合同或判断没有接入，可以指出具体触发条件 | 直接修复生产与独立检查器；再取得原生/原版触发证据。静态发现不等于已现场复现。 |
| **范围不全** | 已有正确实现覆盖一个片段，但未覆盖架构要求的通用消费者、所有者或跨模块合同 | 保留正确片段，扩大同一入口和责任；不重新实现整套系统。 |
| **取证待补** | 已有算法/路径，当前材料不足以确认完整运行或所有量词下的要求 | 先补原任务证据；未通过时定位具体断点，不能预先宣布代码全部缺失或已经完成。 |

同一问题只指定一个主责；协作模块通过合同参与，不共享同一个状态的修改权。以下18项按具体问题名称引用，属于本轮审查范围，不是新模块、独立调度类别或对原 46项过程验收与16项实现验收 的替代。

## 2. 最新实现保护表：这些任务不应重新开工

| 已有能力 | 固定源码位置 | 应保留的边界及后续重点 |
|---|---|---|
| 全窗最小真实模式 | [Grounding.receipt_pattern/ReceiptPattern，98–106、262–277][ground]；[RelationQueries.receipt_relation_material/consume_receipt_pattern，819–920][rq] | 保留变化、已读保持、未知、不可对齐及中间相位。没有高层模型时仍有真实可查询材料。后续改进其共同构造消费者，见 最小残差的共同构造入口。 |
| ExpectedRows（预期关系行）通用计算算子 | [RelationQueries.expected_rows_operator!/exact_expected_rows，444–549、669–761][rq] | 多输入关系、类型化联合输出头、布尔约束、已学纯标量依赖及前态预测限制已经实现。通用关系输出构造 扩生成空间，共同关系执行与续算 改共同执行，均不重造算子。 |
| 内嵌语义身份及注册 | [ConceptIdentity.walk_operator_meanings，104–145][identity]；[Library.registry_from，74–159][library] | 输出头/约束中的实际定义进入身份与依赖；保留两阶段注册和类型核对。不能再次列出旧版本的“内嵌依赖未接入”。 |
| 开放关系进入普通预测 | [ConceptConstruction.compile_open_effect_relation/compile_open_joint，106–238][construction]；[JointMechanisms.result_model，660–716][joint] | 位移、颜色及支持域关系已经进入前态绑定和普通预测；当前专用生成覆盖不等于一般关系生成已经完成。 |
| ACTION6 作用回证对象部件 | [Grounding.clicked_partition_roles，157–191][ground]；[EndpointTransforms.support_role_selector/support_selection，326–381][endpoint]；[TransitionExperiments.observe_transitions!，1356–1361][transition] | c166 新增点击组件相位拆合中的相对成员候选、真实见证/读取及角色语言重开。对象角色竞争与校准 只处理尚未保持竞争的空间消费者，不否认这一新链。 |
| 已学定义参与后续构造 | [ConceptConstruction.published_guard_operands/compose_guard_conditions!，929–1017][construction]；[LocalEffects.relation_corpus，655–792][local] | 实际递归守卫片段与作用语料复用存在；下一步扩大多元、历史、输出和共享变量的类型化构造，见 多元递归定义构造。 |
| 大支持域、多部件和重新入队 | [EndpointTransforms，464–622][endpoint]；[TransitionExperiments，189–459][transition] | 已有可续子集、表达式和多部件搜索，原来源及未完前沿必须保留。不能再次从零写“大对象恢复搜索”。 |
| 六维联合检索 | [AssociationIndex.order_truth/query_orders，42–260][association] | 已有同域 known/possible、共享变量连接、未知/未闭域及游标。多维联合检索 关注生产消费者覆盖和最终扫描代价。 |
| 范围读、缺失读和替代证明 | [RelationQueries，30–180、611–761][rq] | 已有空/缺原子读记录、范围摘要、AND/OR 证明及局部撤回。共同依赖影响范围 收敛跨所有者影响，不复制原事实。 |
| 同命令共同服务各自必要输出 | [OnlineSession.required_effect_queries，764–777][online]；[RelationTasks，1469–1477、1854–1865][tasks] | b65 修复基础模型被共同服务时的完整端口冻结；控制采用仍只属于实际采用用途。缺证明提案的观察合同 处理另外两类缺证明提案。 |
| 真实超时、多个未完根及原票据恢复 | [InterventionClosure，167–267][closure]；[CognitiveStore.cognitive_progress，469–552][cognitive] | 已有 真实计算超时 的原事实、确认/认知水位、独立派发条件和多根恢复。后续使新增 责任所有者 接入原事务，不能新建第二恢复系统。 |
| 多步历史前瞻与端点缺证据续问 | [RelationTasks.question_result/task_arbitration，1658–1674、1998–2029][tasks]；[InterventionClosure，656–665][closure] | 原历史票据和 continuation、端点 next_query 已有实际消费者。开放修订的主动续问 只指出开放作用修复的对应缺口。 |
| 多层质量、输入/输出信息损失 | [CircuitLearning，1023–1498、1800–1857、1994–2152][circuit]；[PublicFrontier.input_partition_information，230–330][frontier] | 同联合质量、共同细化、未知成员保留及历史固定测度已实现。共同评价资格与消费者 处理资格目录、纯计算归位及普通修订消费。 |
| 合法抽象映射和实际动作细化 | [QueryAbstraction，75–267、269–450][abstraction] | 双向后继包含、合法动作、查询、失败及合格概率边界已有；局部证书不自动等于多父网络或全域控制证据，见 多父抽象映射。 |
| 七类共同压缩与分页认知保存 | [Compression，65–97、157–251][compression]；[CognitiveStore，578–665][cognitive] | 已有七类共同选择、成本记录、真实图页和原子指针。知识发布的统一可见根 收敛发布可见根，全成本驱动计算选择 让全部真实成本影响选择。 |

保护表说明“源码确有对应逻辑”，不宣称这些功能已在所有原版场景取得高稳定、高置信度或全部控制资格。当前不能由模块数、有效学习与精化 比例或局部耗时推导全动作—对象因果覆盖已经完成。

## 3. 具体源码问题及唯一责任模块

| 问题名称 | 具体问题 | 状态 | 主责及实际接收方 |
|---|---|---|---|
| 缺证明提案的观察合同 | 缺证明提案成为缺观察合同的空问题 | 代码遗漏 | 主动因果实验与稳定性验证：形成真实取证问题；目标回归与组合控制 提供缺口，多用途动作统一仲裁/事前冻结与唯一动作派发 准入 |
| 开放修订的主动续问 | 开放修订等待没有 next_query 续问 | 代码遗漏 | 内涵外延联合与适用条件学习：提交具体缺证据请求；主动因果实验与稳定性验证/目标回归与组合控制、证据溯源、依赖与版本维护、真实交互与认知事务 承接 |
| 开放修订的语义增益裁决 | 开放修订语义增益漏入裁决 | 代码遗漏 | 逐动作闭合裁决与恢复：统一核对有证语义变化；世界模型与抽象学习 提供证据，独立检查器复算 |
| 模块写入权与编排边界 | 写入权和按 source 分支混杂 | 范围不全 | 真实交互与认知事务：编排与提交边界；动态双向语义扎根、世界模型与抽象学习、预测、实验与行动控制/统一知识组织与共同数学计算 各自写原状态 |
| 通用关系输出构造 | 通用关系输出的生成空间仍受族限定 | 范围不全 | 残差溯因与竞争作用构造：共同作用构造；动态双向语义扎根 绑定、共同数学计算与持续优化 计算、预测、实验与行动控制 消费 |
| 多元递归定义构造 | 递归多元构造覆盖不足 | 范围不全 | 动态假设与递归知识生长：已学语言继续生长；统一知识组织 检索、共同数学计算与持续优化 构造原语 |
| 对象角色竞争与校准 | 对象竞争在特定空间路径被压成单角色 | 范围不全 | 对象结构、成员与跨帧对应：当前候选解释；世界模型与抽象学习 资格、预测、实验与行动控制 区别实验 |
| 最小残差的共同构造入口 | 最小残差进入共同构造任务的入口不齐 | 范围不全 | 残差溯因与竞争作用构造：原问题构造责任；动态双向语义扎根/真实交互与认知事务 原材料、各生成器供候选 |
| 共同依赖影响范围 | 实际读、空范围、新词兴趣未统一影响定位 | 范围不全 | 证据溯源、依赖与版本维护：受影响引用；原 动态双向语义扎根、世界模型与抽象学习、预测、实验与行动控制/真实交互与认知事务 继续各自职责 |
| 多维联合检索 | 多维检索未充分覆盖定义及控制消费者 | 范围不全 | 多维联合检索与作用生产者反查：同身份检索视图；动态双向语义扎根、世界模型与抽象学习、预测、实验与行动控制 公共查询 |
| 共同关系执行与续算 | 关系共同执行图及完整续算不齐 | 范围不全 | 共享计算、增量续算与七类压缩：物理执行与续位；类型化关系与集合计算 定义运算，统一知识组织 提供实际依赖 |
| 共同评价资格与消费者 | 指标资格、数学计算与修订责任需收敛 | 范围不全 | 概率、历史与信息评价计算：有资格的共同评价；原 动态双向语义扎根、世界模型与抽象学习、预测、实验与行动控制/真实交互与认知事务 接收见证 |
| 知识发布的统一可见根 | 定义发布与重解释责任缺共同可见根合同 | 范围不全；恢复证据待补 | 证据溯源、依赖与版本维护：发布一致性；真实交互与认知事务 提交原认知 manifest |
| 全成本驱动计算选择 | 全成本尚未全部进入计划选择 | 范围不全 | 共享计算、增量续算与七类压缩：真实净成本；所有生产消费者提供访问反馈 |
| 目标生产者与前像 | 通用 作用生产者/前像未覆盖新关系合同 | 范围不全 | 目标回归与组合控制：一个目标回归器；多维联合检索与作用生产者反查 查作用，共同数学计算与持续优化 算前像 |
| 历史派发及接口退役 | 历史派发入口与旧程序接口需明确退役 | 范围不全 | 事前冻结与唯一动作派发：唯一派发；原数学 责任所有者 保留有效能力 |
| 多父抽象映射 | 多父抽象路径与实际用途证据未齐 | 取证待补 | 跨层抽象与机制程序组合：映射构造/修订；因果抽象映射与接口网络 登记、目标回归与组合控制/真实交互与认知事务 实际用途 |
| 正式验收量词与完整证据 | 正式第一阶段与第二阶段验收、原过程与实现验收事项 及验收量词需逐项落实 | 验收代码需改；正式取证待补 | 原独立验收入口；不增生产模块 |

### 3.1 先修动作合同与认知裁决

#### 缺证明提案的观察合同：缺证明的程序/目标提案不能只换名为 observation

| 审查项 | 具体结论 |
|---|---|
| **代码位置** | [RelationTasks.task_arbitration，1875–1899；freeze_question_contracts，1413–1512；question_result，1628–1737][tasks]。 |
| **当前逻辑** | qualified_use 为假时增加 program_observation/goal_observation 后 continue，未保存对应程序/目标票据。冻结器没有它们的独立观察语义，可能只从实际控制 proofs 得到空 queries；结算缺相应完成规则，落入 pending/needs_observation。 |
| **后果** | 存在主动取证名称，却没有“读什么、何时完成、回哪个原 责任所有者”的完整合同。尚未举证原版某一步现场发生；不能以该步另有最小模式 有效学习与精化 遮盖原问题一直未完成。 |
| **解决方案** | 目标回归与组合控制 把所缺角色、条件、必要输出交 主动因果实验与稳定性验证；主动因果实验与稳定性验证 生成有公开观察查询的合法实验或 目标回归与组合控制 准备路径。不能形成合法观察时，保留原问题、阻塞原因与实际唤醒范围。多用途动作统一仲裁/事前冻结与唯一动作派发 只接纳可冻结提案；source 只作溯源标签。 |
| **完成边界** | 同一命令服务的问题集合必须等于冻结合同集合。freeze_question_contracts:1459 对 endpoint observation 缺失的 continue 也应在派发前转换成重新仲裁/阻塞。独立 check_ledger 已核对 served 与合同相等，因此不能称这种遗漏能静默通过全部验收。 |

#### 开放修订的主动续问：开放作用修复“等待新证据”必须有具体续问

| 审查项 | 具体结论 |
|---|---|
| **代码位置** | [OnlineSession.repair_open_effect_condition!，335–371][online]；[InterventionClosure.adjudicate_intervention!，616–625、656–665][closure]；[ConceptConstruction.open_effect_questions，277–294][construction]。 |
| **当前逻辑** | 缺绑定返回 awaiting_joint_binding，缺正例返回 awaiting_supporting_response，结果放入 completed_open_repairs。安装 next_query 的循环只处理端点 repairs；开放实验生成器又要求旧 guard proven、holds true 且没有该资格反馈。 |
| **后果** | “当前能算的已算完”可以成立，但真正缺环境证据的开放修订没有同等明确的主动消费者。靠通用探索偶然再遇到正例不构成原修复责任闭环。 |
| **解决方案** | 内涵外延联合与适用条件学习 返回缺哪项绑定/支持/可读输出以及原责任引用；沿现有关系问题、ServiceRound 和 TransitionMemory 安装续问。主动因果实验与稳定性验证 观察、目标回归与组合控制 准备、证据溯源、依赖与版本维护 唤醒，取得真实反馈后只回原 内涵外延联合与适用条件学习 前沿继续。不能新建全局修复队列。 |
| **完成边界** | 原反例→等待→普通仲裁实际选择→事前冻结→真实支持/仍未知→恢复原拟合完整可追踪；中断后请求身份不变，被撤回绑定不获得旧控制资格。 |

#### 开放修订的语义增益裁决：开放条件的实际语义变化不能漏记，也不能把拟合结束一律算学习

| 审查项 | 具体结论 |
|---|---|
| **代码位置** | [OnlineSession.repair_open_effect_condition!，335–371][online]；[InterventionClosure.adjudicate_intervention!，616–625、667–683][closure]；[独立检查器 checked_open_effect_fits/checked_event_closure，3381 起、3659–3776][validation]。 |
| **当前逻辑** | 开放修订保存 replacement、meaning、counterexamples 和 open_repairs；learned 的列举式只包含 source/history/endpoint/context/binding/program/circuit 及端点 repairs，没有开放修订。检查器核验 open_repairs，但 learning 表达式同样未计入。 |
| **后果** | 若最小模式已见、没有其它列举增益且没有可靠控制，已有实质开放条件修订仍可能被判定失败。这是明确代码遗漏和可触发风险，未宣称已找到原版误判事件。 |
| **解决方案** | 世界模型与抽象学习 返回可证 semantic delta（语义变化）：旧/新定义、适用域、候选集合、证据或资格实际改变，以及普通消费者的新判定。逐动作闭合裁决与恢复 与独立检查器基于这种变化统一裁决，不能继续按算法名列举。 |
| **完成边界** | 真实负例改变适用域/资格可以构成学习，即使函数体不变；相同输入重跑、仅存文件、仅搜索结束和纯物理计划变化不能自动算 有效学习与精化。没有新语义但原实际采用必要端口全部受支持可判 可靠复用与控制；其它情形如实保留 真实交互与认知事务/真实计算超时/已确认但尚未裁决 原语义。 |

#### 模块写入权与编排边界：总控只编排，领域状态由原 责任所有者 修改

| 审查项 | 具体结论 |
|---|---|
| **代码位置** | [OnlineSession.OnlineKnowledge，28–55；ingest_confirmed_intervention!，1772–2353；run_online_recorded!，2670–3709][online]；[RelationTasks.RelationAgenda，23–78；task_arbitration，1820–2133][tasks]；[CircuitLearning.ResponseLearning，19–55][circuit]。 |
| **当前逻辑** | 主循环直接修改多类科学状态、程序游标、政策、发布和反馈；RelationTasks 混合支持/反例、历史、作用生产者 索引、问题与仲裁。各新增 source 需同时修改产生、冻结、结算、裁决和检查器的多处名单。 |
| **后果** | 单一在线事务存在，但模块写入权不够可检查，新增功能容易出现 缺证明提案的观察合同、开放修订的主动续问、开放修订的语义增益裁决 的“局部写了，另一消费者漏了”。文件长度本身不证明缺陷，权威状态被多个路径直接改写才是调整对象。 |
| **解决方案** | 先为实际 责任所有者 提取只读提案、反馈应用、修订报告三类接口。动态双向语义扎根 写解释，世界模型与抽象学习 写候选与科学修订，目标回归与组合控制 写原执行游标，统一知识组织 写索引/版本，共同数学计算与持续优化 返回计算，真实交互与认知事务 组织一次入账和提交。每迁移一个族，在同一提交切换全部消费者并删重复分支。 |
| **完成边界** | 不增加第二 Knowledge/TaskQueue/RepairManager；InterventionClosure.unfinished 继续是必要责任原权威。状态封存依据可明确为实际 责任所有者 的变更代次，不能只靠理解别的模块 phase。现有 open/program 修复有 advance() 中间保存，本报告不把 stable_intervention_owners 的阶段优化误报为已证漏存。 |

### 3.2 扩大同一世界模型的生成与解释

#### 通用关系输出构造：ExpectedRows 已有，通用候选生成还不能由所有合法关系自然进入

| 审查项 | 具体结论 |
|---|---|
| **代码位置** | [ConceptConstruction.compile_open_effect_relation，106–142；compile_open_joint，197–238；compile_support_image，500–529][construction]；[JointMechanisms.result_model，660–716][joint]。 |
| **当前逻辑** | 当前生成器主要把 translation/pigment 和 support copy/lookup/joint_lookup 编译成关系输出；普通作用解释仍按已有 作用类别 分派。 |
| **后果** | 数学算子可以表达，不等于世界模型会主动构造、验证并消费所有合法新组合。未覆盖端口不能在编译返回 nothing 后被默认为没有学习责任。 |
| **解决方案** | 残差溯因与竞争作用构造 增加同一类型化关系作用前沿；现有族作为候选优先来源，合法关系组合、输出头和布尔约束进入共同构造。动态双向语义扎根 提供事前/历史绑定和独立后态观察查询，共同数学计算与持续优化 执行 ExpectedRows，预测、实验与行动控制 使用同一关系后继。作用类别 不再是唯一科学模型准入条件。 |
| **完成边界** | 新作用无需再往目标/预测层添加玩法分支；候选有独立可读的原查询、正反未知外延、真实来源及未完前沿。源内拟合不直接取得因果或控制资格。 |

#### 多元递归定义构造：将已学定义从一元守卫片段扩展到多元共同构造

| 审查项 | 具体结论 |
|---|---|
| **代码位置** | [ConceptConstruction.published_guard_operands，929–962；compose_guard_conditions!，964–1017][construction]；[LocalEffects.relation_corpus，655–792][local]；[ConceptTerms，103–172][terms]。 |
| **当前逻辑** | 已发布且当前使用的一元 SceneBefore→RoleBefore 守卫、相同 count 域/连通方式可进入二项合取；作用语料已有反统一、前缀定义和联合子项构造。 |
| **后果** | 这是实际递归生成，但不能外推到跨对象、多参数、历史、不同关系列与输出头的一般定义发明。只保留库深度或源内折叠仍不足以确认高层新语义。 |
| **解决方案** | 统一知识组织 按输入输出类型、阶段、角色映射及可连接接口检索操作数；共同数学计算与持续优化 的 Anti-Unification（反统一）、关系连接和约束提供候选；动态假设与递归知识生长 保留新的多元语义和原父定义依赖，继续供下一代构造。 |
| **完成边界** | 第一代已学定义 的实际定义被 第二代新定义 读取并改变可执行条件、输出或共享参数；不是恒等包装、更名或只内联。冻结来源/语言、源外预测、后续普通控制资格分别取证。 |

#### 对象角色竞争与校准：保留 c166 对象拆合新链，同时修复空间路径的单角色压缩

| 审查项 | 具体结论 |
|---|---|
| **代码位置** | [SpatialLearning.spatial_role，196–227；observe_spatial!，325–379][spatial]；[Grounding.clicked_partition_roles，157–191][ground]；[TransitionExperiments.observe_transitions!，1356–1361][transition]。 |
| **当前逻辑** | spatial_role 在共动邻近组件中偏向唯一最大候选，并列最大可返回空；已有 role 后继续沿它取样。另一条最新点击拆合路径已产生 partition_member 候选并保留原成员/见证进入角色语言。 |
| **后果** | 特定空间探索消费者可能只持有一个解释或没有解释；不能据此宣称整个系统没有多对象、多部件或作用回证。c166 也仅证明该点击拆合片段，不等于全部对象机制已识别。 |
| **解决方案** | 对象结构、成员与跨帧对应 输出可读候选集合和成员证据，世界模型与抽象学习 保留功能角色竞争及可反驳资格；预测、实验与行动控制 可优先一项但不能销毁其它解释。原实际作用差异、最小改变/重复实验经 真实交互与认知事务 回流，统一知识组织 局部撤回绑定资格。 |
| **完成边界** | 共动不直接证明同一对象；多个解释同样符合时仍有竞争或未知。新 partition_member 的实际读和新词兴趣进入 共同依赖影响范围，不能只同步名称。 |

#### 最小残差的共同构造入口：最小模式已留下，还要统一它进入后续构造的责任

| 审查项 | 具体结论 |
|---|---|
| **代码位置** | [LocalEffects.relation_corpus，701–777][local]；[TransitionExperiments.queue_supports!/expand_support_transitions!，189–215、321–459][transition]；[SequenceCorpus，404–471][sequence]；[RelationQueries.receipt_relation_material，819–889][rq]。 |
| **当前逻辑** | 原最小模式和 indexed residual 可查询；未识别 LocalEffect 的语料记录 disposition 后跳过一般作用编译，端点/支持域/历史残差分别走专门生成接线。 |
| **后果** | 信息没有直接丢失，但“任意未解释真实作用→原同一构造任务→假设→普通实验/控制”仍需共同入口。多条日志不能代替一个原问题真正进入学习。 |
| **解决方案** | 残差溯因与竞争作用构造 以原冻结查询和 ReceiptPattern 的明确范围建立一个原构造责任；已有各生成器向同一责任提交候选、反例、未知和续位。变化与保持都能成为约束，未读/不可对齐不能填假。 |
| **完成边界** | 不新增独立干预计数；无高层抽象时最小模式仍能在后续新语言发布后被重新解释。当前可算的原必要修订完成，无界外层语法继续保存前沿，不要求一步穷尽。 |

### 3.3 共同知识与代数真正服务所有消费者

#### 共同依赖影响范围：证据溯源、依赖与版本维护 要同时找到实际读者、空范围及从未出现过旧读者的新词兴趣

| 审查项 | 具体结论 |
|---|---|
| **代码位置** | [Plan.DependencyIndex，288–312][plan]；[AssociationIndex，62–139][association]；[RelationQueries，611–761][rq]；[RelationLearning.relation_work_library/prepare_relation_learning!，74–163][learning]；[TransitionExperiments.sync_support_language!，167–185][transition]。 |
| **当前逻辑** | Plan 存 ref→reader，偏序存自身 readers/域代次，关系求值存范围及证明；新库逐谓词、逐库条目匹配，新角色语言遍历支持语料后按 changed_forms 筛选。 |
| **后果** | 局部正确能力尚未构成公共跨所有者影响入口，新增词汇需要继续添加扫描和专用唤醒；空 作用生产者 及无旧读者的可解释旧模式不自然进入同一闭环。 |
| **解决方案** | 迁移/扩展现有 DependencyIndex 为 证据溯源、依赖与版本维护 共同引用视图，记录精确读、查询范围和类型/接口/结构兴趣。按域、相位、绑定和版本定位影响，保留 AND/OR 替代证明；把结果交原 动态双向语义扎根、世界模型与抽象学习、预测、实验与行动控制 责任所有者，不能在 统一知识组织 推断科学真值。 |
| **完成边界** | 新相关定义唤醒旧空查询；无关发布不重算；来源原事实与当前资格依赖分开；一个 OR 证明失效不撤其它支持；该索引由 CognitiveStore 原认知图保存，不成为第二数据库。 |

#### 多维联合检索：六维共同比较扩展为定义、准备与控制的实际检索入口

| 审查项 | 具体结论 |
|---|---|
| **代码位置** | [AssociationIndex.order_candidates，154–164；query_orders，195–260；observed_orders，398–417；recall_associations，491–523][association]；[GoalRegression.goal_producer_needs，19–45][goal]。 |
| **当前逻辑** | above 且 known 非空时使用倒排交集，其他方向扫描域；最终召回仍扫描同动作/同计数域全部记录，exact/functional 命中主要改变顺序；已有比较视图偏具体颜色/支持/历史样本。 |
| **后果** | 正确性保留得较好，但不能声称所有新定义、反例、作用生产者、跨层映射已经通过共同多维索引减少搜索。 |
| **解决方案** | 世界模型与抽象学习/统一知识组织 在同一语义身份下登记定义、guard、角色、输入输出及映射视图；动态双向语义扎根、世界模型与抽象学习、预测、实验与行动控制 通过同一联合查询消费。分别证明 above/below/time 的保守候选筛选，未知/未索引范围保持显式待核验。 |
| **完成边界** | 与同合同精确查询逐项一致，包含绑定、unknown、missing 和实际读；新关系可用于 目标生产者与前像 的 作用生产者 反查。必要的精确未索引扫描是保持完整性的执行计划，不应因注释写 兼容回退路径 就误删为旧兼容功能。 |

#### 共同关系执行与续算：将关系表达式编译为共享、可续的执行图

| 审查项 | 具体结论 |
|---|---|
| **代码位置** | [RelationQueries.exact_relation_join，351–377；exact_expected_rows，537–548；relation_page!，644–667；evaluate_relation，669–761][rq]；[GalleyAdapter，1–49][galley]。 |
| **当前逻辑** | Join 物化两侧与配对，ExpectedRows 遍历全笛卡尔积；普通 Atom 全通配读取；relation_page 有游标但不是整个表达式续算；表达式 memo 受 COMPRESSION_RUN 是否启用影响。 |
| **后果** | 关系输出语义可执行，但大绑定/多部件/多输出可能重复物化，长计算无法直接从原表达式位置续算。监测、来源和数学解释混在一起增加修改风险。 |
| **解决方案** | 共享计算、增量续算与七类压缩 在同一规范类型表达式上形成 Directed Acyclic Graph（有向无环图，DAG），共享公共子式、下推安全范围、先求共同绑定；ExpectedRows 剩余合法枚举保存真实位置。动态双向语义扎根 负责公开物化，统一知识组织 负责实际范围和证明，类型化关系与集合计算 保留关系/代数语义。 |
| **完成边界** | 续位固定定义、绑定、域、实际读、已知行/证明与未执行位置；incomplete 不冒充语义 unknown；未完成不获得 complete 证书。CountDistinct/否定保留完整域，预测行不变观察事实。 |

#### 共同评价资格与消费者：18 定义共享数学，资格与实际修订消费者必须说清

| 审查项 | 具体结论 |
|---|---|
| **代码位置** | [CircuitLearning，1023–1498、1588–1666、1742–1991、1994–2203][circuit]；[PublicFrontier.input_partition_information，230–287][frontier]。 |
| **当前逻辑** | 已算模型信息、层级质量、共同细化、结构/参数变化及输入/输出损失；同文件还训练、冻结、存储、设计实验和恢复。结构零进入 circuit-obligations，输入损失进入历史细化，输出损失进入投影实验。 |
| **后果** | 已有若干完整消费者，但新增指标仍可能仅写报告或被误当唯一修复原因；不能凭出现字段宣布各抽象层次责任全部完成。 |
| **解决方案** | 将纯信息函数归 概率、历史与信息评价计算，显式输入原冻结测度、域、权重和观察；世界模型与抽象学习 保留模型，预测、实验与行动控制 留提案，真实交互与认知事务 留票据。各评价返回可核验见证与读范围，由原 动态双向语义扎根、世界模型与抽象学习、预测、实验与行动控制 接具体修订/实验；九类历史修订责任 仅作历史覆盖索引。 |
| **完成边界** | 18 项逐一标计算公式、适用域、资格和消费者。无奖励/变化先验/变分合同应 not_applicable；本应支持却未实现是 unsupported，未算完是 incomplete，不能补 0。当前 uniform/reset 仅结构且共享参数，postdictive 为冻结参数下结构更新，必须保留该范围。 |
| **已有保护** | 1809 的完整信息量在有 unresolved 时为 nothing；1970–1971 明确 no_qualified_change_rate。不能为了“18 个数值”放宽。输入损失固定细域/动作/权重/输出，历史零损失不证明世界状态充分；高惊奇也不直接证明机制改变。 |

#### 知识发布的统一可见根：发布新定义及其消费者责任，必须具有一个生产可见根

| 审查项 | 具体结论 |
|---|---|
| **代码位置** | [Library.publish_constructed_definitions!/publish_stitch!，347–377、450–524][library]；[OnlineSession.prepare_effect_learning!，1579–1587；循环语言同步，2793–2801][online]；[CognitiveStore.checkpoint_cognition!，578–665][cognitive]。 |
| **当前逻辑** | Library 写 publication/current.json 后，调用方激活科学状态、更新定义深度，循环再同步角色语言；CognitiveStore 另写认知 manifest/current。各局部有检查和原子文件。 |
| **后果** | 局部原子不自动保证“定义+资格+待重解释责任”同时可见。恢复可能依赖重新扫描补齐；尚未现场复现丢失，本项是待收敛并验证的跨所有者合同，不能伪报已证明数据损坏。 |
| **解决方案** | Library 先校验并写不可变 staging；证据溯源、依赖与版本维护 计算实际影响；真实交互与认知事务 通过既有 CognitiveStore manifest 一次提交库根引用、原 责任所有者 状态及原未完任务。普通读者采用此根指定的快照，移除独立 live publication 指针的并行权威。 |
| **完成边界** | 库仍是原不可变定义，任务仍在原 责任所有者/unfinished，新增的是引用而非事实复制。大求值在锁外，提交前复核父根和实际依赖。staging 前后、提交后待消费、消费中断三类恢复都不漏原任务，不重复入账，不看到新定义搭旧资格。 |

#### 全成本驱动计算选择：完整成本记录还要影响物理计划选用

| 审查项 | 具体结论 |
|---|---|
| **代码位置** | [Compression.compression_choice，69–97；measured_compression!，165–251][compression]。 |
| **当前逻辑** | 224–226 基于直接耗时与 alternative+setup+lookup+verification 选择；227–241 才核算证明材料记录/落盘；锁等待计入 monitoring.inclusive，但没有进入该选择。 |
| **后果** | “有成本日志”和“全部真实净成本驱动选择”仍有距离；单个算子快不代表动作事务更快，重复采样与记录可能抵消收益。 |
| **解决方案** | 数学保真先独立验证；计划选择使用实际发生的维护、桥接、锁、证明、记录和真实复用累计成本；共享/嵌套开销分别归账，不重复累加 inclusive 时间。无证未来复用不能充当已取得收益。 |
| **完成边界** | 同一真实前态、动作域、声明/未知/证明/读范围逐项保持，原配置不降低。局部微基准与整个动作、检查点、峰值分配分别报告，不据游戏普通波动判断优化成功。 |

### 3.4 通用控制、退役与正式证据

#### 目标生产者与前像：新关系输出必须进入同一 作用生产者 与前像消费

| 审查项 | 具体结论 |
|---|---|
| **代码位置** | [GoalRegression.goal_producer_needs/program_establishes_goal/public_goal_offers，19–110、281–327][goal]；[GoalLearning.endpoint_preparation_offers，320–387][goallearning]；[RelationTasks.producer_relations/index_observed_rule!，217–290][tasks]；[RelationSemantics，148–184][semantics]。 |
| **当前逻辑** | 已有联合、投影、端点、接触与程序准备；goal_producer_needs 扫 active 经 projection_patch 检查目标，端点另接准备函数，作用生产者 索引以既有族/实例键组织。 |
| **后果** | 不能说没有目标回归；但任意新关系若没有映射到既有输出通道，可能只进入预测/实验，尚未成为通用准备和控制生产者。 |
| **解决方案** | 目标回归与组合控制 保留一个目标回归器；世界模型与抽象学习 作用合同提供前提、合法共享绑定、联合后继、失败/未知与证明；多维联合检索与作用生产者反查 查效果/参数，共同数学计算与持续优化 用同一关系算前像。无合格接口时回 主动因果实验与稳定性验证 取证，不能硬转换成可控投影。 |
| **完成边界** | 新派生关系进入目标层不必加 作用类别 分支；共享变量、必要端口、前提共同求解；可能、保证、概率资格分别返回。真实回执推进程序，反驳立即重规划。 |

#### 历史派发及接口退役：历史独立派发与旧接口读取按等价职责迁移后退役

| 审查项 | 具体结论 |
|---|---|
| **代码位置** | [Controller.motion_step!，39–71][controller]；[scripts/motion.jl control，122–149][motioncli]；[scripts/run.jl，118–139][runjl]；[ProgramSemantics.legacy_program_interfaces/program_interface_view，917–931、1011–1015、1132–1150][program]。 |
| **当前逻辑** | 历史 motion CLI 可直接调用 submit_action!，主在线入口调用 run_online!，未发现主循环调用 motion_step!。程序当前接口缺失时会查旧哈希，但仍要求当前域/接口确认才有 controlled 资格。 |
| **后果** | 不认定主在线已经双派发；然而仓库仍有第二可执行动作路径，旧接口热路径增加合约复杂度。不能凭 legacy/兼容回退路径 字样删除真实历史反例和有效数学。 |
| **解决方案** | 把旧 CLI 行动用途接入同一 预测、实验与行动控制/真实交互与认知事务 再删除直派；有效运动判断、测量、条件学习保留原 世界模型与抽象学习/共同数学计算与持续优化。旧程序反例确需恢复时，在启动时显式迁移为当前身份/证明；当前执行只消费当前协议，历史审计只读原格式。 |
| **完成边界** | 原运动/修订验收责任先迁移再退役。Grounding.support_candidates/ground_event 仍被 Mechanisms.bind_motion/extract_motion 调用，不是“只定义未使用”；同数学原语有其他调用时不得一起删除。 |

#### 多父抽象映射：先核验多父映射与真实用途，不把局部证书当全域完成

| 审查项 | 具体结论 |
|---|---|
| **代码位置** | [QueryAbstraction.verify_control_map，157–267；task_abstraction_domain/induce_control_abstraction，269–421；lift_abstract_policy，423–450][abstraction]；[Plan.revalidate_policy/continue_policy，270–285][plan]。 |
| **当前逻辑** | 已产生局部任务状态/动作映射、查询保持、boundary、版本证书并细化合法动作；未扩展、未知边界明确保留。 |
| **后果** | 当前证据不足以宣布多父路径、共享角色和所有普通消费者已闭环；也不足以断言抽象映射算法完全缺失。 |
| **解决方案** | 跨层抽象与机制程序组合 提出/修订映射，因果抽象映射与接口网络 登记版本和实际依赖，目标回归与组合控制 实际消费。对多父路径核对同域查询、共享变量、动作细化及联合后继；不相容必须定位具体父映射，反馈原 跨层抽象与机制程序组合。 |
| **完成边界** | 取原版产生映射→当前合法细化→实际控制→原查询反馈→必要修订的完整证据；局部成立只签声明域。先沿原过程与实现验收事项 取证，发现缺实现才补对应接口，不另造整套抽象层。 |

#### 正式验收量词与完整证据：正式验收仍逐项负责；存在见证与全称要求不能混算

| 审查项 | 具体结论 |
|---|---|
| **代码位置** | [config/acceptance/v14_m1.toml][m1]、[v14_m2.toml][m2]；[tests/bench/v14_public_acceptance.py，265–310][acceptance]；[scripts/v14_public_validation.py][validation]及原过程检查器。 |
| **当前逻辑** | 正式第一阶段与第二阶段验收 和原过程与实现验收事项 配置仍存在。run_wins 收集各游戏过程观察后，在 283–285 附近用 any(ok) 汇总某些过程项，没有成功时可能标 UNCOVERED；这种汇总本身不能说明某项究竟要求一个见证、所有已触发事件，还是全部指定目标。 |
| **后果** | “存在一个合格示例”的项目可以用存在量词；“所有已触发合同都正确”和“指定25个目标全部满足”必须用全称。若 bool 结果混合了没场景与合同错误，后者可能被成功或 uncovered 掩盖。不能把全部 any 判为错误，也不能把所有 false 当未覆盖。 |
| **解决方案** | 06 为每一原编号明确量词、前置场景、证据域和失败规则；修改原验收器的结果表示和聚合代码，先区分无合格场景、证据不足、已触发合同错误、执行失败，再聚合。任何已触发的真实合同错误不能靠另一成功见证抹掉。本项同时包含验收代码整改和原版取证，不能只补运行材料而保留混合布尔语义。 |
| **完成边界** | 实际采用反驳后连续改令 真实采用端口反驳后连续下一命令读修订并控制/区别；来源外反例修订后再次采用 来源外反例后再次采用；参数程序及跨步真实输出 跨步数值；前瞻历史实验与状态资格 原前瞻多步历史；全量动作账本及在线恢复 在线中断/全量分母；原版前缀回放 回放；全部25款指定原版胜利 原指定 Public25 每个目标，均按原要求取证。专项、回放、事后重建合同、原版在线用途分开，未覆盖如实保留。 |

## 4. 职责调整后的最小接口关系

本轮不复制上一份 [02-历代职责继承与实际交互核对](02-历代职责继承与实际交互核对.md)中的完整文件清单。原 动态双向语义扎根的四项子职责、世界模型与抽象学习的四项子职责、预测、实验与行动控制的四项子职责、统一知识组织的五项子职责、共同数学计算与持续优化的六项子职责、真实公开游戏环境与真实交互事务/共同可执行知识语义、动作—对象最小因果单元与共同认知评价 及 36条核心原则 全部继承。以下只规定需要收口的交互：

| 产物 | 唯一提供方 | 真实消费者 | 不应由消费者自行重做的事 |
|---|---|---|---|
| 原公开事实、命令及有序相位 | 真实公开游戏环境与真实交互事务 | 动态双向语义扎根、独立检查器 | 后态回填原事前预测、重复入账 |
| 当前可读绑定、成员和未知 | 动态双向语义扎根 | 世界模型与抽象学习/预测、实验与行动控制、共同数学计算与持续优化 | 用视觉最大候选替代科学竞争 |
| 候选、实际修订和语义变化 | 世界模型与抽象学习 | 统一知识组织 发布、预测、实验与行动控制 预测/实验/控制、真实交互与认知事务 裁决 | 统一知识组织/预测、实验与行动控制/真实交互与认知事务 另建模型真值 |
| 可测科学/目标提案 | 主动因果实验与稳定性验证/目标回归与组合控制 | 多用途动作统一仲裁/事前冻结与唯一动作派发 | 真实交互与认知事务 猜测 source 的观察语义 |
| 数学结果、证明、未知与续位 | 共同数学计算与持续优化 | 动态双向语义扎根、世界模型与抽象学习、预测、实验与行动控制/真实交互与认知事务 | 共同数学计算与持续优化 发公开动作或直接授予因果资格 |
| 同身份检索、实际影响和版本 | 统一知识组织 | 所有原 责任所有者 | 全库无条件重学、复制原事实 |
| 原票据结算、必要根、水位及提交 | 真实交互与认知事务 | 原所有者及恢复 | 以队列空、日志数或普通轮转代替闭合 |

一次真实行动可以服务多个问题；每个问题的观察、实际用途、等待和修订各有原所有者。多个职责共享一次计算和证据，不等于共享同一个状态的写入权。共同数学计算与持续优化/统一知识组织 是横向公共能力，不变成 世界模型与抽象学习 的专属末端工具；预测、实验与行动控制 的预测、目标回归和实验都必须消费同一世界模型。

## 5. 旧任务怎样继续、收缩或重排

| 旧计划/开发项 | 本轮调整 | 对应问题及实施位置 |
|---|---|---|
| 从零实现 ExpectedRows、补内嵌定义身份 | **已进入代码，停止重复开工。** 保护当前类型/相位/依赖及联合元组语义。 | 通用关系输出构造 扩生成；共同关系执行与续算 扩执行；目标生产者与前像 扩控制消费者。 |
| 大对象、多部件可续搜索 | **已有前沿，继续在原 责任所有者 上完善。** 不新建平行对象搜索器。 | 对象角色竞争与校准 对象竞争；最小残差的共同构造入口 原问题入口；共同关系执行与续算 长计算续算。 |
| 单端口/联合资格及共同命令输出 | **保留已修逻辑。** 本轮优先补另外的程序/目标合同和开放修订。 | 缺证明提案的观察合同、开放修订的主动续问、开放修订的语义增益裁决。 |
| 新定义进入下一代构造 | **从已实现片段扩展。** 不用“已有深度”当全部完成，也不抹去现有真实构造。 | 多元递归定义构造、共同依赖影响范围、知识发布的统一可见根。 |
| 新加 BACG/共同认知评价/历史修订责任/当前必要认知责任/有效学习与精化 独立管理器 | **收缩到原职责。** 双向扎根由 动态双向语义扎根、世界模型与抽象学习、预测、实验与行动控制，评价由 共同数学计算与持续优化，依赖由 统一知识组织，必要责任由 真实交互与认知事务。 | 模块写入权与编排边界、共同依赖影响范围、共同评价资格与消费者、知识发布的统一可见根。 |
| 18 个指标全部变成数值 | **改为按数学资格实现共同评价与实际消费。** 不适用、未实现、未算完和失败分别表达。 | 共同评价资格与消费者；06 核对资格而不是只数列。 |
| 全局扫描作为长期新词唤醒 | **替换为真实影响和语义兴趣索引。** 保持旧来源与未知完整性。 | 共同依赖影响范围、多维联合检索。 |
| 只做算子局部提速 | **保留局部结果并补真实事务净成本。** 不削候选、历史、未知或运行参数。 | 共同关系执行与续算、全成本驱动计算选择。 |
| 新关系只会预测/实验 | **追加同一合同的 作用生产者/前像/程序消费。** 不另造目标模型。 | 目标生产者与前像、多父抽象映射。 |
| 看到旧函数名就删除 | **先核实际调用与等价职责。** 保留数学原语/证据，退役第二派发和热路径兼容。 | 历史派发及接口退役。 |
| 再跑一些游戏后宣称完成 | **转为原任务的逐项闭环证据。** 普通游戏分数波动不作判断依据，真实极端与合同错误必须分析。 | 正式验收量词与完整证据 和 06。 |

实施先后由依赖决定：先 缺证明提案的观察合同、开放修订的主动续问、开放修订的语义增益裁决、模块写入权与编排边界 的合同和裁决，再使 共同依赖影响范围/知识发布的统一可见根 能保存并唤醒新职责；随后把 通用关系输出构造、多元递归定义构造、对象角色竞争与校准、最小残差的共同构造入口、共同依赖影响范围、多维联合检索、共同关系执行与续算、共同评价资格与消费者、全成本驱动计算选择、目标生产者与前像、历史派发及接口退役、多父抽象映射 的共同能力接入真实消费者。05 将这些工作放入两个里程碑，不能把本表 18 个索引变成 18 个队列或 18 轮架构重写。

## 6. 开始施工前与交付时的核查

Codex 收尾期间实现分支仍可能前进。开始修改前必须读本轮固定提交之后的差异，按 18项源码问题 更新“已修/仍在/待证”；不能以旧报告覆盖新实现。职责发生新增、合并或退役时，同时检查原功能、实际消费者、反向反馈、索引/压缩和恢复，必要的最终设计变化才回写 00/03。

本轮没有证明全部动作、对象角色、条件、历史和相位已达到高因果稳定性或高控制置信度。代码已提供多种学习和控制路径，仍需上述具体缺口修复及原 正式第一阶段与第二阶段验收 整链取证。**完整架构底板、施工文档完整、源码有路径、原生专项通过、原版在线闭环签收，是不同状态；任何一个都不能替代另外几个。**

## 7. 固定源码索引

以下全部固定于实现提交 c1660dee，正文给出函数与行号；不使用移动 HEAD 作证据。

[ground]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/julia/TddESCat/src/Grounding.jl
[rq]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/julia/TddESCat/src/RelationQueries.jl
[identity]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/julia/TddESCat/src/ConceptIdentity.jl
[library]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/julia/TddESCat/src/Library.jl
[construction]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/julia/TddESCat/src/ConceptConstruction.jl
[joint]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/julia/TddESCat/src/JointMechanisms.jl
[endpoint]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/julia/TddESCat/src/EndpointTransforms.jl
[transition]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/julia/TddESCat/src/TransitionExperiments.jl
[local]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/julia/TddESCat/src/LocalEffects.jl
[terms]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/julia/TddESCat/src/ConceptTerms.jl
[association]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/julia/TddESCat/src/AssociationIndex.jl
[online]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/julia/TddESCat/src/OnlineSession.jl
[tasks]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/julia/TddESCat/src/RelationTasks.jl
[closure]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/julia/TddESCat/src/InterventionClosure.jl
[cognitive]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/julia/TddESCat/src/CognitiveStore.jl
[circuit]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/julia/TddESCat/src/CircuitLearning.jl
[frontier]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/julia/TddESCat/src/PublicFrontier.jl
[abstraction]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/julia/TddESCat/src/QueryAbstraction.jl
[compression]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/julia/TddESCat/src/Compression.jl
[validation]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/scripts/v14_public_validation.py
[spatial]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/julia/TddESCat/src/SpatialLearning.jl
[sequence]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/julia/TddESCat/src/SequenceCorpus.jl
[plan]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/julia/TddESCat/src/Plan.jl
[learning]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/julia/TddESCat/src/RelationLearning.jl
[galley]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/julia/TddESCat/src/GalleyAdapter.jl
[goal]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/julia/TddESCat/src/GoalRegression.jl
[goallearning]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/julia/TddESCat/src/GoalLearning.jl
[semantics]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/julia/TddESCat/src/RelationSemantics.jl
[controller]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/julia/TddESCat/src/Controller.jl
[motioncli]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/scripts/motion.jl
[runjl]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/scripts/run.jl
[program]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/julia/TddESCat/src/ProgramSemantics.jl
[m1]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/config/acceptance/v14_m1.toml
[m2]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/config/acceptance/v14_m2.toml
[acceptance]: https://github.com/zdx3578/TddESCat/blob/c1660dee7f24deaed09a09315a5f79482fa164a7/tests/bench/v14_public_acceptance.py

