# Only the final commit of a real, ordinary intervention binds this value.
# A settled checkpoint, final save or startup by itself is not such an event.
const GENERATOR_SETTLEMENT=Base.ScopedValues.ScopedValue{Union{Nothing,String}}(nothing)

function eligible_revision_material(m,groups,excluded)
    haskey(m,"receipt") && !haskey(m["receipt"],"role_cover") || return nothing
    m["family"] in ("numeric_guard","count_decoder") || return nothing
    conditions=m["proof"]["requirements"]
    2<=length(conditions)<=64 || return nothing
    reads=unique(String[m["event"];m["reads"]])
    origins=unique([confirmation_group(groups,e) for e in reads])
    nothing in origins && return nothing
    refs=sort!(String[origins...])
    isdisjoint(excluded,refs) || return nothing
    rows=[Int[r["columns"]...] for r in conditions]
    all(r->!isempty(r) && first(r)>0 && issorted(r) && allunique(r),rows) || return nothing
    (;material=m,reads,groups=refs,rows,distinct=unique(rows))
end

# Offline recovery can read sealed evidence without opening a service.
# Online selection must go through the active worker.
function recorded_revision_pair(items)
    candidates=Int[]
    repeated=Int[]
    pair=Int[]
    for (i,item) in pairs(items)
        rows=item.distinct
        copies=length(rows)==1
        copies && !isempty(pair) && continue
        copies || any(a->any(b->length(a)<length(b) && issubset(a,b),rows),rows) || continue
        pool=copies ? repeated : candidates
        for prior in pool
            isdisjoint(items[prior].groups,item.groups) || continue
            copies || return [prior,i]
            pair=[prior,i]
            break
        end
        any(j->items[j].groups==item.groups,pool) || push!(pool,i)
    end
    !isempty(pair) && return pair
    pool=isempty(candidates) ? repeated : candidates
    isempty(pool) ? Int[] : [first(pool)]
end

function native_revision_pair(worker,items)
    isempty(items) && return Int[]
    # Group numbers are local to a single comparison. No evidence or
    # permission is inherited from another root with an equal row table.
    groups=Dict{String,Int}()
    input=IOBuffer()
    println(input,length(items))
    for item in items
        ids=[get!(groups,group,length(groups)+1) for group in item.groups]
        println(input,length(ids),' ',length(item.distinct))
        println(input,join(ids,' '))
        for row in item.distinct
            println(input,length(row))
            println(input,join(row,' '))
        end
    end
    result=NativeActionCategory.exchange(worker,input,"revision_roots")
    length(result)<=2 && issorted(result) && allunique(result) && all(i->i in eachindex(items),result) &&
        (length(result)<2 || isdisjoint(items[result[1]].groups,items[result[2]].groups)) ||
        error("Unbound revision pair")
    result
end

function revision_roots(materials,groups;excluded=())
    items=NamedTuple[]
    for m in materials
        item=eligible_revision_material(m,groups,excluded)
        isnothing(item) || push!(items,item)
    end
    isempty(items) && return NamedTuple[]
    worker=NativeActionCategory.CHANNEL[]
    isnothing(worker) && !isnothing(LIVE_AUTHORITY[]) && error("Missing revision worker")
    selected=isnothing(worker) ? recorded_revision_pair(items) : native_revision_pair(worker,items)
    roots=NamedTuple[]
    for i in selected
        item=items[i]
        id=response_digest(item.material)
        owner=method_owner(item.material["family"],id)
        push!(roots,(;id,item.reads,item.groups,owner,reader=cover_reader(),item.rows))
    end
    roots
end

function revision_materials(sources,interventions)
    result=Any[sources...]
    for r in interventions
        for s in get(get(r,"discovery",Dict()),"sources",())
            haskey(s,"material") && response_digest(s["material"])==s["definition"] ||
                throw(ArgumentError("Changed revision source"))
            push!(result,s["material"])
        end
    end
    return result
end

include("GeneratorLineage.jl")
include("RevisionPublication.jl")
include("RevisionBounds.jl")
include("VisibleMaps.jl")
include("OrderedRevisions.jl")
include("FibreInvention.jl")
include("FibreAuthority.jl")
include("FibreLessons.jl")
include("FibrePolicy.jl")
include("FibreRuntime.jl")
include("RevisionRequests.jl")
include("RevisionClients.jl")
include("RevisionGaps.jl")
include("MethodObligations.jl")
include("RevisionRuntime.jl")
include("CoverReaderRevisions.jl")
include("ReceiptGuardReaders.jl")
include("ModifierPublication.jl")

