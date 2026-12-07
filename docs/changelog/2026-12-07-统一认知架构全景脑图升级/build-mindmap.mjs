import {createHash} from "node:crypto";
import {enhanceHtml} from "./upgrade-viewer.mjs";
import {frameworkAdditions, checkFramework, makeFrameworkGuide} from "./framework-index.mjs";
import { readFileSync, writeFileSync } from "node:fs";
import { makeMarkdown, makeRelationVolumes } from "./render-index.mjs";

// 纯文档渲染器：由同一个固定语义图数据生成离线交互图与完整静态图。
function validateGraphRelations(graph){
 const nodes=new Map(),degree=new Map(),validId=/^[A-Z][A-Za-z0-9]+$/;
 for(const node of graph.nodes){
  if(!validId.test(node.id)||nodes.has(node.id)||!node.en||!node.cn||!node.detail||!graph.types[node.type])throw Error("invalid node: "+node.id);
  nodes.set(node.id,node);degree.set(node.id,{incoming:0,outgoing:0,actualInputs:0,actualOutputs:0,interfaceInputs:0,interfaceOutputs:0,responsibilities:0,producers:0,consumers:0});
 }
 if(!nodes.has(graph.root))throw Error("missing root");
 for(const node of graph.nodes){const seen=new Set([node.id]);let current=node;while(current.parent){if(!nodes.has(current.parent)||seen.has(current.parent))throw Error("invalid reading hierarchy "+node.id);seen.add(current.parent);current=nodes.get(current.parent)}if(current.id!==graph.root)throw Error("disconnected hierarchy "+node.id)}
 const exact=new Set(),byKind={};
 for(const edge of graph.edges){
  if(edge.from===edge.to||!nodes.has(edge.from)||!nodes.has(edge.to)||!graph.relationKinds[edge.kind]||!edge.label||!edge.label.trim()||!edge.source)throw Error("invalid semantic edge "+JSON.stringify(edge));
  if(["读取／作为输入","产生／更新","约束该责任或产物","覆盖原责任；不设独立学习器"].includes(edge.label.trim()))throw Error("generic relationship without payload "+edge.from+" → "+edge.to);
  const key=JSON.stringify([edge.from,edge.to,edge.kind]);if(exact.has(key))throw Error("duplicate typed relation "+key);exact.add(key);
  const origin=degree.get(edge.from),target=degree.get(edge.to),fromNode=nodes.get(edge.from),toNode=nodes.get(edge.to);
  origin.outgoing++;target.incoming++;byKind[edge.kind]=(byKind[edge.kind]||0)+1;
  if(edge.kind==="input"){if(toNode.type!=="operation"||fromNode.type==="constraint")throw Error("not an actual calculation input "+edge.from+" → "+edge.to);target.actualInputs++}
  if(edge.kind==="output"){if(fromNode.type!=="operation")throw Error("not a producing operation "+edge.from+" → "+edge.to);origin.actualOutputs++;target.producers++}
  if(["input","feedback","support","verification"].includes(edge.kind))origin.consumers++;
  if(edge.kind==="contract"&&edge.label.startsWith("职责接口输入："))target.interfaceInputs++;
  if(edge.kind==="contract"&&edge.label.startsWith("职责接口交付："))origin.interfaceOutputs++;
  if(edge.kind==="responsibility")origin.responsibilities++;
 }
 for(const node of graph.nodes){
  const record=degree.get(node.id);
  if(!record.incoming||!record.outgoing)throw Error("missing explicit incoming/outgoing relation "+node.id);
  if(node.type==="operation"){
   if(!record.actualInputs||!record.actualOutputs)throw Error("missing actual operation input/output "+node.id);
   const owner=nodes.get(node.parent),owners=graph.edges.filter(edge=>edge.to===node.id&&edge.kind==="responsibility");
   if(owner.type==="operation"){
    if(owners.length||!graph.edges.some(edge=>edge.from===node.id&&edge.to===owner.id&&edge.kind==="method"))throw Error("sub-operation lacks its explicit method/owner boundary "+node.id);
   }else if(owners.length!==1||owners[0].from!==owner.id)throw Error("operation lacks unique accountable owner "+node.id);
  }
  if(["result","feedback"].includes(node.type)&&(!record.producers||!record.consumers))throw Error("missing result/feedback producer or downstream consumer "+node.id);
  if(node.type==="responsibility"&&node.id!==graph.root&&(!record.interfaceInputs||!record.interfaceOutputs||!record.responsibilities))throw Error("missing concrete responsibility interface "+node.id);
 }
 for(const path of [...graph.tracePaths,...graph.auditPaths.map(item=>item.nodes)])for(let position=1;position<path.length;position++)if(!graph.edges.some(edge=>edge.from===path[position-1]&&edge.to===path[position]))throw Error("core or audited trace broken "+path[position-1]+" → "+path[position]);
 const colors=validateTextPalette(graph);
 const operations=graph.nodes.filter(node=>node.type==="operation").length,results=graph.nodes.filter(node=>node.type==="result").length,subResponsibilities=graph.nodes.filter(node=>node.type==="responsibility"&&node.id!==graph.root&&!graph.groupKeys.includes(node.id)).length;
 if(graph.counts.nodeCount!==graph.nodes.length||graph.counts.edgeCount!==graph.edges.length||graph.counts.hierarchyLinks!==graph.nodes.filter(node=>node.parent).length||graph.counts.operations!==operations||graph.counts.results!==results||graph.counts.subResponsibilities!==subResponsibilities)throw Error("stale graph statistics");
 return {nodes:graph.nodes.length,edges:graph.edges.length,isolated:0,missingIncoming:0,missingOutgoing:0,operationsWithActualInputOutput:operations,operationsWithUniqueOwner:operations,resultAndFeedbackWithProducerConsumer:graph.nodes.filter(node=>["result","feedback"].includes(node.type)).length,corePaths:graph.tracePaths.length,auditedPaths:graph.auditPaths.length,colors,coreAndSubResponsibilitiesWithInterfaces:graph.nodes.filter(node=>node.type==="responsibility"&&node.id!==graph.root).length,byKind};
}

// Each review view selects exact typed relationships from the complete graph.
function validateReview(graph) {
 const {review}=graph;
 for(const revision of [review.designCommit,review.implementationCommit]){
  if(!/^[a-f0-9]{40}$/.test(revision))throw Error("unversioned review source");
 }
 function validateSource(source){
  const url=new URL(source.url);
  if(!source.label||url.origin!=="https://github.com"||!/^\/zdx3578\/TddESCat\/(blob|tree|commit)\/[a-f0-9]{40}(\/|$)/.test(url.pathname))throw Error("invalid review reference: "+source.url);
 }
 const topics=new Set(), graphRelations=new Set(graph.edges.map(edge=>JSON.stringify([edge.from,edge.kind,edge.to])));
 for(const topic of review.topics){
  if(topics.has(topic.id)||!/^[A-Z][A-Za-z]+$/.test(topic.id)||![topic.cn,topic.en,topic.finding,topic.evidence,topic.open].every(Boolean)||!topic.sources.length)throw Error("incomplete review topic "+topic.id);
  topics.add(topic.id);
  const endpoints=new Set(),seen=new Set();
  for(const relation of topic.relations){
   const key=JSON.stringify(relation);
   if(!graphRelations.has(key)||seen.has(key))throw Error("invalid review relation "+topic.id+" "+key);
   seen.add(key);endpoints.add(relation[0]);endpoints.add(relation[2]);
  }
  const columns=topic.columns.flatMap(column=>column.nodes);
  if(!endpoints.size||columns.length!==endpoints.size||new Set(columns).size!==columns.length||columns.some(id=>!endpoints.has(id))||topic.columns.some(column=>!column.cn||!column.nodes.length))throw Error("invalid review topic layout "+topic.id);
  topic.sources.forEach(validateSource);
 }
 if(!topics.size)throw Error("missing review topics");
 for(const node of graph.nodes){
  if(node.type!=="operation")continue;
  const citation=node.implementationReview;
  if(!citation?.summary || !/^[a-f0-9]{40}$/.test(citation.baseline) || !citation.references?.length)throw Error("missing dated implementation review "+node.id);
  citation.references.forEach(validateSource);
 }
 for(const [index,edge] of graph.edges.entries()){
  if(!edge.auditReference)throw Error("missing relationship review "+(index+1));
  validateSource(edge.auditReference);
  if(index<graph.latestRelationshipAudit.oldEdgeCount && edge.auditReference.label!=="原关系 "+(index+1)+" 逐条审阅")throw Error("wrong historic relationship number "+(index+1));
 }
 if(graph.counts.nodeCount!==graph.nodes.length || graph.counts.edgeCount!==graph.edges.length || graph.counts.hierarchyLinks!==graph.nodes.length-1)throw Error("graph counts have drifted");
}

