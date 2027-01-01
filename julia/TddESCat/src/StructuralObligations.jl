"""Localize lost distinctions on an observed computation, retaining
different implementations of identical partitions for later queries."""
module StructuralObligations
import ..TddESCat as T
const D=T.DirectionalConditions
const R=T.MotionRevisions
const Datum=Union{Nothing,Int}

# Share only the mathematical subproblem inside one prospective or paid
# pass. Authorization, loss locations, provenance and ledger entries
# remain separate. No entry persists across an event or a withdrawal.
const PASS=Base.ScopedValues.ScopedValue{Union{Nothing,Dict{Tuple,NamedTuple}}}(nothing)
function grouped(f)
    Base.ScopedValues.with(f,PASS=>Dict{Tuple,NamedTuple}())
end

function project(columns,answers,query,events;limit)
    batch=PASS[]
    isnothing(batch) && return R.project(columns,answers,query,events;limit)
    key=(columns,answers,query,events,limit)
    proof=get!(batch,key) do
        R.project(columns,answers,query,events;limit)
    end
    deepcopy(proof)
end


struct Node
    name::String
    parents::Vector{String}
    values::Vector{Datum}
    current::Datum
    selectable::Bool
end
function node(name,parents,values,current;selectable=true)
    all(v->isnothing(v) || v isa Int,values) && (isnothing(current) || current isa Int) ||
        throw(ArgumentError("Unknown structural reading"))
    Node(name,collect(parents),collect(values),current,selectable)
end

mutable struct Book
    entries::Dict{String,NamedTuple}
    withdrawn::Set{String}
    trials::Dict{String,NamedTuple}
end
Book()=Book(Dict(),Set(),Dict())

function signature(data,nodes)
    T.semantic_hash((data,[(n.name,n.parents,n.values,n.current,n.selectable) for n in nodes]))
end

function snapshot(ledger,ticket,scope,command,binding,events,groups,outputs,nodes,top)
    data=ticket.data
    T.semantic_hash(data)==ticket.seal==ledger.pending || throw(ArgumentError("Unfrozen projection graph"))
    row=only(filter(r->r.command==command && r.binding==binding && scope in (r.needs,r.ensures),data.records))
    length(events)==length(groups)==length(outputs) && allunique(events) &&
        all(v->v isa String && !isempty(v),Iterators.flatten((events,groups))) &&
        all(y->y isa Bool,outputs) || throw(ArgumentError("Unbound projection history"))
    index=Dict{String,Int}()
    for (i,n) in pairs(nodes)
        length(n.values)==length(outputs) && !isempty(n.name) && !haskey(index,n.name) &&
            allunique(n.parents) && all(haskey(index,p) for p in n.parents) ||
            throw(ArgumentError("Invalid projection dependency"))
        index[n.name]=i
    end
    haskey(index,top) || throw(ArgumentError("No failed predicate"))
    c=T.Truth(row.condition)
    nodes[index[top]].current==(c==T.unknown_truth ? nothing : Int(c==T.proven)) ||
        throw(ArgumentError("Projection differs from frozen condition"))
    identity=(;ticket=ticket.seal,scope,binding,command,top,events=copy(events),groups=copy(groups),
        outputs=copy(outputs),reader=row.effect)
    seal=signature(identity,nodes)
    get!(ledger.graphs,(command,binding,scope),seal)==seal ||
        throw(ArgumentError("Projection already frozen for this direction"))
    (;identity,nodes=deepcopy(nodes),seal)
end

# Work backwards over only the nodes on the failed projection. At a
# reconvergence stop a branch as soon as its inputs still distinguish.
function boundaries(nodes,top,indices)
    by_id=Dict(n.name=>n for n in nodes)
    losses=NamedTuple[]
    unavailable=NamedTuple[]
    for i in indices
        queue=String[top]
        seen=Set{String}()
        for name in queue
            name in seen && continue
            push!(seen,name)
            n=by_id[name]
            if isnothing(n.values[i]) || isnothing(n.current)
                push!(unavailable,(;i,name))
            elseif n.values[i]==n.current
                for parent in n.parents
                    p=by_id[parent]
                    if isnothing(p.values[i]) || isnothing(p.current)
                        push!(unavailable,(;i,name=parent))
                    elseif p.current!=p.values[i]
                        push!(losses,(;i,parent,child=name,previous=p.values[i],now=p.current))
                    else
                        push!(queue,parent)
                    end
                end
            end
        end
    end
    (;losses,unavailable=unique(unavailable))
end