function propose_cover_revision(materials,groups,scope;lineage=nothing)
    parent=isnothing(lineage) ? original_lineage() : lineage
    base=parent.generator
    roots=revision_roots(materials,groups;excluded=parent.groups)
    prefix=(;version=1,parent=base.definition,scope,roots)
    isnothing(lineage) || (prefix=merge(prefix,(;version=2,ancestors=parent.claims)))
    length(roots)==2 || return (;prefix...,status=:insufficient_roots)
    evidence=revision_trials(roots)
    evidence.status==:observed || return (;prefix...,status=evidence.status,evidence)
    method=deletion_definition(evidence.trials)
    rule=emit_deletion_rule(method,cover_reader())
    isnothing(rule) && return (;prefix...,status=method.status,evidence)
    candidate=revise_generator(base,rule)
    proof=(;method.status,method.roots,method.body,method.definition)
    isnothing(candidate) && return (;prefix...,status=:no_extension,evidence,method=proof)
    proposal=(;prefix...,status=:proposed,evidence,method=proof,
        child=candidate,permission=:comparison)
    return (;proposal...,id=response_digest(proposal))
end

function proposal_reads(proposal)
    union([proposal["parent"],proposal["method"]["definition"],proposal["child"]["definition"]],
        [s for r in proposal["roots"] for s in [r["id"];r["owner"];r["reads"];r["groups"]]])
end

function revision_scope(record)
    return (;game=record["game"],window=record["id"],revision=record["revision"],cutoff=record["raw_cutoff"])
end

# Replay on the immutable source, including its version, public roots and
# earliest witnesses. An invalid proposal has no effect on receipt ingestion.
function verify_cover_proposal(record,groups,invalid,game;lineage=original_lineage())
    d=record["discovery"]
    p=d["generator"]["proposal"]
    p["status"]=="proposed" || return :no_proposal
    live=d["generator"]["version"]===3
    d["version"]===5 && (live || d["generator"]["version"]===2) && record["game"]==game &&
        record["phase"]=="settled" && !record["frozen"] && isempty(record["cognition"]["open"]) ||
        return :ineligible
    p["parent"]==lineage.generator.definition==d["generator"]["parent"] || return :stale_parent
    live && !same_lineage(d["generator"],lineage) && return :stale_parent
    isdisjoint(proposal_reads(p),invalid) || return :withdrawn
    materials=revision_materials(d["sources"],record["interventions"])
    actual=propose_cover_revision(materials,groups,revision_scope(record);lineage=live ? lineage : nothing)
    response_digest(actual)==response_digest(p) || return :invalid_proof
    return :comparison
end

function current_cover_revisions(ledger,invalid)
    entries=NamedTuple[]
    for key in sort!(collect(keys(ledger)))
        startswith(key,"claim/") || continue
        claim=parse_json(ledger[key])
        claim["status"]=="comparison" && isdisjoint(claim["reads"],invalid) || continue
        push!(entries,(;key,claim))
    end
    return entries
end

function stage_cover_revisions(load,ledger,head,event,groups,invalid;guard_memo=nothing,derive=nothing)
    next=copy(ledger)
    results=NamedTuple[]
    now=event["event_id"]
    for key in sort!(collect(keys(ledger)))
        any(p->startswith(key,p),("claim/","adopt/","edit/","installed/","reader/","fold/")) || continue
        old=parse_json(ledger[key])
        old["status"] in ("comparison","adopted") && !isdisjoint(old["reads"],invalid) || continue
        old["status"]="withdrawn"
        old["retired"]=now
        next[key]=JSON.json(old)
        item=(;id=old["id"],record=old["record"],status=:withdrawn)
        kind=startswith(key,"adopt/") ? :adoption : startswith(key,"edit/") ? :modifier :
            startswith(key,"installed/") ? :modifier_adoption : startswith(key,"reader/") ? :reader :
            startswith(key,"fold/") ? :reader_adoption : nothing
        push!(results,isnothing(kind) ? item : merge(item,(;kind)))
    end
    seen=Set{String}()
    replaced=Set{String}()
    cursor=get(ledger,"cursor",nothing)
    ref=head
    while !isnothing(ref) && ref!=cursor
        ref in seen && error("Cyclic diagnosis chain")
        push!(seen,ref)
        record=load(ref)
        window=record["id"]
        d=get(record,"discovery",nothing)
        if record["source_sequence"]<event["sequence"] && !isnothing(d) && haskey(d,"generator")
            p=d["generator"]["proposal"]
            live=d["generator"]["version"]===3
            lineage=live ? active_lineage(load,ledger,groups,invalid,event["version_refs"]["game"]) : original_lineage()
            if p["status"]=="proposed"
                id=p["id"]
                key="claim/"*id
                if !haskey(next,key)
                    status=if window in replaced
                        :superseded
                    else
                        try
                            verify_cover_proposal(record,groups,invalid,event["version_refs"]["game"];lineage)
                        catch e
                            e isa InterruptException && rethrow()
                            :invalid_proof
                        end
                    end
                    reads=status==:comparison ? union(proposal_reads(p),lineage.reads) : String[]
                    next[key]=JSON.json((;id,record=ref,window,status,reads,claimed=now,sequence=event["sequence"]))
                    push!(results,(;id,record=ref,status))
                end
            end
            if live && window ∉ replaced && isdisjoint(lineage.reads,invalid)
                activate_transfer!(next,results,load,ledger,record,ref,event,groups,invalid,lineage)
                publish_modifier!(next,results,ledger,lineage,record,ref,event,invalid)
                publish_reader!(next,results,load,ledger,lineage,record,ref,event,groups,invalid;guard_memo,derive)
            end
        end
        push!(replaced,window)
        ref=record["previous_record"]
    end
    ref==cursor || error("Lost committed revision cursor")
    isnothing(head) || (next["cursor"]=head)
    return (;next,results)
