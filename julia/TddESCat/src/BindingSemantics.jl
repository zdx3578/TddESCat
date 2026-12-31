# Closed fragment of relation_catalog. Bit i-1 refers to BINDING_CASES[i].
# Label 2a+b denotes the two ordered parents, not a member identity. The
# high bit of a support is label 00, then 01, 10 and 11 (lexicographic).
const BINDING_LANGUAGE="before/member-1/bool-pair/lexicographic/v1"
const BINDING_TABLES=Tuple(Tuple(r for r in 0:3 if !iszero(s & (8>>r))) for s in 1:15)
const BINDING_CASES=Tuple((s,r) for (s,rows) in pairs(BINDING_TABLES) for r in rows)
const BINDING_MINIMUM=Tuple(sortperm(collect(BINDING_CASES);by=x->(count_ones(x[1]),x...)))
binding_bit(i)=one(UInt32)<<(i-1)
const BINDING_SUPPORTS=ntuple(s->reduce(|,(binding_bit(i) for (i,c) in pairs(BINDING_CASES) if c[1]==s)),15)
const BINDING_PORTS=ntuple(p->reduce(|,(binding_bit(i) for (i,c) in pairs(BINDING_CASES)
    if !iszero(c[2] & (3-p)))),2)

function binding_pair_view(rows)
    isempty(rows) && throw(ArgumentError("Empty Boolean carrier"))
    all(r->r isa Int && 0<=r<=3,rows) || throw(ArgumentError("Invalid Boolean pair"))
    inputs=BitVector[BitVector([!iszero(r & mask) for r in rows]) for mask in (2,1)]
    (;phase="before",domain=(length(rows),1),headers=[1,1],roles=[1,2],inputs,complete=true)
end

function binding_interface(v,output=1)
    output===1 && v.phase=="before" && v.complete===true && length(v.domain)==2 &&
        v.domain[2]===1 && v.headers==[1,1] && v.roles==[1,2] && all(i->i isa Int,v.roles)
end

function binding_indices(view,output=1)
    check_relation_data(view)
    binding_interface(view,output) || throw(ArgumentError("Outside the ordered Boolean binding language"))
    left,right=view.inputs
    labels=Int[2left[i]+right[i] for i in eachindex(left)]
    s=foldl(|,(8>>r for r in labels))
    # Within a table the designated members occur in label order.
    first=trailing_zeros(BINDING_SUPPORTS[s])+1
    Int[first+count_ones(s>>(4-r)) for r in labels]
end

function binding_projection(bits::UInt32,indices)
    BitVector([!iszero(bits & binding_bit(i)) for i in indices])
end

# Scalars are broadcast to their entire support, even though the concrete
# interpreter uses a 1 x 1 matrix. Only the typed meet may mix both sorts.
function binding_apply(op,port,args)
    op=="input" && return BINDING_PORTS[port]
    a=first(args)
    op=="complement" && return ~a
    if op=="image"
        image=zero(UInt32)
        for positions in BINDING_SUPPORTS
            !iszero(a & positions) && (image|=positions)
        end
        return image
    end
    op=="meet" && return a & last(args)
    op=="union" && return a | last(args)
    op=="difference" && return a & ~last(args)
    throw(ArgumentError("No Boolean semantics for $op"))
end

# Keep an independent, closed list. New adapters in relation_catalog do
# not inherit this theorem by matching an operation's short name.
const BINDING_RULES=(
    ("input//1/0",(),1), ("image/1/0/1",(1,),0),
    ("complement/1/1/0",(1,),1), ("complement/0/0/0",(0,),0),
    ("meet/0.0/0/0",(0,0),0), ("meet/0.1/1/0",(0,1),1), ("meet/1.1/1/0",(1,1),1),
    ("union/0.0/0/0",(0,0),0), ("union/1.1/1/0",(1,1),1),
    ("difference/0.0/0/0",(0,0),0), ("difference/1.1/1/0",(1,1),1))
function binding_catalog(rules)
    length(rules)==length(BINDING_RULES)+1 || return false
    seen=Set{Tuple{String,Int}}()
    for r in rules
        k=findfirst(t->first(t)==r.symbol,BINDING_RULES)
        isnothing(k) && return false
        symbol,inputs,mask=BINDING_RULES[k]
        (isempty(inputs) ? r.port in (1,2) : iszero(r.port)) &&
            r.op==first(split(symbol,'/')) && r.axis==Int(r.op=="image") && mask==r.mask &&
            r.inputs==String[relation_sort(i) for i in inputs] && r.result==relation_sort(mask) ||
            return false
        push!(seen,(symbol,r.port))
    end
    length(seen)==length(rules)
end

function binding_value(graph;language=BINDING_LANGUAGE)
    language==BINDING_LANGUAGE || throw(ArgumentError("Changed binding semantics"))
    isempty(graph) && throw(ArgumentError("Empty binding"))
    masks=Int[]
    values=UInt32[]
    for (i,node) in pairs(graph)
        Set(keys(node))==Set((:symbol,:port,:args)) && node.port isa Int &&
            node.args isa AbstractVector && all(j->j isa Int && 1<=j<i,node.args) ||
            throw(ArgumentError("Invalid binding wire"))
        k=findfirst(t->t[1]==node.symbol,BINDING_RULES)
        isnothing(k) && throw(ArgumentError("Outside Boolean grammar"))
        symbol,inputs,output=BINDING_RULES[k]
        (isempty(inputs) ? 1<=node.port<=2 : node.port==0) &&
            Tuple(masks[j] for j in node.args)==inputs || throw(ArgumentError("Invalid binding sorts"))
        args=UInt32[values[j] for j in node.args]
        push!(values,binding_apply(first(split(symbol,'/')),node.port,args))
        push!(masks,output)
    end
    last(masks)==1 && relation_wire(graph,length(graph))==graph ||
        throw(ArgumentError("Unbound Boolean output"))
    last(values)
