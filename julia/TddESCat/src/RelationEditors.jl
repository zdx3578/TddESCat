# Pure, finite relations over two ordered axes. The carrier is the actual
# caller's finite table, never a product of possible values. Bit 0 names
# rows, bit 1 names columns. Removing both gives a truth value.
relation_sort(mask)="finite/"*string(mask)
relation_size(domain,mask)=(isodd(mask) ? domain[1] : 1, mask>=2 ? domain[2] : 1)

function check_relation_data(r)
    r.phase in ("before","receipt") && r.complete===true ||
        throw(ArgumentError("Relative complement requires a complete visible domain"))
    length(r.domain)==2 && all(n->n isa Int && n>0,r.domain) ||
        throw(ArgumentError("Unbound finite carrier"))
    length(r.inputs)==length(r.headers)==length(r.roles)>0 && allunique(r.roles) ||
        throw(ArgumentError("Unbound relation ports"))
    for (mask,data) in zip(r.headers,r.inputs)
        mask isa Int && mask in 0:3 && data isa AbstractVector{Bool} &&
            Base.checked_mul(relation_size(r.domain,mask)...)==length(data) ||
            throw(ArgumentError("Unobserved or malformed relation"))
    end
    true
end

function relation_example(view,output,truth)
    check_relation_data(view)
    output isa Int && output in 0:3 && truth isa AbstractVector{Bool} &&
        Base.checked_mul(relation_size(view.domain,output)...)==length(truth) ||
        throw(ArgumentError("Unknown relation target"))
    (;view,output,truth=BitVector(truth))
end

# Backward slice of an output contract. A missing operand has to be
# constructed from a smaller term by the existing typed enumerator.
function relation_catalog(headers,output;binary=true)
    rules=NamedTuple[]
    function add(op,inputs,mask;port=0,axis=0)
        signature=join((op,join(inputs,"."),mask,axis),"/")
        push!(rules,(;symbol=signature,op,port,axis,mask,inputs=String[relation_sort(m) for m in inputs],
                      result=relation_sort(mask)))
    end
    for (i,m) in pairs(headers)
        add("input",Int[],m;port=i)
    end
    for m in 0:3
        add("complement",[m],m)
        for axis in 1:2
            bit=1<<(axis-1)
            iszero(m & bit) || add("image",[m],m-bit;axis)
        end
        binary || continue
        for n in m:3
            # Two unrelated vectors are not an observed joint carrier.
            # Only expand their product for an actual table contract.
            m==1 && n==2 && 3 ∉ headers && output!=3 && continue
            add("meet",[m,n],m|n)
        end
        add("union",[m,m],m)
        add("difference",[m,m],m)
    end
    feasible=Set(relation_sort.(headers))
    while true
        n=length(feasible)
        for r in rules
            all(in(feasible),r.inputs) && push!(feasible,r.result)
        end
        n==length(feasible) && break
    end
    needed=Set([relation_sort(output)])
    while true
        n=length(needed)
        for r in rules
            r.result in needed && all(in(feasible),r.inputs) && union!(needed,r.inputs)
        end
        n==length(needed) && break
    end
    filter!(r->r.result in needed && all(in(feasible),r.inputs),rules)
    rules
end

function apply_relation(r,view,args)
    r.op=="input" && return reshape(BitVector(view.inputs[r.port]),relation_size(view.domain,r.mask))
    a=first(args)
    result=if r.op=="complement"
        .!a
    elseif r.op=="image"
        any(a;dims=r.axis)
    elseif r.op=="meet"
        a .& last(args)
    elseif r.op=="union"
        a .| last(args)
    elseif r.op=="difference"
        a .& .!last(args)
    else
        throw(ArgumentError("No pure relation adapter"))
    end
    size(result)==relation_size(view.domain,r.mask) || error("Changed relation carrier")
    BitMatrix(result)
end