function validateTextPalette(graph){
 function rgb(hex){if(!/^#[0-9a-fA-F]{6}$/.test(hex))throw Error("invalid palette color "+hex);return [1,3,5].map(offset=>parseInt(hex.slice(offset,offset+2),16)/255)}
 function luminance(color){const linear=color.map(channel=>channel<=0.04045?channel/12.92:Math.pow((channel+0.055)/1.055,2.4));return 0.2126*linear[0]+0.7152*linear[1]+0.0722*linear[2]}
 function contrast(first,second){const one=luminance(first),two=luminance(second);return (Math.max(one,two)+0.05)/(Math.min(one,two)+0.05)}
 const white=rgb("#ffffff"),canvas=rgb("#f5f7fa"),ratios={};
 for(const [type,definition] of Object.entries(graph.types)){
  const foreground=rgb(graph.nodeTextColors[type]),border=rgb(definition[2]),alpha=18/255;
  const backgrounds=[white,white.map((channel,index)=>channel*(1-alpha)+border[index]*alpha),canvas.map((channel,index)=>channel*(1-alpha)+border[index]*alpha)];
  const minimum=Math.min(...backgrounds.map(background=>contrast(foreground,background)));
  if(minimum<4.5)throw Error("node text insufficient contrast "+type+" "+minimum);
  ratios[type]=Math.round(minimum*100)/100;
 }
 if(Object.keys(graph.nodeTextColors).length!==Object.keys(graph.types).length)throw Error("palette type drift");
 return ratios;
}

function escapeMarkup(value){return String(value).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;").replace(/'/g,"&#39;")}

function wrapWords(text,limit){const lines=[];let current="",length=0;const tokens=String(text).match(/[\u3400-\u9fff\u3000-\u303f\uff00-\uffef]|[A-Za-z0-9–—'/-]+|[^\s]|\s+/gu)||[];for(const token of tokens){const size=Array.from(token).reduce((sum,char)=>sum+(/[^\x00-\x7f]/.test(char)?1:0.52),0);if(length+size>limit&&current.trim()){lines.push(current.trim());current="";length=0}if(!current&&/^\s+$/.test(token))continue;if(size>limit){for(const char of token){const amount=/[^\x00-\x7f]/.test(char)?1:0.52;if(length+amount>limit&&current){lines.push(current.trim());current="";length=0}current+=char;length+=amount}}else{current+=token;length+=size}}if(current.trim())lines.push(current.trim());return lines}

function graphIndex(graph){const index=new Map(graph.nodes.map(node=>[node.id,node])),children=new Map();for(const node of graph.nodes){if(node.parent){if(!children.has(node.parent))children.set(node.parent,[]);children.get(node.parent).push(node.id)}}return {index,children}}

function overviewIds(graph){const {index}=graphIndex(graph),ids=new Set(graph.nodes.filter(node=>node.overview).map(node=>node.id));for(const path of graph.tracePaths)for(const id of path)ids.add(id);for(const id of [...ids]){let node=index.get(id);while(node&&node.parent){ids.add(node.parent);node=index.get(node.parent)}}return ids}

function reviewStrip(graph,width){
 const margin=38,gap=14,top=158,padding=12,columns=Math.min(5,graph.review.topics.length);
 const cardWidth=(width-margin*2-gap*(columns-1))/columns;
 const cards=[];
 let cursor=top;
 for(let start=0;start<graph.review.topics.length;start+=columns){
  const row=graph.review.topics.slice(start,start+columns).map(topic=>({topic,lines:wrapWords(topic.finding,(cardWidth-padding*2)/12)}));
  const height=34+14*Math.max(...row.map(card=>card.lines.length));
  row.forEach((card,column)=>cards.push({...card,x:margin+column*(cardWidth+gap),y:cursor,w:cardWidth,h:height}));
  cursor+=height+gap;
 }
 return {cards,bottom:cursor};
}

function layoutGraph(graph,included){const {index,children}=graphIndex(graph),positions=new Map(),panels=[];const laneWidth=378,gutter=54,margin=38,innerPadding=14,rowGap=100,totalWidth=margin*2+5*laneWidth+4*gutter;const strip=reviewStrip(graph,totalWidth),top=strip.bottom+30;
 function makeBox(id,x,y,width,group,depth,header=false){const node=index.get(id);const chinese=wrapWords(node.cn,(width-48)/15);const english=wrapWords(node.en,(width-48)/10.8);const height=Math.max(header?70:57,24+chinese.length*17+english.length*12);const rect={id,x,y,w:width,h:height,group,depth,header,chinese,english};positions.set(id,rect);return rect}
 const root=makeBox(graph.root,(totalWidth-740)/2,69,740,graph.root,0,true);
 function descendants(id,depth=0,result=[]){for(const child of children.get(id)||[]){if(!included.has(child))continue;result.push({id:child,depth});descendants(child,depth+1,result)}return result}
 function placePanel(id,column,rowY,span=1,columns=1){const left=margin+column*(laneWidth+gutter),width=span*laneWidth+(span-1)*gutter;const header=makeBox(id,left+innerPadding,rowY+innerPadding,width-innerPadding*2,id,0,true);const list=descendants(id),contentY=header.y+header.h+16;const subWidth=(width-innerPadding*2-(columns-1)*22)/columns;const perColumn=Math.ceil(list.length/columns)||1;const bottoms=[];
  for(let col=0;col<columns;col++){let cursorY=contentY;for(const item of list.slice(col*perColumn,(col+1)*perColumn)){const indent=Math.min(item.depth,2)*13;const rect=makeBox(item.id,left+innerPadding+col*(subWidth+22)+indent,cursorY,subWidth-indent,id,item.depth+1);cursorY+=rect.h+12}bottoms.push(cursorY)}
  const height=Math.max(110,Math.max(contentY,...bottoms)-rowY+5);panels.push({id,x:left,y:rowY,w:width,h:height,count:list.length});return height;
 }
 let rowY=top;const rows=[graph.groupKeys.slice(0,5),graph.groupKeys.slice(5,10),graph.groupKeys.slice(10,12)];
 for(let rowIndex=0;rowIndex<rows.length;rowIndex++){let heights=[];if(rowIndex<2){for(let i=0;i<rows[rowIndex].length;i++)heights.push(placePanel(rows[rowIndex][i],i,rowY))}else{heights.push(placePanel(rows[rowIndex][0],0,rowY));heights.push(placePanel(rows[rowIndex][1],1,rowY,4,4))}rowY+=Math.max(...heights)+rowGap}
 return {width:totalWidth,height:rowY+94,positions,panels,strip}
}

function relationMatches(edge,filter){return !filter||filter==="all"||filter==="dataflow"&&(["input","output","interfaceRead","interfaceDelivery"].includes(edge.kind))||edge.kind===filter}

function focusLayoutGraph(graph,selected,filter){
 const {index}=graphIndex(graph),positions=new Map(),incoming=new Set(),outgoing=new Set(),incident=graph.edges.filter(edge=>relationMatches(edge,filter)&&(edge.from===selected||edge.to===selected));
 for(const edge of incident){if(edge.to===selected)incoming.add(edge.from);if(edge.from===selected)outgoing.add(edge.to)}
 const both=[...incoming].filter(id=>outgoing.has(id)),sources=[...incoming].filter(id=>!outgoing.has(id)),consumers=[...outgoing].filter(id=>!incoming.has(id));
 const order=(first,second)=>index.get(first).type.localeCompare(index.get(second).type)||index.get(first).cn.localeCompare(index.get(second).cn,"zh-Hans");
 sources.sort(order);both.sort(order);consumers.sort(order);
 const width=1840,boxWidth=365,centerWidth=398,left=42,center=(width-centerWidth)/2,right=width-42-boxWidth,top=144,spacing=15;
 function makeBox(id,x,y,w,group,header=false){const node=index.get(id),chinese=wrapWords(node.cn,(w-48)/15),english=wrapWords(node.en,(w-48)/10.8),height=Math.max(header?78:62,26+chinese.length*17+english.length*12);const rect={id,x,y,w,h:height,group,depth:0,header,chinese,english};positions.set(id,rect);return rect}
 function column(ids,x,y,w,group){let cursorY=y;for(const id of ids){const rect=makeBox(id,x,cursorY,w,group);cursorY+=rect.h+spacing}return cursorY}
 const leftEnd=column(sources,left,top,boxWidth,"IncomingRelations"),rightEnd=column(consumers,right,top,boxWidth,"OutgoingRelations");
 const selectedY=both.length?top:Math.max(top,(Math.max(leftEnd,rightEnd)+top)/2-42);
 const central=makeBox(selected,center,selectedY,centerWidth,"SelectedFocus",true);
 const centerEnd=column(both,center,central.y+central.h+50,centerWidth,"BidirectionalRelations");
 const height=Math.max(leftEnd,rightEnd,centerEnd,central.y+central.h,340)+150;
 return {width,height,positions,panels:[],focus:{selected,sources,consumers,both,incident:incident.length,central,columns:[{x:left+boxWidth/2,cn:"流入关系",en:"Incoming Relations"},{x:width/2,cn:"焦点节点与双向邻接",en:"Selected Node and Bidirectional Neighbors"},{x:right+boxWidth/2,cn:"流出关系",en:"Outgoing Relations"}]}}
}

function reviewLayout(graph,topic) {
 const {index}=graphIndex(graph),positions=new Map(),headings=[];
 const boxWidth=300,gap=110,margin=44,top=125;
 let bottom=top;
 for(const [columnIndex,column] of topic.columns.entries()){
  const left=margin+columnIndex*(boxWidth+gap);
  headings.push({x:left+boxWidth/2,cn:column.cn});
  let cursor=top;
  for(const id of column.nodes){
   const node=index.get(id),chinese=wrapWords(node.cn,(boxWidth-44)/15),english=wrapWords(node.en,(boxWidth-44)/10.8);
   const height=Math.max(64,28+chinese.length*17+english.length*12);
   positions.set(id,{id,x:left,y:cursor,w:boxWidth,h:height,group:columnIndex,depth:0,header:false,chinese,english});
   cursor+=height+24;
  }
  bottom=Math.max(bottom,cursor);
 }
 return {width:2*margin+topic.columns.length*boxWidth+(topic.columns.length-1)*gap,height:bottom+138,positions,panels:[],headings};
}

function graphSvg(graph,included,opts={}){const {index,children}=graphIndex(graph),selected=opts.selected||null,selectedType=opts.selectedType||"",mode=opts.mode||"all",interactive=!!opts.interactive,relationFilter=opts.relationFilter||"all",focused=mode==="selected"&&!!selected;
 const topic=opts.topic||null, topicRelations=topic?new Set(topic.relations.map(relation=>JSON.stringify(relation))):null;
 const layout=topic?reviewLayout(graph,topic):focused?focusLayoutGraph(graph,selected,relationFilter):layoutGraph(graph,included),{positions,panels,width,height}=layout;const esc=escapeMarkup;
 const tracePairs=new Set();for(const path of graph.tracePaths)for(let index=1;index<path.length;index++)tracePairs.add(path[index-1]+"~"+path[index]);
 const edgeTypes=Object.fromEntries(Object.entries(graph.relationKinds).map(([kind,definition])=>[kind,[definition.color,definition.cn,definition.dash]]));edgeTypes.hierarchy=["#a0aec0","归属（非执行顺序）","2 5"];const edgeIds=new Map(graph.edges.map((edge,index)=>[edge,index]));
 const selectedNeighbors=new Set(selected?[selected]:[]);if(selected){for(const edge of graph.edges)if(edge.from===selected||edge.to===selected){selectedNeighbors.add(edge.from);selectedNeighbors.add(edge.to)}const parent=index.get(selected).parent;if(parent)selectedNeighbors.add(parent);for(const child of children.get(selected)||[])selectedNeighbors.add(child)}
 const output=[];output.push(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${width} ${height}" role="img" aria-label="${esc(graph.title)}" ${interactive?'id="architectureGraph" tabindex="0"':'width="'+width+'" height="'+height+'"'}><title>${esc(graph.title)}</title><desc>同一统一类型化语义图，完整 ${graph.counts.nodeCount} 节点、${graph.counts.edgeCount} 显式关系与 ${graph.counts.hierarchyLinks} 归属关系。</desc><defs>`);
 for(const [kind,[color]] of Object.entries(edgeTypes))if(kind!=="hierarchy")output.push(`<marker id="Arrow${kind}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" fill="${color}"/></marker>`);
 output.push(`<style>text{font-family:"Noto Sans CJK SC","Microsoft YaHei","PingFang SC","Arial",sans-serif} .node{cursor:pointer;outline:none}.node:hover .nodeOutline,.node:focus .nodeOutline{stroke-width:2.8}.edge{pointer-events:stroke;cursor:pointer}.edge:hover,.edge.edgeSelected{opacity:1;stroke-width:3.5}.expandControl{cursor:pointer}.nodeLabel{pointer-events:none}</style></defs><rect width="${width}" height="${height}" fill="#f5f7fa"/>`);
 output.push(`<text x="38" y="34" font-size="23" font-weight="700" fill="#172334">${esc(topic?topic.cn:"统一认知架构 · 全景知识与过程网络")}</text><text x="${width-38}" y="30" text-anchor="end" font-size="12" fill="#4a5e74">框架文档 ${esc(graph.frameworkUpdate.designCommit.slice(0,12))} · 接口复核 ${esc(graph.frameworkUpdate.implementationCommit.slice(0,12))}</text>`);
 let lx=38;for(const [kind,[english,chinese,color]] of Object.entries(graph.types)){output.push(`<rect x="${lx}" y="47" width="9" height="9" rx="2" fill="${color}"/><text x="${lx+15}" y="55" fill="#334155" font-size="12">${esc(chinese)}</text>`);lx+=chinese.length*12+43}
 if(topic){for(const column of layout.headings)output.push(`<text x="${column.x}" y="101" font-size="15" text-anchor="middle" font-weight="700" fill="#253b53">${esc(column.cn)}</text>`)}
 if(focused){for(const column of layout.focus.columns){output.push(`<text x="${column.x}" y="101" font-size="15" text-anchor="middle" font-weight="700" fill="#253b53">${esc(column.cn)}</text><text x="${column.x}" y="118" font-size="11" text-anchor="middle" fill="#52677d">${esc(column.en)}</text>`)}}
 for(const panel of panels){output.push(`<rect x="${panel.x}" y="${panel.y}" width="${panel.w}" height="${panel.h}" rx="13" fill="#ffffff" stroke="#d5dee8" stroke-width="1.3"/><rect x="${panel.x}" y="${panel.y}" width="${panel.w}" height="5" rx="2" fill="${graph.types[index.get(panel.id).type][2]}" opacity=".8"/>`)}
 const hierarchy=focused||topic?[]:graph.nodes.filter(n=>n.parent&&positions.has(n.id)&&positions.has(n.parent)).map(n=>({from:n.parent,to:n.id,kind:"hierarchy",label:"归属关系，仅表示职责或概念阅读组织；非计算依赖。"}));
 const realEdges=graph.edges.filter(e=>positions.has(e.from)&&positions.has(e.to)&&relationMatches(e,relationFilter)),visibleEdges=realEdges.filter(e=>topic?topicRelations.has(JSON.stringify([e.from,e.kind,e.to])):mode==="all"||(mode==="core"&&(tracePairs.has(e.from+"~"+e.to)||selected&&(e.from===selected||e.to===selected)))||(focused&&(e.from===selected||e.to===selected)));
 const parallelGroups=new Map(),parallelOffsets=new Map();for(const edge of visibleEdges){const key=[edge.from,edge.to].sort().join("~");if(!parallelGroups.has(key))parallelGroups.set(key,[]);parallelGroups.get(key).push(edge)}for(const group of parallelGroups.values()){for(let position=0;position<group.length;position++)parallelOffsets.set(group[position],Math.max(-17,Math.min(17,(position-(group.length-1)/2)*5.5)))}
 function geometry(edge){const first=positions.get(edge.from),second=positions.get(edge.to);const laneOffset=parallelOffsets.get(edge)||0,firstY=first.y+first.h/2+laneOffset,secondY=second.y+second.h/2+laneOffset,firstX=first.x+first.w/2,secondX=second.x+second.w/2;
 if(focused&&Math.abs(firstX-secondX)<90){const incoming=edge.to===selected,origin=incoming?first.x:first.x+first.w,target=incoming?second.x:second.x+second.w,bend=incoming?Math.min(first.x,second.x)-64-Math.abs(laneOffset):Math.max(first.x+first.w,second.x+second.w)+64+Math.abs(laneOffset);return `M ${origin} ${firstY} C ${bend} ${firstY}, ${bend} ${secondY}, ${target} ${secondY}`}
  if(edge.kind==="hierarchy"){if(first.group===second.group){const bend=Math.min(first.x,second.x)-8;return `M ${first.x} ${firstY} C ${bend} ${firstY}, ${bend} ${secondY}, ${second.x} ${secondY}`}return `M ${firstX} ${first.y+first.h} C ${firstX} ${first.y+first.h+30}, ${secondX} ${second.y-30}, ${secondX} ${second.y}`}
  if(first.group===second.group||Math.abs(firstX-secondX)<75){const bend=Math.max(first.x+first.w,second.x+second.w)+18+(edge.kind==="feedback"?8:0)+laneOffset;return `M ${first.x+first.w} ${firstY} C ${bend} ${firstY}, ${bend} ${secondY}, ${second.x+second.w} ${secondY}`}
  const forward=secondX>firstX,origin=forward?first.x+first.w:first.x,target=forward?second.x:second.x+second.w,span=Math.max(32,Math.abs(target-origin)*.42),sign=forward?1:-1;return `M ${origin} ${firstY} C ${origin+span*sign} ${firstY}, ${target-span*sign} ${secondY}, ${target} ${secondY}`
 }
 function renderEdge(edge){const type=edgeTypes[edge.kind],isTrace=tracePairs.has(edge.from+"~"+edge.to),isSelected=selected&&(edge.from===selected||edge.to===selected);const faded=selected&&!isSelected,opacity=edge.kind==="hierarchy"?(selected?(isSelected?.45:.08):.24):faded?.05:isSelected?.94:isTrace?.72:mode==="all"?.18:.65;const strokeWidth=edge.kind==="hierarchy"?1:isSelected?2.7:isTrace?1.8:1.15;output.push(`<path class="edge" ${interactive&&edge.kind!=="hierarchy"?'data-edge-index="'+edgeIds.get(edge)+'" tabindex="-1"':''} d="${geometry(edge)}" fill="none" stroke="${type[0]}" stroke-width="${strokeWidth}" opacity="${opacity}" ${type[2]?'stroke-dasharray="'+type[2]+'"':''} ${edge.kind==="hierarchy"?'':'marker-end="url(#Arrow'+edge.kind+')"' }><title>${esc(index.get(edge.from).cn+" → "+index.get(edge.to).cn+"｜"+type[1]+"："+edge.label)}</title></path>`)}
 for(const edge of hierarchy)renderEdge(edge);
 for(const edge of visibleEdges.filter(e=>!tracePairs.has(e.from+"~"+e.to)&&!(selected&&(e.from===selected||e.to===selected))))renderEdge(edge);
 for(const edge of visibleEdges.filter(e=>tracePairs.has(e.from+"~"+e.to)&&!(selected&&(e.from===selected||e.to===selected))))renderEdge(edge);
 if(selected)for(const edge of visibleEdges.filter(e=>e.from===selected||e.to===selected))renderEdge(edge);
 for(const [id,rect] of positions){const node=index.get(id),{x,y,w,h,chinese,english,header}=rect,kind=graph.types[node.type],color=kind[2],textColor=graph.nodeTextColors[node.type],matchesType=!selectedType||node.type===selectedType,isSelected=id===selected,dim=(selected&&!selectedNeighbors.has(id)&&!header)||(selectedType&&!matchesType&&!header);const childIds=children.get(id)||[],expanded=childIds.some(child=>included.has(child));const opacity=dim?.38:1;const radius=node.type==="concept"?13:node.type==="operation"?5:8;const outline=isSelected?"#12253b":color;const fill=header?color+"12":"#ffffff";
  output.push(`<g class="node" ${interactive?`data-node="${id}" role="button" tabindex="0" aria-label="${esc(node.cn+" · "+node.en)}"`:""} opacity="${opacity}"><title>${esc(node.cn+" · "+node.en+"\n"+kind[1]+"\n"+node.detail)}</title><rect class="nodeOutline" x="${x}" y="${y}" width="${w}" height="${h}" rx="${radius}" fill="${fill}" stroke="${outline}" stroke-width="${isSelected?3:header?1.9:1.05}"/><rect x="${x+1.5}" y="${y+6}" width="${header?5:4}" height="${h-12}" rx="2" fill="${color}"/>`);
  let lineY=y+18;for(const line of chinese){output.push(`<text class="nodeLabel" x="${x+13}" y="${lineY}" font-size="${header?15:14}" font-weight="${header?700:600}" fill="${textColor}">${esc(line)}</text>`);lineY+=17}
  for(const line of english){output.push(`<text class="nodeLabel" x="${x+13}" y="${lineY-2}" font-size="10.6" fill="${textColor}">${esc(line)}</text>`);lineY+=12}
  if(interactive&&!focused&&!topic&&childIds.length&&id!==graph.root){output.push(`<g class="expandControl" data-expand="${id}" role="button" aria-label="${expanded?"折叠":"展开"} ${esc(node.cn)}"><rect x="${x+w-23}" y="${y+5}" width="17" height="17" rx="4" fill="#eef2f7" stroke="#cbd5e1"/><text x="${x+w-14.5}" y="${y+17.5}" font-size="14" text-anchor="middle" fill="#405064">${expanded?"−":"+"}</text></g>`)}
  output.push("</g>")
 }
 if(layout.strip){
  for(const card of layout.strip.cards){
   const {topic:subject,x,y,w,h,lines}=card;
   const opener=interactive?`<g data-topic="${esc(subject.id)}" tabindex="0" role="button" aria-label="${esc(subject.cn)}" style="cursor:pointer">`:`<a href="${esc(subject.sources[0].url)}">`;
   output.push(opener+`<title>${esc(subject.en+" · "+subject.cn+"\n"+subject.evidence+"\n"+subject.open)}</title><rect x="${x}" y="${y}" width="${w}" height="${h}" rx="7" fill="#f0f5f8" stroke="#b5c7d4"/><text x="${x+12}" y="${y+18}" fill="#244b66" font-size="14" font-weight="700">${esc(subject.cn)}</text>`);
   lines.forEach((line,number)=>output.push(`<text x="${x+12}" y="${y+36+number*14}" fill="#3e5263" font-size="12">${esc(line)}</text>`));
   output.push(interactive?"</g>":"</a>");
  }
 }
 let ex=38,legendY=height-76;for(const [kind,[color,label,dash]] of Object.entries(edgeTypes)){if((focused||topic)&&kind==="hierarchy"||topic&&!visibleEdges.some(edge=>edge.kind===kind))continue;const itemWidth=label.length*12+64;if(ex+itemWidth>width-38){ex=38;legendY+=23}output.push(`<line x1="${ex}" y1="${legendY}" x2="${ex+25}" y2="${legendY}" stroke="${color}" stroke-width="2" ${dash?'stroke-dasharray="'+dash+'"':''} ${kind==="hierarchy"?"":'marker-end="url(#Arrow'+kind+')"'}/><text x="${ex+32}" y="${legendY+4}" font-size="12" fill="#334155">${esc(label)}</text>`);ex+=itemWidth}
 output.push(`<text x="38" y="${height-25}" font-size="12" fill="#56677a">完整模型：${graph.counts.nodeCount} 个节点 · ${graph.counts.edgeCount} 条语义关系 · ${graph.counts.hierarchyLinks} 条归属关系。当前可见：${positions.size} 节点，${visibleEdges.length} 条语义关系。图形计数只核对设计结构。实现和使用证据请查看离线网页中的审查专题。</text></svg>`);
 return {markup:output.join("\n"),layout,visibleEdges:visibleEdges.length}
}

function boot(graph){const {index,children}=graphIndex(graph);let included=overviewIds(graph),selected=null,selectedType="",mode="core",relationFilter="all",activeEdge=null,camera=null,current=null,drag=null;
 const host=document.getElementById("canvas"),status=document.getElementById("status"),detail=document.getElementById("detail"),search=document.getElementById("search"),matches=document.getElementById("matches"),edgeMode=document.getElementById("edgeMode"),typeMode=document.getElementById("typeMode"),groupList=document.getElementById("groupList"),relationMode=document.getElementById("relationMode"),focusButton=document.getElementById("focusRelations"),locateButton=document.getElementById("locateInGraph");
 const topicSelect=document.getElementById("reviewTopic");
 let topic=null;
 const esc=escapeMarkup,allIds=()=>new Set(graph.nodes.map(node=>node.id));const labels=Object.fromEntries(Object.entries(graph.relationKinds).map(([key,definition])=>[key,definition.cn]));const kindOrder=Object.keys(graph.relationKinds);const edgeIndex=new Map(graph.edges.map((edge,index)=>[edge,index]));
 function reveal(id){included.add(id);let node=index.get(id);while(node&&node.parent){included.add(node.parent);node=index.get(node.parent)}}
 function applyCamera(){const svg=host.querySelector("svg");if(svg&&camera)svg.setAttribute("viewBox",[camera.x,camera.y,camera.w,camera.h].join(" "))}
 function fit(){const {width,height}=current.layout;camera={x:0,y:0,w:width,h:height};applyCamera()}
 function focusNode(id){const rect=current.layout.positions.get(id);if(!rect)return;const aspect=Math.max(.5,host.clientWidth/Math.max(1,host.clientHeight)),width=Math.max(680,rect.w*2.25),height=width/aspect;camera={x:rect.x+rect.w/2-width/2,y:rect.y+rect.h/2-height/2,w:width,h:height};applyCamera()}
 function render({refit=false,focus=null}={}){if(mode!=="topic"){topic=null;topicSelect.value=""}current=graphSvg(graph,included,{interactive:true,selected,selectedType,mode,relationFilter,topic});host.innerHTML=current.markup;const svg=host.querySelector("svg");svg.style.width="100%";svg.style.height="100%";if(refit||!camera)fit();else applyCamera();if(focus)focusNode(focus);const directCount=selected?graph.edges.filter(edge=>edge.from===selected||edge.to===selected).length:0;status.textContent="可见 "+current.layout.positions.size+" / "+graph.counts.nodeCount+" 节点 · "+current.visibleEdges+" / "+graph.counts.edgeCount+" 显式关系 · "+(mode==="core"?"核心闭环":mode==="all"?"全部可见关系":topic?topic.cn:"一跳关系焦点")+(selected?" · 焦点总关系 "+directCount+" 条":"")+(relationFilter!=="all"?" · 已筛选关系类型":"");focusButton.disabled=!selected;locateButton.disabled=!selected;if(activeEdge!==null){const path=host.querySelector('[data-edge-index="'+activeEdge+'"]');if(path)path.classList.add("edgeSelected")}renderDetail()}
 function revealAdjacent(id){reveal(id);for(const edge of graph.edges){if(edge.from===id)reveal(edge.to);if(edge.to===id)reveal(edge.from)}}
 function selectNode(id,focus=false){if(!index.has(id))return;selected=id;activeEdge=null;relationFilter="all";relationMode.value=relationFilter;selectedType="";typeMode.value="";revealAdjacent(id);mode="selected";edgeMode.value=mode;render({refit:true})}
 function chooseEdge(number){if(!Number.isInteger(number)||!graph.edges[number])return;activeEdge=number;for(const path of host.querySelectorAll(".edgeSelected"))path.classList.remove("edgeSelected");const path=host.querySelector('[data-edge-index="'+number+'"]');if(path)path.classList.add("edgeSelected");renderDetail()}
 function linkButton(id,body){return `<button class="nodeLink" data-select="${id}">${body}</button>`}

 function sourceLinks(sources){
  return '<ul class="sources">'+sources.map(source=>`<li><a href="${esc(source.url)}" target="_blank" rel="noopener noreferrer">${esc(source.label)}</a></li>`).join("")+"</ul>";
 }
 function showTopic(id){
  topic=graph.review.topics.find(candidate=>candidate.id===id)||null;
  topicSelect.value=topic?topic.id:"";
  selected=null;activeEdge=null;selectedType="";typeMode.value="";
  relationFilter="all";relationMode.value=relationFilter;
  mode=topic?"topic":"core";edgeMode.value=mode;
  if(!topic)included=overviewIds(graph);
  render({refit:true});
 }
 function topicDescription(){
  const relations=topic.relations.map(([from,kind,to])=>graph.edges.find(edge=>edge.from===from&&edge.kind===kind&&edge.to===to)).filter(edge=>relationMatches(edge,relationFilter));
  const relationButtons=relations.map(edge=>`<button class="nodeLink" data-inspect-edge="${edgeIndex.get(edge)}"><small>关系 ${edgeIndex.get(edge)+1} · ${esc(labels[edge.kind])}</small>${esc(index.get(edge.from).cn)} → ${esc(index.get(edge.to).cn)}</button>`).join("");
  return `<h2>${esc(topic.cn)}</h2><p class="english">${esc(topic.en)}</p><p>${esc(topic.finding)}</p><h3>源码与审查记录</h3><p>${esc(topic.evidence)}</p><h3>还需怎样的证据</h3><p>${esc(topic.open)}</p><h3>固定版本来源</h3>${sourceLinks(topic.sources)}<h3>图中关系（${relations.length}）</h3>${relationButtons||'<p class="muted">此专题没有该类型的关系。</p>'}`;
 }
 function renderDetail(){
  if(!selected&&activeEdge===null){
   detail.innerHTML=topic?topicDescription():`<h2>三轮审查</h2><p>选择一个问题，查看图上的实际关系、源码依据和仍需验证的环节。</p>${graph.review.topics.map(item=>`<button class="nodeLink" data-topic="${esc(item.id)}">${esc(item.cn)}</button>`).join("")}<h3>阅读全图</h3><p>选节点查看全部一跳关系，选连线查看含义与来源。结构连通性、普通入口的静态调用和真实交互的控制证据分别核查。</p>`;return
  }
  let html="";
  if(activeEdge!==null){
   const edge=graph.edges[activeEdge],definition=graph.relationKinds[edge.kind],from=index.get(edge.from),to=index.get(edge.to);
   html+=`<section class="relationshipCard"><div class="typeLabel" style="color:${definition.color}">关系 ${activeEdge+1} · ${esc(definition.cn)} · ${esc(definition.en)}</div><h3>来源节点 → 目标节点</h3>${linkButton(from.id,esc(from.cn)+"<small>"+esc(from.en)+"</small>")}<div class="directionArrow">↓</div>${linkButton(to.id,esc(to.cn)+"<small>"+esc(to.en)+"</small>")}<p><strong>关系内容：</strong>${esc(edge.label)}</p><p class="muted"><strong>关系类型：</strong>${esc(definition.meaning)}</p><p class="muted"><strong>来源：</strong>${esc(edge.source)}</p></section>`;
  }
  if(activeEdge!==null&&graph.edges[activeEdge].auditReference){
   html+='<h3>关系依据</h3>'+sourceLinks([graph.edges[activeEdge].auditReference]);
  }
  if(!selected){detail.innerHTML=html+(topic?topicDescription():"");return}
  const node=index.get(selected),kind=graph.types[node.type],parent=index.get(node.parent),descendants=children.get(selected)||[],incoming=graph.edges.filter(edge=>edge.to===selected),outgoing=graph.edges.filter(edge=>edge.from===selected);
  const actualInputs=incoming.filter(edge=>edge.kind==="input").length,actualOutputs=outgoing.filter(edge=>edge.kind==="output").length;
  html+=`<div class="typeLabel" style="color:${kind[2]}">${esc(kind[1])} · ${esc(kind[0])}</div><h2>${esc(node.cn)}</h2><p class="english">${esc(node.en)}</p><p class="identifier">${esc(node.id)}</p><p>${esc(node.detail)}</p><p class="muted">来源：${esc(node.source)}</p><div class="relationCounts"><div><strong>${incoming.length}</strong><small>全部流入</small></div><div><strong>${outgoing.length}</strong><small>全部流出</small></div><div><strong>${actualInputs}</strong><small>实际输入</small></div><div><strong>${actualOutputs}</strong><small>实际输出</small></div></div>`;
  if(node.implementationReview){
   const review=node.implementationReview;
   html+=`<section class="implementation"><h3>操作的源码审阅</h3><p>${esc(review.summary)}</p><p class="muted">审阅基准 ${esc(review.baseline)}</p>${sourceLinks(review.references)}</section>`;
  }
  if(node.type!=="operation")html+='<p class="muted">非计算操作节点可能只有定义、证据、约束或职责接口，不强行要求虚构运行时输入输出。上述全部关系不含阅读归属。</p>';
  if(parent)html+=`<h3>阅读归属（不计入关系完整性）</h3>${linkButton(parent.id,esc(parent.cn)+" · "+esc(parent.en))}`;
  function edgeList(list,isIncoming){
   const filtered=list.filter(edge=>relationMatches(edge,relationFilter));if(!filtered.length)return '<p class="muted">当前筛选下无此方向关系；全部关系总数见上方。</p>';
   return kindOrder.map(key=>{const group=filtered.filter(edge=>edge.kind===key);if(!group.length)return "";const definition=graph.relationKinds[key];return `<h4 style="color:${definition.color}">${esc(definition.cn)}（${group.length}）</h4>`+group.map(edge=>{
    const other=index.get(isIncoming?edge.from:edge.to),button=linkButton(other.id,`<span class="relationLabel" style="color:${definition.color}">${esc(definition.cn)} · ${esc(definition.en)}</span><strong>${esc(other.cn)}</strong><small>${esc(other.en)}</small><span>${esc(edge.label)}</span>`);
    return `<div class="relationItem">${button}<button class="inspectEdge" data-inspect-edge="${edgeIndex.get(edge)}">查看这条关系</button></div>`;
   }).join("")}).join("")
  }
  html+=`<h3>流入／关联来源（${incoming.filter(edge=>relationMatches(edge,relationFilter)).length} / ${incoming.length}）</h3>${edgeList(incoming,true)}<h3>流出／消费者与约束对象（${outgoing.filter(edge=>relationMatches(edge,relationFilter)).length} / ${outgoing.length}）</h3>${edgeList(outgoing,false)}`;
  if(descendants.length)html+=`<details class="navigation"><summary>包含的阅读内容（${descendants.length}，不计入实际数据流）</summary>${descendants.map(id=>linkButton(id,esc(index.get(id).cn)+"<small>"+esc(index.get(id).en)+"</small>")).join("")}</details>`;
  detail.innerHTML=html;
 }
 function searchNodes(){const query=search.value.trim().toLowerCase();if(!query){matches.innerHTML="";return []}const edgeNumber=/^#?([0-9]+)$/.exec(query);
  if(edgeNumber){
   const number=Number(edgeNumber[1])-1,edge=graph.edges[number];
   matches.innerHTML=edge?`<button class="nodeLink" data-inspect-edge="${number}"><small>关系 ${number+1} · ${esc(labels[edge.kind])}</small>${esc(index.get(edge.from).cn)} → ${esc(index.get(edge.to).cn)}</button>`:'<div class="muted">没有这个关系编号。</div>';
   return edge?[{edgeNumber:number}]:[];
  }
  const result=graph.nodes.filter(node=>(node.cn+" "+node.en+" "+node.id).toLowerCase().includes(query));matches.innerHTML=`<div class="muted">${result.length} 个匹配</div>`+result.slice(0,24).map(node=>linkButton(node.id,`<strong>${esc(node.cn)}</strong><small>${esc(node.en)}</small>`)).join("");return result}
 function toggleChildren(id){const kids=children.get(id)||[];if(kids.some(child=>included.has(child))){function removeDesc(parent){for(const child of children.get(parent)||[]){included.delete(child);removeDesc(child)}}removeDesc(id);if(selected&&!included.has(selected))selected=id}else for(const child of kids)included.add(child);render({focus:id})}
 function zoom(factor,clientX=null,clientY=null){if(!camera)return;const rect=host.getBoundingClientRect(),svg=host.querySelector("svg"),matrix=svg.getScreenCTM();let centerX=camera.x+camera.w/2,centerY=camera.y+camera.h/2;if(matrix&&clientX!==null){const p=svg.createSVGPoint();p.x=clientX;p.y=clientY;const position=p.matrixTransform(matrix.inverse());centerX=position.x;centerY=position.y}const nextW=Math.min(current.layout.width*5,Math.max(180,camera.w*factor)),actual=nextW/camera.w;camera={x:centerX+(camera.x-centerX)*actual,y:centerY+(camera.y-centerY)*actual,w:nextW,h:camera.h*actual};applyCamera()}
 host.addEventListener("wheel",event=>{event.preventDefault();zoom(Math.exp(Math.max(-160,Math.min(160,event.deltaY))*.002),event.clientX,event.clientY)},{passive:false});
 host.addEventListener("pointerdown",event=>{if(event.target.closest("[data-topic]")||event.target.closest("[data-node]")||event.target.closest("[data-edge-index]")||event.button!==0)return;const svg=host.querySelector("svg"),matrix=svg.getScreenCTM();if(!matrix)return;drag={id:event.pointerId,x:event.clientX,y:event.clientY,scaleX:1/matrix.a,scaleY:1/matrix.d,camera:{...camera}};host.setPointerCapture(event.pointerId);host.classList.add("dragging")});
 host.addEventListener("pointermove",event=>{if(!drag||drag.id!==event.pointerId)return;camera={...drag.camera,x:drag.camera.x-(event.clientX-drag.x)*drag.scaleX,y:drag.camera.y-(event.clientY-drag.y)*drag.scaleY};applyCamera()});
 function stopDrag(){drag=null;host.classList.remove("dragging")}host.addEventListener("pointerup",stopDrag);host.addEventListener("pointercancel",stopDrag);
 host.addEventListener("click",event=>{const subject=event.target.closest("[data-topic]");if(subject){showTopic(subject.dataset.topic);return}const expand=event.target.closest("[data-expand]");if(expand){toggleChildren(expand.dataset.expand);return}const relation=event.target.closest("[data-edge-index]");if(relation){chooseEdge(Number(relation.dataset.edgeIndex));return}const node=event.target.closest("[data-node]");if(node)selectNode(node.dataset.node)});
 host.addEventListener("keydown",event=>{const subject=event.target.closest("[data-topic]");if(subject&&(event.key==="Enter"||event.key===" ")){event.preventDefault();showTopic(subject.dataset.topic);return}if((event.key==="Enter"||event.key===" ")&&event.target.closest("[data-node]")){event.preventDefault();selectNode(event.target.closest("[data-node]").dataset.node)}});
 for(const element of [detail,matches,groupList])element.addEventListener("click",event=>{const topicButton=event.target.closest("[data-topic]");if(topicButton){showTopic(topicButton.dataset.topic);return}const inspect=event.target.closest("[data-inspect-edge]");if(inspect){
   const number=Number(inspect.dataset.inspectEdge);
   if(element===matches){selectNode(graph.edges[number].from);matches.innerHTML="";search.value=""}
   chooseEdge(number);return
  }const button=event.target.closest("[data-select]");if(button){selectNode(button.dataset.select,true);if(element===matches){matches.innerHTML="";search.value=""}}});
 topicSelect.addEventListener("change",()=>showTopic(topicSelect.value));
 groupList.innerHTML=graph.groupKeys.map(id=>linkButton(id,esc(index.get(id).cn))).join("");
 document.getElementById("overview").addEventListener("click",()=>{included=overviewIds(graph);selected=null;activeEdge=null;selectedType="";typeMode.value="";relationFilter="all";relationMode.value=relationFilter;mode="core";edgeMode.value=mode;render({refit:true})});
 document.getElementById("expandAll").addEventListener("click",()=>{included=allIds();mode="all";edgeMode.value=mode;selected=null;activeEdge=null;selectedType="";typeMode.value="";relationFilter="all";relationMode.value=relationFilter;render({refit:true})});
 focusButton.addEventListener("click",()=>{if(selected){mode="selected";edgeMode.value=mode;activeEdge=null;revealAdjacent(selected);render({refit:true})}});
 locateButton.addEventListener("click",()=>{if(selected){mode="core";edgeMode.value=mode;activeEdge=null;revealAdjacent(selected);render({focus:selected})}});
 document.getElementById("fit").addEventListener("click",fit);
 document.getElementById("zoomIn").addEventListener("click",()=>zoom(.8));
 document.getElementById("zoomOut").addEventListener("click",()=>zoom(1.25));
 document.getElementById("clear").addEventListener("click",()=>{selected=null;activeEdge=null;selectedType="";typeMode.value="";relationFilter="all";relationMode.value=relationFilter;if(mode==="selected"){mode="core";edgeMode.value=mode}render({refit:true})});
 document.getElementById("export").addEventListener("click",()=>{const text=graphSvg(graph,allIds(),{mode:"all"}).markup,url=URL.createObjectURL(new Blob([text],{type:"image/svg+xml;charset=utf-8"}));const a=document.createElement("a");a.href=url;a.download="统一认知架构全景脑图.svg";document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000)});
 edgeMode.addEventListener("change",()=>{if(edgeMode.value==="selected"&&!selected){edgeMode.value=mode;status.textContent="请先选择一个节点，再查看其全部直接关系。";return}mode=edgeMode.value;activeEdge=null;if(selected)revealAdjacent(selected);render({refit:true})});typeMode.addEventListener("change",()=>{selectedType=typeMode.value;render()});
 relationMode.addEventListener("change",()=>{relationFilter=relationMode.value;activeEdge=null;render({refit:mode==="selected"})});
 search.addEventListener("input",searchNodes);search.addEventListener("keydown",event=>{if(event.key==="Enter"){const first=searchNodes()[0];if(first){if(Number.isInteger(first.edgeNumber)){selectNode(graph.edges[first.edgeNumber].from);chooseEdge(first.edgeNumber)}else selectNode(first.id);matches.innerHTML="";search.value=""}}});
 showTopic(graph.review.topics[0].id)
}

function makeHtml(graph){const data=JSON.stringify(graph).replace(/</g,"\\u003c");const functions=[escapeMarkup,wrapWords,graphIndex,overviewIds,reviewStrip,layoutGraph,relationMatches,focusLayoutGraph,reviewLayout,graphSvg,boot].map(fn=>fn.toString()).join("\n\n");const options=Object.entries(graph.types).map(([type,[en,cn]])=>`<option value="${type}">${escapeMarkup(cn)}</option>`).join("");const relationOptions=Object.entries(graph.relationKinds).map(([key,definition])=>`<option value="${key}">${escapeMarkup(definition.cn)}</option>`).join("");return `<!doctype html>
<html lang="zh-Hans"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${escapeMarkup(graph.title)}</title><style>
*{box-sizing:border-box}body{margin:0;font:14px/1.55 "Noto Sans CJK SC","Microsoft YaHei","PingFang SC",system-ui,sans-serif;color:#23354a;background:#f5f7fa}header{background:white;border-bottom:1px solid #dce4ed;padding:12px 18px}h1{margin:0;font-size:19px;color:#152940;letter-spacing:.02em}.subtitle{margin-top:3px;color:#62758a;font-size:12px}.toolbar{display:flex;flex-wrap:wrap;gap:7px;align-items:center;margin-top:10px}button,select,input{font:inherit;color:inherit}button,select{border:1px solid #cbd5e1;background:#fff;border-radius:5px;padding:6px 9px}button{cursor:pointer}button:hover{background:#eaf1f7;border-color:#9eb1c4}button.primary{background:#243e5a;color:#fff;border-color:#243e5a}button.primary:hover{background:#395775}select{max-width:180px}.workspace{display:grid;grid-template-columns:minmax(0,1fr) 395px;height:calc(100dvh - 126px);min-height:470px}.mapArea{display:flex;min-width:0;min-height:0;flex-direction:column}.canvas{background:#f5f7fa;flex:1;min-height:0;overflow:hidden;touch-action:none;cursor:grab}.canvas.dragging{cursor:grabbing}.mapStatus{font-size:12px;padding:5px 12px;border-top:1px solid #dce4ed;background:#fff;color:#54677b}aside{overflow:auto;background:white;border-left:1px solid #dce4ed;padding:12px 14px}.search{width:100%;border:1px solid #b8c7d7;border-radius:5px;padding:8px 10px}.results{max-height:240px;overflow:auto}.nodeLink{display:block;width:100%;text-align:left;margin:4px 0;padding:7px 9px;border:1px solid #e0e6ed;background:#f8fafc;border-radius:5px;line-height:1.45;overflow-wrap:anywhere}.nodeLink strong,.nodeLink small,.nodeLink span{display:block}.nodeLink small{font-size:11px;color:#52697f}.nodeLink .relationLabel{font-size:11px;color:#42638a}.nodeLink span{font-size:12px}.muted{color:#6b7e91;font-size:12px}h2{font-size:17px;margin:6px 0}h3{font-size:13px;margin:14px 0 5px;color:#334c64}p{margin:6px 0 10px}.english{color:#4e6379}.identifier{font-size:11px;color:#5e7081;overflow-wrap:anywhere;background:#f4f6f9;padding:6px;border-radius:4px}.typeLabel{font-size:11px;font-weight:700;margin-top:10px}.relationCounts{display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin:10px 0}.relationCounts div{background:#f3f6fa;border:1px solid #dce4ed;border-radius:6px;text-align:center;padding:6px 3px}.relationCounts strong,.relationCounts small{display:block}.relationCounts strong{font-size:17px}.relationCounts small{font-size:10px;color:#53697f}h4{font-size:12px;margin:12px 0 5px}.relationshipCard{padding:10px;border:1px solid #bccbd9;border-radius:7px;background:#f6f9fc;margin:6px 0 14px}.directionArrow{text-align:center;color:#53697f;font-size:18px;line-height:1}.relationItem{position:relative;margin-bottom:7px}.inspectEdge{display:block;margin:0 0 7px auto;padding:3px 7px;font-size:11px}.nodeLink .relationLabel{font-weight:600}button:disabled{opacity:.45;cursor:not-allowed}.navigation{margin-top:12px;border-top:1px solid #e1e8ee;padding-top:10px}.navigation .nodeLink{display:inline-block;width:auto;font-size:11px;padding:5px 6px;margin:2px}details summary{cursor:pointer;color:#425a73;font-size:13px;font-weight:600}@media(max-width:830px){.workspace{display:flex;flex-direction:column;height:auto;min-height:0}.mapArea{height:66vh}aside{height:48vh;border-top:1px solid #dce4ed;border-left:0}.toolbar{gap:5px}.toolbar button,.toolbar select{font-size:12px}.subtitle{font-size:11px}}
.sources{padding-left:20px;overflow-wrap:anywhere}.sources a{color:#255c82;text-underline-offset:2px}.sources li+li{margin-top:5px}.implementation{border-left:3px solid #819bab;padding:0 12px}.implementation .muted{overflow-wrap:anywhere}#reviewTopic{font-weight:600;max-width:24em;color:#244f70;border-color:#86a5bd}
@media(min-width:831px){body{height:100vh;height:100dvh;display:flex;flex-direction:column}header{flex:none}.workspace{flex:1;min-height:0;height:auto}}
@media(pointer:coarse){button,select,.nodeLink{min-height:40px}}
</style></head><body><header><h1>${escapeMarkup(graph.title)}</h1><div class="subtitle">单一关系网络 · ${graph.counts.nodeCount} 节点 / ${graph.counts.edgeCount} 条设计关系 / ${graph.counts.hierarchyLinks} 条阅读归属 · 框架文档 ${graph.frameworkUpdate.designCommit.slice(0,12)} · 接口复核 ${graph.frameworkUpdate.implementationCommit.slice(0,12)}</div><div class="toolbar"><button class="primary" id="overview">核心闭环总览</button><select id="reviewTopic" aria-label="选择架构审查专题"><option value="">选择审查专题</option>${graph.review.topics.map(item=>`<option value="${escapeMarkup(item.id)}">${escapeMarkup(item.cn)}</option>`).join("")}</select><button id="expandAll">展开完整全图</button><select id="edgeMode" aria-label="关系显示"><option value="core">核心闭环关系</option><option value="all">全部可见关系</option><option value="selected">一跳关系焦点</option><option value="topic" disabled>审查专题关系</option></select><select id="relationMode" aria-label="显式关系类型"><option value="all">全部关系类型</option><option value="dataflow">仅实际输入和输出</option>${relationOptions}</select><button id="focusRelations" disabled>聚焦全部邻接</button><button id="locateInGraph" disabled>全图定位</button><select id="typeMode" aria-label="节点类型强调"><option value="">所有节点类型</option>${options}</select><button id="fit">适应全图</button><button id="zoomIn" aria-label="放大">放大 ＋</button><button id="zoomOut" aria-label="缩小">缩小 −</button><button id="clear">清除选中</button><button id="export">导出完整 SVG</button></div></header><noscript>请打开同目录的<a href="./统一认知架构全景脑图.svg">完整静态脑图</a>。</noscript><main class="workspace"><section class="mapArea"><div id="canvas" class="canvas" aria-label="可拖动和缩放的统一认知架构脑图"></div><div id="status" class="mapStatus" aria-live="polite"></div></section><aside><input type="search" id="search" class="search" placeholder="搜索中文、英文、标识或关系编号" aria-label="搜索节点或关系编号"><div class="results" id="matches"></div><details class="navigation"><summary>${graph.groupKeys.length} 个阅读分区</summary><div id="groupList"></div></details><div id="detail"></div></aside></main><script id="graphData" type="application/json">${data}</script><script>${functions}\nboot(JSON.parse(document.getElementById("graphData").textContent));</script></body></html>`}

function validateNodeLabelColors(graph,rendered){
 const {index}=graphIndex(graph),expected=[];
 for(const [id,rect] of rendered.layout.positions){const color=graph.nodeTextColors[index.get(id).type];for(let line=0;line<rect.chinese.length+rect.english.length;line++)expected.push(color)}
 const actual=[...rendered.markup.matchAll(/<text class="nodeLabel"[^>]*fill="([^"]+)">/g)].map(match=>match[1]);
 if(actual.length!==expected.length||actual.some((color,index)=>color!==expected[index]))throw Error("Chinese/English node text palette mismatch");
 return actual.length;
}

function validateRenderedLayouts(graph){
 const allIds=new Set(graph.nodes.map(node=>node.id)),overview=overviewIds(graph);
 const complete=graphSvg(graph,allIds,{mode:"all"}),core=graphSvg(graph,overview,{mode:"core"});
 function check(layout,expectedCount){const positions=[...layout.positions.values()];if(positions.length!==expectedCount)throw Error("missing layout nodes");for(const rect of positions)if(rect.x<0||rect.y<0||rect.x+rect.w>layout.width||rect.y+rect.h>layout.height)throw Error("node out of layout bounds "+rect.id);for(let firstIndex=0;firstIndex<positions.length;firstIndex++)for(let secondIndex=firstIndex+1;secondIndex<positions.length;secondIndex++){const first=positions[firstIndex],second=positions[secondIndex];if(first.x<second.x+second.w&&second.x<first.x+first.w&&first.y<second.y+second.h&&second.y<first.y+first.h)throw Error("node rectangles overlap "+first.id+" "+second.id)}}
 check(complete.layout,graph.nodes.length);check(core.layout,overview.size);const completeColoredLines=validateNodeLabelColors(graph,complete);validateNodeLabelColors(graph,core);if(complete.visibleEdges!==graph.edges.length)throw Error("complete graph omitted semantic edges");
 const filters=["all","dataflow",...Object.keys(graph.relationKinds)];let focusCount=0,filterCount=0,maxFocusNodes=0,reviewFilterCount=0;
 for(const topic of graph.review.topics){
  const nodeCount=topic.columns.reduce((sum,column)=>sum+column.nodes.length,0);
  for(const filter of filters){
   const view=graphSvg(graph,allIds,{topic,mode:"topic",interactive:true,relationFilter:filter});
   const edgeIndexes=topic.relations.filter(relation=>relationMatches({kind:relation[1]},filter)).map(([from,kind,to])=>graph.edges.findIndex(edge=>edge.from===from&&edge.kind===kind&&edge.to===to));
   const renderedIndexes=[...view.markup.matchAll(/data-edge-index="(\d+)"/g)].map(match=>Number(match[1]));
   if(view.visibleEdges!==edgeIndexes.length||renderedIndexes.length!==edgeIndexes.length||edgeIndexes.some(index=>!renderedIndexes.includes(index)))throw Error("review renderer omitted typed relation "+topic.id+" "+filter);
   check(view.layout,nodeCount);
   validateNodeLabelColors(graph,view);
   reviewFilterCount++;
  }
 }
 for(const node of graph.nodes){for(const filter of filters){const incident=graph.edges.filter(edge=>relationMatches(edge,filter)&&(edge.from===node.id||edge.to===node.id)),neighbors=new Set([node.id]);for(const edge of incident){neighbors.add(edge.from);neighbors.add(edge.to)}const layout=focusLayoutGraph(graph,node.id,filter);check(layout,neighbors.size);if(layout.focus.incident!==incident.length||[...neighbors].some(id=>!layout.positions.has(id)))throw Error("focus layout missing endpoint "+node.id+" "+filter);if(filter==="all"){const rendered=graphSvg(graph,new Set([node.id]),{mode:"selected",selected:node.id,interactive:true,relationFilter:filter});if(rendered.visibleEdges!==incident.length||rendered.layout.positions.size!==neighbors.size||(rendered.markup.match(/data-edge-index=/g)||[]).length!==incident.length)throw Error("focus renderer omitted relation "+node.id);validateNodeLabelColors(graph,rendered);focusCount++;maxFocusNodes=Math.max(maxFocusNodes,neighbors.size)}filterCount++}}
 return {complete,reviewFilterCount,overviewNodes:core.layout.positions.size,overviewRelations:core.visibleEdges,focusCount,filterCount,maxFocusNodes,completeColoredLines};
}

const graph = JSON.parse(readFileSync(new URL("./graph-data.json", import.meta.url), "utf8"));
const update = graph.frameworkUpdate;
for (const [items, length, expectedHash] of [
 [graph.nodes, update.originalNodes, update.originalNodeDigest],
 [graph.edges, update.originalEdges, update.originalEdgeDigest]
]) {
 const hash = createHash("sha256").update(JSON.stringify(items.slice(0, length))).digest("hex");
 if (hash !== expectedHash) throw Error("历史节点或边登记顺序、载荷已变更");
}
checkFramework(graph);
const relationIntegrity = validateGraphRelations(graph);
validateReview(graph);
const layoutIntegrity = validateRenderedLayouts(graph);
// The three views share the same checked graph and audit provenance.
writeFileSync(new URL("./阅读新版脑图.md",import.meta.url),makeFrameworkGuide(graph));
const markdown=makeMarkdown(graph);
const volumes=makeRelationVolumes(graph);
for(const [name,contents] of volumes)writeFileSync(new URL(name,import.meta.url),contents);
writeFileSync(new URL("./00-统一认知架构全景脑图.md", import.meta.url), markdown);
writeFileSync(new URL("./统一认知架构全景脑图.html", import.meta.url), enhanceHtml(makeHtml(graph),frameworkAdditions(graph),graph));
writeFileSync(new URL("./统一认知架构全景脑图.svg", import.meta.url), layoutIntegrity.complete.markup);
console.log(JSON.stringify({relationIntegrity, layoutIntegrity:{reviewFilterCount:layoutIntegrity.reviewFilterCount,completeNodes:layoutIntegrity.complete.layout.positions.size,completeRelations:layoutIntegrity.complete.visibleEdges,overviewNodes:layoutIntegrity.overviewNodes,overviewRelations:layoutIntegrity.overviewRelations,focusCount:layoutIntegrity.focusCount,filterCount:layoutIntegrity.filterCount,maxFocusNodes:layoutIntegrity.maxFocusNodes,completeColoredLines:layoutIntegrity.completeColoredLines}},null,2));