end

# A differential test of the actual, separately implemented interpreter.
# No semantic equation or paid observation is inferred from the test cases.
function check_binding(graph;adapters=relation_adapters([1,1],1))
    bits=binding_value(graph)
    received=zero(UInt32)
    offset=0
    for rows in BINDING_TABLES
        actual=execute_relation(graph,binding_pair_view(rows),1;adapters)
        for b in actual
            offset+=1
            b && (received|=binding_bit(offset))
        end
    end
    received==bits && offset==32 || error("Concrete and canonical binding semantics differ")
    bits
end

# The membership test itself is constructive. An exact support is a meet
# of four presence/absence conditions. A mask answers only under its
# coverage guard. Repeated predicates share a DAG node.
function binding_program(bits::UInt32)
    graph=NamedTuple[]
    seen=Dict{Tuple,Int}()
    function emit(symbol,args...;port=0)
        get!(seen,(symbol,port,args)) do
            push!(graph,(;symbol,port,args=Int[args...]))
            length(graph)
        end
    end
    function member(r)
        p=emit("input//1/0";port=1)
        q=emit("input//1/0";port=2)
        x=iszero(r & 2) ? emit("complement/1/1/0",p) : p
        y=iszero(r & 1) ? emit("complement/1/1/0",q) : q
        emit("meet/1.1/1/0",x,y)
    end
    function presence(r,s)
        v=emit("image/1/0/1",member(r))
        iszero(s & (8>>r)) ? emit("complement/0/0/0",v) : v
    end
    merge_nodes(op,xs)=foldl((a,b)->emit(op,a,b),xs)
    terms=Int[]
    for (s,mask) in pairs(BINDING_SUPPORTS)
        iszero(bits & mask) && continue
        guard=merge_nodes("meet/0.0/0/0",(presence(r,s) for r in 0:3))
        positive=Int[member(r) for (i,(k,r)) in pairs(BINDING_CASES)
            if k==s && !iszero(bits & binding_bit(i))]
        push!(terms,emit("meet/0.1/1/0",guard,merge_nodes("union/1.1/1/0",positive)))
    end
    if isempty(terms)
        x=emit("input//1/0";port=1)
        push!(terms,emit("difference/1.1/1/0",x,x))
    end
    program=relation_wire(graph,merge_nodes("union/1.1/1/0",terms))
    binding_value(program)==bits || error("Inexact binding synthesis")
    program
end

# Row and member numbers index the original paid examples. A contradiction
# is an obstruction for ALL program depths, not just a failed enumeration.
function binding_fibres(samples)
    seen=zeros(Int,32)
    source=Tuple{Int,Int}[]
    cases=Int[]
    answers=Int[]
    conflict=Tuple{Int,Int}[]
    known=positive=zero(UInt32)
    for (j,sample) in pairs(samples)
        (;view,truth,output)=sample
        relation_example(view,output,truth)
        indices=binding_indices(view,output)
        for (i,c) in pairs(indices)
            push!(source,(j,i))
            push!(cases,c)
            push!(answers,Int(truth[i]))
            if iszero(seen[c])
                seen[c]=length(source)
                known|=binding_bit(c)
                truth[i] && (positive|=binding_bit(c))
            elseif isempty(conflict) && answers[seen[c]]!=answers[end]
                append!(conflict,(source[seen[c]],(j,i)))
            end
        end
    end
    (;known,positive,conflict,cases,answers,source)
end

function binding_target(samples)
    f=binding_fibres(samples)
    !isempty(f.conflict) && return (;state=:conflict,core=f.conflict)
    known=binding_program(f.known)
    answer=binding_program(f.positive)
    adapters=relation_adapters([1,1],1)
    for s in samples
        all(execute_relation(known,s.view,1;adapters)) &&
            execute_relation(answer,s.view,1;adapters)==s.truth || error("Lost binding example")
    end
    (;state=:constructed,covered=f.known,accepted=f.positive,known,answer,
      extensions=one(Int64)<<(32-count_ones(f.known)))
end

function binding_prediction(target,view)
    target.state==:constructed || throw(ArgumentError("Contradictory binding"))
    indices=binding_indices(view)
    known=binding_projection(target.covered,indices)
    value=binding_projection(target.accepted,indices)
    Union{Bool,Nothing}[known[i] ? value[i] : nothing for i in eachindex(indices)]
end

# Each split covers all pairs crossing its two children. The first
# difference in size order is minimal for *each* such pair. No quadratic
# enumeration, and no inference that the abstract table is reachable.
function binding_splits(values)
    groups=NamedTuple[]
    function divide(indices)
        length(indices)>1 || return
        pos=findfirst(BINDING_MINIMUM) do i
            !allequal(values[j] & binding_bit(i) for j in indices)
        end
        isnothing(pos) && return
        bit=BINDING_MINIMUM[pos]
        s,r=BINDING_CASES[bit]
        yes=Int[j for j in indices if !iszero(values[j] & binding_bit(bit))]
        no=setdiff(indices,yes)
        push!(groups,(;bit,rows=collect(BINDING_TABLES[s]),member=findfirst(==(r),BINDING_TABLES[s]),no,yes))
        divide(no)
        divide(yes)
    end
    divide(collect(eachindex(values)))
    groups
end