# Each instruction names its actual predecessor nodes. The wire cannot
# contain values, arbitrary calls, dispatch, authority, or receipt access.
function relation_wire(nodes,root)
    entries=NamedTuple[]
    seen=Dict{Int,Int}()
    function copy_node(i)
        haskey(seen,i) && return seen[i]
        node=nodes[i]
        args=Int[copy_node(j) for j in node.args]
        push!(entries,(;node.symbol,node.port,args))
        seen[i]=length(entries)
    end
    copy_node(root)
    entries
end

function relation_adapters(headers,output)
    rules=relation_catalog(headers,output)
    Dict((r.symbol,r.port)=>r for r in rules)
end

function execute_relation(graph,view,output;adapters=relation_adapters(view.headers,output))
    check_relation_data(view)
    isempty(graph) && throw(ArgumentError("Empty relation graph"))
    masks=String[]
    values=BitMatrix[]
    for (i,node) in pairs(graph)
        r=get(adapters,(node.symbol,node.port),nothing)
        !isnothing(r) && all(j->1<=j<i,node.args) && masks[node.args]==r.inputs ||
            throw(ArgumentError("Ill-typed relation graph"))
        push!(masks,r.result)
        push!(values,apply_relation(r,view,values[node.args]))
    end
    last(masks)==relation_sort(output) && relation_wire(graph,length(graph))==graph ||
        throw(ArgumentError("Unbound relation result or unused computation"))
    BitVector(vec(last(values)))
end

include("BindingSemantics.jl")
include("PurePrograms.jl")

# next_derivation! is shared with the typed relation builder. Its products
# are cursors into buckets, not materialized lists of candidate programs.
mutable struct RelationEditorSearch
    rules::Vector{NamedTuple}
    buckets::Dict{Tuple{String,Int},Vector{Int}}
    size::Int
    operator::Int
    partition::Vector{Int}
    arguments::Vector{Int}
    nodes::Vector{NamedTuple}
    tested::Int
    aliases::Int
    witnesses::Vector{NamedTuple}
    solutions::Vector{Int}
    shortest::Int
    signature::String
end

function relation_evidence(samples,binary,rules)
    exact=binary && all(s->binding_interface(s.view,s.output),samples)
    exact && !binding_catalog(rules) && throw(ArgumentError("Changed Boolean binding catalogue"))
    signature=semantic_hash(exact ? (samples,binary,BINDING_LANGUAGE) : (samples,binary))
    (;exact,signature)
end

function relation_search(samples;binary=true)
    isempty(samples) && throw(ArgumentError("Missing relation examples"))
    firstcase=first(samples)
    (;headers,roles)=firstcase.view
    for r in samples
        relation_example(r.view,r.output,r.truth)
        r.view.headers==headers && r.view.roles==roles && r.view.phase==firstcase.view.phase &&
            r.output==firstcase.output ||
            throw(ArgumentError("Mixed relation interfaces"))
    end
    rules=relation_catalog(headers,firstcase.output;binary)
    RelationEditorSearch(rules,Dict(),1,1,Int[],Int[],NamedTuple[],0,0,NamedTuple[],Int[],
        typemax(Int),relation_evidence(samples,binary,rules).signature)
end

function relation_result(f,state)
    programs=[relation_wire(f.nodes,r) for r in f.solutions]
    (;state,programs,f.tested,f.aliases,classes=length(f.nodes),
        witnesses=copy(f.witnesses),f.signature)
end

