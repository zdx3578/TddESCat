# All consumers supply the same data. Only the owner of a particular
# contract can turn an allowed index into an execution or a consequence.
module FactorUses
import ..TddESCat as T
const N=T.NativeActionCategory
const D=T.GeneratedReads
const SPACE="factor-use/"
const HEAD=SPACE*"head"
const EPISODES=SPACE*"history/"
const GAPS=SPACE*"missing/"
const EDITS=SPACE*"editor/"
const MATERIAL=SPACE*"repairs/"
const WORK=SPACE*"work/"

function snapshot(order)
    (;prefix=order.before,order.anchor,phase=:before,order.menu,order.build,order.catalog,
        order.protection,permissions=order.reads,generation=T.semantic_hash((order.anchor,order.reads)))
end

# Only share a column after including the new point in the equality test.
# Keep all original paths for withdrawal and the next differing query.
function coordinates(readings)
    width=length(last(readings))
    all(x->length(x)==width,readings) || error("Changed observation interface")
    owner=Dict{Vector{Int},Int}()
    columns=Vector{Int}[]
    aliases=Vector{Int}[]
    query=Int[]
    for j in 1:width
        raw=Int[x[j] for x in readings]
        partition=N.labels(raw)
        i=get!(owner,partition) do
            push!(columns,raw[1:end-1])
            push!(query,last(raw))
            push!(aliases,Int[])
            length(columns)
        end
        push!(aliases[i],j)
    end
    (;columns,query,aliases)
end

# Work backwards from an actual minimal obstruction. The source relation
# is the strict order of complete, consecutively collected invocations.
# The first invocation has no predecessor. An interrupted history does
# not supply a fictitious value or a boundary.
function predecessor!(history,slot,columns,query,core,order,cursor)
    while any(!iszero,cursor)
        for i in eachindex(cursor)
            iszero(cursor[i]) || (cursor[i]=order.input[cursor[i]])
        end
        # Equality labels for the entire permission, never the first option.
        # The empty preimage of the first element has a separate domain.
        labels=N.labels([iszero(j) ? nothing : history[j].allowed[slot] for j in cursor])
        allequal(labels[i] for i in core) && continue
        push!(columns,labels[1:end-1])
        push!(query,last(labels))
        return true
    end
    false
end

function factor!(work,snap,purpose,history,slot,readings)
    bindings=String[r.event for r in history]
    allowed=Set{Int}[Set(r.allowed[slot]) for r in history]
    (;columns,query,aliases)=coordinates([Vector{Int}[r.readings[slot] for r in history];[readings]])
    trace=NamedTuple[]
    order=nothing
    cursor=collect(1:length(history)+1)
    while true
        ordinal=length(trace)+1
        occurrence=T.semantic_hash((purpose,slot,ordinal))
        e=T.JointUse(snap.prefix,bindings,columns,allowed;purpose=occurrence,query)
        result=T.advance_search!(work,snap,e)
        if result.status in (:withdrawn,:pending)
            return (;aliases,trace,scope=String(result.status),need="evidence",options=Int[],
                cursor=result.status==:pending ? result.proof.cursor : nothing)
        end
        f=result.factor
        steps=isnothing(order) ? 0 : length(history)+1-last(cursor)
        push!(trace,(;occurrence,steps,result.proof.status,result.proof.minimal,
            result.proof.first,result.proof.checked,factor=f))
        f.need=="reading" || break
        if isnothing(order)
            T.goal_authority_active()
            order=T.ExperimentSearch.derive_order(N.CHANNEL[],length(cursor))
        end
        predecessor!(history,slot,columns,query,f.core,order,cursor) || break
    end
    f=last(trace).factor
    (;aliases,trace,f.scope,f.need,f.options,cursor=nothing)
end

# Inputs and outputs are from actual producers on an identical action.
# The order of members is part of the binding. No collation by colour.
function interface(sites,paths,images)
    n=length(sites)
    n>0 && issorted(sites) && allunique(sites) && !isempty(paths) && allunique(paths) &&
        length(images)==length(paths) && all(v->length(v)==n,images) || error("Malformed use")
    # The default execution is the existing member order. Derive alternatives
    # from first differences of current roles, without a prescribed sorting axis.
    orders=[collect(1:n)]
    for v in Iterators.drop(images,1)
        changed=v .!= first(images)
        allequal(changed) && continue
        p=[findall(changed);findall(.!changed)]
        p in orders || push!(orders,p)
    end
    # Derive relationship columns from the images rather than assigning
    # meanings to the colours, sites or command ids.
    world=first.(images)
    method=Int[n]
    compute=Int[n,length(unique(images))]
    for v in images
        push!(method,length(unique(v)))
        push!(compute,count(!=(first(v)),v))
    end
    for (j,v) in pairs(images), i in 1:j-1
        equal=v .== images[i]
        append!(method,(Int(first(equal)),count(equal)))
        push!(compute,something(findfirst(!,equal),n+1))
    end
    # Orders are materialized only if different. Their identities must
    # still be bound to the same generating role on each subsequent use.
    key=T.semantic_hash((sites,paths,orders))
    (;sites,paths,images,orders,key,readings=[world,method,compute])
