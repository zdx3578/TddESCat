/** 新接口与旧图共用一份 graph-data.json。两端可沿同一个边号相互定位。 */
export function frameworkAdditions(graph) {
  const update = graph.frameworkUpdate;
  const nodes = graph.nodes.slice(update.originalNodes).map(node => ({
    id: node.id, title: node.cn, owner: node.parent, ...node.interface
  }));
  const edges = graph.edges.slice(update.originalEdges).map((edge, index) => ({
    from: edge.from, to: edge.to, payload: edge.label, ...edge.transfer,
    number: update.originalEdges + index + 1
  }));
  return {nodes, edges, routes: update.routes, evidence: update.evidence};
}

export function checkFramework(graph) {
  const update = graph.frameworkUpdate, {nodes, edges, routes} = frameworkAdditions(graph);
  const originals = new Set(graph.nodes.slice(0, update.originalNodes).map(node => node.id));
  const all = new Set(graph.nodes.map(node => node.id));
  const statusNames = new Set(['设计','已接入','局部接入','待验证']);
  const purposes = new Set(['read','deliver','feedback','verify','constraint','pin']);
  const pair = (from, to) => JSON.stringify([from,to]);
  const directed = new Set(graph.edges.map(edge => pair(edge.from,edge.to)));
  for (const node of nodes) {
    if (!originals.has(node.owner) || !node.inputs.length || !node.outputs.length ||
        !node.algorithm || !node.check || !statusNames.has(node.status) || !node.code.length) {
      throw Error('不完整的功能接口 ' + node.id);
    }
    if (!edges.some(edge=>edge.from === node.id) || !edges.some(edge=>edge.to === node.id)) throw Error('接口缺入边或出边 ' + node.id);
  }
  for (const edge of edges) {
    if (!all.has(edge.from) || !all.has(edge.to) || !edge.payload || !edge.why ||
        !statusNames.has(edge.status) || !purposes.has(edge.purpose)) throw Error('不完整的连接 ' + edge.number);
  }
  for (const route of routes) {
    if (!route.title || !route.check || route.steps.length < 2) throw Error('路径缺少复核条件');
    for (let pos=1; pos<route.steps.length; pos++) {
      if (!directed.has(pair(route.steps[pos-1],route.steps[pos]))) throw Error('路径中没有对应方向的边 '+route.title+' '+route.steps[pos-1]+' → '+route.steps[pos]);
    }
  }
}