# Materialize only the first different table of a candidate as a witness.
# Equality on these examples is never promoted to a universal identity.
function advance_relation!(f,samples;budget=4096,binary=true)
    (;exact,signature)=relation_evidence(samples,binary,f.rules)
    budget>0 && signature==f.signature ||
        throw(ArgumentError("Changed relation evidence or allowance"))
    isempty(f.rules) && return relation_result(f,"unreachable")
    # Only the closed fragment may quotient by all behaviours. For other
    # languages this is still pruning on the submitted examples alone.
    fibres=exact ? binding_fibres(samples) : nothing
    exact && !isempty(fibres.conflict) && return relation_result(f,"unreachable")
    seen=Dict((r.result,r.tables)=>i for (i,r) in pairs(f.nodes))
    target=relation_sort(first(samples).output)
    for _ in 1:budget
        f.size>f.shortest && return relation_result(f,"complete")
        # With unary/binary operators the next new value cannot cost more
        # than 1 + twice the largest existing minimal representative.
        f.size>1+2*(isempty(f.nodes) ? 0 : last(f.nodes).size) &&
            return relation_result(f,isempty(f.solutions) ? "unreachable" : "complete")
        size=f.size
        next=next_derivation!(f)
        isnothing(next) && continue
        rule,args=next
        length(args)==2 && rule.op in ("meet","union") && rule.inputs[1]==rule.inputs[2] &&
            first(args)>last(args) && continue
        tables=if exact
            binding_apply(rule.op,rule.port,UInt32[f.nodes[j].tables for j in args])
        else
            BitMatrix[apply_relation(rule,s.view,[f.nodes[j].tables[i] for j in args])
                for (i,s) in pairs(samples)]
        end
        f.tested+=1
        # Keep the entire first minimum layer, including observationally
        # equal emitting graphs, before pruning their common descendants.
        key=(rule.result,tables)
        repeated=haskey(seen,key)
        repeated && (f.aliases+=1)
        winner=false
        if rule.result==target
            miss=exact ? ((tables ⊻ fibres.positive) & fibres.known) :
                findfirst(i->vec(tables[i])!=samples[i].truth,eachindex(samples))
            if exact ? iszero(miss) : isnothing(miss)
                winner=true
                f.shortest=size
            elseif !repeated
                bad,at=if exact
                    fibres.source[findfirst(c->!iszero(binding_bit(c) & miss),fibres.cases)]
                else
                    (miss,findfirst(vec(tables[miss]) .!= samples[miss].truth))
                end
                push!(f.witnesses,(;test=f.tested,sample=bad,at,expected=samples[bad].truth[at]))
            end
        end
        repeated && !winner && continue
        push!(f.nodes,(;rule.symbol,rule.port,args,rule.result,tables,size))
        i=length(f.nodes)
        winner && push!(f.solutions,i)
        repeated && continue
        seen[key]=i
        push!(get!(Vector{Int},f.buckets,(rule.result,size)),i)
    end
    relation_result(f,"pending")
end

# The only grammar visible to an edit consists of pure relation calls,
# the old graph and the typed sockets present on the incoming parent.
function relation_interface(headers,output)
    slots=relation_sort.(headers)
    result=relation_sort(output)
    adapters=relation_adapters(headers,output)
    registry=Dict(r.symbol=>primitive(r.inputs,r.result) for r in values(adapters) if r.op!="input")
    registry["parent"]=primitive([result;slots],"Parent")
    registry["edit"]=primitive(["Parent",result],"Edit")
    (;slots,registry,adapters)
end

function relation_term(graph,interface)
    terms=ConceptTerm[]
    for (i,node) in pairs(graph)
        spec=get(interface.adapters,(node.symbol,node.port),nothing)
        !isnothing(spec) && length(node.args)==length(spec.inputs) && all(j->1<=j<i,node.args) ||
            throw(ArgumentError("Unbound edit operand"))
        push!(terms,iszero(node.port) ? Call(node.symbol,terms[node.args]) : Slot(node.port-1))
    end
    last(terms)
end

function relation_program(term,headers)
    nodes=NamedTuple[]
    seen=Dict{Tuple,Int}()
    function visit(t)
        key=term_shape(t)
        haskey(seen,key) && return seen[key]
        if t isa Slot
            port=t.index+1
            symbol="input//$(headers[port])/0"
            args=Int[]
        elseif t isa Call
            port=0
            symbol=t.name
            args=Int[visit(c) for c in t.children]
        else
            throw(ArgumentError("An editor retained a literal or an unbound parameter"))
        end
        push!(nodes,(;symbol,port,args))
        seen[key]=length(nodes)
    end
    visit(term)
    nodes
end

function relation_parent(graph,interface)
    args=ConceptTerm[relation_term(graph,interface)]
    append!(args,Slot(i-1) for i in eachindex(interface.slots))
    Call("parent",args)
end