end

function check_order(images,order,actual)
    n=length(actual)
    n>0 && length(order)==n && all(i->i isa Int,order) && isperm(order) &&
        all(v->length(v)==n,images) || throw(ArgumentError("Incomplete verification order or image"))
    comparisons=0
    verdict=Dict{Vector{Int},Bool}()
    allowed=Int[]
    for (i,v) in pairs(images)
        hit=get!(verdict,v) do
            for j in order
                comparisons+=1
                v[j]==actual[j] || return false
            end
            true
        end
        hit && push!(allowed,i)
    end
    (;allowed,comparisons)
end

function consume(x,factors)
    # Different proofs can have one common concrete use.
    function concrete(i,outputs)
        ids=factors[i].options
        isempty(ids) && return nothing
        all(j->checkbounds(Bool,outputs,j),ids) || error("Unbound executable role")
        allequal(outputs[j] for j in ids) ? outputs[first(ids)] : nothing
    end
    (;value=concrete(1,first.(x.images)),image=concrete(2,x.images),order=concrete(3,x.orders))
end

function observe(x,execution,actual;meter=nothing)
    length(actual)==length(x.sites) || error("Incomplete factor receipt")
    # Run a chosen verification before the comparison. The cold reference
    # uses direct vector equality and cannot borrow a learned decision.
    started=time_ns()
    selected=isnothing(execution.order) ? nothing : check_order(x.images,execution.order,actual)
    chosen=time_ns()
    reference=findall(==(actual),x.images)
    direct=time_ns()
    fixed=check_order(x.images,first(x.orders),actual)
    ended=time_ns()
    if !isnothing(meter) && !isnothing(selected)
        meter[] = meter[] .+ (Int(chosen-started),Int(direct-chosen),Int(ended-direct))
    end
    checks=[fixed;[check_order(x.images,o,actual) for o in Iterators.drop(x.orders,1)]]
    all(c->c.allowed==reference,checks) &&
        (isnothing(selected) || selected.allowed==reference) || error("Verification changed a permission")
    counts=Int[c.comparisons for c in checks]
    allowed=[findall(v->first(v)==first(actual),x.images),reference,
        findall(==(minimum(counts)),counts)]
    verdicts=[isnothing(execution.value) ? nothing : execution.value==first(actual),
        isnothing(execution.image) ? nothing : execution.image==actual,
        isnothing(selected) ? nothing : selected.comparisons==minimum(counts)]
    (;allowed,counts,verdicts,comparisons=isnothing(selected) ? nothing : selected.comparisons)
end

include("FactorInputs.jl")
include("FactorLanguage.jl")
include("FactorEdits.jl")
include("FactorBindings.jl")
include("FactorTrial.jl")
include("FactorSelection.jl")
include("FiniteDiscovery.jl")

gap_key(order)=GAPS*T.semantic_hash((order.anchor,order.selected))

function terminal_inputs(order,entry,action,forecast)
    input=T.freeze_effect_input(entry,action)
    input.scope.before==order.before && input.scope.command==order.selected &&
        first(order.selected)!=7 || error("Unbound factor consumer")
    endpoint=T.effect_reference(input,forecast)
    isnothing(endpoint) && return nothing
    base=D.raster(last(entry.observation.frames))
    signed=copy(base)
    for (i,value) in endpoint
        signed[i]=value
    end
    (;base,signed)
end

