/** 文档索引与 HTML/SVG 共用已验证的数据。所有列表保持源数组的登记顺序。 */
export function makeMarkdown(graph) {
  const lines = [];
  const nodes = new Map(graph.nodes.map(node => [node.id, node]));
  const incoming = new Map(graph.nodes.map(node => [node.id, []]));
  const outgoing = new Map(graph.nodes.map(node => [node.id, []]));
  const kindCounts = {};
  graph.edges.forEach((edge, index) => {
    const entry = {edge, number: index + 1};
    incoming.get(edge.to).push(entry);
    outgoing.get(edge.from).push(entry);
    kindCounts[edge.kind] = (kindCounts[edge.kind] || 0) + 1;
  });
  const cell = value => String(value ?? '').replaceAll('|', '&#124;').replaceAll('\n', ' ');
  const row = values => lines.push('| ' + values.map(cell).join(' | ') + ' |');
  const table = headings => {row(headings); lines.push('|' + headings.map(() => '---').join('|') + '|');};
  const section = title => lines.push('', '## ' + title, '');
  const refs = items => (items || []).map(item => '[' + item.label + '](' + item.url + ')').join(' · ');
  const label = id => nodes.get(id).cn;
  const neighbors = (items,side) => items.map(({edge,number}) => label(edge[side]) + '〔' + number + '〕').join('、');
  const ofKind = (items,...kinds) => items.filter(({edge}) => kinds.includes(edge.kind));
  const group = node => {
    while (node.parent && !graph.groupKeys.includes(node.id)) node = nodes.get(node.parent);
    return node.id;
  };
  const operations = graph.nodes.filter(node => node.type === 'operation');
  const products = graph.nodes.filter(node => ['result','feedback'].includes(node.type));
  const base = 'https://github.com/zdx3578/TddESCat/commit/';
  lines.push('# ' + graph.title,'',
    '[阅读本轮新增模块、接口与证据](阅读新版脑图.md) · [下载完整离线脑图](统一认知架构全景脑图.html)','',
    '从一次真实动作读这张图。先找行动前准备读哪个结果，再沿同一个票据查公开回执、联合输出、修订与下一次行动。图中的职责和数学方法描述设计；操作详情附有对应实现的源码、提交及适用边界。','',
    '**' + graph.nodes.length + ' 个节点，' + graph.edges.length + ' 条显式关系，' + (graph.nodes.length - 1) + ' 条阅读归属，' + operations.length + ' 项操作。** 前 1,343 条完整保留旧版的编号、方向、载荷与证据，新接口从 1,344 号起登记。','',
    '[离线交互脑图](统一认知架构全景脑图.html) · [完整矢量图](统一认知架构全景脑图.svg) · [图谱数据](graph-data.json) · [生成器](build-mindmap.mjs) · [Codex 完整实施计划](https://github.com/zdx3578/TddESCat/blob/0fdf5d52805801c8c5943ca9721cee393d7b4df5/docs/changelog/2026-12-07-认知生长与计算自反馈实施计划/00-Codex执行入口与原版验收.md)','',
    '在浏览器直接打开下载后的 HTML，首页先展示本轮功能接口，切换全图可查看七项职责及其交接。选择审查专题可看同一个图的局部关系，选择节点可查看每一条直接连线的方向、条件和用途。公开回执、报告与源码链接需要相应的仓库访问权限。Markdown 主索引与四册逐边附录共同给出可搜索的完整登记表；边号始终按图谱登记顺序。','',
    '三轮依据分别是[逐边与源码审查](' + base + 'ae8e9e5af4014a6d7e47dd5975172bb8eb71233a)、[历代架构与算法闭环复查](' + base + '501ade186b1069f079c8041f70bcc2ad543f71f4)、[代数计算、惊奇与行动职责](' + base + graph.review.designCommit + ')。旧图当时另核对[实现分支快照](' + base + graph.review.implementationCommit + ')。原始操作定位和各轮实现基线保留在对应链接中。');
  section('旧版三次审查及其固定证据日期');
  for (const topic of graph.review.topics) {
    lines.push('### ' + topic.en + '（' + topic.cn + '）','',topic.finding,'',topic.evidence,'',topic.open,'');
    for (const column of topic.columns) lines.push('- **' + column.cn + '**　' + column.nodes.map(label).join('、'));
    lines.push('', refs(topic.sources),'');
  }
  section('归属、关系与责任');
  lines.push('阅读归属显示概念放在哪里查。显式关系说明谁规定、读取、产生或核验什么。一次读取的事件可能相同，承担决定的责任、适用域和证据截止仍须分别核对。','');
  table(['节点英文全称','中文类别','数量']);
  for (const [key,[english,chinese]] of Object.entries(graph.types)) row([english,chinese,graph.nodes.filter(node=>node.type===key).length]);
  // 保留规范文档使用的历史锚点。
  lines.push('','<a id="3-十种显式语义关系及阅读归属"></a>','');
  table(['关系英文全称','中文类别','成立含义','数量']);
  for (const [key,kind] of Object.entries(graph.relationKinds)) row([kind.en,kind.cn,kind.meaning,kindCounts[key] || 0]);
  row(['Reading Hierarchy','阅读归属','只用于导航，不计入显式关系。',graph.nodes.length-1]);
  section('真实交互、认知修订与再行动');
  lines.push('路径中的相邻节点均有对应方向的显式边。每条边是否交付数据、提供证据，或者只规定约束，按末尾链接的逐边登记表读取。不同事件可以经过不同路径。','');
  table(['阅读路径','按顺序经过的节点']);
  graph.tracePaths.forEach((path,index) => row(['核心路径 ' + (index+1), path.map(label).join(' → ')]));
  for(const path of graph.auditPaths) row([path.cn,path.nodes.map(label).join(' → ')]);
  section('全部节点与具体含义');
  for (const id of [graph.root,...graph.groupKeys]) {
    const members = graph.nodes.filter(node=>group(node)===id);
    if (!members.length) continue;
    lines.push('### ' + label(id),''); table(['英文全称／固定标识','中文名称','类别','含义、资格和适用范围','显式流入／流出']);
    for (const node of members) row([node.en + ' · ' + node.id,node.cn,graph.types[node.type][1],node.detail,incoming.get(node.id).length+'／'+outgoing.get(node.id).length]);
    lines.push('');
  }
  section('全部操作的真实输入、输出与源码审阅');
  table(['操作及主责','实际读取／边号','实际产生／边号','既有源码依据及适用边界']);
  for (const node of operations) {
    const review=node.implementationReview;
    row([node.en+'（'+node.cn+'） · '+label(node.parent),neighbors(ofKind(incoming.get(node.id),'input'),'from'),neighbors(ofKind(outgoing.get(node.id),'output'),'to'),review.summary+' '+refs(review.references)]);
  }
  section('七个核心模块及子职责的接口');
  table(['职责','职责接口输入／边号','职责接口交付／边号','负责的操作或子职责']);
  for (const node of graph.nodes.filter(node=>node.type==='responsibility' && node.id!==graph.root)) {
    row([node.cn,neighbors(incoming.get(node.id).filter(({edge})=>edge.kind==='contract' && edge.label.startsWith('职责接口输入')),'from'),neighbors(outgoing.get(node.id).filter(({edge})=>edge.kind==='contract' && edge.label.startsWith('职责接口交付')),'to'),neighbors(ofKind(outgoing.get(node.id),'responsibility'),'to')]);
  }
  section('结果、公开反馈及下游消费者');
  table(['结果或真实反馈','生产者／边号','读取、反馈、支持或核验／边号']);
  for(const node of products) row([node.cn,neighbors(ofKind(incoming.get(node.id),'output'),'from'),neighbors(ofKind(outgoing.get(node.id),'input','feedback','support','verification'),'to')]);
  section('逐条显式关系与审查依据');
  lines.push('审阅原始边可比较本轮措辞与原文；新增边按其对应的设计来源复查。源码位置只证明被引用的具体分支和条件。','');
  for (const {start,end,name} of relationSections(graph)) lines.push('- [关系 ' + (start+1) + ' 至 ' + end + '](' + name + ')');
  section('维护与复核');
  lines.push('修改 graph-data.json 后，在本目录用 Node.js 执行 `node build-mindmap.mjs`，同步生成 Markdown、HTML 和 SVG。生成器检查端点、方向、类型、归属、职责、输入输出及路径。真实效果、来源外泛化与控制稳定性另按实施计划追踪每一次原版公开回执。','');
  return lines.join('\n');
}

