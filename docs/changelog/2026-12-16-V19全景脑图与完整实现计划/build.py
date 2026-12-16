"""从原图、迁移清单和实现计划生成完全离线的单文件阅读器。仅使用标准库。"""
from pathlib import Path
import re,json,html,sys,hashlib

here=Path(__file__).resolve().parent
history=here.parent
def read(p): return Path(p).read_text(encoding="utf-8")
raw_path=history/"2026-12-07-统一认知架构全景脑图升级/graph-data.json"
mapped_path=history/"2026-12-16-V19统一认知架构重整与脑图底稿/07-旧图全量映射与新增关系.json"
plan_path=here/"00-V19最新完整实现计划.md"
if len(sys.argv)==4: raw_path,mapped_path,plan_path=sys.argv[1:]
raw=json.loads(read(raw_path))
mapped=json.loads(read(mapped_path))
nodes=[None]
operations={op[0]:op[1:] for op in mapped['operations']}
interfaces={op[0]:op[1:] for op in mapped['interfaces']}
for num,identity,zh,kind,parent,owner,rule in mapped['originalNodes']:
    n=raw['nodes'][num-1]
    assert num==len(nodes) and identity==n['id'] and zh==n['cn'] and n['type']==kind
    item=dict(i=num,en=n['en'],cn=zh,id=identity,k=kind,p=parent,o=owner,r=rule,d=n['detail'])
    if num in operations: item['op']=operations[num]
    if num in interfaces:
        item['contract']=interfaces[num]
        item['spec']={k:n['interface'][k] for k in ('inputs','outputs','algorithm','check')}
    nodes.append(item)
for num,identity,en,zh,owner,operation,status,meaning in mapped['proposedInterfaces']:
    assert num==len(nodes) and nodes[operation]['o']==owner
    nodes.append(dict(i=num,id=identity,en=en,cn=zh,k="proposed",p=operation,o=owner,r=status,d=meaning))
assert len({n['id'] for n in nodes[1:]})==360 and len(operations)==59 and len(interfaces)==20
edges=[]
for idx,f,t,kind,rule,book,line in mapped['originalEdges']:
    e=raw['edges'][idx-1]
    assert idx==len(edges)+1 and [nodes[f]['id'],nodes[t]['id'],kind]==[e['from'],e['to'],e['kind']]
    edges.append([f,t,kind,e['label'],rule,book,line])
legacy_count=len(edges)
for f,t,kind,label in mapped['proposedRelations']:
    assert max(f,t)>330 and nodes[f] and nodes[t]
    edges.append([f,t,kind,label,'建议交付，待独立核验'])
assert (legacy_count,len(edges))==(1436,1541)
assert len(set(tuple(e[:3]) for e in edges))==len(edges)
assert all(any(e[0]==i for e in edges) and any(e[1]==i for e in edges) for i in range(331,361))
trace_titles=['公开动作到再次学习','冻结与逐项结算','结算与闭合裁决','从目标到提案','从机制到规划','竞争解释与扎根','抽象到当前绑定','因子提议概念','新定义发布','机制资格','授权与覆盖','覆盖与裁决','学习后核验','事后冲突与发明','事前实验价值','首次公开行动','角色歧义与准备','修订评价与反馈']
paths=[
['新版交付','从反例到透明的复验归因',[50,331,341,344,345,360,305],'单项优先资格、完整命令与真实独立控制逐一核对。'],
['新版交付','角色歧义怎样变成新实验',[74,333,334,335,332,95],'读不出时回到探针精化。需要准备时转入目标回归。'],
['新版交付','内部分歧怎样推动联合修订',[94,336,337,338,359,123],'内部区别没有公开读数时应继续搜索。'],
['新版交付','许可如何在反证后撤回',[302,343,345,346,358,303],'最后一条支持证明失效时，暂停受影响派发。'],
['新版交付','方法怎样改进生成方法',[349,352,353,354,355,356,353],'仅有次序改变时不能认领生成器改进。'],
['新版交付','物理收益如何返回普通计算',[136,350,351,349,135],'核对试算、恢复、失效及普通工作负载。'],
['新版交付','版本迁移与旧问题重验',[124,347,357,349,338,339,103],'原查询必须能在相同范围重算。']]
for title,seq,limited,advice in mapped['topicPaths']:
    paths.append(['旧图专题',title,[edges[seq[0]-1][0]]+[edges[k-1][1] for k in seq],advice,seq])
for title,seq in mapped['auditPaths']:paths.append(['验收检查',title,seq,'逐段检查原图设计职责，仍需核真实采用。'])
for title,seq in zip(trace_titles,mapped['tracePaths'],strict=True):paths.append(['旧图追踪',title,seq,'保留原图路径，不据此推定生产闭合。'])
for _,title,seq,*extras in paths:
    assert all(any(e[0]==f and e[1]==t for e in edges)for f,t in zip(seq,seq[1:])),title
assert len(paths)==53
data=dict(nodes=nodes,edges=edges,kinds=dict((k,v) for k,v,_ in mapped['edgeKinds']),old=legacy_count,paths=paths,source=mapped['source'],special=mapped['specialCases'],multi=mapped['multipleWriters'],parallel=mapped['parallelEdges'])
def inline(s):
    s=html.escape(s)
    s=re.sub(r'\[([^\]]+)\]\((https://github.com/[^)]+)\)',r'<a href="\2" target="_blank" rel="noopener">\1 ↗</a>',s)
    s=re.sub(r'`([^`]+)`',r'<code>\1</code>',s)
    return re.sub(r'\*\*(.*?)\*\*',r'<strong>\1</strong>',s)
def chapter(md):
    out=[];mode='';depth=0
    for line in md.splitlines():
        if line.startswith('```'):
            if mode=='code':out.append('</code></pre>');mode=''
            else:out.append('<pre><code>');mode='code'
            continue
        if mode=='code':out.append(html.escape(line)+'\n');continue
        if line.startswith('|'):
            if re.fullmatch(r'[|: \-]+',line): continue
            if mode!='table':out.append('<div class="wide"><table>');mode='table';tag='th'
            else:tag='td'
            out.append('<tr>'+''.join(f'<{tag}>{inline(cell.strip())}</{tag}>' for cell in line.strip('|').split('|'))+'</tr>')
            continue
        if mode=='table':out.append('</table></div>');mode=''
        if not line.strip() or line.startswith('<a id='):continue
        if line.startswith('#'):
            heading,txt=line.split(' ',1)
            rank=min(len(heading)+1,5)
            out.append(f'<h{rank}>{inline(txt)}</h{rank}>')
        else:out.append('<p>'+inline(re.sub('^- ','• ',line))+'</p>')
    if mode=='table':out.append('</table></div>')
    assert mode!='code'
    return ''.join(out)
plan=read(plan_path)
parts=plan.split('<!-- chapter -->')
data['plan']=[chapter(x) for x in parts]
data['titles']=[re.search(r'^#+ (.+)',x,re.M).group(1) for x in parts]
page=read(here/'viewer.html.in')
packed=json.dumps(data,ensure_ascii=False,separators=(',',':')).replace('<',r'\u003c')
out=page.replace('@@BUNDLE@@',packed)
assert out!=page
file=here/'V19-认知架构全景脑图.html'
file.write_text(out,encoding='utf-8')
print(len(nodes)-1,len(edges),len(paths),len(parts),file.stat().st_size,hashlib.sha256(file.read_bytes()).hexdigest())
