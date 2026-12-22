# The receipt needs only the first sufficient numerical implication.
# At that point a singleton has one known incidence column. The learned
# universal reader certifies inclusion. The existential reader certifies
# a loss on deletion.
# Neither may remove an occurrence from the published source relation.
const RECEIPT_GUARD_VERSION=1

# A smaller solver input has yet to pay for checking every dependency.
# Exercise it on bounded captures only, including recovery of that contract.
function receipt_guard_version(config,frozen)
    budget=get(config.execution,"max_ordinary_actions",nothing)
    return !frozen && budget isa Int && budget>0 ? RECEIPT_GUARD_VERSION : 0
end

function lower_receipt_guard(ctx)
    isnothing(ctx.proof) && return nothing
    p=ctx.program
    p.definition==ctx.proof["definition"]==ctx.claim["definition"] &&
        response_digest(p.body)==p.definition && p.body.operation==:equal_row_fold ||
        error("Changed adopted fold")
    # Select a physical representative only when BOTH actual consumers
    # allow it on the smallest nontrivial equality class.
    rules=NamedTuple{(:operation,:kind,:method,:index),Tuple{Symbol,Symbol,String,Int}}[]
    for (kind,operation) in ((:all,:covered),(:any,:lost_on_deletion))
        test=cover_reader(kind)
        selected=reader_projection(p,((1,),(1,)),test)
        isnothing(selected) && return nothing
        rule=only(r for r in p.body.rules if r.kind==kind)
        push!(rules,(;operation,kind,rule.method,index=only(selected)))
    end
    body=(;version=RECEIPT_GUARD_VERSION,domain=:sufficient_singletons,reader=p.definition,rules)
    return (;body,definition=response_digest(body))
end

guard_entry(k)=startswith(k,"adopt/") || startswith(k,"claim/") ||
    startswith(k,"reader/") || startswith(k,"fold/")

function guard_cached(entry,ledger,groups,invalid,game)
    !isnothing(entry) && entry.game==game &&
        count(guard_entry,keys(ledger))==length(entry.routes) &&
        all(p->get(ledger,p.first,nothing)==p.second,entry.routes) &&
        all(t->(t.ref in invalid)==t.withdrawn && confirmation_group(groups,t.ref)==t.group,entry.origins)
end

function bind_receipt_guard(memo,ctx,ledger,groups,invalid,game)
    program=lower_receipt_guard(ctx)
    isnothing(program) && return nothing
    p=ctx.proof
    adopted=confirmation_group(groups,p["claimed"])
    isnothing(adopted) && return nothing
    ancestors=union(p["reads"],p["groups"],[p["claimed"],adopted,program.definition])
    isdisjoint(ancestors,invalid) || return nothing
    blocked=sort!(union(p["groups"],[adopted]))
    source=(;program,claim=p["id"],record=p["record"],claimed=p["claimed"],
        sequence=p["sequence"],blocked)
    if !isnothing(memo)
        routes=Dict(k=>v for (k,v) in ledger if guard_entry(k))
        # Include competing parents too. Restoring an earlier disjoint
        # proof can change which grammar supplies the physical operation.
        for s in values(routes)
            union!(ancestors,parse_json(s)["reads"])
        end
        origins=NamedTuple{(:ref,:group,:withdrawn),Tuple{String,Union{String,Nothing},Bool}}[
            (;ref,group=confirmation_group(groups,ref),withdrawn=ref in invalid) for ref in ancestors]
        memo.guard=(;game,routes,origins,source)
    end
    return source
end

function receipt_guard_context(load,ledger,groups,invalid,game)
    memo=role_memory()
    cached=isnothing(memo) ? nothing : memo.guard
    guard_cached(cached,ledger,groups,invalid,game) && return cached.source
    isnothing(memo) || (memo.guard=nothing)
    any(k->startswith(k,"fold/"),keys(ledger)) || return nothing
    parent=active_lineage(load,ledger,groups,invalid,game)
    ctx=reader_context(load,parent,ledger,invalid)
    return bind_receipt_guard(memo,ctx,ledger,groups,invalid,game)
end

# Share the reader already checked during adoption. No authorization is
# possible until the next request observes the matching committed ledger.
function admit_receipt_guard!(memo,ctx,proof,ledger,next,groups,invalid,game)
    isnothing(memo) && return
    count(guard_entry,keys(next))==count(guard_entry,keys(ledger))+1 &&
        all(p->!guard_entry(p.first) || get(next,p.first,nothing)==p.second,ledger) || return
    bind_receipt_guard(memo,merge(ctx,(;proof)),next,groups,invalid,game)
    return
