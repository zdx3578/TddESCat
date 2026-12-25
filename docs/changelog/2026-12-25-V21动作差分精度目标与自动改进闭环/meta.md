# 从一次预测错误到生成方法改进的闭环

台北时间 2026 年 12 月 25 日星期五 12:31。以正式分支 [74467274](https://github.com/zdx3578/TddESCat/commit/74467274c1f745e2319283f95c0e4ce1b2ce45e1) 为准。下面先给出可复核的实测差异，再列出需要接入的算法。这里没有新开游戏，也没有改动生产代码。

## 每五步处理新失败，按独立后续证据验收

对[上一轮 25 款同轨对照](https://github.com/zdx3578/TddESCat/blob/4c7d7c52caf06456daca9f32722f1078063d64f5/docs/changelog/2026-12-25-V21范畴操作全面复查与原生CAP补足/window/continuous.csv.gz)按游戏及原始普通动作序号每五步重新分组。先分段再看连续行，边界不把后面的步骤前移。该轨迹与用户所引第三批不同。这里是离线重分组，不能当作对生产诊断文件已逐份复核。

|问题|涉及动作|涉及五步段|
|---|---:|---:|
|有可比较端点|7,263|1,500|
|实际非空|6,385|1,391|
|非空完整预报失败|3,234|1,107|
|其中已发出非空写入，仍不能完整命中|2,569|984|
|加入共同作用后新增非空全对|41|27|
|加入共同作用后丢失原非空全对|0|0|

**109 个五步段没有非空端点，17 个只有一次。** 第一种情况下非空完整率无定义，第二种只能取零或全对。因此每五步适合出具待处理问题和首个差异证据。候选能否晋级按冻结的独立后续集合评判。2,569 条记录即使只问有无变化可以判对，仍有位置、颜色或范围错误。这个数量来自实际编辑集合，不能解释成下文监视器的二元概率已正确校准。

## 源码到消费者的缺口

|具体问题|代码位置与实际逻辑|后果和改法|
|---|---|---|
|已有细粒度判分没有直接进入窗口诊断|[AdjacentIntake 73-122](https://github.com/zdx3578/TddESCat/blob/74467274c1f745e2319283f95c0e4ce1b2ce45e1/julia/TddESCat/src/AdjacentIntake.jl#L73-L122)冻结实发命令并逐帧回代。[AdjacentEffects 367-387](https://github.com/zdx3578/TddESCat/blob/74467274c1f745e2319283f95c0e4ce1b2ce45e1/julia/TddESCat/src/AdjacentEffects.jl#L367-L387)按完整编辑四元组求交，显式区分预报空与拒答。[OnlineSession 1442-1442](https://github.com/zdx3578/TddESCat/blob/74467274c1f745e2319283f95c0e4ce1b2ce45e1/julia/TddESCat/src/OnlineSession.jl#L1442-L1442)保存 `adjacent_effect`。[WindowDiagnosis 48-150](https://github.com/zdx3578/TddESCat/blob/74467274c1f745e2319283f95c0e4ce1b2ce45e1/julia/TddESCat/src/WindowDiagnosis.jl#L48-L150)读取关系残差、控制、算子判断等，此处未直接取上述差分结算|已有关系残差未必覆盖每一笔漏报和误写。保留现有核验摘要并引用对应决策与结算。先核对当前事件及前驱，再从冻结写入和原始回执复得两个集合差，关联到首个失败来源。仅有计数不够定位错误|
|监视器校准的对象较粗|[OperatorMonitor 26-63](https://github.com/zdx3578/TddESCat/blob/74467274c1f745e2319283f95c0e4ce1b2ce45e1/julia/TddESCat/src/OperatorMonitor.jl#L26-L63)对是否存在末帧变化计算平方损失。[CommonActions 617-649](https://github.com/zdx3578/TddESCat/blob/74467274c1f745e2319283f95c0e4ce1b2ce45e1/julia/TddESCat/src/CommonActions.jl#L617-L649)另有成员首次错误、未知和外部实际变化|保留变化有无校准，另对可定位的具体写入和整步全对分别结算。成员未知、整屏未覆盖、内部结构冲突分别保留。位置正确但新值错误时，对集合算一漏一错，对待修问题只建立一条来源记录|
|五步请求未必能生成新算子|[WindowDiagnosis 1-5](https://github.com/zdx3578/TddESCat/blob/74467274c1f745e2319283f95c0e4ce1b2ce45e1/julia/TddESCat/src/WindowDiagnosis.jl#L1-L5)及[WindowDiagnosis 740-761](https://github.com/zdx3578/TddESCat/blob/74467274c1f745e2319283f95c0e4ce1b2ce45e1/julia/TddESCat/src/WindowDiagnosis.jl#L740-L761)处理五步、最后不足五步、超时和修订。[WindowDiagnosis 678-729](https://github.com/zdx3578/TddESCat/blob/74467274c1f745e2319283f95c0e4ce1b2ce45e1/julia/TddESCat/src/WindowDiagnosis.jl#L678-L729)依据独立残差组和领域包含关系调整可比构造请求。[WindowDiagnosis 846-875](https://github.com/zdx3578/TddESCat/blob/74467274c1f745e2319283f95c0e4ce1b2ce45e1/julia/TddESCat/src/WindowDiagnosis.jl#L846-L875)保存请求、截止事件与版本。[OnlineDriver 1017-1027](https://github.com/zdx3578/TddESCat/blob/74467274c1f745e2319283f95c0e4ce1b2ce45e1/julia/TddESCat/src/OnlineDriver.jl#L1017-L1027)读取已提交的窗口请求|在构造请求生成之前，从第一条真实差分错误补充待解释的问题。保留重算、撤证、修订和超时记录。不得让同一条实测因不同分组名称被多次计作证据。后续发令记录实际读取的请求及其第一个产物|
|已有生成器只接收一类案例|[ReadGenerationLearning 60-85](https://github.com/zdx3578/TddESCat/blob/74467274c1f745e2319283f95c0e4ce1b2ce45e1/julia/TddESCat/src/ReadGenerationLearning.jl#L60-L85)只保留最后一轮非空、已解、不重复的问题。[ReadGenerationLearning 93-149](https://github.com/zdx3578/TddESCat/blob/74467274c1f745e2319283f95c0e4ce1b2ce45e1/julia/TddESCat/src/ReadGenerationLearning.jl#L93-L149)先用两组提案、再用两组验证。[GeneratorEdits 646-682](https://github.com/zdx3578/TddESCat/blob/74467274c1f745e2319283f95c0e4ce1b2ce45e1/julia/TddESCat/src/GeneratorEdits.jl#L646-L682)复核语义保持及搜索量。[MechanismLearning 2124-2147](https://github.com/zdx3578/TddESCat/blob/74467274c1f745e2319283f95c0e4ce1b2ce45e1/julia/TddESCat/src/MechanismLearning.jl#L2124-L2147)本次先用父程序，结算后新授权只作用于后续问题|保留这条同义降本路径。在过滤掉未解问题之前，另将失败见证交给能力发现任务。允许生成新的关系或维度，按未见历史的预测和控制结果独立准入。不能用搜索量减少签发预测能力证书|
|方法层的范围容易被高估|[GeneratorLineage 1-38](https://github.com/zdx3578/TddESCat/blob/74467274c1f745e2319283f95c0e4ce1b2ce45e1/julia/TddESCat/src/GeneratorLineage.jl#L1-L38)的覆盖改写和迁移有有限规则及任务族限制。[WindowDiagnosis 772-842](https://github.com/zdx3578/TddESCat/blob/74467274c1f745e2319283f95c0e4ce1b2ce45e1/julia/TddESCat/src/WindowDiagnosis.jl#L772-L842)按版本启用覆盖方法、读者和修改器。[GeneratorEdits 711-730](https://github.com/zdx3578/TddESCat/blob/74467274c1f745e2319283f95c0e4ce1b2ce45e1/julia/TddESCat/src/GeneratorEdits.jl#L711-L730)按来源、时序、撤证和屏蔽选择可用后代|分别记录每条谱系的任务族、生成程序、首次调用和失效来源。把覆盖方法的生成与相位读数程序接到同一问题时，要保留跨程序交接证据。两次独立成功不能算作前一代促进后一代|
|运行费用与控制收益容易混算|[ExecutionTrace 64-99](https://github.com/zdx3578/TddESCat/blob/74467274c1f745e2319283f95c0e4ce1b2ce45e1/julia/TddESCat/src/ExecutionTrace.jl#L64-L99)记阶段、调用与复用，[ExecutionTrace 139-170](https://github.com/zdx3578/TddESCat/blob/74467274c1f745e2319283f95c0e4ce1b2ce45e1/julia/TddESCat/src/ExecutionTrace.jl#L139-L170)分阶段统计桥接费用。[ActionAgenda 1515-1534](https://github.com/zdx3578/TddESCat/blob/74467274c1f745e2319283f95c0e4ce1b2ce45e1/julia/TddESCat/src/ActionAgenda.jl#L1515-L1534)撤掉新提案和标记重算同一轮。[Python 独立复核 18-49](https://github.com/zdx3578/TddESCat/blob/74467274c1f745e2319283f95c0e4ce1b2ce45e1/scripts/v21_common_actions.py#L18-L49)核验撤销与工作进程输入|按同一事件关联本次生成、核验、跨语言调用、撤证重建及后续复用。服务执行时间可能包含在等待中，不能重复相加。重算能证明选令不同，替代命令的真实效果须另开同前缀官方会话验证|

## 系统每一步如何自己改，Codex 每一轮如何判断

**内层由求解器持续执行。** 最小问题以实际下发动作的公开前驱、命令与绑定、所问用途和首个分歧为依据。前驱给出当步可读截止点，命令防止归功于未下发选择，用途决定是否需要区分过程，分歧指向应修改的最小读取。具体结果只在收据到达以后生成问题。若一次真实动作有多个独立错误，逐项保留并标明共同事件。

```text
对每一笔实际回执
    校验冻结预测与实发绑定，逐窗口回代并结算端点
    追到首次错误的读取、作用或适用条件，登记依赖及未解释部分
    对用途已足够的共同答案直接复用
    若当前输入没有可执行方法，保留缺少哪一个合法读取
    若已有相同读数但后果冲突，找最相近的一对正反证据
    仅在新的后续问题上启用本步产生的候选
每五步及尾段
    去重原始支持组，保留未读、未提出、未采用、已反驳与被撤证的区别
    先处理证据损坏或泄漏，再处理会破坏完整预测的可比冲突
    有同域旧方法时，比较独立修复组、独立破坏组和实测费用
    已有同答却昂贵的任务进入同义降本，缺少答案的任务进入能力发现
    提交问题来源和预期证伪条件，下一次读取时记录消费者
```

建议在现有构造请求内按以下办法选择。对每一项候选分别计算“此前独立验证组中被修好的非空动作集合、被破坏的原正确动作集合、补回的实际编辑、额外误写和实测新增费用”。只在同一用途及可比历史中，若一个方案修复集合包含另一个、破坏集合为其子集、命中不少、误写与费用不增且至少一项严格改善，优先安排前者。互不可比保留并列与反例。不具备独立证据的候选列为待验证，允许提出能够改变具体预测的最小实验。没有数字时不能填零。复用 [WindowDiagnosis 690-729](https://github.com/zdx3578/TddESCat/blob/74467274c1f745e2319283f95c0e4ce1b2ce45e1/julia/TddESCat/src/WindowDiagnosis.jl#L690-L729) 的来源分组和优先级边界，不跨越正式调度已经承诺的控制任务。

**外层由 Codex 运行同一验证程序。** 先固定源码提交、配置、正式公共构建和数据分组。相同前缀、重复回执及其派生物不能分散作为独立证据。观察过并用于修改方法的历史归入开发回归，后续换新留出。每轮只改一个可归因的生成操作或接口，运行下列四种互不混淆的检验。

1. **单一规律修复。** 保持历史命令和动作顺序不变，按旧版与新版分别从相同初始知识重放。逐次冻结后才读回执。找出第一处不同、它修好的实例以及所有破坏。只在旧样本改善记为回归修复。
2. **同义降本。** 使用同一完整问题比较原直接计算、原生 Categories, Algorithms, Programming（范畴、算法与编程，CAP）构造和生成的紧凑程序。对照每项答案、失败见证、未知范围、来源与撤证结果。统计端到端时间、搜索数、分配与桥接费用。若只少搜索，按搜索量改善记账。
3. **生成能力迁移。** 第一类真实反例产生新生成方法，封存其版本。另一类独立问题只给父代和子代相同的合法输入及旧知识，不提供上一题成品算子。两者重建全部相关缓存。要求子代产生可执行的新定义、实际改变此前无法正确回答的问题，并通过独立后续证据。屏蔽这条方法及其派生物后重算，差异应能追溯到该方法。子代再从后来的失败提出第二次改写，并在新的独立问题中复验后，才记录跨代改进。
4. **控制归因。** 同一前缀撤掉新增作用或只撤掉其仲裁标记。若改变发令，分别从官方相同前缀执行两支，逐项核对目标、保持约束、完整回执及公开进度。首令、续令和主动补测分别统计。若只改变预报，记录预报增益，控制归因仍未建立。

例如第一类问题由“组内初末一致、中途分歧”提出一个新生成方法，自动求能使所需读数在商上成立的最小细分。第二类问题换成“同一占位有不同后续动作”。只把“确定失败见证、按可执行读取逐维细分、在商上回代核验”的方法带过去。若必须由 Codex 人工告诉系统第二次应当读取哪个位置、哪个颜色或哪条命令，只能记为开发者改进。若系统自动找出必要的动作角色并实际改变未见问题的预报或控制，才算该方法迁移。这个例子是待验证的跨类别实验。

### 运行与复现

正式批次沿用 [现有采集入口 128-166](https://github.com/zdx3578/TddESCat/blob/74467274c1f745e2319283f95c0e4ce1b2ce45e1/scripts/v21_collect.py#L128-L166) 的 `--common-actions` 与[统一 375 步配置](https://github.com/zdx3578/TddESCat/blob/74467274c1f745e2319283f95c0e4ce1b2ce45e1/config/v21_common_diagnostic.toml#L1-L4)。开始、结束都复核运行身份。[公开验证入口 41-53](https://github.com/zdx3578/TddESCat/blob/74467274c1f745e2319283f95c0e4ce1b2ce45e1/scripts/v21_collect.py#L41-L53)已有窗口、上下文、类别和发现复核。新增差分与代际结算应加入同一验证流程。[原有来源报告 123-154](https://github.com/zdx3578/TddESCat/blob/74467274c1f745e2319283f95c0e4ce1b2ce45e1/scripts/v21_operator_report.py#L123-L154)明确将单次采集的独立性、因果和高置信度保留为未知。只要没有同源复查和真实独立比较，继续保持未知。

以下复算仅使用上文的已公开归档表。将表路径作为唯一命令行参数传入 Python。每行三个值依次是指标、动作或格子总数、出现该指标的五步段数量，最后两行分别为仅一次非空和没有非空的段数。

```python
import csv, gzip, sys
from collections import Counter
rows = list(csv.DictReader(gzip.open(sys.argv[1], "rt")))
games = {row["game"] for row in rows}
assert len(games) == 25
keys = {(row["game"], int(row["step"])) for row in rows}
assert len(keys) == len(rows) and all(1 <= step <= 300 for game, step in keys)
windows = {(game, step): Counter() for game in games for step in range(60)}
for row in rows:
    current = windows[row["game"], (int(row["step"])-1)//5]
    changed, hit, wrong, exact, old = (int(row[key]) for key in
        ("changes", "hits", "wrong", "exact", "base_exact"))
    current.update(comparable=1, nonempty=int(changed>0),
                   failed=int(changed>0 and not exact),
                   positive_but_failed=int(changed>0 and hit+wrong>0 and not exact),
                   missing=changed-hit, wrong=wrong,
                   repaired=int(changed>0 and exact and not old),
                   broken=int(changed>0 and old and not exact))
for name in next(iter(windows.values())):
    print(name, sum(window[name] for window in windows.values()),
          sum(window[name]>0 for window in windows.values()))
print("singleton_nonempty", sum(window["nonempty"]==1 for window in windows.values()))
print("empty_nonempty", sum(window["nonempty"]==0 for window in windows.values()))
```