end

Base.@nospecializeinfer function generator_transaction(store,event,phase,previous,@nospecialize(owners),progress)
    (isnothing(previous) || !haskey(owners,:run) || phase!="settled" || isnothing(GENERATOR_SETTLEMENT[]) ||
        GENERATOR_SETTLEMENT[]!=event["event_id"] || event["action"]["id"]==0 ||
        isnothing(progress) || !isempty(progress.open)) && return nothing
    run=owners.run
    (get(run,:recursive_discovery_version,0)==7 && get(run,:enforce_ordinary_closure,false) &&
        !get(run,:diagnosis_final,false) && hasproperty(run.state,:generator) &&
        any(c->c.event==event["event_id"],progress.closed)) || return nothing
    h=get(previous,"self_diagnosis",nothing)
    isnothing(h) && return nothing
    ledger=run.state.generator
    load(ref)=parse_json(String(read_blob(store,ref)))
    guard_memo=get(run,:receipt_guard_version,0)===RECEIPT_GUARD_VERSION ? role_memory() : nothing
    stage=stage_cover_revisions(load,ledger,h["record"],event,run.state.confirmations.seen,
        run.state.knowledge.dependencies.invalid;guard_memo,
        derive=get(run,:reader_derivation_version,0)===READER_DERIVATION_VERSION)
    stage.next==ledger && return nothing
    mark_cognitive_write!(:generator)
    return (;ledger,stage...,receipt=(;version=1,event=event["event_id"],source=h["record"],
        stage.results,before=response_digest(ledger),after=response_digest(stage.next)))
end

function published_revision_probe(store,run,learned,tasks,interventions,sources,game;lineage=original_lineage())
    learned.status==:generated || return (;status=:missing_knowledge)
    groups=run.state.confirmations.seen
    invalid=run.state.knowledge.dependencies.invalid
    for entry in current_cover_revisions(run.state.generator,invalid)
        record=parse_json(String(read_blob(store,entry.claim["record"])))
        p=record["discovery"]["generator"]["proposal"]
        (p["id"]==entry.claim["id"] && entry.claim["window"]==record["id"] &&
            verify_cover_proposal(record,groups,invalid,game;lineage)==:comparison) || continue
        blocked=union(Set(g for r in p["roots"] for g in r["groups"]),lineage.groups)
        refs=[id for r in interventions for id in (r.event,r.before)]
        append!(refs,[ref for s in sources for ref in [s.event;s.reads]])
        incoming=[confirmation_group(groups,id) for id in refs]
        (nothing in incoming || !isdisjoint(incoming,blocked)) && continue
        evidence=revision_trials(revision_roots(revision_materials(record["discovery"]["sources"],
            record["interventions"]),groups;excluded=lineage.groups))
        method=deletion_definition(evidence.trials)
        for task in tasks
            task.status in ("new_requirement","reuse_available") || continue
            controls=compare_cover_revision(learned,method,task.needs,task.strategies;parent=lineage.generator)
            return (;status=:compared,claim=entry.claim,task.cohort,controls)
        end
    end
    return (;status=:no_independent_target)
end

function generator_inputs(sources,interventions)
    observed=[Dict("discovery"=>Dict("sources"=>get(r.discovery,:sources,()))) for r in interventions
        if hasproperty(r,:discovery) && !isnothing(r.discovery)]
    inputs=parse_json(JSON.json((;sources,observed)))
    return (;sources=inputs["sources"],raw=inputs["observed"],observed=revision_materials((),inputs["observed"]))
end

function generator_diagnosis(store,run,scope,learned,sources,interventions,tasks,open;lineage=nothing,
                             inputs=generator_inputs(sources,interventions))
    materials=Any[inputs.sources;inputs.observed]
    groups=run.state.confirmations.seen
    active=isnothing(lineage) ? original_lineage() : lineage
    probe=published_revision_probe(store,run,learned,tasks,interventions,sources,scope.game;lineage=active)
    if isnothing(lineage)
        proposal=isempty(open) ? propose_cover_revision(materials,groups,scope) : (;status=:open_receipts)
        return (;version=2,parent=active.generator.definition,proposal,probe)
    end
    load(ref)=parse_json(String(read_blob(store,ref)))
    transfer=isempty(open) ? compare_live_revision(load,run.state.generator,active,groups,
        run.state.knowledge.dependencies.invalid,scope.game,inputs.raw) : (;status=:open_receipts)
    proposal=isempty(open) ? propose_cover_revision(materials,groups,scope;lineage) : (;status=:open_receipts)
    return (;version=3,parent=active.generator.definition,active=lineage_material(active),proposal,probe,transfer)
end