const repository = 'https://github.com/zdx3578/TddESCat';
const theory = 'docs/changelog/2026-12-06-可执行关系算子与认知代数双向演化';
const log = 'docs/changelog/2026-12-07-认知生长与计算自反馈实施计划/实施记录.md';
const section = (title) => ['','## '+title,''];
const clean = (value) => String(value).replaceAll('|','&#124;').replaceAll('\n',' ');
const row = (cells) => '| '+cells.map(clean).join(' | ')+' |';
function fileLink(path, commit, lines) {
  return repository+'/blob/'+commit+'/'+path+(lines ? '#L'+String(lines).replace(/^L/,'').replace(/[-–](?:L)?/,'-L') : '');
}
export function makeFrameworkGuide(graph) {
  const update=graph.frameworkUpdate, {nodes, edges, routes}=frameworkAdditions(graph);
  const titles = new Map(graph.nodes.map(node=>[node.id,node.cn]));
  const label = id => titles.get(id);
  const graphLinks='[完整离线脑图](统一认知架构全景脑图.html) · [完整矢量图](统一认知架构全景脑图.svg) · [所有节点与关系](00-统一认知架构全景脑图.md) · [统一图谱数据](graph-data.json)';
  const lines=[
    '# 自主生长的因果世界模型 · 12 月 5—6 日脑图升级', '',
    graphLinks, '',
    '原图可追溯至台北时间 12 月 4 日 23:10 的修订版，5 日讨论沿用其结构。旧图的 '+update.originalNodes+' 个节点和 '+update.originalEdges+' 条关系逐项保留，新登记 '+nodes.length+' 个功能接口和 '+edges.length+' 条有向连接。完整图含 '+graph.nodes.length+' 个节点、'+graph.edges.length+' 条有向关系。每个接口给出归属、具体读写、判断算法和验证界限。',
    '',
    '先在离线图选择一条问题路径，点开连接两端，读它传递的量和采用条件。切换全图可在原有模块中定位新接口，继续查看旧的一跳关系。下载后的 HTML 自含图谱与交互程序，查阅外部固定版本源码需要联网。',
    ...section('两天里改变了什么'),
    '| 旧图已有的能力 | 这次需要在图上回答的问题 | 可检查的交付 |','| --- | --- | --- |',
    row(['公开交互、语义扎根、世界模型学习','空任务知识能从什么事实开工？后来遇到原语言解释不了的作用，能否再次生长？','保存事前动作与全相位可读作用、冲突双方和缺读原因。新的事前定义只重开受影响的旧问题，后续普通预测的实际读取才能证明被采用。']),
    row(['分层惊奇、信息损失、抽象和知识发布','同一预测误差可能来自绑定、历史或作用结构。应尝试哪一种修改？','冻结比较域，分别计算预测惊奇、输入、输出及控制抽象损失。在连续参数、条件重算和离散编辑之间提出可执行候选，检验保留了哪些必要读数和控制用途。']),
    row(['动作选择、公开回执、机制资格','一个动作既影响环境又改变模型知识，多个用途如何共同选择和独立结算？','合并同一个完整动作及兼容读数，比较联合结果。一次派发共享一个回执。按资格作用域分开判读、处理反例，主选用途更新目标游标。']),
    row(['既有半环、关系运算、反统一和压缩','12 月 5 日讨论中，同一查询究竟在算存在性、计数、来源还是所有后继的保证？更短的表述保住了什么？','事前固定值域、量词、重复计数与见证。具体查询先核对预测和必要控制，反统一、分解与组合产生的可行候选才比较固定编码下的描述长度。']),
    row(['共同数学计算、因子秩、变量树和优化计划','哪种真实重复或慢查询值得重排？等价的替代路线是否真被使用？','读取实际后端、重复与中间成本，对相同请求核对精确行对、证书、总耗时和采用次数。有可执行事前解释的因子才能回送构造器。']),
    '','12 月 5 日的原版归档给出了读图例子。回执 `c000000109` 支持计量用途中预先声明的读数 30，同时推翻整帧预测，程序撤回第二步。下一次派发 `c000000110` 仍采用同一动作，所用证明已换为接触关系实验。另一个归档中的同一命令承载九个问题，其中七个结算、两个待证。动作相同仍可能是不同决策，同一回执上的多种用途共享一次干预。 [原版动作与计量因果对照]('+fileLink('docs/changelog/2026-12-05-原版动作与计量因果对照/实施记录.md','20557e733e41ea5921f6e4727bda23cd83b42d32')+') · [逐份确认的原始回执验收]('+fileLink('docs/changelog/2026-12-05-逐份确认的原始回执验收/实施记录.md','20557e733e41ea5921f6e4727bda23cd83b42d32')+')',
    ...section('一个世界模型，两个演化对象，三项验收'),
    '世界模型整体描述环境中可能发生什么、什么条件起作用、哪些目标可以控制。初次生成、因果修订、知识抽象和组合都改变这套语义。共同数学计算维护同一查询的物理执行结构。旧图的七项核心职责继续承担交付，三个共享约定分别管理可执行知识语义、动作—对象最小因果单元和共同认知评价。',
    '',
    '| 演化对象或操作 | 通过什么验收 | 可得出的结论 |','| --- | --- | --- |',
    row(['世界模型中的预测与机制','事前冻结后观察来源外真实预测或可达干预，记录支持、反驳、未读及可比条件','仅在取得相应证据的对象、动作、条件和效果范围内授予资格。']),
    row(['同一世界模型中的抽象与组合','同域核对必要输入区别、输出信息、合法续步、目标与副作用','在该用途成立的范围内复用压缩表示。丢掉唯一可行策略就需细化。']),
    row(['等价物理执行计划','相同输入与声明域，核对完整有序结果、见证、完备性，再比较含试算、构建、失效和复用的全程成本','精确等价、成本净收益、后续普通流量采用分别登记。']),
    ...section('路由怎样决定'),
    '第六章的总算法由依赖就绪触发。首次公开观测可以启动生长，已有合格知识可以直接服务控制。计算成本变坏可单独启动等价优化。反例只撤回使用受影响证明的资格，其余工作按可用事实继续。正向读依赖把真实语义需求带给计算后端，反向交付只提出能在动作前重新读取的定义候选。',
    '',
    '- **有合格联合概率。** 在同一组候选模型、完整动作和可读投影上，联合信息增益等于观测前的模型熵减去按各观察概率加权的观测后模型熵。重复读数的新增条件信息为零。若未来决策价值已计入知识更新的收益，选择动作时只计一次。',
    '- **有限候选且缺合格概率。** 把同一完整动作下相容的联合读数分桶，保证排除数等于候选总数减去最坏桶存活数。未读项可与多个桶相容。只有覆盖所有合法后继时才给保证动作数；同域优先较少保证步数，再比可证区分能力。不可比域保留未知并公平服务。',
    '- **物理方案。** 动作回执不提供计算耗时的替代值。用相同公开输入在两种执行顺序核对输出和总成本。秩或共享因子是提出精确重写的依据，批准物理计划仍要经过等价证明、端到端净益及普通流量采用。',
    '', '[第六章完整算法与依赖就绪伪代码]('+ fileLink(theory+'/03-自主生长世界模型与双内生反馈完整统一算法.md',update.designCommit,'151-229')+') · [两日讨论、12 月 5 日实施索引及闭环判据]('+fileLink(theory+'/04-两日讨论与现行代码复核及后续实施次序.md',update.designCommit)+')',
    ...section('从问题沿图复核')
  ];
  for (const route of routes) lines.push('### '+route.title,'',route.steps.map(label).join(' → '),'',route.check,'');
  lines.push(...section('新增接口及全部有向交接'),
    '“已接入”只表明当前固定源码具有所列通路。“局部接入”须结合条件与未覆盖范围。“设计”表示主规格要求。“待验证”表示需要新的原版运行或普通消费者证据。旧图逐边审阅仍沿用各自固定日期。','');
  for (const node of nodes) {
    lines.push('### '+label(node.id),'','归属 **'+label(node.owner)+'**　·　'+node.status,'',
      '**输入**　'+node.inputs.join('；'),'','**输出**　'+node.outputs.join('；'),'',
      '**判断**　'+node.algorithm,'','**验证**　'+node.check,'');
    const adjacent=edges.filter(edge=>edge.from===node.id||edge.to===node.id);
    lines.push('| 边号 | 方向与对端 | 传递内容 | 状态与成立条件 |','| ---: | --- | --- | --- |');
    for (const edge of adjacent) lines.push(row([edge.number,edge.to===node.id?'来自 '+label(edge.from):'送往 '+label(edge.to),edge.payload,edge.status+'。'+edge.why]));
    lines.push('');
  }
  lines.push(...section('源码、原版记录与仍待取得的证据'));
  for (const item of update.evidence) {
    const url=fileLink(item.path,update.implementationCommit,item.lines);
    lines.push('- **'+item.title+'**　'+item.proof+' '+item.limit+' [固定版本源码或记录]('+url+')');
  }
  lines.push('', '原版会话前缀确认了来源登记与六次普通干预。精确连接两组配对各取得相同的 36 次查询结果，各进行了 18 次试算；后续普通请求采用替代路线均为零。两组带反馈全程耗时分别为 176.283 和 143.659 秒，对照分别为 137.351 和 125.014 秒。来源外采用、跨情境控制稳定性以及正式物理路线净收益仍需对应的原版过程记录。 [原版实施记录]('+fileLink(log,update.designCommit)+')','',
    '动作—对象覆盖以实际合法动作、参数、事前可区分对象、条件、相位效果及用途逐项检查。可尝试菜单、试过动作和确认过机制的分母应分列。缺读、未尝试、单次支持、独立复验、被反驳和资格撤回要分别呈现。现有公开覆盖报告不能推出所有动作因果、对象语义和控制效果均具有高稳定性与高置信度。','',
    '### 从哪些代码位置补齐原版过程证据','',
    '| 具体问题 | 代码位置 | 当前逻辑 | 对脑图判读的影响 | 应跟踪的下一份交付 |','| --- | --- | --- | --- | --- |',
    row(['来源外普通预测是否真正采用新定义','[ConceptConstruction.jl 的普通消费者]('+fileLink('julia/TddESCat/src/ConceptConstruction.jl',update.implementationCommit,'2111-2149')+')','检查实际冻结的读依赖、独立确认组、守卫和读数。','发布定义本身只能确认版本产生。','同一原版轨迹给出来源事件、新版本、来源外前态、普通消费者冻结记录与结果。']),
    row(['动作对象和多用途控制能否全面闭合','[逐域结算]('+fileLink('julia/TddESCat/src/ControlQualifications.jl',update.implementationCommit,'313-354')+') · [覆盖审计]('+fileLink('tests/bench/public_coverage.py',update.implementationCommit,'195-226')+')','资格按作用域去重，覆盖报告登记可尝试参数及已尝试项。','已尝试数不能量化每一对象角色、稳定机制或控制用途的成功范围。','逐一列出可达条件、独立回执、未读范围、反例、撤回和下一次可达探测。']),
    row(['等价路线是否降低普通查询的总成本','[实际连接与配对]('+fileLink('julia/TddESCat/src/GalleyAdapter.jl',update.implementationCommit,'110-177')+')','有序精确行对可验证，普通采用与成对试算分别记账。','两组初测均未采用替代路线，现有样本没有正净益。','固定同一提交和真实请求，在相同语义下记录两种执行顺序、试算维护成本与后续采用。']),
    row(['物理共享因子能否生成环境知识','[物理候选回流构造器]('+fileLink('julia/TddESCat/src/ConceptConstruction.jl',update.implementationCommit,'2952-3004')+')','按事前公开字段、已注册定义和同域残差筛选可重开的构造任务。','一个精确数学分解只提供候选资格。','定位原残差经新字段分开、独立动作区分竞争解释、后续普通消费者读取新定义的整段过程。']),
    '', '维护时编辑本目录 `graph-data.json` 中的节点、边或专题。所有新节点的输入、输出、算法、状态、来源和验证条件都跟随对应固定标识，连接同时记录载荷、方向及采用条件。在该目录运行 `node build-mindmap.mjs` 会校验历史数据摘要、接口双向连通及全部专题的相邻步骤，重新生成索引、分卷、HTML 和 SVG。','',
    '[原脑图固定版本]('+repository+'/commit/'+update.baseCommit+') · [本次框架文档基线]('+repository+'/commit/'+update.designCommit+') · [本次实现复核基线]('+repository+'/commit/'+update.implementationCommit+')','');
  return lines.join('\n');
}
