# Read-only translation of two existing producer languages. The result
# contains data and finite primitive names, never callable host code.
module PurePrograms
import ..TddESCat as T
const REL="finite-relation"
const KEY="revision-key"
const VERSION="typed/visible-pure/1"
const SORTS=("finite/0","finite/1","finite/2","finite/3")
const RULES=("input","meet","union","difference","complement","image")
state(why;node=0)= (;status="unproved",obligation=why,node)
need(i,p,sort)=(;consumer=i,port=p,sort)
finite(k)=SORTS[k+1]
mask(sort)=something(findfirst(==(sort),SORTS),0)-1
visible(p)=p==1 ? "Key" : "Visible"

function infer(body,node,args)
    (;handler,ports)=body
    (;op,port,axis)=node
    if op=="input"
        isempty(args) && iszero(axis) && 1<=port<=length(ports) || return nothing
        return ports[port].sort
    end
    iszero(port) || return nothing
    if handler==KEY
        iszero(axis) || return nothing
        op=="read" && args==["Visible"] && return "Key"
        op=="join" && args==["Key","Key"] && return "Key"
        return nothing
    end
    masks=mask.(args)
    all(i->i>=0,masks) || return nothing
    if op=="image"
        length(args)==1 && axis in (1,2) || return nothing
        bit=1<<(axis-1)
        m=only(masks)
        iszero(m & bit) && return nothing
        return finite(m-bit)
    end
    iszero(axis) || return nothing
    op=="complement" && length(args)==1 && return only(args)
    length(args)==2 || return nothing
    a,b=masks
    if op=="meet"
        a<=b || return nothing
        a==1 && b==2 && body.output!=finite(3) &&
            all(p->p.sort!=finite(3),ports) && return nothing
        return finite(a | b)
    end
    op in ("union","difference") && a==b && return finite(a)
    nothing
end

# Backwards contracts preserve every input edge, including two ports
# pointing to the very same producer. Forward interpretation is allowed
# only after every obligation is accounted for and all nodes are used.
function certify(body)
    (;version,phase,handler,ports,nodes,root,output)=body
    version==VERSION && handler in (REL,KEY) || return state("handler")
    phase in ("before","receipt") && (handler!=KEY || phase=="before") || return state("phase")
    !isempty(ports) && allunique(p.role for p in ports) || return state("roles")
    for (i,p) in pairs(ports)
        p.slot===i && (handler==REL ? p.sort in SORTS : p.sort==visible(i) && p.role===i-1) ||
            return state("interface")
    end
    !isempty(nodes) && root===length(nodes) && last(nodes).result==output &&
        (handler==REL ? output in SORTS : output=="Key") || return state("output")
    uses=[NamedTuple[] for _ in nodes]
    reads=[Int[] for _ in ports]
    push!(uses[root],need(0,1,output))
    for i in reverse(eachindex(nodes))
        n=nodes[i]
        n.version===1 && n.effect=="pure" || return state("effect";node=i)
        (handler==REL ? n.op in RULES : n.op in ("input","read","join")) ||
            return state("semantics";node=i)
        !isempty(uses[i]) && all(r->r.sort==n.result,uses[i]) || return state("use";node=i)
        n.port isa Int && n.axis isa Int && all(j->j isa Int && 1<=j<i,n.args) ||
            return state("dependency";node=i)
        sorts=String[nodes[j].result for j in n.args]
        n.inputs==sorts && infer(body,n,sorts)==n.result || return state("type";node=i)
        for (k,j) in pairs(n.args)
            push!(uses[j],need(i,k,sorts[k]))
        end
        iszero(n.port) || push!(reads[n.port],i)
    end
    (;status="verified",body,uses,reads,definition=T.semantic_hash(body))
end

instruction(op,port,axis,args,inputs,result)=(;op,port,axis,args=copy(args),
    inputs=copy(inputs),result,version=1,effect="pure")

function relation(graph,view,output;adapters=T.relation_adapters(view.headers,output))
    T.check_relation_data(view)
    output isa Int && 0<=output<=3 || return state("output")
    ports=[(;slot=i,sort=finite(v),role=view.roles[i]) for (i,v) in pairs(view.headers)]
    nodes=NamedTuple[]
    for (i,row) in pairs(graph)
        r=get(adapters,(row.symbol,row.port),nothing)
        isnothing(r) && return state("semantics";node=i)
        push!(nodes,instruction(r.op,row.port,r.axis,row.args,r.inputs,r.result))
    end
    proof=certify((;version=VERSION,view.phase,handler=REL,ports,nodes,
        root=length(nodes),output=finite(output)))
    proof.status=="verified" || return proof
    original=restore(proof)
    original==graph && T.relation_wire(original,length(original))==original ||
        return state("source")
    proof
end

function revision(f)
    T.verify_method_functor(f) || return state("functor")
    ports=[(;slot=i,sort=visible(i),role=i-1) for i in 1:f.width]
    nodes=[instruction(String(r.name),r.slot+1,0,r.args,
        String[f.nodes[j].sort for j in r.args],r.sort) for r in f.nodes]
    proof=certify((;version=VERSION,phase="before",handler=KEY,ports,nodes,
        root=f.start,output="Key"))
    proof.status=="verified" || return proof
    restore(proof)==f.nodes || return state("source")
    proof
end

function restore(proof)
    body=proof.body
    if body.handler==KEY
        return [(;name=Symbol(n.op),slot=n.port-1,args=copy(n.args),sort=n.result) for n in body.nodes]
    end
    map(body.nodes) do n
        symbol=join((n.op,join(mask.(n.inputs),"."),mask(n.result),n.axis),"/")
        (;symbol,n.port,args=copy(n.args))
    end
end

include("PureEvaluation.jl")
include("PureProduct.jl")
include("PureContracts.jl")
end