function questions(k,book,order,entry,action,forecast;prefix=nothing)
    snap=snapshot(order)
    at=2length(order.reads)
    invalid=k.dependencies.invalid
    blank(state)=(;state,pending=nothing,uses=NamedTuple[])
    isdisjoint(order.reads,invalid) || return blank("withdrawn")
    order.mode=="no_discovery" && return blank("disabled")
    inputs=terminal_inputs(order,entry,action,forecast)
    isnothing(inputs) && return blank("unsigned")
    retain=order.mode ∉ ("no_retention","shadow")
    pending=retain && order.mode!="no_failure" ? cleared(book,gap_key(order),invalid) : nothing
    !isnothing(pending) && pending.event ∉ order.reads && error("Foreign uncovered obligation")
    candidates=offered(order,inputs.base,inputs.signed,pending)
    uses=NamedTuple[]
    work=T.joint_workspace(k)
    for (i,r) in pairs(candidates)
        x=r.definition
        # A new syntax with an unchanged image is not a new opportunity.
        effect=reach(x,r.candidates)
        purpose=T.semantic_hash((order.anchor,order.before,order.selected,i,r.owner))
        prior=retain ? cleared(book,EPISODES*r.id,invalid) : nothing
        history=isnothing(prior) ? NamedTuple[] : prior.rows
        sources=String[p.event for p in history]
        issubset(sources,order.reads) && allunique(sources) ||
            error("Crossed command history")
        valid=r.binding ∉ invalid && r.id ∉ invalid && purpose ∉ invalid
        layers=valid ? [factor!(work,snap,purpose,history,j,x.readings[j]) for j in eachindex(x.readings)] : NamedTuple[]
        execution=valid ? consume(x,layers) : nothing
        edits=valid && retain && order.mode!="no_failure" ? new_edits(book,r,snap,at,invalid;work,prefix) : NamedTuple[]
        push!(uses,(;purpose,r.id,r.owner,r.problem,r.binding,valid,sources,origins=T.semantic_hash(r.origins),
            input=T.semantic_hash(x),evidence=T.semantic_hash(history),effect,layers,execution,edits))
    end
    selection=selection!(work,snap,book,order,candidates,uses,inputs.base,inputs.signed)
    wake=retain && order.mode!="no_failure" ? open_read(work,book,snap,prefix) : nothing
    (;state="signed",pending,uses,selection,wake)
end

function freeze(k,book,record,entry;recorded=nothing,prefix=nothing)
    order=record["search_experiment"]
    timed=@timed questions(k,book,order,entry,record["action"],record["adjacent_effect"].forecast;prefix)
    cost=isnothing(recorded) ? T.search_charge(timed,nothing,"factor") : recorded
    keys(cost)==(:elapsed_ns,:allocated,:compile_ns) && all(n->n isa Int && n>=0,cost) ||
        error("Invalid factor cost")
    body=(;version=8,control=false,order=order.seal,at=2length(order.reads),timed.value...,cost)
    (;body...,seal=T.semantic_hash(body))
end

function authorize(k,book,record,entry;prefix=nothing)
    plan=record["factor_uses"]
    actual=freeze(k,book,record,entry;recorded=plan.cost,prefix)
    plan==actual || error("Changed factor use before issue")
    true
end

function validate(plan,order,paid,entry,result)
    !plan.control && plan.version===8 && plan.at==2length(order.reads) &&
        plan.seal==T.semantic_hash(Base.structdiff(plan,(;seal=nothing))) &&
        plan.order==paid.seal==order.seal && paid.event==result.event["event_id"] &&
        paid.before==entry.event["event_id"]==result.event["before_ref"]==order.before &&
        order.selected==paid.selected==T.action_key(result.event["action"]) &&
        result.event["completion"]=="confirmed" && paid.event ∉ order.reads ||
        error("Changed factor receipt")
end

function impact(x,use,actual)
    errors(v)=isnothing(v) ? nothing : count(v .!= actual)
    references=errors.(x.images)
    active=errors(use.execution.image)
    added=map(use.edits) do p
        changed=isnothing(p.generated) ? nothing : errors(p.generated.image)
        (;p.id,without=errors(p.old),changed)
    end
    (;references,active,added)
end