# The invariant is failure on old evidence, correction on all the same
# evidence, then a fresh examination of that frozen correction. The answer
# and the parent port numbers never enter the generated definition.
function relation_witness(r)
    (;training,holdout,issued,settled,old,replacement)=r
    !isempty(training) && !isempty(r.parent) && 0<issued<settled &&
        holdout.at==settled && all(t->0<t.at<issued,training) || return :chronology
    roots=Set{String}()
    for t in training
        (isempty(t.roots) || any(isempty,t.roots)) && return :unbound
        union!(roots,t.roots)
    end
    !isempty(holdout.roots) && all(!isempty,holdout.roots) &&
        isdisjoint(roots,holdout.roots) || return :overlap
    changed=false
    v=holdout.sample.view
    for t in (training...,holdout)
        (;view,output,truth)=t.sample
        view.headers==v.headers && view.roles==v.roles && view.phase==v.phase &&
            output==holdout.sample.output || return :incompatible
        relation_example(view,output,truth)
        before=execute_relation(old,view,output)
        after=execute_relation(replacement,view,output)
        after==truth || return :refuted
        t.at<issued && before!=truth && (changed=true)
    end
    changed ? :observed : :unchanged
end

function relation_teaching(r)
    sort!(unique(String[root for t in (r.training...,r.holdout) for root in t.roots]))
end

function induce_relation_editor(a,b;ancestor=nothing,composition=nothing,published=nothing,
                                decisions=NamedTuple[])
    for r in (a,b)
        status=relation_witness(r)
        status==:observed || return (;status)
    end
    roots=relation_teaching.((a,b))
    a.parent!=b.parent && isdisjoint(roots...) || return (;status=:overlap)
    x,y=a.holdout.sample,b.holdout.sample
    x.view.headers==y.view.headers && x.view.phase==y.view.phase && x.output==y.output ||
        return (;status=:incompatible)
    (;headers,phase)=x.view
    interface=relation_interface(headers,x.output)
    # A composition proposed after two independent corrections is a
    # hypothesis. It must fit every original example on both sides.
    # Neither old correction is replaced in the teaching record.
    if !isnothing(composition)
        for r in (a,b), t in (r.training...,r.holdout)
            execute_relation(composition,t.sample.view,x.output)==t.sample.truth ||
                return (;status=:refuted)
        end
    end
    function edit(r)
        graph=isnothing(composition) ? r.replacement : composition
        Call("edit",relation_parent(r.old,interface),relation_term(graph,interface))
    end
    if !isnothing(ancestor)
        ancestor.through<min(minimum(t.at for t in a.training),minimum(t.at for t in b.training)) &&
            all(z->isdisjoint(z,ancestor.roots),roots) ||
            return (;status=:dependent)
        for r in (a,b)
            hasproperty(r,:predecessor) || return (;status=:unproved_parent)
            t=materialize_editor(ancestor,r.holdout.sample.view,r.predecessor;
                at=r.issued,parent=r.parent,roots=relation_teaching(r))
            t.status==:generated && t.graph==r.old || return (;status=:unproved_parent)
        end
    end
    scheme=anti_unify(edit(a),edit(b),interface.registry;left_slots=interface.slots,right_slots=interface.slots)
    isnothing(scheme) && return (;status=:incompatible)
    (;pattern,sorts,left_args,right_args)=scheme
    pattern isa Call && pattern.name=="edit" || return (;status=:unbound)
    for (r,args) in ((a,left_args),(b,right_args))
        term_shape(instantiate_term(pattern,args))==term_shape(edit(r)) || error("Lost editor substitution")
        bound=match_term(first(pattern.children),relation_parent(r.old,interface),sorts,
            interface.registry;slots=interface.slots)
        isnothing(bound) && return (;status=:unbound)
    end
    occurrences=revision_sharing(pattern,left_args,right_args)
    body=(;version=1,phase,headers=copy(headers),x.output,pattern,sorts,occurrences)
    definition=response_digest((;body.version,body.phase,body.headers,body.output,pattern=term_shape(pattern),
        body.sorts,body.occurrences))
    parents=sort!([a.parent,b.parent])
    through=max(a.settled,b.settled)
    if !isnothing(published)
        published>=through || return (;status=:chronology)
        through=published
    end
    depth=isnothing(ancestor) ? 1 : ancestor.depth+1
    prior=isnothing(ancestor) ? nothing : ancestor.id
    lineage=isnothing(ancestor) ? String[] : [ancestor.lineage;ancestor.id]
    definitions=isnothing(ancestor) ? String[] : [ancestor.definitions;ancestor.definition]
    definition in definitions && return (;status=:unchanged)
    support=sort!(unique([roots[1];roots[2];isnothing(ancestor) ? String[] : ancestor.roots]))
    latest=max(a.settled,b.settled)
    for d in decisions
        !isnothing(composition) && !isnothing(published) &&
            latest<d.issued<d.settled<=published || return (;status=:chronology)
        d.parent ∉ parents && !isempty(d.parent) && !isempty(d.roots) && all(!isempty,d.roots) &&
            isdisjoint(d.roots,support) || return (;status=:overlap)
        (;view,output,truth)=d.sample
        phase==view.phase && headers==view.headers && view.roles==x.view.roles &&
            output==x.output==1 && all(==(1),headers) || return (;status=:incompatible)
        relation_example(view,output,truth)
        (execute_relation(composition,view,output) .& first(view.inputs))==truth ||
            return (;status=:refuted)
        append!(support,d.roots)
        push!(parents,d.parent)
        latest=d.settled
    end
    sort!(unique!(support))
    sort!(parents)
    claim=(;definition,parents,through,depth,prior,lineage,definitions,roots=support)
    (;status=:generated,body,claim...,id="relation-editor/"*semantic_hash(claim))