# Historical fits are reconstruction only. Retain the entire partition
# class, including aliases, and split it when the next query differs.
function trace_structural_obligations!(book,ledger,frozen,event;limit=4096)
    (;identity,nodes)=frozen
    signature(identity,nodes)==frozen.seal &&
        get(ledger.receipts,event,nothing)==identity.ticket ||
        throw(ArgumentError("Graph or receipt mismatch"))
    facts=get(ledger.facts,identity.scope,())
    event ∉ identity.events || throw(ArgumentError("Event reused from history"))
    fact=only(r for r in facts if r.event==event && r.binding==identity.binding &&
        r.effect==identity.reader)
    fact.graph==frozen.seal || throw(ArgumentError("Graph was not frozen for this payment"))
    prior=get(book.entries,fact.id,nothing)
    isnothing(prior) || prior.reason==:limited && limit>prior.limit ||
        throw(ArgumentError("Already revised"))
    blocked=fact.outcome==:refuted
    affected=blocked ? sort!([k for k in keys(ledger.proofs)
        if D.reaches(ledger,k,identity.scope) && isempty(D.active(ledger,k))]) : String[]
    function record(reason;losses=NamedTuple[],unavailable=NamedTuple[],proof=nothing,trial=nothing)
        result=(;reason,affected,losses,unavailable,proof,trial,event,scope=identity.scope,
            graph=frozen.seal,measured=fact.measured,limit)
        book.entries[fact.id]=deepcopy(result)
        result
    end
    blocked || return record(fact.outcome)
    identity.scope in ledger.revoked || error("Refuted scope is still active")
    union!(book.withdrawn,ledger.invalid)
    event ∉ book.withdrawn && fact.group ∉ book.withdrawn &&
        isdisjoint(book.withdrawn,identity.events) && isdisjoint(book.withdrawn,identity.groups) ||
        return record(:withdrawn_history)
    # Before a direction was proposed its history can be used for fitting.
    # Later paid occurrences must agree with their original measured effect.
    index=Dict(e=>i for (i,e) in pairs(identity.events))
    for p in facts
        p.binding==identity.binding && haskey(index,p.event) || continue
        i=index[p.event]
        p.group==identity.groups[i] && p.measured==D.value(identity.outputs[i]) ||
            throw(ArgumentError("Altered reconstruction history"))
    end
    y=fact.measured==T.proven
    crossed=findall(!=(y),identity.outputs)
    isempty(crossed) && return record(:rule_refuted)
    (;losses,unavailable)=boundaries(nodes,identity.top,crossed)
    top=only(n for n in nodes if n.name==identity.top)
    conflicts=[i for i in crossed if top.values[i]==top.current]
    isempty(conflicts) && return record(isempty(unavailable) ? :rule_refuted : :missing_read;unavailable)
    selectable=filter(n->n.selectable,nodes)
    isempty(selectable) && return record(:no_read;losses,unavailable)
    columns=[vcat(n.values,n.current) for n in selectable]
    query=[n.current for n in selectable]
    answers=Int[identity.outputs;y]
    events=[identity.events;event]
    groups=[identity.groups;fact.group]
    proof=project(columns,answers,query,events;limit)
    if proof.status!="defined"
        return record(proof.status=="limited" ? :limited : :unresolved;losses,unavailable,proof)
    end
    proof.answer==Int(y) && all(p->p.answer==Int(y),proof.alternatives) ||
        error("An accepted repair loses the triggering receipt")
    names=getproperty.(selectable,:name)
    # A counterexample never certifies its own repair.
    used=sort!(unique([i for p in proof.alternatives for k in p.key for i in proof.aliases[k]]))
    body=(;scope=identity.scope,graph=frozen.seal,columns,answers,names,events,groups,used,
        identity.binding,identity.reader,identity.command)
    trial=T.semantic_hash(body)
    book.trials[trial]=body
    record(:trial;losses,unavailable,proof,trial)
end

function withdraw!(book::Book,ledger,sources)
    all(s->s isa String && !isempty(s) && !startswith(s,"implication/"),sources) ||
        throw(ArgumentError("Invalid structural source"))
    union!(book.withdrawn,ledger.invalid,sources)
    for s in sources
        D.withdraw!(ledger,s)
    end
    retired=sort!([id for (id,t) in book.trials if id in book.withdrawn ||
        !isdisjoint(book.withdrawn,t.events) || !isdisjoint(book.withdrawn,t.groups)])
    union!(book.withdrawn,retired)
    retired
end

function retry(book,trial,scope,binding,command,values;limit=4096)
    t=book.trials[trial]
    T.semantic_hash(t)==trial || error("Changed repair definition")
    (scope,binding,command)==(t.scope,t.binding,t.command) || return (;status=:outside)
    trial ∉ book.withdrawn && isdisjoint(book.withdrawn,t.events) && isdisjoint(book.withdrawn,t.groups) ||
        return (;status=:withdrawn)
    all(k->isnothing(get(values,k,nothing)) || values[k] isa Int,t.names) ||
        throw(ArgumentError("Invalid structural query"))
    query=Datum[get(values,k,nothing) for k in t.names]
    missing=String[t.names[i] for i in t.used if isnothing(query[i])]
    isempty(missing) || return (;status=:missing_read,missing)
    proof=project(t.columns,t.answers,query,t.events;limit)
    (;status=Symbol(proof.status),proof,trial,scope,binding,command,outcome=proof.answer)
end
# Install a new trial, never overwrite the refuted predicate. Paid roots
# supply a training path, not prospective confirmation or control.
function register!(ledger,book,trial,old)
    t=book.trials[trial]
    T.semantic_hash(t)==trial && any(side->D.claim_key(old,side)==t.scope,D.SIDES) ||
        throw(ArgumentError("Repair belongs to a different statement"))
    refs=unique([trial;t.events;t.groups])
    isdisjoint(book.withdrawn,refs) && isdisjoint(ledger.invalid,refs) && t.scope in ledger.revoked ||
        throw(ArgumentError("Repair has no current refutation or lost its evidence"))
    q=D.Statement(old.scope,old.purpose,trial,"projection/"*trial,old.effect)
    for side in D.SIDES
        D.support!(ledger,q,side,refs)
    end
    q
end
end
using .StructuralObligations: trace_structural_obligations!