# Only measured, already completed activities become inputs. An outstanding
# task remains a question. The original payment is never invoked a second time.
function feedback!(k,book,record,entry,result,groups,paid;meter=nothing)
    plan=record["factor_uses"]
    order=record["search_experiment"]
    validate(plan,order,paid,entry,result)
    event=paid.event
    stop(state)=(;state,event,plan.seal)
    plan.state=="signed" || return stop(plan.state)
    paid.boundary=="continuous" && book.anchor==order.anchor || return stop("boundary")
    invalid=k.dependencies.invalid
    isdisjoint(order.reads,invalid) && isdisjoint((order.seal,plan.seal,event),invalid) ||
        return stop("withdrawn")
    # The complete prefix is used for the independent-gain check. A fresh
    # confirmation may still teach an observation if *other* receipts had
    # no confirmation group. Never promote that to an independent gain.
    verdict=T.assess_source_independence(groups,event,order.reads[2:end])
    group=verdict.group
    separation=string(verdict.status)
    retain=!isnothing(group) && group ∉ invalid && isempty(verdict.overlap) &&
        order.mode ∉ ("no_retention","shadow")
    at=plan.at+1
    previous=get(book.stats,HEAD,nothing)
    if !isnothing(previous)
        previous.event==event && error("Duplicated factor payment")
        previous.at<at && previous.event in order.reads || error("Out-of-order factor feedback")
    end
    inputs=terminal_inputs(order,entry,record["action"],record["adjacent_effect"].forecast)
    rows=offered(order,inputs.base,inputs.signed,plan.pending)
    length(rows)==length(plan.uses) || error("Missing use")
    frozen=Dict{String,NamedTuple}()
    for u in plan.uses, e in u.edits
        isnothing(e.generated) && continue
        archive=cleared(book,EDITS*e.schema,invalid)
        (isnothing(archive) || last(archive.chain).id!=e.generated.id) && return stop("withdrawn")
        frozen[e.schema]=archive
    end
    actual=D.raster(last(result.observation.frames))
    gaps=member_gaps(order,rows,inputs.signed,actual)
    surface_scores=whole(rows,plan.uses,inputs.base,inputs.signed,actual)
    checked=NamedTuple[]
    origins=String[]
    for ref in order.reads[2:end]
        g=T.confirmation_group(groups,ref)
        isnothing(g) || push!(origins,g)
    end
    permission=unique([order.reads;origins;event;isnothing(group) ? String[] : [group]])
    snap=merge(snapshot(order),(;prefix=event,phase=:after,permissions=permission,at))
    binding_budget=min(4096,T.ExperimentSearch.COMMAND_BUDGET)
    allowance=Ref(T.ExperimentSearch.COMMAND_BUDGET-binding_budget)
    for (r,use) in zip(rows,plan.uses)
        x=r.definition
        r.id==use.id && use.input==T.semantic_hash(x) && r.binding==use.binding &&
            use.origins==T.semantic_hash(r.origins) ||
            error("Changed factor binding")
        prior=cleared(book,EPISODES*r.id,invalid)
        history=isnothing(prior) ? NamedTuple[] : prior.rows
        if !use.valid || !isdisjoint((r.id,r.binding,use.purpose),invalid) ||
                T.semantic_hash(history)!=use.evidence
            push!(checked,(;use.purpose,state="withdrawn"))
            continue
        end
        observed=actual[x.sites]
        outcome=observe(x,use.execution,observed;meter)
        comparison=impact(x,use,observed)
        edits=NamedTuple[]
        if retain
            for step in use.edits
                push!(edits,settle_edit!(k,book,snap,r,step,observed,group,allowance,frozen))
            end
            row=(;event,group,r.binding,x.readings,outcome.allowed)
            rows_after=NamedTuple[history;row]
            roots=unique(String[v for q in rows_after for v in (q.event,q.group)])
            support=unique([isnothing(prior) ? String[] : prior.support;r.binding;r.origins])
            book.stats[EPISODES*r.id]=(;rows=rows_after,roots,support)
        end
        push!(checked,(;use.purpose,state="measured",outcome,comparison,edits))
    end
    selection=settle_selection!(k,book,order,plan,rows,inputs.base,inputs.signed,actual,event,group,retain)
    distinctions=NamedTuple[]
    if retain && separation=="separate" && order.mode!="no_failure"
        for trial in chosen_distinctions(rows,plan.uses)
            push!(distinctions,settle_distinction!(k,book,snap,trial,actual,group))
        end
    end
    wake=retain && order.mode!="no_failure" ? settle_read!(k,book,snap,plan.wake) : nothing
    binding=retain && order.mode!="no_failure" ? binding_step!(k,book,snap;budget=binding_budget) : nothing
    if retain
        T.mark_cognitive_write!(:generated_routes)
        if order.mode!="no_failure"
            missing=unresolved(order,gaps,actual)
            book.stats[gap_key(order)]=(;event,groups=missing,roots=unique([event,group]),support=[order.seal])
        end
        book.stats[HEAD]=(;event,at)
    end
    (;state="checked",event,plan.seal,group,separation,retain,gaps,surface_scores,selection,binding,distinctions,wake,
        original=count(actual .!= inputs.signed),checked)
end

function settle!(k,book,record,checks,entry,result,groups,paid)
    meter=Ref((0,0,0))
    timed=@timed feedback!(k,book,record,entry,result,groups,checks["search_experiment"];meter)
    row=isnothing(paid) ? nothing : paid.row["factor_uses"]
    cost=T.search_charge(timed,row,"feedback")
    # Original clock readings are never instructions. Re-execute all
    # three verifiers on replay, and import only leaf timing fields.
    fields=(:chosen_ns,:direct_ns,:fixed_ns)
    amounts=isnothing(row) ? meter[] : map(k->T.recorded_amount(row["costs"]["verification"],String(k)),fields)
    sum(big,amounts)<=cost.elapsed_ns || error("Verification exceeds recorded feedback")
    (;timed.value...,costs=(;feedback=cost,verification=NamedTuple{fields}(amounts)))
end
end