end

function materialize_editor(rule,view,graph;at,parent,roots,invalid=(),demand=nothing)
    (;body,definition,parents,through,depth,prior)=rule
    check_relation_data(view)
    rule.id=="relation-editor/"*semantic_hash((;definition,parents,through,depth,prior,
        rule.lineage,rule.definitions,rule.roots)) &&
        definition==response_digest((;body.version,body.phase,body.headers,body.output,
            pattern=term_shape(body.pattern),body.sorts,body.occurrences)) || error("Changed editor lineage")
    at>through || return (;status=:chronology)
    !isempty(roots) && all(!isempty,roots) && !isempty(parent) &&
        parent ∉ parents && isdisjoint(roots,rule.roots) ||
        return (;status=:overlap)
    rule.id ∉ invalid && parent ∉ invalid && definition ∉ invalid &&
        all(deps->isdisjoint(invalid,deps),(parents,rule.roots,rule.lineage,rule.definitions,roots)) ||
        return (;status=:withdrawn)
    view.phase==body.phase && view.headers==body.headers || return (;status=:incompatible)
    interface=relation_interface(body.headers,body.output)
    input=relation_parent(graph,interface)
    args=match_term(first(body.pattern.children),input,body.sorts,interface.registry;slots=interface.slots)
    isnothing(args) && return (;status=:unbound)
    edit=instantiate_term(body.pattern,args)
    term_shape(first(edit.children))==term_shape(input) || error("Changed editor parent")
    result=relation_program(last(edit.children),body.headers)
    value=execute_relation(result,view,body.output;adapters=interface.adapters)
    proof=PurePrograms.relation(result,view,body.output;adapters=interface.adapters)
    proof.status=="verified" && PurePrograms.run(proof.body,view.inputs,view.domain)==value ||
        error("Relation translation failed before use")
    if !isnothing(demand)
        prior=PurePrograms.relation(graph,view,body.output;adapters=interface.adapters)
        outcome=PurePrograms.check_edit(prior,proof,rule,view,value,demand;at,parent,roots,invalid)
        outcome.status==:proved || return outcome
        return (;status=:generated,graph=result,value,outcome.audit,authority=false)
    end
    (;status=:generated,graph=result,value)
end

