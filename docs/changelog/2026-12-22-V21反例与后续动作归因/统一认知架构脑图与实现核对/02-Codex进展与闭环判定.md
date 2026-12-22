# Codex 实现进展怎样逐次核对

[总入口](00-统一认知架构与查阅入口.md) · [交互脑图](统一认知架构与实现核对.html) · [进展判定与维护](02-Codex进展与闭环判定.md)

## 读懂两个维度

**证据等级**回答“查到了什么”。**用途范围**回答“在哪条路径有效”。局部实证可能来自离线对照，也可能来自旧版真实轨迹，不能自动涵盖现行构建。研究对照的实验证明它被计算过，不授予正式决策资格。设计功能所附源码定位的是已有邻接组件。

| 证据 | 项数 | 允许的结论 |
|---|---:|---|
| 仅设计 | 2 | 目标和验收已定义，邻近实现可复用。 |
| 已有实现 | 9 | 找到了计算或核验实现，尚缺声明范围内的完整使用链。 |
| 接入主路 | 34 | 有具体入口与下游读者。核验侧指其自己的正式检查路径。 |
| 局部实证 | 33 | 有指明范围的原件记录，可能包含失败或负面结果。 |

本轮没有把任何整项直接提升到全域稳定通过。每个判断只覆盖其声明范围。证据不足、没有机会、被反驳、有效但未获采用、改变决定和持续改善必须分开留存。

## 六个里程碑现在哪里需要接手

