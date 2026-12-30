# 脱离 Codex 实验前的九组范畴能力复查

台北时间 2026 年 12 月 30 日，星期三，10:50。源码固定在 `impl/2026-12-26-v22-cap-gap-cognition` 的 [6db2f2d96bff](https://github.com/zdx3578/TddESCat/commit/6db2f2d96bff9cedf02d610b4d3a06eaead11925)。复查对象是原[第 44 篇实施计划](https://github.com/zdx3578/TddESCat/blob/8feaf9532505f71d498bd326e56950cc66e04844/docs/changelog/2026-12-29-认知系统的多维架构与决策闭环/44-认知能力自主构建的Codex统一实施计划.md)、[第 45 篇逐项验收](https://github.com/zdx3578/TddESCat/blob/8feaf9532505f71d498bd326e56950cc66e04844/docs/changelog/2026-12-29-认知系统的多维架构与决策闭环/45-从范畴构造到可交付认知能力的逐项验收.md)、[第 46 篇实证](https://github.com/zdx3578/TddESCat/blob/8feaf9532505f71d498bd326e56950cc66e04844/docs/changelog/2026-12-29-认知系统的多维架构与决策闭环/46-移除具名判断后由公开历史重建可执行程序的原生实证.md)。本篇给[第 05 篇实验](05-开始脱离Codex实验的执行计划与验收.md)和[第 09 篇统一搜索](09-统一搜索接口与本地Codex实施入口.md)补充开跑判断、实测及联合冲突规则。沿用原有两项交付。

**现在可以在不改代码的条件下启动无人指导的现状测量。** 对“从公开动作差分发现一项需要，借用或组合已有算法，交给下一次真实使用”这个最小问题，暂未发现还必须预制的新范畴。最缺的是一条可核实的连续记录，能回答谁提出了要求、为什么就在此时搜索、调用如何选定、在后来哪一次使结果变好、依据失效后如何再找。只证明给定目标下的搜索成功，还不足以宣布已经脱离 Codex。

| 要作的决定 | 现有证据足以支持什么 | 尚需满足的条件 |
|---|---|---|
| 能否马上拿走运行中的人工提示 | 可以。固定程序、配置、工具和授权，允许正常学习 | 运行者不得点名要发现的属性、用途、工具链或修订方向。未记录来源就记不可判定 |
| 能否认定出现一次自主生长 | 已有局部学习、再用和修订的证据 | 同一连续历史内完成出题、选法、使用、干预对照与反馈后的再决定。只使用已存在的库也可合格 |
| 能否宣称两种动力都在工作 | 两条路径各有局部依据 | 失败、新可能性各有独立实例，并有一次反例或撤证后自行重证、复用。人工注入单列 |
| 能否宣称稳定控制或递归发明 | 现有资料不够 | 补真实可比干预、目标外保护、复用与跨任务对照。完整发布流程另验 |

最小性看必须预先组织哪些认知判断。数学库、搜索器、解释器、现成软件和已掌握的程序都可以是基础。实际需求须能从已经发生的可见事实或可执行关系中重建，证据不足时允许没有答案。软件目录能回答“怎样做”，工具的名称和人工能力清单均不能代替“为什么现在需要做”。

**第一次不妨这样判。** 如果系统从原有分组的实际后继发现摘要不够用，自行找到一个此前没绑定过的库函数，重建后被下一次原调用取用，拿掉这次新绑定会再现错误，随后系统依据反馈保留它并再次调用，这就是一例局部自主生长。若人先指定了“找这个函数来做分组”，即使程序性能相同，也只证明指定用途下的自动求解。若只是在同一用途内填了一个新样本，还要说明什么新的可执行关系得以建立。

## 一、这次实际核了哪些版本

从实现端[第 21 篇记录](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/docs/changelog/2026-12-30-认知能力自主构建/21-锁定构建的前七阶段与补验分母.md)的 `6863a8f51db6` 到本次固定头，按两棵提交树的路径与文件对象比较，共 560 个路径变化，含 60 个 Julia 源文件及 2 个原生包文件。原生变更是 [FiniteTerms.gi](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/gap/ActionCognition/gap/FiniteTerms.gi) 和[对应测试](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/gap/ActionCognition/tst/finite_terms.g)。七套对应的 Julia 回归里，[有限能力](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/tests/julia/v22_finite_capabilities.jl)和[生成路由](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/tests/julia/v22_generated_routes.jl)有变化。最后两次提交改的是[控制前缀回归](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/tests/julia/v14_active_control.jl)。不把旧版整批通过数抄到新版。

| 证据 | 本轮查到的事实 | 约束 |
|---|---|---|
| 当前源码静态核对 | 用[复核器中的映射和固定摘要](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/v22_construction_review.py#L19-L95)核对前一日第 11、13、44、45、46 篇的五个固定摘要，在七套现行测试中匹配 23 个测试标题片段。映射覆盖 6、12、8、10 和九种执行模式 | 同一测试可支持多项主张。旧版去重为 30 个实测段、703 条断言。此次未重跑 Julia 全套 |
| 当前原生包实跑 | 核对包内 26 个文件的 Git 对象，运行 [testall.g](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/gap/ActionCognition/tst/testall.g)。4,369 组有限作用输入、16 个启动要求、1,923 次有限读数、64 次点拉回及有限项闭包等通过 | 16 项是启动契约检查。不能由此推算八类运算的在线使用率 |
| 当前固定历史实跑 | 下文第 46 篇复算与原固定摘要完全一致。另做 250,047 组联合约束穷举 | 前者有真实公开历史，后者只测有限数学算法。均未新开游戏 |
| 旧版同构建阶段 | [封存记录](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/docs/changelog/2026-12-30-认知能力自主构建/evidence/21-round11.json)有回归、回放、读数、派生、构造、细化、方法七段。1,250 条回放命令的共同对照两边整组命中均为 835，增量为零。253 个构造问题获支持 154，冲突 99 | 旧版另补验后仍有 51 项受平台或归档条件限制。不能当作现版通过数，亦不能据此说缺了 51 种能力 |

[第 24 篇](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/docs/changelog/2026-12-30-认知能力自主构建/24-实发预测在分组变化时的逐字段复算.md)记录了旧版公开 50 步批次中 sp80 第 28 条命令未签发。修订后复算的是第 27 条已确认命令，分组压力复算的 94 行次不一致从 46 降至 0。第 28 条及此后的实际运行要另取证。[顺序复核器](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/v22_chain_review.py#L19-L24)还要求同一构建依次完成公开 50 步、干预、公开 300 步、迁移。即使顺序完整，[复核结果](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/v22_chain_review.py#L266-L274)也不自动授予正式验收、因果改善或控制收益。

## 二、九组成果逐项判断

这里区分测试映射、有限算法、运行路径、实际收益四种证据。第 45 篇允许暂未遇到自然机会的构造先做隔离验证，真实使用仍须单列。Groups, Algorithms, Programming（群、算法与编程系统，GAP）提供执行与搜索，Categories, Algorithms, Programming（范畴、算法与编程框架，CAP）提供已装范畴可做的数学构造。Julia 也有独立有限算法。下面按实际执行者归因。

| 原有成果 | 代码位置、现有逻辑 | 容易误判的后果 | 首轮怎么处理 |
|---|---|---|---|
| 六种范畴表示 | [FinitePresentations](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/FinitePresentations.jl#L13-L99)实现有向重边、路径解释和交换方块，[同文件后段](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/FinitePresentations.jl#L161-L230)实现内部范畴、可表性与元素，[FiniteQuotients](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/FiniteQuotients.jl#L38-L113)处理作用和不完整后继 | 一张方块、一张有限作用表各自只约束已经给出的部分，未证系统会自动切换表示 | 可开跑。记录旧表示丢了什么、哪项新表示恢复了该用途。现有表示够用就停止 |
| 十二种范畴构造 | [限制、切片和换基](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/FinitePresentations.jl#L101-L159)、[商与后缀](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/FiniteQuotients.jl#L115-L151)、[拼合重写](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/OccurrenceRewriting.jl#L34-L95)均有有限实现，真实使用见下表 | 可调用片段有固定输入，不能据此声称十二种均按需选择、均由 CAP 接管 | 暂不加第十三种。只在真实失败证明缺运算时补，先区分缺证据、缺参数、缺适配与数学不可解 |
| 八类范畴运算 | [逐项映射](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/v22_construction_review.py#L65-L74)覆盖类型复合、共同约束、像商分解、接口拼合、谓词关系、上下文运输、程序求值、转移细化 | 同一测试支撑多类运算。启动可用也不能证明本次调用的来源、域与效果 | 直接复用。每次留下执行者、输入范围、实际读线、输出、独立回代和失败原件。多行共同约束按第四节处理 |
| 十种能力生成方向 | [读数](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/GeneratedReads.jl#L156-L183)、[条件](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/GeneratedConditions.jl#L9-L74)、[迁移](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/GeneratedTransfers.jl#L67-L99)、[实验](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/GeneratedExperiments.jl#L153-L219)、[方法](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/RevisionInduction.jl#L129-L218)有具体程序 | 十个方向均有测试映射，多数调用仍依赖特定问题的入口。迁移明确返回 `control=false` | 首次选一项真实需求验证完整闭环。其余按自然机会查，次序见下文 |
| 七个层次 | [逐层参照](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/v22_blind_reads.py#L84-L89)可解析真实证据、范畴结构、递归构造、知识组织、认知能力、世界与内部模型、递归改进。[依赖索引](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/KnowledgeDependencies.jl#L392-L433)能追溯读取 | 有七种标签未必能从一个实际结果追到原始依据和后来的修订 | 沿同一次用途跨层追踪。缺哪个环节就报告哪个，无须先造七套模块 |
| 十一类视角、63 个维度 | 用[离线解析器](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/v22_blind_reads.py#L34-L82)实际复核了前一日第 11 篇。视角、维度、范畴组及反查一致 | 复核器会按预先约定的语义登记证据。标签匹配不等于维度自产 | 先封存生成程序与输出，再独立打开清单。对每项候选删读数、找重新混合的原件，并保留清单外的新维度 |
| 189 条依赖、140 条反馈 | 同一解析器重算两类有向边，并核对依赖倒排。[登记](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/v22_blind_reads.py#L120-L155)与[报告](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/v22_blind_reads.py#L447-L508)按证据评级 | 读过一次不证明必要。发过提醒不证明收件者因它而修订 | 允许合法替代后分别断读线、屏蔽通知。比较输出、覆盖、资格、计算代价、修订和首次再用时点的差异 |
| 九种递归模式 | [RevisionPrograms](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/RevisionPrograms.jl#L191-L289)执行纯程序，[回归](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/tests/julia/v22_generated_methods.jl#L72-L88)逐模式核结果、来源、撤证和零外部效应 | 九种访问方式未证明能自行发明九种方法，亦不授权多次行动 | 现有执行层够用。等真实方法任务出现时再比新程序、代价、跨任务收益及再修订 |
| 二十组、七十八项能力 | [旧版逐项账本](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/docs/changelog/2026-12-30-认知能力自主构建/evidence/21-round11.json)中二十组有 98 个归属关系，去重后指向 53 项，另有 25 项未映入这些组。七十八项均有专项记录 | 独立复核 27、回放 9、干预类证据 11、专项撤证 6，口径重叠。七阶段账本未给生产使用记分，不能当成线上没有代码 | 保留监控和退化检查。补证按实际使用机会排序，不强配 25 项，不把 98 个归属当作 98 项实现 |

### 十二种构造如何接到了实际调用

| 构造侧 | 能复查的路径 | 尚需举证 |
|---|---|---|
| 遗忘函子、余积与推出、双推出重写 | [反馈修复](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/GeneratedFeedback.jl#L28-L99)调用 [restore_guard](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/FiniteBindings.jl#L103-L136)，从删掉条件造成的异答重建条件，检查可重写接口 | 证明这个条件在后来的独立使用中有增量价值。已有用途内修订与发明新方法分开 |
| 可表预层、元素范畴 | [成员重绑](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/FiniteBindings.jl#L4-L73)检查给定角色图式和元素，在[生成迁移](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/GeneratedTransfers.jl#L85-L99)重排成员 | 证明角色和原始来源未被错误替换。目标域的控制须另授 |
| 自由构造、商函子、切片范畴、换基 | [路径与解释](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/FinitePresentations.jl#L46-L82)、[商检查](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/FiniteQuotients.jl#L115-L151)、[公共基底与换基](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/FinitePresentations.jl#L137-L159)可对给定输入求值 | 保留哪个旧消费者要求恢复、哪个前后文使合并失败、谁因新基底改用新绑定。不能将类似的分组计算算成已调用这些函数 |
| 自然变换、关系范畴 | [运输和关系复合](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/GeneratedRoutes.jl#L15-L105)检查给定生成箭头和共同中间项。[接续计划](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/GeneratedHandoffs.jl#L56-L105)据此求前提 | 不完整签名只给局部结果。每个命令的已知后继、未知和未尝试须分开 |
| 内部函子 | [方法图与翻译](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/RevisionPrograms.jl#L68-L166)在纯程序内检验单位、端点和复合，再由[归纳器](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/RevisionInduction.jl#L188-L218)生成实例 | 恢复父例之后，要在未用于归纳的新失败族中改变后续结果，才能给方法记增量价值 |

十个能力方向可按用途分批核查。第一批重点观察成员归类、历史区别、条件精简、再触发、独立校验。第二批随合法机会核查主动实验、可达后果、要求反查、逐步组合。最后单列方法产生新程序。一项取得局部闭环即可证明存在性，其他未遇项目不得填通过。

## 三、离最小闭环最近的证据

**最接近生长的是后续依赖于一次真实反馈。** [屏蔽首次缺答反馈](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/docs/changelog/2026-12-30-认知能力自主构建/16-只屏蔽首次缺答的一个修订通知.md)把相同完整历史流去重后有 9 个首次缺口，其中 8 个复访，7 个因此可以整笔结算，1 个仍有其他缺答，1 个没有复访。控制分支在相应结算中屏蔽该形态的所有同值样本，随后输入相同。这证明一次特定反馈能改变后续使用。用途、比较语义和样本形成方式仍由现有流程提供。

**最容易高估的是由判断正确推断选择正确。** 本次直接执行当前 [v22_finite_terms.py](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/tests/bench/v22_finite_terms.py#L238-L334) 的 `run`，通过[正式协议](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/tests/bench/v22_partition_audit.py#L62-L97)调用当前原生服务。GAP 4.16.1、CAP 2026.12-24、FinSetsForCAP 2026.12-05。固定的公开历史来自 [50cef03e7fe0](https://github.com/zdx3578/TddESCat/commit/50cef03e7fe0daa6f7ccb7ed71ad5357ca828415)。本次用 GitHub 连接器取得该提交的 25 项文件清单，代替本地 `git ls-tree` 的清单输出。保留原归档逐件校验。没有替换预测、构造、复算或任何游戏回执。

| 分母 | 本次复算 | 支持的结论 |
|---|---|---|
| 25 款各 300 条公开历史命令 | 共 7,500 条，6,954 条可比，546 条不可比 | 覆盖固定历史。没有新派发或取得新控制授权 |
| 各流前 50 步的[构造资料](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/tests/bench/v22_finite_terms.py#L147-L181) | 两份预测与实际结果共 198 种输入三元组，5 种相等结构，32 个谓词，得到 3 个判断 | 判断名称已拿掉，目标列仍由既有程序形成。可证明给定用途下重建程序 |
| 后续 5,786 条可比命令 | 23,699,456 位置次。新出现 78 种输入，共 4,559 位置次。三种判断与直接计算一致 | 有限判断等价。不能解读为预测这些位置的下一帧全部正确 |
| 只查竞争解释的分歧 | 需要相对比较的有 42,248 位置次。双方同时错 141,831 位置次，其中 141,744 次双方同答 | 保留独立共同错误检查。若未维护该检查，几乎所有共同错误都不可见 |
| 按历史输赢动态选择 | 第一种错 148,222，第二种错 177,601，动态选择错 148,853 | 比始终选第一种多错 631 位置次。程序恢复与选择政策分账，后者尚无相对较强对手的净改善 |

原生包由现有项目配置加载。先按入口将结果序列化为 JSON，再读回调用 [controls](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/v22_construction_review.py#L85-L95)，排除传输和计时字段，所得摘要 `1d2d30feaf61168f29ec5ebb01121a2baa69107e10680414aa36408707351ad2` 与固定值相同。复算要在读回后排序，内存中整数键与归档读回的字符串键排序可不同。

**两种动力都要比较下一次。** 同目录[第 11 篇](11-原生范畴搜索与公开历史接线实验及完整复算.md)的独立校准中，47 次冲突修订后下一笔均能分组，阻断修订仍有 45 次能分组，真正新增 2 次。旧读法分组依然正确时另有 31 次可少读字段，29 次有下一笔，其中 8 次精简方案已不足。这组统计与上面的历史和分母不同。它说明新可能性值得主动找，也说明“这一笔能省”只足以提出方案。

**真实动作已有局部改变。** [三款旧版试验](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/docs/changelog/2026-12-29-认知能力自主构建/evidence/39-dispatch-pilot03.json)基于 `7f4304fc`，150 步中 135 次请求、36 次派发服务、26 次选择改变，其中 21 次直接改变。21 组有目标对照，13 胜、1 负、7 平，配对关卡进展差为零，未获新控制授权。不可推到当前全部游戏、更不能推到所有动作和对象的因果置信度。

## 四、统一搜索要补足多方冲突，原生求解器已经存在

[第 10 篇](10-从结构差异和新增可能性递归求解到独立验证.md)对确定输出采用同摘要异答对。这条规则在确定用途上成立。若用途要求找一个所有来源都允许的共同结果，必须改查整个同组的交集。若用途本来要求恢复每份结果集合的完整内容，就比较集合本身的相等性。若要估计随机分布，须另按事先定义的统计标准判断。三种用途不能相互替代。

例如三行各自允许 `{1,2}`、`{2,3}`、`{1,3}`。任取两行都有共同结果，三行却没有共同解。此时只找一对互斥行会丢失整个问题。若有一个事前读数将前两行归在一起并分开第三行，前两行可以共用 2，第三行仍保留原来的两个选择。无需把三行全部拆开。

[GeneratedReads.jl](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/GeneratedReads.jl#L256-L258)已经转给 [JointRefinements.jl](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/JointRefinements.jl#L165-L225)，正式通道调用 [Discovery.gi](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/gap/ActionCognition/gap/Discovery.gi#L917-L1021) 的 `ACJointCore` 和 `ACJointSearch`。这是 GAP 有限搜索。它用宿主提供的行、列和允许集合求区别，CAP 可在相关范畴已构造时另查拉回、像与分解。不要把每一步都记成 CAP 调用。[现有条件证明](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/GeneratedConditions.jl#L40-L80)有把条件转为两种单值集合的专用路径，不能拿它代替一般的多值输入。[现有回归](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/tests/julia/v22_generated_reads.jl#L90-L101)已包括三重冲突。

```text
核对同一用途的实际输入、时点、成员与完整命令
    缺少输出证据时等待。明确一行都无可接受答案时回查该行的前提
    确定输出转成单元素集合。共同选择用途保留原有选择集合
    对当前选择的读数，检查每个可能共组的原件子集
        缺测读数与所有相容取值同查，不把缺失编码当成新区别
        若没有空交集，返回共同选择、逐行回代和逐项删读反例
        若有空交集，逐行试删得到一个按包含关系极小的冲突集合
        只展开能在此集合上给出至少两个不同已知值的合法读数
        每个分支加入对应读数，重新检查全部相容子集
        没有可用读数时，把待分开的原件及用途作为子问题
            有可补证据则等待或提实验，缺计算则查工具或组合
            读数集合变更后重建问题身份，不能复用旧续算位置
            已穷尽时仅报告当前证据和当前语言内不可分
    完整解逐项移除读数，恢复原冲突。多个不可比极小解分别保留
    若仍有缺测或未完成搜索，保留状态和见证，不签发未经证明的完整性
```

理由是任何保留共同选择的解，都必须把每个空交集的冲突集合至少分开一次，否则这个集合仍可能处在同一组。最小性按包含关系检验。合法读数的获取成本、后续使用价值和控制权限仍要分别验证。已知读数缺失时，即使现有候选能排除部分冲突，宿主仍可返回 `missing_read`（读数不全）。单行矛盾、缺输出、缺读数、当前不可分和续算中分别记录。

### 新增独立穷举

三行、两列，每个读数都可为缺失或两个已知值之一。每行可接受的结果为三个结果中任一非空子集。共 `7³ × 3⁶ = 250,047` 组。独立对照完全枚举行子集和列子集，利用空交集直接定义冲突，用是否命中全部冲突找全极小解。再核原生程序每份删除见证指向的行确有矛盾、按包含极小、删列后仍可同组。对照不调用原生的冲突查找函数。

| 计数 | 本次结果 |
|---|---:|
| 至少有一套可分读数，包含无需增加读数的情形 | 162,225 |
| 当前两列不能满足全部共同选择约束 | 87,822 |
| 其中只有三方合在一起才冲突的输入，横跨上述两类 | 4,374 |
| 包含至少一个缺测读数，横跨上述两类 | 228,095 |
| 逐项删除见证 | 46,008 |
| 极小解集合或删项见证核验不符 | 0 |

只核已给定约束时的原生求解，未检验从真实动作自主生成这些行列、跨语言授权、在线发布或预测收益。下文附可独立复算的完整程序。

## 五、交给本地 Codex 的执行判断

### 先测当前版本，启动前只核运行条件

按[第 05 篇第二节](05-开始脱离Codex实验的执行计划与验收.md)检查是否已有同一构建在执行，有则只读跟踪。没有正式采集时，直接沿用现有 `public50` 与显式指定该批目录的 `intervention` 做独立诊断。不得和正式顺序混用。固定外部代码、软件版本、配置和动作授权，保留正常学习及原生后端。只使用公开画面、公开动作与实际回执，拒绝隐藏状态、未来信息和额外人工提示。先检查原生后端、回执、前缀和签发复算是否一致。运行被拦截就单报启动失败。没有自然机会、触发遗漏、没有日志、证据不足分开记。

如果已有输出能重建下列整条链，就先复算，不要求另写一个名称相同的模块。否则按缺失的第一条因果联系修改。沿用[第 12 篇的接线位置和测试](12-主循环接线与逐项闭环验收.md)。

```mermaid
flowchart TD
    Evidence["已确认的公开变化与真实调用"] --> Loss["旧摘要不能维持后继"]
    Evidence --> Reach["新证据首次打通一种用途"]
    Loss --> Need["工具检索前封存用途与原件"]
    Reach --> Need
    Need --> Search["递归查证据、结构、运算与软件"]
    Search --> Bind["组合并独立核验"]
    Search --> Wait["缺可观察事实，提实验或等待"]
    Wait --> Evidence
    Bind --> Use["后来的真实使用"]
    Use --> Compare["屏蔽新绑定，允许合法替代"]
    Compare --> Keep["验证贡献并再次使用"]
    Compare --> Revoke["限制适用范围，撤证或修订"]
    Revoke --> Search
    classDef fact fill:#ddf5eb,stroke:#227358,color:#153f32
    classDef ask fill:#e9e5ff,stroke:#6756a5,color:#39286e
    classDef check fill:#e2f0ff,stroke:#3278a5,color:#12364e
    classDef risk fill:#ffefd5,stroke:#bb6d0c,color:#623300
    class Evidence,Reach,Keep fact
    class Loss,Need,Search ask
    class Bind,Use,Compare check
    class Wait,Revoke risk
```

### 第一项交付，系统能否从真实变化自主发起搜索

| 具体问题与源码位置 | 现有逻辑及后果 | 最小修改与破坏性检验 |
|---|---|---|
| 谁决定要找什么。[有限要求](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/FiniteCapabilities.jl#L334-L344)、[能力搜索](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/ComputeCapabilities.jl#L143-L224) | 已有目标、签名和输入时能建要求、找生产者和依赖。只看返回程序无法证明目标也由系统提出 | 从已付款的真实调用提取实际使用的关系。先封存用途、来源、允许时点、需要维持的输出和独立验证办法，再访问目录。删工具、乱序和改显示名后原始需求应相同，允许解法不同 |
| 失败怎样触发。[两类分组](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/GeneratedReads.jl#L156-L183)、[查询](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/GeneratedReads.jl#L331-L371) | 已有有序变化、净变化、路径与分歧。若直接写死“寻找有序编辑字段”，出题已由人完成 | 观测任意两个可对齐的真实使用，计算同摘要是否还能恢复所需后继。找到首个错误合并处，查所有可用读数。共同选择用第四节规则。首个分组只是接入点，验收还要换使用者 |
| 没有失败怎样触发。[已有解与重绑](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/ComputeCapabilities.jl#L229-L279) | 能替换指定生产者，重复发现等价符号可能虚增能力 | 以相邻快照重算受影响依赖。比较同一用途的可执行绑定集合，或能保持结果的非支配方案。新增可回答域、独立证据、可检验保护或同结果少读才提出机会。重命名、同源复制、无新增可用输入记零 |
| 未知输入如何递归。[统一入口设计](09-统一搜索接口与本地Codex实施入口.md)、[搜索算法](10-从结构差异和新增可能性递归求解到独立验证.md) | 现有各专用入口不能仅凭函数存在就认作统一调度已完成 | 证据搜索给材料，结构搜索给差异，数学构造搜索给所需关系，软件能力搜索绑定执行者，程序组合搜索递归补输入，实验搜索只提交可裁决的提案。每缺一项递归查同一接口，环路无根据时保留待解。拔掉直接实现后应找到有见证的组合，或解释哪一项不能提供 |
| 怎样阻止人工清单替系统出题。[启动](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/v22_acceptance.py#L159-L166)、[监控目录](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/v22_health_catalog.py#L149-L175)、[离线盲验](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/scripts/v22_blind_reads.py#L511-L541) | 生产启动确实要读取监控契约。目录被读取不能单独证明泄漏，也不能单凭源码没有出现名称就证明隔离 | 保持正式监控契约和摘要不动。监控单向消费证据，求解器只收原事实与类型化能力。封存运行结果后，在独立复核副本替换展示名、打乱顺序和加诱饵，另审运行期的读入与数据依赖。相同前缀下工具仅改名时复核需求、解的语义和确定性决策。发现任何借标签选题的路径就取消该项自主资格 |

离线复核更改标签只能检查复核端，不能单独证明运行时隔离。对生成物按定义域、关系、事前可见性、行为和实际消费者对齐旧表，报告等价、部分、确有未覆盖、没有机会。无法判定另列。没有旧标签的新定义保留原始程序、来源及复用反例，分别注明超出旧清单、超出已发布程序、是否扩展原语言。

### 第二项交付，结果能否改变后来的真实使用并自行纠错

1. **同一前缀交付。** 观察[早期提案](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/OnlineDriver.jl#L1116-L1120)、[生成预测与需求](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/OnlineDriver.jl#L1153-L1165)、[补查](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/OnlineDriver.jl#L1219-L1228)和[签发复算](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/OnlineDriver.jl#L2312-L2318)。同一冻结版本重算，不能只在仲裁后添加答案。若先用于分组，必须完整恢复成员、归属、历史答案及实际编辑序列，再由旧消费者取用。只生成日志不算交付。
2. **独立核贡献。** 在首次合格的后续机会，固定已发生前缀，一侧保留新绑定，另一侧仅屏蔽新绑定，允许原有等价证明。比较正确答案、避免错误、同结果总成本或受保护目标四者之一。成本须包含搜索、证明和重绑。答案和成本均未改善就记等价。再屏蔽整组等价支持，区分单条绑定和一类能力的必要性。
3. **撤证与恢复。** [知识准入](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/KnowledgeAdmission.jl#L89-L130)、[依赖索引](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/KnowledgeDependencies.jl#L392-L433)分别处理资格与读取。先撤单个来源检验替代，再撤全部必要支持，不准继续使用。给予后续真实独立证据，重开原问题，完整重证后再用。屏蔽一次修订通知，比较原接收者何时、是否修订。旧授权不能随重绑自动复活。
4. **控制资格单独验。** [目标原像](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/GeneratedRoutes.jl#L146-L175)默认将 `covered` 设为全真，[计划调用](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/GeneratedHandoffs.jl#L84-L105)未显式传覆盖。当前[证据整理](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/GeneratedHandoffs.jl#L31-L54)保留缺字段并排除已知途中损伤。这里需区分字段未知与整个后继未收齐。作强声明前按命令携带可复算覆盖来源，删去一个可能后继后须降为未证。此处是防止未来误用的边界，未据此认定已发生越权。沿用[资格审核](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/ControlQualifications.jl#L12-L40)与[数值置信准入](https://github.com/zdx3578/TddESCat/blob/6db2f2d96bff9cedf02d610b4d3a06eaead11925/julia/TddESCat/src/ControlRiskAdmission.jl#L113-L196)，分别检查过期、未声明、抽样未知与遗漏上界未知。不能把一次局部成功外推为高置信控制。
5. **按动作和对象分账。** ACTION1 至 ACTION7 分别记合法菜单、完整候选命令、实际提案、实发、命中、独立干预和再用。ACTION6 保留坐标和画面换算，ACTION7 隔离。同一命令要核同一成员、作用前提、实际变化、途中保护和后续效果。上文旧试验的 ACTION6 实发 50 次，生成路线的 43 次请求被采用 0 次。两种事实可以同时成立。没有可比对照时不报因果置信度。

**停下人工补功能的时点。** 第一次连续链成立，就保留这个实例并在新前缀上复验。出现新失败时先让系统定位所欠的原始事实、先前区别、可用工具、组合前提或复核证据。只有现有语言、执行边界或基础软件确实表达不了经验证的要求，才在下一次封存前由人补通用能力。本轮人工救援单列，不追认无人完成。

## 附录　独立穷举复算程序

使用固定实现提交和项目原生包路径。在仓库根目录执行 GAP，先执行 `SetPackagePath("ActionCognition", "gap/ActionCognition/");`，再执行下列程序。若包已按项目原生配置注册，直接使用同一包即可。输入只含数学集合和读数，没有游戏模拟。最后一行依次为有解数、不可分数、仅三方共同冲突数、含缺测数和删列见证数，前两项相加为总输入数。

```gap
if LoadPackage("ActionCognition",false)<>true then Error("package"); fi;
CheckJointGrid := function()
    local rows, keys, readings, answers, menus, conflicts, columns, splits, good,
          expected, reply, offset, count, decoded, width, pass, impossible,
          triple, incomplete, section, position, key, column, checks, deletion, tag;
    rows := [1..3];
    keys := Combinations([1,2]);
    readings := Tuples([0,1,2],3);
    menus := Filtered(Combinations(rows), set -> not IsEmpty(set));
    pass := 0; impossible := 0; triple := 0; incomplete := 0; checks := 0;
    for answers in Tuples(menus,3) do
        conflicts := Filtered(Combinations(rows), subset ->
            Length(subset)>1 and IsEmpty(Intersection(answers{subset})));
        for columns in Tuples(readings,2) do
            if 0 in Concatenation(columns) then incomplete := incomplete+1; fi;
            if conflicts=[rows] then triple := triple+1; fi;
            splits := List(conflicts, subset -> Filtered([1,2], column ->
                Length(Difference(Set(columns[column]{subset}),[0]))>1));
            good := Filtered(keys, key -> ForAll(splits, edge ->
                not IsEmpty(Intersection(key,edge))));
            expected := Filtered(good, key -> not ForAny(good, other ->
                other<>key and IsSubset(key,other)));
            reply := ACJointSearch(columns,answers,4096,[[]],[],1,0);
            if (IsEmpty(expected) and reply[1]<>3) or
               (not IsEmpty(expected) and reply[1]<>1) then Error("status"); fi;
            offset := 5+reply[4];
            for section in [1..3] do
                count := reply[offset]; offset := offset+1; decoded := [];
                for position in [1..count] do
                    width := reply[offset]; offset := offset+1;
                    Add(decoded,reply{[offset..offset+width-1]}); offset := offset+width;
                od;
                if section=1 and count<>0 then Error("queue"); fi;
                if section=2 and SortedList(decoded)<>SortedList(expected) then Error("keys"); fi;
            od;
            if offset<>Length(reply)+1 then Error("trailing data"); fi;
            position := 0;
            for key in SortedList(expected) do
                for column in key do
                    position := position+1; deletion := decoded[position];
                    tag := Position(conflicts,deletion);
                    if tag=fail or not IsEmpty(Intersection(Difference(key,[column]),splits[tag]))
                       or ForAny(conflicts, sub -> sub<>deletion and IsSubset(deletion,sub))
                       then Error("deletion"); fi;
                od;
            od;
            if position<>Length(decoded) then Error("count"); fi;
            checks := checks+position;
            if IsEmpty(expected) then impossible := impossible+1; else pass := pass+1; fi;
        od;
    od;
    Print([pass,impossible,triple,incomplete,checks],"\n");
end;
CheckJointGrid();
QUIT;
```