end

function receipt_guard_eligible(source,request)
    isnothing(source) && return false
    (;event,before,groups,index)=request
    a,b=confirmation_group(groups,before),confirmation_group(groups,event)
    return source.sequence<request.guard.sequence && !isnothing(a) && !isnothing(b) && a!=b &&
        a ∉ source.blocked && b ∉ source.blocked && isdisjoint((event,before,a,b),index.invalid)
end

# Only called with the atom(s) already independently sufficient on every
# negative example. Recheck the particular atom supplying the proof and
# reconstruct the ordered proof and its first private witness in one pass.
function execute_receipt_guard(program,atom,negative_features,negatives)
    length(negatives)==length(negative_features) || return nothing
    field,value=atom
    return singleton_cover(program,negatives) do i
        row=negative_features[i]
        haskey(row,field) && row[field]!=value
    end
end

function singleton_cover(holds,program,negatives)
    n=length(negatives)
    2<=n<=64 || return nothing
    full,loss=program.body.rules
    full.operation==:covered && loss.operation==:lost_on_deletion && full.kind==:all && loss.kind==:any &&
        full.index==loss.index==1 || error("Wrong consumer for a singleton guard")
    source=negatives[loss.index]
    # The deleted conjunction is empty, so this particular row becomes
    # unseparated. Its original occurrence must be returned to the caller.
    representative=holds(full.index)
    observe_rows(cover_reader(full.kind),(representative,)) &&
        observe_rows(cover_reader(loss.kind),(representative,)) || return nothing
    requirements=NamedTuple{(:source,:columns),Tuple{eltype(negatives),Vector{Int}}}[]
    sizehint!(requirements,n)
    for i in eachindex(negatives)
        holds(i)==representative || return nothing
        push!(requirements,(source=negatives[i],columns=[1]))
    end
    return (;status=:covered,selected=[1],requirements,deletion=NamedTuple[(;column=1,source)],
            unresolved=eltype(negatives)[])
end

# The receipt consumer needs only the first sufficient atom. Search in
# canonical x/y order and stop before materializing the unused alternatives.
function receipt_singleton!(request,r,rows,negatives)
    gate=request.guard
    isnothing(gate) && return nothing
    2<=length(negatives)<=64 || return nothing
    measured=@timed begin
        axis=all(j->r[1]!=rows[j][1],negatives) ? 1 : all(j->r[2]!=rows[j][2],negatives) ? 2 : 0
        axis==0 && return nothing
        source=receipt_guard_context(gate.load,gate.ledger,request.groups,request.index.invalid,gate.game)
        folded_singleton(source,request,rows,r,negatives,axis)
    end
    isnothing(measured.value) && return nothing
    return deliver_singleton!(source,gate,negatives,measured)
end

function folded_singleton(source,request,rows,r,negatives,axis)
    receipt_guard_eligible(source,request) || return nothing
    cover=singleton_cover(source.program,negatives) do i
        rows[negatives[i]][axis]!=r[axis]
    end
    isnothing(cover) && return nothing
    return (;literals=[(axis==1 ? "x" : "y",r[axis])],cover)
end

function deliver_singleton!(source,gate,negatives,measured)
    (;claim,record,claimed,sequence,program)=source
    isempty(gate.deliveries) || error("Repeated guard projection")
    push!(gate.deliveries,(;claim,record,claimed,sequence,method=program.definition,program.body.reader,
        rows=length(negatives),supplied=1,witness=first(negatives),
        elapsed_ns=compression_ns(measured),allocated=measured.bytes))
    return measured.value
end

function publish_receipt_guard!(check,guard,sources)
    (isnothing(guard) || isempty(guard.deliveries)) && return
    delivered=only(guard.deliveries)
    origin=only(s for s in sources if s.material.family=="numeric_guard")
    m=origin.material
    m.proof.selected==[1] && length(m.proof.requirements)==delivered.rows &&
        only(m.proof.deletion).source==delivered.witness && length(m.receipt.fields)==1 ||
        error("A learned row reader did not reach the original guard")
    check["receipt_guard"]=(;version=RECEIPT_GUARD_VERSION,delivered...,target=origin.definition)
end