function relationSections(graph) {
  const last = graph.edges.length;
  const limits = [0,469,938,1343,last];
  return limits.slice(1).map((end,index) => ({
    start:limits[index], end, name:'0'+(index+1)+'-修订后关系'+(limits[index]+1)+'至'+end+'.md'
  }));
}

export function makeRelationVolumes(graph) {
  const nodes = new Map(graph.nodes.map(node => [node.id,node]));
  const cell = value => String(value).replaceAll('|','&#124;').replaceAll('\n',' ');
  return relationSections(graph).map(({start,end,name}) => {
    const rows = ['# 修订后关系 '+(start+1)+' 至 '+end, '',
      '[完整架构脑图](00-统一认知架构全景脑图.md) · [离线交互脑图](统一认知架构全景脑图.html)','',
      '编号沿用原审查。旧条目的审查链接固定到原报告中的对应行，新增条目链接到形成该设计的审查材料。节点的操作源码、职责接口及其证据条件见主索引。',''];
    for(let index=start;index<end;index++){
      if ((index-start)%50===0) rows.push('','## 关系 '+(index+1)+' 至 '+Math.min(index+50,end),'','| 边号 | 来源 → 接收者 | 类别 | 修订后的含义 | 审查依据 |','|---|---|---|---|---|');
      const edge=graph.edges[index],ref=edge.auditReference;
      const columns=[index+1,nodes.get(edge.from).cn+' → '+nodes.get(edge.to).cn,graph.relationKinds[edge.kind].cn,edge.label,'['+ref.label+']('+ref.url+')'];
      rows.push('| '+columns.map(cell).join(' | ')+' |');
    }
    return [name,rows.join('\n')+'\n'];
  });
}