# Rebuild each predecessor on the very same unseen parent. Removing one
# editor removes all of its descendants, not other ways of proving a value.
function reconstruct_editors(chain,view,graph;at,parent,roots,invalid=(),demands=nothing)
    stages=NamedTuple[]
    if !isnothing(demands)
        length(demands)==length(chain) && all(!isnothing,demands) ||
            return (;status=:unproved,stages,obligation="incomplete contracts",authority=false)
    end
    lineage=String[]
    current=graph
    for (i,rule) in enumerate(chain)
        rule.lineage==lineage || return (;status=:missing_ancestor,stages)
        demand=isnothing(demands) ? nothing : demands[i]
        outcome=materialize_editor(rule,view,current;at,parent,roots,invalid,demand)
        if outcome.status!=:generated
            isnothing(demands) && return (;outcome.status,stages)
            return (;outcome.status,stages,failed=i,reason=outcome,authority=false)
        end
        current=outcome.graph
        push!(lineage,rule.id)
        stage=(;rule.id,rule.definition,outcome.value,graph=current)
        push!(stages,isnothing(demand) ? stage : (;stage...,outcome.audit))
    end
    isempty(stages) && return (;status=:missing_ancestor,stages)
    result=(;status=:generated,stages,graph=current,value=last(stages).value)
    isnothing(demands) ? result : (;result...,authority=false)
end

# A synthesis request is downstream of a settled use. Its caller owns the
# frozen observations; the search only sees a finite algebra and equations.
struct RelationEditUse
    kind::Symbol
    origin::String
    purpose::String
    examples::Vector{NamedTuple}
    binary::Bool
    budget::Int
    resume::Union{Nothing,String}
end
RelationEditUse(origin,purpose,examples;binary=true,budget=4096,resume=nothing)=
    RelationEditUse(:observed_use,origin,purpose,examples,binary,budget,resume)

function resume_search(e::RelationEditUse,result;budget=e.budget)
    result.state=="pending" || throw(ArgumentError("No live relation cursor"))
    RelationEditUse(e.origin,e.purpose,e.examples;binary=e.binary,budget,resume=result.continuation)
end

function search_step!(k,s,e::RelationEditUse)
    e.kind==:observed_use && s.phase==:after && s.prefix==e.origin &&
        !isempty(e.purpose) && e.budget>0 && !isempty(e.examples) ||
        throw(ArgumentError("Invalid relation discovery"))
    all(x->0<x.at<=s.at && !isempty(x.roots) && all(!isempty,x.roots) &&
        issubset(x.roots,s.permissions),e.examples) || throw(ArgumentError("Unpaid relation observations"))
    bank=k.constructions
    slot=semantic_hash(("edit",e.purpose,s.prefix,s.anchor,s.generation))
    material=semantic_hash((e.examples,e.binary,s.at,s.build,s.catalog,s.protection,s.permissions,s.menu))
    old=get(bank.search_events,slot,nothing)
    !isnothing(old) && old.material!=material && throw(ArgumentError("Changed relation occurrence"))
    if !isdisjoint((s.prefix,s.anchor),k.dependencies.invalid) ||
            any(x->!isdisjoint(x.roots,k.dependencies.invalid),e.examples)
        delete!(bank.search_frontiers,slot)
        return (;state="withdrawn")
    end
    !isnothing(old) && isnothing(e.resume) && return deepcopy(old.result)
    live=get(bank.search_frontiers,slot,nothing)
    isnothing(live) ? isnothing(e.resume) || throw(ArgumentError("Spent relation cursor")) :
        e.resume==live.seal || throw(ArgumentError("Foreign relation cursor"))
    samples=[x.sample for x in e.examples]
    f=isnothing(live) ? relation_search(samples;binary=e.binary) : live.frontier
    report=advance_relation!(f,samples;budget=e.budget,binary=e.binary)
    continuation=nothing
    if report.state=="pending"
        continuation=semantic_hash((slot,material,f.size,f.operator,f.partition,f.arguments,f.tested))
        bank.search_frontiers[slot]=(;seal=continuation,frontier=f)
    else
        delete!(bank.search_frontiers,slot)
    end
    result=(;report...,continuation)
    bank.search_events[slot]=(;material,result=deepcopy(result))
    result
end