| 原计划 | 本次观察与待验 | 首查原件 |
|---|---|---|
| [1 事务与恢复](https://github.com/zdx3578/TddESCat/blob/d11027f69d7a9d969314cc3f30ff5b1194df6c09/docs/changelog/2026-12-22-V21反例与后续动作归因/历代能力闭环实施计划/02-事务恢复与逐用途结算.md) | 逐用途冻结、按确认组归约、撤权和原生编排已进入实现。缺同题多证明的独立复用、已采用多代方法后的真实中断恢复。 | [12](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/12-逐用途事前承诺与原件复核.md) · [13](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/13-逐用途批量归约与局部重开.md) · [14](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/14-用途恢复与原生采集入口.md) · [23](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/23-补齐五步窗口的遗漏读数和逐用途核验.md) |
| [2 维度与作用](https://github.com/zdx3578/TddESCat/blob/d11027f69d7a9d969314cc3f30ff5b1194df6c09/docs/changelog/2026-12-22-V21反例与后续动作归因/历代能力闭环实施计划/03-对象维度与最小因果单元.md) | 遗漏可进入普通读者。新方向读数在34次后续读取中12项支持、22项未决，训练来自同一游戏。需跨布局独立复验。 | [18](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/18-从无人回答的变化建立后续读者.md) · [35](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/35-方向读数的准确构造与后续验证.md) · [37](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/37-拆并成员与数值定义的证据边界.md) |
| [3 联合控制](https://github.com/zdx3578/TddESCat/blob/d11027f69d7a9d969314cc3f30ff5b1194df6c09/docs/changelog/2026-12-22-V21反例与后续动作归因/历代能力闭环实施计划/04-联合实验与目标控制.md) | 已有剩余搜索、联合续策、极小读数及准备路径。待同一实局证明实验改变下一步且兑现后继，七类动作独立核验。 | [24](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/24-联合实验逐后继求解与准备约束.md) · [26](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/26-联合反例的极小读数和同题重算.md) · [27](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/27-单步同答后的多方准备路径.md) · [31](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/31-倒推的写入证据与程序投票.md) |
| [4 计算接入](https://github.com/zdx3578/TddESCat/blob/d11027f69d7a9d969314cc3f30ff5b1194df6c09/docs/changelog/2026-12-22-V21反例与后续动作归因/历代能力闭环实施计划/05-代数概率与程序后端的统一接入.md) | 第41篇已为文字计数接入逐用途语义与缺答隔离，其他读者待核实。向量试验未获生产准入。需验证概率质量是否完整抵达各后继及撤证后的决策差异。 | [32](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/32-跨游戏逐动作留出与偏序反例.md) · [33](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/33-向量符号改绑与精确顺序对照.md) · [36](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/36-位置函数与精确点击仲裁.md) · [40](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/40-比较域轮换与原始证据身份.md) · [41](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/41-计数语义与失败后的用途隔离.md) |
| [5 认知路由](https://github.com/zdx3578/TddESCat/blob/d11027f69d7a9d969314cc3f30ff5b1194df6c09/docs/changelog/2026-12-22-V21反例与后续动作归因/历代能力闭环实施计划/06-计算自省与认知路由.md) | 可复核重排、计时、物理复核节奏。仍需证明有效结果被下一次实际读取，算清包含维护和核验的总费用。 | [20](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/20-按实测绑定阶段复核选中补算.md) · [29](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/29-重排资格与排序的三路复算.md) · [40](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/40-比较域轮换与原始证据身份.md) |
| [6 方法改进](https://github.com/zdx3578/TddESCat/blob/d11027f69d7a9d969314cc3f30ff5b1194df6c09/docs/changelog/2026-12-22-V21反例与后续动作归因/历代能力闭环实施计划/07-新能力与跨代方法改进.md) | 有受限的生成器、修改器和父本记录。待固定同一父本，换生成方法后独立证明再次改进且旧能力保持。 | [原方法要求](https://github.com/zdx3578/TddESCat/blob/d11027f69d7a9d969314cc3f30ff5b1194df6c09/docs/changelog/2026-12-22-V21反例与后续动作归因/历代能力闭环实施计划/07-新能力与跨代方法改进.md) · [既有归因边界](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/25-无覆盖项原生身份与三路逐字段恢复.md) |

**要修正的结论。** 旧的比较域轮换引用了来源标识。相同证据更换会话名，也可能改变其他候选的先后。第 40 篇改按完整命令、来源类别、理由和单位形成公开选择集合，再交错轮查。每个问题仍保留自己的证据与服务次数。同一批历史折为 44 组后，跨会话选择分歧从 2 组降至 0 组。在新版固定轮换下，加入位置提案与不加的净差为 0 组。第 36 篇旧顺序下的 4 组改选只能留作历史，不支持向量路线改善控制。

**另一条边界。** 第 25 篇三路单项点击学习撤除的历史记录中，第八步首次判断变化，第十一步真实发令分叉。第十二步起恢复与正常仍有内部标识差异。不能用这条历史记录替代新轮换下的控制重验。真实实验组和计算对照要按生成时的版本保留。

**本次更新的实例。** 第 41 篇改变了[批量条件计数](06-实验控制知识与计算.md#批量条件计数)的判断。旧入口在失败时也可能使用显式行作答。现在首先确定允许的生产者。已经交给原生进程的问题不得在失败后改用枚举作答。若原生答案与独立枚举冲突，保留冲突，撤销该候选的本次资格。这个变化同时涉及[计算能力目录](06-实验控制知识与计算.md#计算能力目录)、[实验排序](06-实验控制知识与计算.md#信息价值与选路)和[核验侧](07-外部知识自我认知与验收.md#独立重读与拒收)。提交附带的故障注入只检查能否拒绝错误答案。功能继续列为“接入主路”，等待真实后续使用、跨用途复验和完整计费。

## 逐次更新算法

1. 固定新旧提交、基线文档及实际构建。将变更文件列表粘入“变更复核”。文件反查只覆盖图中列出的源码，未映射文件必须人工定位，包括新模块、重命名、配置与独立核验入口。
2. 对每项变更，从实际生产调用者查到冻结输入、合法前提、输出、使用者、回执和失效。图中“前提”和“影响”是审查关联，包含跨步反馈和拟接路径。只检查图中的一跳不足以证明完整，继续追到首个没有变化的消费边界。
3. 反查原责任与关联里程碑。归档必须明确是哪次真实机会、哪条声明、哪个输入版本、哪项方法和哪名实际读者。在实现侧修复问题时，同步核对独立读取器是否仍重建相同契约。
4. 实现有变化时保留旧证据，重开受影响用途。以独立输入、同源去重、反例、未决项、知识保持及总费用判定。未执行的命令没有世界结果。一次新确认不能覆盖其他未覆盖参数。
5. 不接受根据提交数量自动提高等级。按受影响功能分别给出实际调用、采用与效果。复验后再更新正式快照。笔记只是一份待核查的增量。

### 导出物怎样使用

交互文件内的“导出机器可读基线”包含完整视图。每项以中英文功能名及交付职责定位。分组是主责，输入和输出是接口，技术含操作含义，知识字段说明需要和禁用的来源，源码包含路径、行段和链接，当前事实、缺口和验收分别记录。版本表示历史关联，并不证明首次实现时间。前提和影响为审查关联，旧责任编号指向原始顺序。改名时应保留旧名映射。

每次评审先导出当前基线和笔记。用于新版本时按完整路径和函数语义重新定位，保留每条原件自己的实际构建，禁止仅替换链接里的提交号。可从 HTML 内标识为 `contents` 的资料段取出同一份 JSON。文档分支更新时同时刷新图、反查表和对应章节，核对所有交叉引用。离线笔记记录版本或日期、结论、证据、未决和下一步，导入只接收同一快照，不覆盖已存项。

### 需要保留的分母

每个完整命令与参数域分别统计公开可用、提出、获准、实发、可读、具可比组、独立复验和目标兑现。对象语义、环境变化、控制可靠性分别计算。按变化像素同时报正确报出占已报比例及占实际变化比例。缺读、拒答和未发生不补成零或成功。每五个普通动作与尾窗记录未决承诺。把实际执行、核验额外费用、方法维护及恢复分列。详见[验收原稿](https://github.com/zdx3578/TddESCat/blob/d11027f69d7a9d969314cc3f30ff5b1194df6c09/docs/changelog/2026-12-22-V21反例与后续动作归因/历代能力闭环实施计划/08-原生复验与整体验收.md)。

## 从上版快照接续的提交

逐项按提交和同目录的实现记录排列，说明改动归属。含测试更新和历史复核，不能把每次提交都算成功能新增。

| 提交 | 变化 | 对应记录 |
|---|---|---|
| [3415cb56](https://github.com/zdx3578/TddESCat/commit/3415cb568fdd0b2bc414cd3ae821abd1e7bb3ec6) | 冻结同一公开命令的逐用途读者和实读证明，独立核对派发前合约 | [12](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/12-逐用途事前承诺与原件复核.md) |
| [1fb90048](https://github.com/zdx3578/TddESCat/commit/1fb90048cf7959759f31bee8042f3119b98a56bc) | 批量归约逐用途证据并按有效反例局部重开，拦截已失效的控制读者 | [13](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/13-逐用途批量归约与局部重开.md) |
| [ee36e63d](https://github.com/zdx3578/TddESCat/commit/ee36e63dc9214dcd1674302e77c0454f76eacdcf) | 复核逐用途检查点与后续读者，接入单条撤证和原生二十五款采集编排 | [14](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/14-用途恢复与原生采集入口.md) |
| [f41f5008](https://github.com/zdx3578/TddESCat/commit/f41f50087b08067456cc7e2e6b93fafe769cd933) | 修复逐用途派发覆盖冻结评估开关导致首步确认后结算失败 | [15](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/15-保留真实派发的学习开关.md) |
| [7a430402](https://github.com/zdx3578/TddESCat/commit/7a43040237791ea5bd13b68bb630de063de1f2b8) | 按相位重读格点并核对时钟实际写入，用非点击及远端拆并证据重开角色 | [16](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/16-逐相位证据与非点击对象划分.md) |
| [25e116bf](https://github.com/zdx3578/TddESCat/commit/25e116bf0891da3dc1056362d8b18191320c1c48) | 分离逐位置读数来源和求值，按联合反例给点击作用域签发删项见证 | [17](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/17-逐位置来源和联合删项见证.md) |
| [63a14b71](https://github.com/zdx3578/TddESCat/commit/63a14b71eb9bfac01af3d9a1cc623bb05d42b675) | 将遗漏读数接入普通干预、后续预测和逐来源恢复，独立复核五步窗口 | [18](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/18-从无人回答的变化建立后续读者.md) |
| [915a2cda](https://github.com/zdx3578/TddESCat/commit/915a2cdadd199830c51d84af1812e6a427ae63a7) | 从绑定作用生成有序开放程序并回译，保护分区改写的逐来源读者 | [19](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/19-绑定作用的开放程序和分区读者.md) |
| [439b72fa](https://github.com/zdx3578/TddESCat/commit/439b72fa54072bc7124edc4f895bad8c7e18ce32) | 按绑定与预测的实际计时区间核验排名外选中动作的补算 | [20](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/20-按实测绑定阶段复核选中补算.md) |
| [5aa352bd](https://github.com/zdx3578/TddESCat/commit/5aa352bd279a22c2889fb84d7f54adf087c37bf8) | 把多方策略冲突的剩余搜索交回原求解器并逐回执重建删项证据 | [21](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/21-按证据版本接续联合冲突搜索.md) |
| [f3c22c13](https://github.com/zdx3578/TddESCat/commit/f3c22c13f834836ac2d7f4d87bbf43c23f53a9cc) | 复核第49版相位与位置证据在点击撤除、重开投票和实际选择中的分歧 | [22](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/22-按联合删项版本重走点击撤证与恢复.md) |
| [8042a2b0](https://github.com/zdx3578/TddESCat/commit/8042a2b0012cb7fb1ff0f2caf9cbc6b69f7f0a37) | 从已裁决动作传递遗漏读数与逐用途结算并独立核对五步窗口 | [23](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/23-补齐五步窗口的遗漏读数和逐用途核验.md) |
| [bafb85cd](https://github.com/zdx3578/TddESCat/commit/bafb85cd3996809daf26774ad14c09c58b42ca37) | 联合实验逐可读分支核验共同续策、目标损失和可执行准备 | [24](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/24-联合实验逐后继求解与准备约束.md) |
| [81252de0](https://github.com/zdx3578/TddESCat/commit/81252de0e100323b20c854b89e9d34c908725b48) | 核实未设覆盖项的正常启动并逐字段追踪三路原生撤证恢复 | [25](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/25-无覆盖项原生身份与三路逐字段恢复.md) |
| [1720d5a7](https://github.com/zdx3578/TddESCat/commit/1720d5a7430a0828c461e0abd442b2f5203e7552) | 从联合实验的各个真实来源求全部极小区别并在同一投影上重算策略 | [26](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/26-联合反例的极小读数和同题重算.md) |
| [3ad80399](https://github.com/zdx3578/TddESCat/commit/3ad803996abee3d496bbc3796c08f887b94d1a68) | 按全体解释的有序后继搜索多步实验并独立复原允许域和命令映射 | [27](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/27-单步同答后的多方准备路径.md) |
| [c8e06048](https://github.com/zdx3578/TddESCat/commit/c8e060487b91bf4a744317705f883e3d4ab2be04) | 区分历史等待与可付起点并逐轮复核实验重开资格 | [28](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/28-无历史起点时让出实验机会.md) |
| [c5019aab](https://github.com/zdx3578/TddESCat/commit/c5019aabce480d584f74b2df6a55044da0a9d7a5) | 按真实服务轮次分离重排的提前入列与排序效果并复算命令 | [29](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/29-重排资格与排序的三路复算.md) |
| [ce6ef5c3](https://github.com/zdx3578/TddESCat/commit/ce6ef5c3639731fc2ce7895e48e6be134a82c132) | 从公开相位与原始空间提案检出静止实验漏报并结算实际取证 | [30](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/30-静止证据的未报机会与实际取证.md) |
| [3106ea17](https://github.com/zdx3578/TddESCat/commit/3106ea178778ae9a14bcfccbc3632ce6f8e5cb0e) | 按实际目标绑定倒推写入证据和程序投票并复用同一前缀的机制版本 | [31](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/31-倒推的写入证据与程序投票.md) |
| [fc384310](https://github.com/zdx3578/TddESCat/commit/fc384310e52b6fc200331571bfa393d93239efd4) | 实现逐游戏留出和逐动作冻结的六轴偏序重绑并独立核验联合投影与撤证 | [32](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/32-跨游戏逐动作留出与偏序反例.md) |
| [975b3c1d](https://github.com/zdx3578/TddESCat/commit/975b3c1dab0db778812be2c4d79df6d94c279c3b) | 按来源维护复相位角色提案并在完整关系构造及跨游戏留出上核回顺序 | [33](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/33-向量符号改绑与精确顺序对照.md) |
| [612f370e](https://github.com/zdx3578/TddESCat/commit/612f370e37aad8470bda6ec8ae59d96cfeec7216) | 修复精简派发与恢复丢失静止替代动作及实发来源并对照原始回执 | [34](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/34-静止替代提案的派发和恢复.md) |
| [5d9c2da5](https://github.com/zdx3578/TddESCat/commit/5d9c2da51f6b05241569f92896cec60f43903399) | 在原关系语言未解时从完整角色前缘构造方向条件并逐动作验证签发 | [35](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/35-方向读数的准确构造与后续验证.md) |
| [a77056eb](https://github.com/zdx3578/TddESCat/commit/a77056eb785b41b2652487a78b90c4e1977a6aaa) | 按角色相对位移重建可撤证的位置函数并复算共同实验仲裁与实际成本 | [36](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/36-位置函数与精确点击仲裁.md) |
| [42b824cc](https://github.com/zdx3578/TddESCat/commit/42b824cc488d93617f79d8f1d34142d4f074b387) | 隔离拆并成员与整形数值读数并从原始检查点复验动作排序 | [37](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/37-拆并成员与数值定义的证据边界.md) |
| [fa9e84da](https://github.com/zdx3578/TddESCat/commit/fa9e84dae8a50944a8b50ea3f61afa528cb581bc) | 从原帧复核联合计数缺读并只读重验异常中断的采集报告 | [38](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/38-联合计数缺读与原件复核.md) |
| [aeb18793](https://github.com/zdx3578/TddESCat/commit/aeb18793624c7a28695fb134e9f0e6556cb5cdb2) | 使五组历史回归显式检验竞争解释、确认来源与事前读数 | [39](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/39-扩展回归的歧义与确认来源.md) |
| [b8a0d530](https://github.com/zdx3578/TddESCat/commit/b8a0d530bb0629599a6d8ff2445bc5a2b497118e) | 按公开命令轮换可比较问题并独立复算跨会话的选择分叉 | [40](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/40-比较域轮换与原始证据身份.md) |
| [2b08b8df](https://github.com/zdx3578/TddESCat/commit/2b08b8df0f94936bf42096518db5f0dd15f22a3e) | 约束逐用途计算语义并隔离原生文字计数的缺答、冲突和费用 | [41](https://github.com/zdx3578/TddESCat/blob/2b08b8df0f94936bf42096518db5f0dd15f22a3e/docs/changelog/2026-12-22-V21反例与后续动作归因/41-计数语义与失败后的用途隔离.md) |

## 给下一次 Codex 直接使用的核对指令

> 先读本目录的查阅入口、架构依赖和进展判定。上次实现基线为 `2b08b8df0f94936bf42096518db5f0dd15f22a3e`。在 `impl/2026-12-18-v21-unified-cognition` 解析本次实际提交，核实祖先关系。若历史分叉，先说明共同祖先及双方差异。逐次清点变更、删除和重命名，用完整路径查第 08 篇及离线图，列出直接受影响的功能、关联的下游和未命中路径。未命中项逐一判定为现有责任的新实现、新责任或无关变更，留下理由。
>
> 对每个受影响功能，查看变更前后函数、生产入口、输入来源、实际使用者、失效和撤销路径。沿真实调用继续检查间接依赖，直到对输出无影响或抵达最终命令、知识变更或核验结果。分别写清问题、源码位置、原逻辑、后果、修正方法、反例及下次验收。技术求值需要列出输入、计算规则、输出和失效条件。若引入外部知识，追到来源、适用前提、真实交互的独立验证、撤证后的替代证明与实际费用。
>
> 从同一条真实公开轨迹配对事前承诺、实际发出命令、原始回执、后续使用及独立复核。分别记录可用机会、实际触发、结果明确、被反驳和仍未决的数量。对动作对象最小因果单元逐项检查对象语义、因果区别、作用稳定性和控制兑现。不能用生成候选、进入排名、单次胜出或检查器运行成功替代这些结论。单独记录退化、无机会和负结果。没有独立原件时保留缺口。
>
> 更新对应功能的证据范围、受影响的跨层路径、原计划里程碑及下一项可推翻当前判断的实验。核实 Markdown、全景图和交互图的同一功能给出一致结论。保存上一版提交与本次核查的实现提交，在文档分支当日目录归档。只在核查范围写明后更新基线，未核查项保留其原证据版本。

