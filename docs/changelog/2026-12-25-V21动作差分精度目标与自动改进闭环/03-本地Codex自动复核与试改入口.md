# 本地 Codex 自动复核与试改入口

台北时间 2026 年 12 月 25 日星期五 12:45。已有工具完成端点预测的固定历史复核、不同源码候选配对、五步汇总和原生缺口计算。它不会自行改线上服务、提交实验改动或证明新策略能通关。

## 所需内容

- 保留本文档目录下的 [bench](bench)、[evidence](evidence) 两个目录，工具从自身位置定位归档和配置。运行示例的当前目录是本文档所在目录。
- [实验快照 a6ca869b](https://github.com/zdx3578/TddESCat/tree/a6ca869b7fb1e08f10fad12127b463d31bb70eb7)提供原始公开历史、协议核验程序和原生桥。下列命令中 `/work/experiment` 代表这个快照的根目录。它需包含 `docs/changelog/2026-12-24-V21相邻动作差分与算子验证/evidence` 下前三批历史、`docs/changelog/2026-12-25-V21动作差分预测与连续控制/evidence` 下联合实发及前三批上下文评分档，以及所用 `tests/bench` 和 `scripts`。单独拿文档分支没有这些原始输入。
- [正式快照 da851469](https://github.com/zdx3578/TddESCat/tree/da851469d513a067f0bdb852fd82dab2a0058e25)或在其上修改的工作副本用 `/work/implementation` 表示。参考快照为 [74467274](https://github.com/zdx3578/TddESCat/tree/74467274c1f745e2319283f95c0e4ce1b2ce45e1)。本轮对两个提交实际加载的九个 Julia 源文件逐一核对，读入源码摘要见 [revision-check.json](evidence/revision-check.json) 和每批 `manifest.json`。若新版本增加源码依赖，同步扩充 [capture.py](bench/capture.py) 的摘要清单。
- 使用 Python 3.11 或更新版，Julia 1.12.6，GAP 4.16.1，CAP 2026.12-24，FinSetsForCAP 2026.12-05。`/opt/gap/bin/gap` 和 `/opt/julia/bin/julia` 是本机可执行文件路径的示例，`/opt/gap` 是传给 GAP 的软件根目录，必须能找到相应包。替换为真实位置即可。无需设置环境变量、启动虚拟机或使用游戏调试接口。
- [goals.toml](bench/goals.toml)固定每批轨迹数、普通动作数和统一门槛。[targets.toml](bench/targets.toml)单独配置三项百分比。每轮输出使用尚不存在的目录，防止上次生成的结果混入。

## 怎样跑

第一条只验证评分定义。第二条从原始历史和已保存的事前承诺重新评分，调用原生 GAP 对照候选缺失，逐批比对逐步错误、统计及原先的转移与上下文记录。它不重训 Julia。第三条检查本轮建议的混合门槛。

```bash
python3 -B bench/test_score.py -v
python3 -B bench/cycle.py archive /work/experiment /work/verification /opt/gap/bin/gap /opt/gap --percent 90
python3 -B bench/readiness.py /work/verification --target effect
```

**本次基线预期后两条各返回 2。** 依次执行，并区分“完成评分但未达目标”和“执行中断”。返回 0 表示所选固定历史条件通过，2 且本次新生成了完整结果文件并输出判定才表示未达标。参数错误也可能返回 2，不能仅检查数字。任何无本次完整输出的情况先修复运行问题。不要用忽略所有非零退出码的写法。

重新训练和冻结指定 Julia 工作副本的五路预报时使用下列命令。将归档旧版的 `context` 作为强对照。默认 `combined` 表示简单合成，`formal` 表示本诊断器内的正式预测函数组合。按实际改动选择要评的出口。

```bash
python3 -B bench/cycle.py trial /work/experiment /work/review-next /opt/gap/bin/gap /opt/gap --formal /work/implementation --julia /opt/julia/bin/julia --method combined --baseline-method context --percent 90
python3 -B bench/readiness.py /work/review-next --target effect
```

`entry` 对三项均要求 90%。`effect` 要求捕获和写入各 95%、非空整步 90%。`robust` 三项均为 95%，`stretch` 均为 99%。每批各自过线，任一项低于同批对照或分母为空也不能通过。`cycle.py` 只用统一百分比，`readiness.py` 在同一次完整输出上独立应用指定的三个门槛。修改预测器时将固定评分器和候选源码置于不同目录，记录修改前后提交及未提交差异。

### 每个工具究竟执行了什么

1. [capture.py](bench/capture.py)按公开记录顺序校验命令、回执与边界。发令时只把命令给 Julia，收到预测写出并刷新文件的确认才交付回执。预测程序按单向协议运行，不防御主动绕过协议读本地文件的代码。正式留出应把评分数据与候选运行权限分开。
2. [freeze.jl](bench/freeze.jl)在同一前缀执行五路预测，拒绝读取未来标识、前后不匹配、同一格重复写入。收到回执才逐窗口重建并学习。各方法共享相邻记忆与已结算档案，时钟索引来自上下文预报。不能把结果当作五次独立训练。若新增能力只改了 `AdjacentIntake.jl`、Rust 或服务选令，必须另在正式承诺位置采集，单改外层不会影响本工具读数。
3. [score.py](bench/score.py)独立从公开前后像素重算净差分，按档案、动作序号、命令及参数核对两版。每格比较位置和结果值，同时验前值。空写的明确保持与未知分开。检查逐步数、哈希、配对恒等式和重建计数。归档复核时前三批另核对原评分的变化数、正确格、误写和非空全对，旧表不包含每个写入地址的完整对照。
4. [gaps.py](bench/gaps.py)和 [gaps.g](bench/gaps.g)对回执完成后的真实缺口定位并互检。五路候选上界只在本次候选程序输出之内计算，不把归档的第六个对照混入。对手命令没有实发记录时不能据此生成控制结论。
5. [cycle.py](bench/cycle.py)按普通命令序号生成五步汇总，将缺失位置按此前先例与第一条可复查见证分组。[readiness.py](bench/readiness.py)分解整步距离，并给出每批最低正确数、须新增的正确格和整步下界。它接受已完成的评分包，不单独替代原始核验。

## 先读哪几个结果

|文件|字段解释和使用方式|
|---|---|
|[cycle.json](evidence/cycle.json)|`fixed_history_pass` 表示四批全部满足统一门槛且各批三项不退。`independent_generalization`、`live_control`、`generator_transfer` 分别表示留出泛化、真实控制及方法迁移，当前明确未测。`regressed_or_undefined` 指相对原方案退步或分母不足的指标|
|[readiness-effect.json](evidence/readiness-effect.json)|`minimum_hits` 是最低正确格，`minimum_exact` 是最低非空全对次数，`max_wrong_at_minimum_hits` 只在恰好达到最低正确格时解释。`need_hits`、`need_exact` 相对当前被评分的方案。`need_novel_correct_cells` 和 `need_novel_whole_steps` 已扣除事后能够从其他路取回的答案|
|[第三批 review.json](evidence/third/review.json)|`coverage` 记录普通、重置及连续动作。`methods` 给出各路及对照。`pairs` 把原先全对与当前全对配对，区分修好、破坏和共同结果。`by_action` 只按可比普通命令分类。`failures` 按互斥状态归档。`error_distance` 统计至少要纠正的位置数量|
|[第三批 gaps.json](evidence/third/gaps.json)|`totals` 是缺口计数。`first_examples` 中的 `proposals` 按相邻、正式函数、原地址迁移、上下文、简单合成排列，负一代表该格没写。`earlier_steps` 依次为同命令同址、同类同址、同命令任意位置、同类任意位置、任意同色变化、该位置任意变化的最近先例。空值为无此先例|
|[五步分段](evidence/third/windows.tsv.gz)及[逐步错误](evidence/third/errors.tsv.gz)|`capture` 定位公开档案，`start` 是五步首个普通序号，`step` 是逐步序号，`continuous` 表示可比次数，`nonempty` 是非空数，`exact` 是非空全对数。`missed`、`wrong` 是漏报、误写，`fixed`、`broken` 是相对于对照修复及破坏的步数。零非空窗口不计算非空率|
|[冻结预报](evidence/third/frozen.tsv.gz)及[摘要](evidence/third/manifest.json)|档案、动作序号、动作种类和坐标确定一条发令。每路写入按列、行、前值、后值排列，坐标从零开始。`hold` 为明确保持，`unknown` 为未知。其余列是合成决定、空间条件检查、冲突、时序及新增读数等辅助计数，具体提取见 `freeze.jl`。摘要记录源码、公开记录及解压后预测文件的校验值|
|[原生调用](evidence/third/native.txt)及[冲突题](evidence/third/conflicts.tsv)|软件版本、批次数、图数、题数、逻辑配对、仍不可分数量及两种调用计时。逐题记录事件、题号、正反例数、选中字段掩码及配对计数。计时只供定位，不作为加速承诺|

## 给接手者的第一轮任务

先保持评价程序与历史不变。按[七项改动](01-七项能力如何生成新的正确变化.md)把一条有历史先例但五路未写的失败，通过来源索引追到第一个未生成或被拒的位置。在相同旧能力上增加一个通用、可在发令前执行的成员相对读数或绑定程序，禁止按样本身份产生规则。对全体相关旧历史重算，报告第一次预测改变、净新增正确数和破坏数。接着以未参与修改的整段前缀进行冻结验证。若只是减少误写但缺口上界不动，记为判别改进，另继续生成工作。新方法接到对应的正式发令后，还须执行[控制及方法检验](02-如何从目标逆推动作并验证生成器.md)。
