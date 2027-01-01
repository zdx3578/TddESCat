# 脱离 Codex 实验的并行启动与两次验收

台北时间 2027 年 1 月 1 日，星期五，11:18。实现核对到 [e1c5cc63](https://github.com/zdx3578/TddESCat/commit/e1c5cc63f0df5220a78758ac948e55974c2b0507)，分支 `impl/2026-12-26-v22-cap-gap-cognition`。文档分支 `docs/2026-12-26-v22-cap-gap-cognition`。沿用[原第 08 篇的四个里程碑](https://github.com/zdx3578/TddESCat/blob/53fb0c5e65dd44cff988bab3c945e5325df2588b/docs/changelog/2026-12-31-递归自我改进与单位计算的知识增益/08-脱离Codex实验的认知构造方法自主发明统一实施计划.md)。本篇安排提前获得证据的两次交付，不增加里程碑。

## 当前执行入口与交接顺序

先读[第 11 篇实施细则](./11-上下文中的假设与层次组织及三条反向传播实施细则.md)第四、五、七节，再用[第 10 篇同一历史划分的反例与复算程序](./10-同一历史划分不等于同一假设与三条反向计算复核.md)验通。此处接续实现 [98344076](https://github.com/zdx3578/TddESCat/tree/983440768666ee448628535219379d5c18f30ef7) 与独立研究 [6159f754](https://github.com/zdx3578/TddESCat/tree/6159f7547ee1769d9732c41eea9776965431cd4c)。下方早期现场表及旧行号保留作历史核对。新开发按第 11 篇及本地实际工作树定位，冻结旧批照原版本验收。只读已封存结果，保持暂停任务原状。

**V21 和 V22 的抽象、多维偏序、反统一、共同变换、整体组织和六种生长继续贯通。** 竞争假设和条件修订沿用既有思路。本次增加从适用范围、用途和可见续接判定能否迁移的实际计算。并列解释可以共享历史划分，每一条仍保留可执行程序。层次范畴组织成员与整体，范畴塔按需改变构造环境。

| 下一次开发先做什么 | 先交付的证据 |
|---|---|
| 一，核对同域划分、不同程序、不同用途及真实证据来源 | 历史九条同答程序在新输入上能分出两个结果，事前未知与事后否定分开。格数正确不获得整幅权限 |
| 二，分别接入 Reverse Mode Automatic Differentiation（反向模式自动微分）、Predicate Transformer（谓词变换器）和 Counterexample-Guided Refinement（反例引导的结构细化） | 数值梯度能复算。目标按可见回执求共同策略。结构失约只撤失效支持。每路有独立入口、反例、消费和禁用对照。沿用已有规划与唯一仲裁 |
| 三，在新研究入口撤掉人工见证条件与专用解法 | 记录系统如何自己发现需要判定的区别、如何生成新程序、如何在不同父图上复用。给出最早完整链或首个不可自动跨越的缺口 |
| 四，另行冻结真正不同输入的官方新局 | 保留原四组关闭项与独立研究的四组对照。三路逐项去除另记。整体实际进入再次组织、上层错误能修订方法，才分别关闭原第三、第四项 |

以上为两次交付内的工作顺序，仍沿用原四项里程碑。已知五点循环和第 10 篇的具体变量只进工程回归。禁止向自主发现组交付这些任务的解法、标签和触发条件。

[第 02 篇独立复算和反例](02-查表与结构外推的区分及两批公开回执复算.md) · [第 03 篇七个可复跑程序](03-有限位置与动作反向关系完整复算程序.md)

## 早期现场判断与封存核对

10:58 由运行方报告的进度与之后远端能查到的版本分开。机器 82 的运行目录未随实现提交。后两行的远端状态不能推出前两行任务已经结束。

| 批次 | 已知范围 | 最早有用操作 |
|---|---|---|
| 78cdc33a | 当时 1,229 / 1,250，尚差 21 步 | 先确认属于统一登记还是单独采集。只读已封存结果。先看首次独立复用与首次恢复，按游戏检查失败或可能性方向的缺口 |
| 9dfe2cf1 | 当时 244 项回归、7 项回放，进入第六阶段 refine | 沿用原注册程序。第七阶段 methods 封存后先复核方法链，未进入公开新局也能回答历史复用问题 |
| 38e94895 | Python 3,630 通过、193 跳过，后续记录另报本机 7 项回放 | 普通 FinSet（有限集合）保留项目独立核验。无需为本轮更换共享安装。不能把其他构建的回放计入此批 |
| e1c5cc63 | 后续已提交有限区间研究。第 17 篇记载 Python 3,635 通过、193 跳过，Julia 专项 12,033 项 | 固定作已知解法的阳性对照。新实验从无该专用知识的运行入口开始。远端这次未能再次确认另一实施分支与其同步 |

正式编排 [v22_autonomous_growth.py 第 68–84 行](https://github.com/zdx3578/TddESCat/blob/e1c5cc63f0df5220a78758ac948e55974c2b0507/scripts/v22_autonomous_growth.py#L68-L84)、[v22_autonomous_growth.py 第 130–163 行](https://github.com/zdx3578/TddESCat/blob/e1c5cc63f0df5220a78758ac948e55974c2b0507/scripts/v22_autonomous_growth.py#L130-L163) 和 [v22_autonomous_growth.toml](https://github.com/zdx3578/TddESCat/blob/e1c5cc63f0df5220a78758ac948e55974c2b0507/config/v22_autonomous_growth.toml) 已把构建、输入、文档、各阶段和对照顺序登记下来。第七阶段后依次为 public50、intervention、public300、transfer，之后还有全链审查与独立对照。[v22_chain_review.py 第 89–116 行](https://github.com/zdx3578/TddESCat/blob/e1c5cc63f0df5220a78758ac948e55974c2b0507/scripts/v22_chain_review.py#L89-L116) 要求同一版本、机器、工作树和运行时，阶段完整有序且不得时间重叠。**可以并行的是只读分析、不同目录中的初步实验和既有正式任务。** 不往旧批追加新阶段，不拼接不同版本，不改原运行参数，不为了新提交重启已有验收。新实验核验通过才值得另开同版本全链。

## 第一次交付　立即查清已有链路，覆盖原里程碑一、二的初筛

### 第七阶段一封存就查方法

在原登记根目录读取 registration.json 和 status.json。确认完整构建摘要、原工作树和解释器，按 stages 数组实际内容判断完成，日志里的当前阶段名不足以判断。若使用统一登记，下列小程序接收两个位置参数，分别是统一登记根目录和全新的外部结果目录。用同一批原生 Python 运行。它只调用仓库的复核器，按注册表读取参数，保持原定稿复核命令不动。未取得远端运行目录，本段是待现场执行的操作说明。

```python
import json
from pathlib import Path
import subprocess
import sys

run, destination = [Path(value).resolve() for value in sys.argv[1:]]
registration = json.loads((run / "registration.json").read_text())
status = json.loads((run / "status.json").read_text())
prefix = ["regression", "replay", "readers", "derived", "constructions", "refine", "methods"]
if [item["stage"] for item in status["stages"][:7]] != prefix:
    raise SystemExit("前七阶段尚未封存或次序不同")
checkout = Path(registration["root"]).resolve(strict=True)
native = Path(registration["native"])
review = registration["commands"]["review"]
papers = Path(review[review.index("--papers") + 1]).resolve(strict=True)
if not native.samefile(sys.executable) or status["build"] != registration["build"]:
    raise SystemExit("请核对原解释器与构建")
blocked = [run, checkout, papers, Path(registration["bundle"]).resolve()]
if destination.exists() or any(destination.is_relative_to(path) for path in blocked):
    raise SystemExit("复核结果必须放到全新的外部目录")
arguments = [str(native), "-B", "-u", "-m", "scripts.v22_chain_review",
             "--build", registration["build"], "--papers", str(papers),
             "--output", str(destination)]
for name in prefix:
    arguments.extend(["--stage", str(run / name)])
subprocess.run(arguments, check=True, cwd=checkout)
```

[v22_chain_review.py 第 224–296 行](https://github.com/zdx3578/TddESCat/blob/e1c5cc63f0df5220a78758ac948e55974c2b0507/scripts/v22_chain_review.py#L224-L296) 的前缀复核会写出 review.json，保留 pending、issues 和 formal_acceptance。pending 是仍缺的阶段，issues 是各阶段的异常，formal_acceptance 为假表示本次复核不授予正式资格。前缀诊断不用 --require-complete，原正式流程必须保留。若是独立 methods 采集，仅按其原方法复核入口检查，不合成统一登记。

| 具体问题与代码 | 当前逻辑及后果 | 立即核验或改进 |
|---|---|---|
| 计算方法提速能否证明世界机制学会了，[v22_method_trials.py 第 130–169 行](https://github.com/zdx3578/TddESCat/blob/e1c5cc63f0df5220a78758ac948e55974c2b0507/scripts/v22_method_trials.py#L130-L169) | 子代和孙代各有独立复核和服务。访问量、计算用时、服务用时都改善才能授予 calculation_only，范围只限计算 | 查独立消费者、实际服务成本和撤回记录。不能把两层提速当作两次新动作机制发现 |
| 方法链是否属于同一任务，[v22_revision_study.py 第 287–343 行](https://github.com/zdx3578/TddESCat/blob/e1c5cc63f0df5220a78758ac948e55974c2b0507/scripts/v22_revision_study.py#L287-L343) | 1,250 次历史结算检查发布、使用、新输入、修订、后继、跨用途、重建等总计。各非零项可能来自不同来源 | 联读 methods/revisions/report.json 的规模、lineages.json 的谱系、review.jsonl.gz 的逐笔记录。沿同一根证据和程序版本连回首次产生、第三方调用、独立确认、撤回、重建与再次使用。每个连接给出原记录位置，缺一项单独报告 |
| 撤证是否影响实际输出，[v22_revision_study.py 第 30–100 行](https://github.com/zdx3578/TddESCat/blob/e1c5cc63f0df5220a78758ac948e55974c2b0507/scripts/v22_revision_study.py#L30-L100) | 现有工具可删除祖先及其依赖，核对封印与剩余调用 | 除封印差异，还要比较同一输入的实际答案或计算代价。若有另一条独立证明保住答案，写明哪条路径保留，不能判为该祖先必要 |

建议输出第一条完整谱系，同时对每条不完整谱系按时间顺序找第一个失败的连接。方法编号必须追溯到版本和根事件，消费者必须返回调用时真正使用的程序摘要。若现有记录缺了连接键，报告无法识别和所缺事件，以后在签发与结算的同一位置补证。禁止按时间相邻猜测归因。

### 第八阶段一封存就看真实新局

统一登记目录要求 public50 已写入 status.json 的 stages 和 commands，原工作树干净，原运行时及原登记文档仍在。用本批对应版本的解释器和脚本绝对路径，将下列中文路径替换为登记中的实际路径。两个命令对应两类输入。

```sh
/原解释器绝对路径 -B /原工作树/scripts/v22_growth_report.py --run /统一登记根目录 --stage public50 --measured-tree /原工作树 --output /新外部目录/整批复核
/原解释器绝对路径 -B /原工作树/scripts/v22_growth_report.py --diagnostic /已闭合的单款公开会话目录 --measured-tree /原工作树 --output /新外部目录/单款诊断
```

单款入口要求符合脚本的会话格式，只作诊断。独立采集目录缺 registration.json 时不能调用整批入口。[v22_growth_report.py 第 597–655 行](https://github.com/zdx3578/TddESCat/blob/e1c5cc63f0df5220a78758ac948e55974c2b0507/scripts/v22_growth_report.py#L597-L655) 在不加 --controls 时只检查到指定阶段。加了该参数需正式编排与全部对照完成。旧批 78cdc33a 的 commands 调用参数与后来增加 dispatch_plan 的脚本不同，必须配对版本。[v22_growth_report.py 第 690–791 行](https://github.com/zdx3578/TddESCat/blob/e1c5cc63f0df5220a78758ac948e55974c2b0507/scripts/v22_growth_report.py#L690-L791) 同时记录读出程序和被测工作树身份。

先看 growth.json 中 review.observed_local 的独立复用链条数、missing_directions 缺失的触发方向、observed_recoveries 的恢复次数与 first_recovery 的首个恢复事件。再回到 full 目录里的各游戏文件检查需求、局部见证与触发来源。[v22_growth_report.py 第 243–265 行](https://github.com/zdx3578/TddESCat/blob/e1c5cc63f0df5220a78758ac948e55974c2b0507/scripts/v22_growth_report.py#L243-L265) 对同一问题要求不同绑定、不同确认、来源相连、后一次确实复用且反馈为正，**两次均没有改变动作**。这一证据可以说明使用了预测，不能据此宣布控制改善。动作真的改选时转到 [v22_forks.py 第 356–376 行](https://github.com/zdx3578/TddESCat/blob/e1c5cc63f0df5220a78758ac948e55974c2b0507/scripts/v22_forks.py#L356-L376)，在相同公开前缀预签并分别实发原命令和新命令，报告两边所有分歧与失败。

## 第二次交付　冻结一次真正无人补题的发现试验，贯通原四项里程碑

### 先划清已有突破和缺口

[第 16 篇](https://github.com/zdx3578/TddESCat/blob/e1c5cc63f0df5220a78758ac948e55974c2b0507/docs/changelog/2027-01-01-成员合并与跨层修订/16-用新动作反例修订成员响应并在后续输入检验.md) 的第二批 85 个输入共有 161,458 个位置判定。旧相对模型正确 148,917、错误 434、未答 12,107。加入额外过程后正确 143,989、错误 338、未答 17,131。共同作答改对 320、误改 224，新增正确 3,248、放弃正确 8,272。总正确变化为 320 减 224 加 3,248 减 8,272，等于负 4,928。改对都来自 sp80，误改都来自 tr87。224 是 16 次各 14 个位置，不能当作 224 个独立反例。先保留每个动作的整套证据，再分析成员。

[第 17 篇](https://github.com/zdx3578/TddESCat/blob/e1c5cc63f0df5220a78758ac948e55974c2b0507/docs/changelog/2027-01-01-成员合并与跨层修订/17-从共同位移的反例生成有限区间上的可逆作用.md) 的 85 份前缀中 48 份普通平移，21 份该语言不适用，16 份得到五步预签。80 个完整输入都新，目标颜色支撑只有五种，都是同一命令同一局部轨迹。相对每步从最新实收平移的对照，真正区分的只有第四步的 16 个分支。连续开环平移为 48 / 80，逐步校正为 64 / 80，有限作用为 80 / 80。**人给了区间假设、约束反推方法和算术表达目录。系统成功反推空间宽度与位移，在 11 个双端口表达中找出取余。** 可以认定有限作用参数发现，仍缺生成这种假设的独立证据。这 80 个问题的评分单位与上一段不同，不能冲销 4,928 个损失。

| 具体问题与位置 | 当前逻辑及后果 | 应接入的逻辑 |
|---|---|---|
| 如何选择需要保持的关系，[MemberResponses.jl 第 128–199 行](https://github.com/zdx3578/TddESCat/blob/e1c5cc63f0df5220a78758ac948e55974c2b0507/julia/TddESCat/src/MemberResponses.jl#L128-L199)、[MemberResponses.jl 第 240–257 行](https://github.com/zdx3578/TddESCat/blob/e1c5cc63f0df5220a78758ac948e55974c2b0507/julia/TddESCat/src/MemberResponses.jl#L240-L257)、[v22_member_responses.jl 第 16–25 行](https://github.com/zdx3578/TddESCat/blob/e1c5cc63f0df5220a78758ac948e55974c2b0507/tests/bench/v22_member_responses.jl#L16-L25) | 固定和相对响应及最小覆盖由研究入口调用。分类满足已有样本也可能遗漏整体作用域 | 给每个反例回连完整支撑、成员对应、各处理阶段的投影。找到两条被压成同一输入却应产生不同输出的证据，先询问上游丢失了什么 |
| 谁提出新问题，[v22_transport_lessons.py 第 50–81 行](https://github.com/zdx3578/TddESCat/blob/e1c5cc63f0df5220a78758ac948e55974c2b0507/tests/bench/v22_transport_lessons.py#L50-L81)、[v22_transport_trials.py 第 63–128 行](https://github.com/zdx3578/TddESCat/blob/e1c5cc63f0df5220a78758ac948e55974c2b0507/tests/bench/v22_transport_trials.py#L63-L128) | 研究脚本从前次试验选出目标，再组织预签与实发，已知目标会降低难度 | 正式发现组只能看当前公开前缀、原问题和自身尚未解决的证据义务。不得读专项课题、游戏名、目标颜色标签、预制候选轴和触发步数 |
| 谁创造假设，[FiniteTransports.jl 第 126–151 行](https://github.com/zdx3578/TddESCat/blob/e1c5cc63f0df5220a78758ac948e55974c2b0507/julia/TddESCat/src/FiniteTransports.jl#L126-L151)、[FiniteTransports.jl 第 165–194 行](https://github.com/zdx3578/TddESCat/blob/e1c5cc63f0df5220a78758ac948e55974c2b0507/julia/TddESCat/src/FiniteTransports.jl#L165-L194)、[FiniteTransports.jl 第 226–249 行](https://github.com/zdx3578/TddESCat/blob/e1c5cc63f0df5220a78758ac948e55974c2b0507/julia/TddESCat/src/FiniteTransports.jl#L226-L249) | 现有源文件会在给定有限区间语言内求解与执行。被模块载入不代表由主循环自行提出 | 保留源文件作独立对照。新任务通过公共类型、关系、程序合成与缺失映射求解。追踪实际被调用的构造来源，拒绝包装后调用同一专用程序 |
| 局部结果何时能影响整幅，[MotionPrograms.jl 第 147–229 行](https://github.com/zdx3578/TddESCat/blob/e1c5cc63f0df5220a78758ac948e55974c2b0507/julia/TddESCat/src/MotionPrograms.jl#L147-L229)、[RevisionTrials.jl 第 139–166 行](https://github.com/zdx3578/TddESCat/blob/e1c5cc63f0df5220a78758ac948e55974c2b0507/julia/TddESCat/src/RevisionTrials.jl#L139-L166) | 现有候选按保证值与保护条件入选，完整图须组成且一致。预览没有直接控制权 | 先签局部集合及必须不变的关系。所有未覆盖格保留未知。完整预测通过全集覆盖、重叠一致和保护检查才提交现有整幅入口 |
| 如何实际消费，[ExperimentSearch.jl 第 402–431 行](https://github.com/zdx3578/TddESCat/blob/e1c5cc63f0df5220a78758ac948e55974c2b0507/julia/TddESCat/src/ExperimentSearch.jl#L402-L431)、[OnlineDriver.jl 第 1181–1193 行](https://github.com/zdx3578/TddESCat/blob/e1c5cc63f0df5220a78758ac948e55974c2b0507/julia/TddESCat/src/OnlineDriver.jl#L1181-L1193) | 事前快照已有整体、修订和因子提案。专项独立采集不能证明已被仲裁消费 | 新方法沿同一提案入口带上证据、预计消除的分歧及成本。记录落选理由、实际执行的完整命令、使用方法的消费者。共享一次公开回执与一次结算 |
| 如何从反例改进发明方法，[RevisionRuntime.jl 第 215–244 行](https://github.com/zdx3578/TddESCat/blob/e1c5cc63f0df5220a78758ac948e55974c2b0507/julia/TddESCat/src/RevisionRuntime.jl#L215-L244)、[RevisionInduction.jl 第 152–202 行](https://github.com/zdx3578/TddESCat/blob/e1c5cc63f0df5220a78758ac948e55974c2b0507/julia/TddESCat/src/RevisionInduction.jl#L152-L202) | 已有撤回与依赖失效、独立根检查、带类型的反统一和修订父方法的条件 | 记录从失败到修复的程序编辑，在不同根上抽出稳定部分与可变绑定。只有新任务重新生成、被消费并独立确认后才承认获得新方法 |

### 一个发现循环承担六种生长

```mermaid
flowchart TD
    receipt["公开回执与有序差分"] --> defect{"失约或新可达用途"}
    defect -->|失败| trace["沿投影回查丢失区别"]
    defect -->|机会| use["寻找能用新映射的任务"]
    trace --> ask["提出缺失关系或映射"]
    use --> ask
    ask --> build["组合有类型的程序"]
    build --> proof{"原生范畴核验"}
    proof -->|反例| trace
    proof -->|满足| issue["冻结提案并交给消费者"]
    issue --> settle{"独立实收结算"}
    settle -->|失败| withdraw["撤回并追溯依赖"]
    withdraw --> trace
    settle -->|不同根上复用| learn["归纳构造方法"]
    learn --> build
    classDef evidence fill:#d6f3ff,stroke:#14739d,color:#12374d
    classDef check fill:#ffeacf,stroke:#b85b13,color:#643810
    classDef growth fill:#d9f4dc,stroke:#22844a,color:#194f28
    class receipt,issue,use evidence
    class defect,proof,settle,withdraw check
    class trace,ask,build,learn growth
```

1. Evidence Expansion（证据扩容）。第一笔差分就保存动作参数、有序帧变化、终帧净变化、未变部分和恢复位置。用前帧加编辑复原后帧。一次共变只能提出候选整体，不授权因果身份。另保留所有可用命令和未尝试原因。
2. Dimension Expansion（维度扩容）。把同一抽象输入同一命令却有不同输出的记录两两配成冲突。由原处理图逐层回溯，生成在冲突两端取值不同且事前可得的可计算变量。先用已有映射及其组合，仍冲突时寻找缺失类型或关系。
3. Hierarchical Expansion（层次扩容）。按变量相等关系的核比较粗细。每个变量覆盖能拆开的冲突对，枚举满足全部要求的包含极小组合。若删除某变量后同一批仍无冲突，就没有证据表明它必要。保留不可比较的商，不强取唯一层次。
4. Compositional Expansion（组合扩容）。从共同变化提出若干可重叠成员组合，另设拆分与无整体两项竞争解释。固定同一成员对应，同时核验方向、端口角色、关系存在与缺失、过程和反向复原。新增成员、撤去成员、换一种内部实现后检查外部任务是否还得到相同承诺。仅凭一套内部组织可做候选，不能声称可替换。
5. Operator Expansion（算子扩容）。对于已有案例上的具体变换，先将具体输出投到目标抽象，按来源商逐类检查目标是否相同。原生 Categories, Algorithms, Programming（范畴、算法与编程，CAP）可对适合的满射使用 IsColiftable、Colift 和 PreCompose 核对因子方程。非确定结果保留关系与歧义。若确有逆的义务，再给正反映射逐点核验双向恒等。只需在实际声明的载体上验证，载体是否充分仍由新回执检验。
6. Method Expansion（方法扩容）。将两条根证据不重叠的成功构造按类型反统一，留下固定操作和需要从新问题绑定的参数。第三条独立来源只给问题，由新方法重建程序。再用更晚的独立确认。子方法还要在父方法失效的独立证据上完成修订和复用。新整体可以作为下轮成员，方法也能作为下轮被修订对象。

### 下一次只向系统提供问题证据

以下为待接入的算法。程序语言仍须有类型、安全解释器、顺序、相等、有限枚举、关系和映射组合等基础。公开全部可用原语，记录生成式的来源。若解释器已提供取余，重新选中取余只证明组合选择。若要主张发明了运算，再单列不含该原语及其等价宏的检验，允许从更基础操作生成有界执行程序。有限样本不能保证唯一外推。

```text
处理每个公开动作前缀
    仅使用已经结算的事件，冻结原程序在合法完整命令上的预测
    从真实冲突、未覆盖的承诺和新可连接的消费者产生需求
    对每个需求
        追至第一处压合不同必要结果的投影，或第一处无可调用映射的端口
        枚举满足输入输出类型的变量、商、成员图和程序组合
        先排除违反实际证据、方向、身份、时序或已保护承诺的候选
        对原生核验失败项保存具体不交换的两条路径，作为下一轮需求
        对未决定的集合保留所有候选，记录每个命令使哪些候选分歧
        同答时预签共同承诺，异答时把最可区分的合法命令交现有仲裁
    在唯一动作入口记录提案、命令、来源、预期差异与真实消费者
    从唯一公开回执结算正确、错误、弃答、保护失败与计算成本
    删除被否定的证据路径，重新检查仍有其他独立路径的承诺
    在独立修订上归纳构造程序，下一任务撤去原答案后重新生成
    无法生成时输出首个无解义务、已见反例和缺失的类型或原语
```

路由计算先限制合法、未破坏既有保护且可真实执行的命令。合并在可观察用途上等价的程序，防止重复枚举制造票数。在同一任务上，将每条命令下可比较的候选两两配对，统计预测明确不同的对数，除以全部候选对数。任一端未定义不计作分歧，另报未定义对数。少于两个候选时不给区分收益。优先选择能保证解决更多现存冲突的提案，再比较区分比例、可获得的新承诺数、实测同类计算耗时，最后按原有命令次序稳定决胜。候选不足时披露估计缺失。该比例是可判别性，在没有先验分布时不解释成信息熵或成功概率。这一顺序只能在新实验预登记后使用，不改变旧批。

### 试验分组与停止人工补题的边界

先在独立工作目录、同版普通有限集合与原生核验器上做公开历史预演。新局用 Strict Public Application Programming Interface（严格公开应用程序接口），只读公开帧、动作回执、允许的行动位置及公开进度。按官方可用命令集合逐项记录 ACTION1 至 ACTION7。ACTION6 记录完整坐标并核验 grid_to_screen，ACTION7 单独结算。保存未出现、不可用、未试、已试、已预测、已被选择、实发与成功各自分母。所有新局对照保持原配置和相同公开前缀。禁止把已知的 tr87 标签、局部答案或研究文件交给生成器。

| 新试验比较 | 固定条件与变化项 | 能回答的问题 |
|---|---|---|
| 已知程序 | 使用现有专项求解器，输入与调用机会另记 | 原解法在公开复现条件下是否有效 |
| 自主发现 | 去除专项求解器、等价别名、手工课题及其派生缓存，保留公开前缀和通用解释器 | 能否自己发现需求并产生可执行程序 |
| 生成器撤除 | 在自主组相同前缀禁用新方法及依赖后代，其他既有知识一致 | 得益究竟依赖新方法还是已有程序 |
| 直接记忆和简单变换 | 分列同起点查表、保持、最近位移与当前生产基线，不在事后挑赢家 | 是否超过记忆，新增答案是否牺牲原正确承诺 |

现有 [v22_search_config.py 第 5–15 行](https://github.com/zdx3578/TddESCat/blob/e1c5cc63f0df5220a78758ac948e55974c2b0507/scripts/v22_search_config.py#L5-L15) 的 no_failure、no_opportunity、no_discovery、no_retention 分别关闭失败、机会、发现、保留。它们仍按原协议运行，不单独识别上述专项求解器的贡献。新增比较在独立研究入口冻结，不能改变已经登记的四组。

两批及后续六批独立研究已有回放，无需将同一回放再作为新增证据。更改实现只复核相应的工程通路。真正考核时，程序、可用原语、任务产生规则、输入隔离、操作记录和评分规则先登记再开新局。四组共享前缀只回答同命令的预测差异。若不同策略选择不同命令，则用独立公开会话重走同一前缀，逐步对齐动作、回执和起始画面后实发，不能用一条记录代答另一动作。原处理结果单独留存，不允许批内改程序后继续算原样本。若发现实现故障，结束本批并注明可用范围。

### 如何判定“脱离 Codex”推进到了哪里

| 沿用原计划 | 最小可复核见证 | 不足时下一项工程工作 |
|---|---|---|
| 一，重建构造方法 | 两个不重叠的解决来源，第三任务没有提供答案或目标程序，方法从问题生成可执行程序，再由独立回执确认 | 若只有调参，找出第一个人工注入的假设，改为可枚举的类型化约束。若连问题都没有，先连通冲突或可能性产生需求的入口 |
| 二，真实消费者 | 新程序在事前被消费，独立确认，有反例引起修订且后续使用改进版。撤掉方法后对应答案或成本改变 | 只有候选就定位未提案、未仲裁、未执行或未结算。没有独立确认就保持待证 |
| 三，新整体可替换 | 至少两种内部组织在声明接口下得到相同外部承诺，替换后在后续输入保持，移除必要关系能复现冲突 | 只合并成员不能升级。列出漏掉的角色、边界、过程或共同变量 |
| 四，上层反例修订组织方法 | 从上层错误追到首次丢失关系，修订生成组织的方法，在独立第三任务重建并复用。撤去方法与后代后相应效果消失或成本退化 | 若生成语言用尽，保留第一个无法表达的构造问题。不得让 Codex 在该批追加对应游戏规则后报成功 |

每次只报最高得到完整证据的结论。局部预测、完整帧与过程、对象语义、可重复干预、目标控制、公开关卡进度分别结算。逐项报告共同作答的改对及误改，新增作答的对错，转为未答的原对原错，未覆盖的机会，以及去掉贡献最大单款后的结果。局部能力的首次见证只表示存在。稳定性还须按独立前缀、独立游戏、动作与目标拆分重复验证。不足时注明未知。单次计算收益须包含生成、原生验证、登记、调度、撤回及消费者服务总耗时，重叠计时不相加。

**交给本地 Codex 的第一份回报**应列明新构建、与未提交生成器的重合检查，以及三个反向入口各自的首次消费。先记录一条可复算的方法谱系，或首个断点及反例。再列尚未关闭的验收、下一个无人补题实验的冻结构建和实际首笔。未出现新方法、没有对应机会或尚未实发均按原样报告。