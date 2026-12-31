# 从多项式接口到带证明的可执行接线图

台北时间 2026 年 12 月 31 日，星期四。承接[第 15 篇](15-从动作画面差分到可组合证明与迭代继承.md)。本文区分作者的结论、可复核的附录代码和本次新写的证明。下一篇用真实公开轨迹、原生有限范畴运算及 Lean 检验哪些区别必须留下。

**最有价值的保证是证明可以与它所证明的那一个程序一起组合。** 单靠把图画成范畴图，并不会得到规格的充分性。系统每发明一项方法，都要同时回答它能处理什么、承诺什么、依赖哪些外部事实、删除证明后运行的是不是刚才检查过的计算。

## 一、读论文时应分清的三个对象

C. B. Aberlé 的 [Compositional Program Verification with Polynomial Functors in Dependent Type Theory](https://arxiv.org/abs/2604.01303v1)（《依赖类型论中基于多项式函子的组合式程序验证》，2026 年 4 月 1 日）给出了[正文与附录](https://arxiv.org/pdf/2604.01303v1)和[排版源文件](https://arxiv.org/src/2604.01303v1)。下文采用 PDF 编号。源码定位均按文末脚本从该版附录抽取的行号。脚本在本机还原作者代码并做下述消歧，原作署名和 [Creative Commons Attribution 4.0](https://creativecommons.org/licenses/by/4.0/) 许可归作者。本文新增的三个验证模块独立列出。

| 问题 | 数学对象 | 本项目的一个解释 |
|---|---|---|
| 能请求什么，收到哪类回答 | Polynomial Functor（多项式函子）以请求的类型和按请求变化的回答类型定义接口 | 请求特定两个画面的差分，回答的坐标与这对画面的定义域相容 |
| 怎样利用下游服务给出回答 | Free Monad（自由单子）把立即结束或继续请求编码成良基的调用树 | 先请求构造差分，将实际返回的差分交给回放函数 |
| 怎样证明这次回答满足用途 | Dependent Polynomial（依赖多项式）及依赖调用树把前提、保证、具体程序联系起来 | 允许用于给定旧值的差分必须在该旧值上成功恢复指定新值。跨旧值替换是另一个命题 |

依赖类型把“这段计算”和“关于它的判断”绑在一起。只要证明的索引换成另一张图，即便接口相同，旧证明通常也不能直接用于新图。这一点比所有模块都调用某套范畴软件更重要。

## 二、正文与附录逐节对应

### 第一节与第二节　把执行接口和服务调用分开

引言要解决大型程序被反复整体证实的问题。第二节的多项式作用可以读成“先选一个请求，再给每种可能回答指定后续去向”。请求也叫位置，在这篇论文里它没有默认的屏幕坐标含义。方向是该请求可能收到的返回值。普通多项式之间的透镜将上层请求转换为下层请求，再把返回值沿反方向转换回去。程序实现把下层扩成一棵调用树，因而一次上层请求可以不调用、调用一次或调用多次下层服务。

| 抽取位置 | 如何读源码 | 需要防止的误读 |
|---|---|---|
| cpv.agda 21–31 | `Poly`、多项式作用和实现类型 `_⇒_` | 接口只规定回答类型。回答对不对还需要规格 |
| 33–48 | `return` 直接给出结果。`bind` 是一次请求及其所有后续。单子绑定 `_>>=_` 把计算接到叶子上 | 一个请求的回答不同，后续程序可以不同。验证一条成功路径不覆盖其他返回 |
| 50–64，127–143 | `sum` 以标签选择一个服务。`Free⇒` 递归代入服务实现。`comp` 一次替换一族端口 | 内层绑定处理结果，外层替换处理接口依赖。论文的组合方向顺服务依赖读，提供方调用依赖方 |

这里同时有两层自由构造。固定服务时，返回类型上的单子描述如何把回答接入下一次计算。把服务本身变成自由服务时，Kleisli Composition（克莱斯利复合）允许替换整个子服务。不能直接把一个副作用当成可复制或可交换的数学函数。

### 第三节　接线图怎样变成程序

66–125 行的列表折叠将空表情况和递推步骤作为可请求的服务。145–163 行以追加和连接说明同一折叠如何改接不同的具体服务。注意追加例子的累加器和被遍历列表的方向，迁移时应以递归方程核对元素顺序。164–186 行的 `WD.Wiring` 只有两种构造。外部连线必须选中一个类型相合的输入，内部盒子必须为每个端口给出输出类型正确的子图。定理 3.1 的 `compose` 沿这两种构造消去图，叶子只转交请求，内部逐个代入实现。

这给出有类型的良基嵌套语法。图上的重复使用不自动保证运行时只计算一次。共享缓存要证明命中与重算等价，循环要另给延迟、递减或状态迁移语义。不能从这一种接线语法推导任意带反馈的弦图都能终止。

### 第四节　有状态执行

188–236 行用 Mealy Machine（米利机）表达每次请求返回回答与后继机器。`run-mealy` 执行一棵有限调用树，沿真实回答传递更新后的机器。`prog→mealy` 用实现把依赖端机器提升成供上层调用的机器。依赖的箭头从所提供的服务指向被调用服务，执行解释从被调用服务的机器返回上层机器，这就是后文的反变方向。

状态服务分别读、写。238–250 行每次读取一对相邻数，写回后一项及两者之和，返回旧的前一项。单次调用的结构递归和持续接受请求的余递归是两件事。把一次真实动作接进去，还需明确执行次数、是否有回执以及未知结果的语义。

### 第五节　证明为什么能沿相同的线组合

252–266 行把规格写成两个依赖族。前置条件为当前请求给出证据类型，后置条件同时依赖请求、这份前提证据和真实回答。268–287 行的 `FreeDep` 直接以实际调用树作为索引。289–306 行使规格能跟随服务标签分派。308–337 行把下游实现与其证明一起代入。定理 5.3 的假设包括每个盒子的局部验证和端口规格的一致性。只有接口类型相同还不够。

给定终点目标和下游契约，Verification Condition Generation（验证条件生成）可按如下方程反推。

- 立即返回时，待证义务是目标在实际返回值上成立。
- 调用服务时，先构造该请求的前置证据。对该请求的每个可能回答和每份合法后置证据，都要能继续证明相应分支。
- 提供方和需求方规格不同，就补一段适配证明。每个被允许的上层请求都能满足下层前提，下层允许的每个结果都能交付上层所要求的结论。

下文的 `Conditions.Need` 将这两个归纳方程直接编成 Agda 类型。随后的 `sound` 和 `extract` 分别把条件的证据转成论文的程序证明、把程序证明转回条件的证据。因此对这套判断规则，两边的可证性相互蕴含。未证明两份证明对象相等，也未声称这是任意现实语义下最弱的前提。尤其要防止下游后置永远为假造成的空真。实际执行还需要供应机器的存在和合法性，或显式声明可能失败、超时及未知。

### 第六节　把证明保留到下一次请求

339–361 行的 `DepMealy` 以实际机器为索引，在合法请求上同时交付当次后置证明与后继机器的证明。状态不变量必须初始化并在每次写入时保持。363–394 行把这一性质沿调用树传播。命题 6.2 将已验证程序与已验证依赖机组合，命题 6.3 处理带标签的二元和。二者都要求传入依赖端保证。未见游戏回执不能靠这条定理变成已知事实。

### 第七节　统一到哪一种数学形式

Interface Category（接口范畴）以服务为对象、依赖实现为态射。Specification Category（规格范畴）以服务和规格为对象，态射包含程序及对该程序的验证。Forgetful Functor（遗忘函子）忘掉规格和证明，保留实现。它保持组合和论文中以带标签的和给出的幺半结构。系统与已验证系统分别构成 Lax Monoidal Presheaf（松幺半预层），消去验证信息的映射形成 Monoidal Natural Transformation（幺半自然变换）。定义 7.1 给出了可以移植到其他语境的抽象条件。

对工程最有约束力的检验是同一件事情走两条路线。先把带证明的组件接起来再忘掉证明，和先忘掉每块证明再接程序，两边应产生同一个执行语义。观察集合必须明确包含哪些返回值、拒绝、状态变化和执行次数。若只比较最终画面，两个外部动作被误合并仍可能通过。

```mermaid
flowchart TD
    VerifiedParts["实现与对应的局部证明"] -->|证明复合| VerifiedAll["组合程序与整图证明"]
    VerifiedParts -->|遗忘局部证明| RawParts["原程序组件"]
    VerifiedAll -->|遗忘整图证明| RawAll["实际组合程序"]
    RawParts -->|程序复合| RawAll
    VerifiedAll -->|依赖机器有证据| CheckedMachine["保证回答与后继状态"]
    RawAll -->|执行解释| Machine["回答与后继机器"]
    CheckedMachine -->|遗忘状态证明| Machine
    classDef proof fill:#d6f4e3,stroke:#18825b,color:#123a2b
    classDef work fill:#deecfe,stroke:#2865ae,color:#17365b
    class VerifiedParts,VerifiedAll,CheckedMachine proof
    class RawParts,RawAll,Machine work
```

### 第八、九节及四个附录的边界

相关工作把多项式交互、程序逻辑和组合系统联系起来。结论把组合战术、其他依赖类型语言的实现及信息流等列为后续方向。由程序生成局部目标、由反例发现可能遗漏的规格、自动证明全新原语，所需能力逐层增加。

| 附录 | 对项目的启发 | 核验边界 |
|---|---|---|
| Appendix A（并发与关系验证） | 左、右、同时三种请求允许联合规格。例如两个端口各自合法，合在一起仍要证明不重复签发 | 附录扩展是并行协议的草图。可丢弃与可复制应分别处理。没有线程调度、内存一致性或多次派发安全的通用证明 |
| Appendix B（与模式及承载系统的联系） | 程序由一台具体服务机器解释。同一算法换后端时应保持可观察行为 | 数学联系不替代后端实现的精化证明 |
| Appendix C（扩展示例） | 折叠归纳、不变量、追加和斐波那契示例展示局部证明从哪里来 | 局部数学引理需要提供。下节检验规格强度 |
| Appendix D（完整代码清单） | 可抽取接口、实现、接线、程序证明和机器证明 | 在下载的清单中可以直接定位 `compose`、`compDep`、`prog→mealyD`。没有找到逐图递归的独立验证函数和第七节全部范畴相干律的独立证明声明。本次补写前者，不扩大原文的机器核验范围 |

## 三、Agda 原生核验和补充证明

本次直接取 arXiv 第一版的 TeX 清单。原始归档的 SHA-256 为 `f69759d694ff3d8834d7253b1102bb7db8ab53fc53e5fe1ab33806f6e8ddda4d`，其中 `paper-eptcs.tex` 为 `297915e3565d0e9c782ac2552d4963dbc0b9bb88ede4752f73e518611f4aefc2`。下表中的通过均为实际类型检查。除了 Agda 自带原语，没有载入标准库或外部证明库。

| 复核对象 | Agda 2.8.0 | Agda 2.9.0 | 范围 |
|---|---|---|---|
| 原样还原附录 D 共 394 行 | 第 246 行名字歧义 | 同样失败 | 第 14 行的二元和与第 241 行导入的自然数加法重名 |
| 附录 D 仅给自然数加法起别名，对应更新一处调用 | 通过 | 通过 | 两处名称变更，未修改算法、契约或证明目标 |
| 附录 A、C 的代码段分别加上模块及导入上下文 | 通过 | 通过 | 检查实际清单，未把正文所有陈述算入 |
| ProofWiring.agda | 通过 | 通过 | 反推条件与原判断双向构造、按图递归合成证明、提升到有状态执行 |
| Stronger.agda | 通过 | 通过 | 证明恒零机满足原输出契约，无法满足次序契约，原机满足次序契约 |
| Cell.agda | 通过 | 通过 | 自然数单格、实际差分构造与校验回放两个盒子、整机证明和 5 变 9 的求值 |

### 三个具有不同含义的实验证据

1. **必要条件能随程序结构生成。** 在给定服务契约和终点要求后，`Need` 机械地计算每个分支该证明什么。`Certified` 的索引是实际图，`composeProof` 每次调用论文的 `compDep` 组装子证明，不重新证明内部实现。`execution` 把组合结果接入有证明的外部机器。代码里手写了递归原则以及局部证明，尚无通用引理发现器。
2. **完全通过的规格可能遗漏最重要的关系。** 附录 C 抽取后 75–77 行的 `FibDep` 要求返回某个斐波那契数，索引在单次回答内存在。恒零机每次都可以选择第零项。加强后的 `Ordered` 把同一个序号沿后继机器递增，在第二次调用即排除恒零。原机从相邻两项开始递推，所以仍能证明。这个对照说明的是两个目标的强弱，原算法没有因此被判错。
3. **从第一笔差分就可以有普遍证明。** `recordDelta` 接收旧值和新值。同值时产生空编辑，异值时带上要求的旧值和写入的新值。`reconstruct` 请求前者，再把真实返回的编辑作用到旧值。局部 `recover` 对任意两自然数证明成功，这项证明经组合后成为 `verified`。它不允许我们推断收到的是唯一、最小或可在别的初值使用的编辑。要替换计算过程，必须比较所有许可初值上的返回与拒绝。下一篇专门验证这个更强命题。

与此对应，未来对游戏历史的一个有效试验是把“曾改动后又恢复”的轨迹替换成“从未改动”。如果某项回放优化对这个替换毫无察觉，应先看消费者是否只关心原起点的终点，或还要求保留每个初值的成功与拒绝。前一项用途可以接受，后一项用途会立即产生反例。不能先假定所有用途都要保留全部过程。

## 四、复现实验

将下面一段保存为 `unpack.py`，在独立空目录内以文档路径为参数执行。该脚本只提取三级标题为文件名的代码块，不覆盖同名文件。也可用它直接提取下一篇的复核程序。代码标识沿用原作者和工具语法。

```python
from pathlib import Path
import re, sys
for doc in sys.argv[1:]:
    body=Path(doc).read_text(encoding='utf-8')
    for name,source in re.findall(r'^### ([a-zA-Z][a-zA-Z0-9_.-]+)\n\n\x60{3}\w+\n(.*?)^\x60{3}$',body,re.M|re.S):
        path=Path(name)
        assert not path.exists(), name
        path.write_text(source,encoding='utf-8')
        print(path)
```

```bash
python3 -B unpack.py /path/to/16-论文逐节解读与Agda接线证明实核.md
curl -fL https://arxiv.org/src/2604.01303v1 -o paper.tar
sha256sum paper.tar
python3 -B decode.py paper.tar
wc -l original/cpv.agda
sha256sum original/cpv.agda cpv.agda
# 该子目录内应当复现歧义
(cd original && agda --safe --no-libraries -i . cpv.agda)
# 以下应全部通过。在两个版本各执行一遍。
agda --version
for name in cpv Examples Parallel ProofWiring Stronger Cell
do
    agda --safe --no-libraries -i . "$name.agda" || exit 1
done
```

原样还原的文本校验值为 `6cea20e48d6c18f0d58d11877b34cef6f267528d84dafbbdbcf403d7eef10a8b`，消歧后为 `a956103f7ecbf9f7923709366d1c0253116d94aca50d6ad9bd1ad0392da98145`。若上游更换打包方式，先核对 TeX 和这两个抽取结果再解释差异。

### decode.py

```python
from pathlib import Path
import re, sys, tarfile
with tarfile.open(sys.argv[1]) as archive:
    content=archive.extractfile('paper-eptcs.tex').read().decode()
def clean(listing):
    for escaped,literal in [(r'\textgreater{}','>'),(r'\textless{}','<'),(r'\textquotesingle{}',"'"),(r'\textbackslash{}','\\'),(r'\textasciitilde{}','~'),(r'\textasciicircum{}','^'),(r'\{','«'),(r'\}','»'),(r'\#','#'),(r'\_','_'),('{-}','-')]:
        listing=listing.replace(escaped,literal)
    listing=re.sub(r'\\[a-zA-Z]+Tok\{([^{}]*)\}',r'\1',listing)
    listing=listing.replace('«','{').replace('»','}')
    
    assert 'Tok{' not in listing
    return '\n'.join(row.rstrip() for row in listing.strip().splitlines())+'\n'
def section(start,stop=None):
    source=content.split(start,1)[1]
    if stop: source=source.split(stop,1)[0]
    return '\n'.join(clean(part.split(r'\end{Highlighting}',1)[0]) for part in source.split(r'\begin{Highlighting}[]')[1:])
core=section(r'\section{Full Agda Code}')
assert 'module cpv where' in core
Path('original').mkdir(exist_ok=True)
Path('original/cpv.agda').write_text(core)
Path('cpv.agda').write_text(core.replace('import Agda.Builtin.Nat\n','import Agda.Builtin.Nat renaming (_+_ to _plus_)\n').replace('x + y','x plus y'))
header='''{-# OPTIONS --safe --without-K --guardedness #-}
module MODULE where
open import cpv
open import Agda.Builtin.Unit
open import Agda.Builtin.Sigma
'''
examples=section(r'\section{Extended Examples}',r'\section{Full Agda Code}')
prefix='''open example1
open example2
open example4
open import Agda.Builtin.Nat renaming (_+_ to plus)
'''
Path('Examples.agda').write_text(header.replace('MODULE','Examples')+prefix+examples)
parallel=section(r'\section{Concurrency and Relational',r'\section{Connection to')
Path('Parallel.agda').write_text(header.replace('MODULE','Parallel')+parallel)
```

### ProofWiring.agda

```agda
{-# OPTIONS --safe --without-K --guardedness #-}
module ProofWiring where

open import cpv
open import Agda.Builtin.Sigma

-- Backward generation of the local verification condition.
module Conditions (service : Poly) (law : DepPoly service)
                  (Answer : Set) (goal : Answer → Set) where
  Need : Free service Answer → Set
  Need (return result) = goal result
  Need (bind request next) =
    Σ (law .fst request)
      (λ pre → (reply : service .snd request) → law .snd request pre reply →
        Need (next reply))

  sound : (program : Free service Answer) → Need program →
          FreeDep service law Answer goal program
  sound (return result) proof = returnD proof
  sound (bind request next) (pre , rest) =
    bindD pre (λ reply post → sound (next reply) (rest reply post))

  extract : (program : Free service Answer) →
            FreeDep service law Answer goal program → Need program
  extract (return result) (returnD proof) = proof
  extract (bind request next) (bindD pre rest) =
    pre , λ reply post → extract (next reply) (rest reply post)

-- Index the certificate by the actual erasure, not by an arbitrary graph id.
module Checked (Boxes : Set) (Ports : Boxes → Set)
  (requires : (label : Boxes) → Ports label → Poly)
  (offers : Boxes → Poly) (Inputs : Set) (input : Inputs → Poly)
  (program : (label : Boxes) → offers label ⇒ Free (sum (Ports label) (requires label)))
  (contracts : (index : Inputs) → DepPoly (input index)) where

  Diagram = Wiring Boxes Ports requires offers Inputs input

  data Certified : {output : Poly} → DepPoly output → Diagram output → Set₁ where
    leaf : (index : Inputs) → Certified (contracts index) (wire index)
    node : (label : Boxes)
      {children : (port : Ports label) → Diagram (requires label port)}
      {goal : DepPoly (offers label)}
      (local : (port : Ports label) → DepPoly (requires label port))
      → ⇒Dep (offers label) goal
          (FreeDep (sum (Ports label) (requires label))
                   (sumDep (Ports label) (requires label) local)) (program label)
      → ((port : Ports label) → Certified (local port) (children port))
      → Certified goal (box label children)

  composeProof : {output : Poly} {goal : DepPoly output}
    {drawing : Diagram output} → Certified goal drawing →
    ⇒Dep output goal (FreeDep (sum Inputs input) (sumDep Inputs input contracts))
      (compose drawing program)
  composeProof (leaf index) request pre =
    bindD pre (λ reply post → returnD post)
  composeProof (node label {children} {goal} local proof sub) =
    compDep (Ports label) {p = offers label} {q = requires label}
      {r = sum Inputs input} {s = goal} {t = local} {v = sumDep Inputs input contracts}
      {f = program label} {g = λ port → compose (children port) program}
      proof (λ port → composeProof (sub port))

  execution : {output : Poly} {goal : DepPoly output}
    {drawing : Diagram output} → Certified goal drawing →
    {runner : Mealy (sum Inputs input)} →
    DepMealy (sum Inputs input) (sumDep Inputs input contracts) runner →
    DepMealy output goal (prog→mealy (compose drawing program) runner)
  execution {drawing = drawing} certificate machine =
    prog→mealyD {f = compose drawing program} (composeProof certificate) machine
```

### Stronger.agda

```agda
{-# OPTIONS --safe --without-K --guardedness #-}
module Stronger where
open import cpv
open import Examples
open import Agda.Builtin.Nat using (Nat; suc)
open import Agda.Builtin.Sigma
open import Agda.Builtin.Unit
open example4

Clock : Poly
Clock = ⊤ , (λ _ → Nat)
fixed : Mealy Clock
fixed .app _ = 0 , fixed

weakPass : DepMealy Clock FibDep fixed
weakPass .appD _ _ = (0 , isFibZero) , weakPass

record Ordered (index : Nat) (machine : Mealy Clock) : Set where
  coinductive
  field
    present : IsFib index (machine .app tt .fst)
    advance : Ordered (suc index) (machine .app tt .snd)
open Ordered

notSecond : IsFib 1 0 → ⊥
notSecond ()
strongReject : Ordered 0 fixed → ⊥
strongReject witness = notSecond (witness .advance .present)

correctAt : {index current next : Nat} →
  IsFib index current → IsFib (suc index) next →
  Ordered index (prog→mealy fib-update (state-mealy (current , next)))
correctAt first second .present = first
correctAt first second .advance = correctAt second (isFibRec first second)

strongPass : Ordered 0 fib
strongPass = correctAt isFibZero isFibOne
```

### Cell.agda

```agda
{-# OPTIONS --safe --without-K --guardedness #-}
module Cell where
open import cpv
open import ProofWiring
open import Agda.Builtin.Sigma
open import Agda.Builtin.Unit
open import Agda.Builtin.Equality
open import Agda.Builtin.Nat using (Nat; zero; suc)
open import Agda.Builtin.Maybe

data Compare (before after : Nat) : Set where
  same : before ≡ after → Compare before after
  different : (before ≡ after → ⊥) → Compare before after

compare : (before after : Nat) → Compare before after
compare zero zero = same refl
compare zero (suc _) = different (λ ())
compare (suc _) zero = different (λ ())
compare (suc old) (suc new) with compare old new
... | same refl = same refl
... | different deny = different (λ { refl → deny refl })

data Patch : Set where
  idle : Patch
  write : Nat → Nat → Patch

build : Nat → Nat → Patch
build old new with compare old new
... | same _ = idle
... | different _ = write old new

applyPatch : Nat → Patch → Maybe Nat
applyPatch old idle = just old
applyPatch old (write required result) with compare old required
... | same _ = just result
... | different _ = nothing

recover : (before after : Nat) → applyPatch before (build before after) ≡ just after
recover before after with compare before after
... | same refl = refl
... | different _ with compare before before
...   | same _ = refl
...   | different deny with deny refl
...     | ()

data Stage : Set where
  recordDelta reconstruct : Stage
Signature : Stage → Poly
Signature recordDelta = (Nat × Nat) , λ _ → Patch
Signature reconstruct = (Nat × Nat) , λ _ → Maybe Nat

Contract : (stage : Stage) → DepPoly (Signature stage)
Contract recordDelta .fst _ = ⊤
Contract recordDelta .snd (old , new) _ delta = applyPatch old delta ≡ just new
Contract reconstruct .fst _ = ⊤
Contract reconstruct .snd (old , new) _ response = response ≡ just new

Ports : Stage → Set
Ports recordDelta = ⊥
Ports reconstruct = ⊤
Source : (stage : Stage) → Ports stage → Poly
Source _ _ = Signature recordDelta

implement : (stage : Stage) → Signature stage ⇒ Free (sum (Ports stage) (Source stage))
implement recordDelta (old , new) = return (build old new)
implement reconstruct (old , new) =
  bind (tt , (old , new)) (λ delta → return (applyPatch old delta))

external : ⊥ → Poly
external ()
externalSpec : (port : ⊥) → DepPoly (external port)
externalSpec ()
open Checked Stage Ports Source Signature ⊥ external implement externalSpec
recorded : Diagram (Signature recordDelta)
recorded = box recordDelta (λ ())
full : Diagram (Signature reconstruct)
full = box reconstruct (λ _ → recorded)

recordedOK : Certified (Contract recordDelta) recorded
recordedOK = node recordDelta (λ ()) (λ { (old , new) _ → returnD (recover old new) }) (λ ())

module Caller (old new : Nat) where
  module Local = Conditions (sum ⊤ (Source reconstruct))
    (sumDep ⊤ (Source reconstruct) (λ _ → Contract recordDelta))
    (Maybe Nat) (λ response → response ≡ just new)
  localProof : Local.Need (implement reconstruct (old , new))
  localProof = tt , (λ delta guarantee → guarantee)
  caller = Local.sound (implement reconstruct (old , new)) localProof

fullOK : Certified (Contract reconstruct) full
fullOK = node reconstruct (λ _ → Contract recordDelta)
       (λ { (old , new) _ → Caller.caller old new }) (λ _ → recordedOK)

empty : Mealy (sum ⊥ external)
empty .app (() , _)
emptyOK : DepMealy _ (sumDep ⊥ external externalSpec) empty
emptyOK .appD (() , _)
machine = prog→mealy (compose full implement) empty
verified : DepMealy _ (Contract reconstruct) machine
verified = execution fullOK emptyOK

test : machine .app (5 , 9) .fst ≡ just 9
test = refl
```
