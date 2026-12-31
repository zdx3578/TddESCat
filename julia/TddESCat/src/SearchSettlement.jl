# A derived History can be rebuilt from the contiguous original trial log.
# Tickets and search evidence, unlike this index, live in the main transaction.
const SEARCH_HISTORY=Base.ScopedValues.ScopedValue{Any}(nothing)
const SEARCH_TICKET="unified_search"
const SEARCH_BUILD=Base.ScopedValues.ScopedValue{String}("")

search_slot(prefix)="partition/"*prefix
function search_protocol(session,frozen)
    v=get(session,"unified_search_version",0)
    v===0 && return (;history=nothing,mode=:full,build="")
    v===UNIFIED_SEARCH_VERSION && !frozen && get(session,"step_review_version",0)===1 ||
        error("Invalid search session")
    build=session["unified_search_build"]
    occursin(r"^[a-f0-9]{64}\z",build) || error("Missing search producer")
    (;history=GeneratedReads.History(),mode=checked_search_mode(session["unified_search_mode"]),build)
end

function active_search_inventory()
    if !goal_authority_active()
        return (;digest="reference",program="reference")
    end
    book=search_inventory()
    for (adapter,ops) in SEARCH_ADAPTERS, op in ops
        status=native_search_status(book,op,adapter)
        status==:ready || error("Unavailable native capability $adapter/$op: $status")
    end
    (;book.digest,program=NativeActionCategory.CHANNEL[].identity["program"])
end

struct SearchBefore
    kind::Symbol
    origin::String
    command::NTuple{3,Int}
    sequence::Int
    reads::Vector{String}
end

function search_step!(k,s,e::SearchBefore)
    e.kind==:before_use && !isempty(e.reads) && e.origin==s.prefix==last(e.reads) && first(e.reads)==s.anchor &&
        allunique(e.reads) && all(in(s.permissions),e.reads) &&
        GeneratedReads.legal(e.command) && first(e.command) in s.menu && e.sequence>0 ||
        throw(ArgumentError("Illegal search opportunity"))
    index=k.dependencies
    isdisjoint(e.reads,index.invalid) || throw(ArgumentError("Withdrawn observation prefix"))
    (;plans,invalid,method)=search_bindings(k,s,e)
    requests=hasproperty(s,:reader) ? observed_requests(k,s.reader) : NamedTuple[]
    terminal=search_terminal(k,s,requests)
    mode=String(search_mode())
    body=(;version=UNIFIED_SEARCH_VERSION,s.anchor,s.prefix,s.catalog,s.build,e.command,e.sequence,
        s.menu,s.protection,mode,plans=deepcopy(plans),invalid,requests,method,reads=e.reads)
    isnothing(terminal) || (body=merge(body,(;terminal)))
    (;body...,seal=semantic_hash(body))
end

function published_search(bank,prefix)
    previous=get(bank.search_events,search_slot(prefix),nothing)
    isnothing(previous) && return nothing
    get(previous.record,:status,nothing)=="withdrawn" && return nothing
    previous
end

function search_bindings(k,s,e)
    index=k.dependencies
    previous=published_search(k.constructions,e.origin)
    plans=NamedTuple[]
    invalid=String[]
    if !isnothing(previous) && previous.anchor==s.anchor
        previous.sequence<e.sequence && previous.catalog==s.catalog && previous.build==s.build ||
            throw(ArgumentError("Future or foreign search program"))
        for p in previous.plans
            owner=get(index.owners,p.id,nothing)
            if p.id in index.invalid || isnothing(owner)
                push!(invalid,p.id)
            else
                owner.origin.definition==p.definition && owner.origin.source==e.origin &&
                    owner.origin.fields==p.fields && issubset(owner.reads,e.reads) &&
                    isdisjoint(owner.reads,index.invalid) || error("Unproved search binding")
                push!(plans,p)
            end
        end
    end
    method=sealed_search_method(k,!isnothing(previous) && previous.anchor==s.anchor ? previous : nothing,e,invalid)
    # No generator can supply a result without a live input plan.
    if isempty(plans) && !isnothing(method)
        push!(invalid,method.id)
        method=nothing
    end
    (;plans,invalid,method)
end

# The receipt can add facts, withdraw authority, and invalidate a waiting
# consumer. It cannot retrospectively choose a different pre-action binding.
function live_search_issue(k,s,issue)
    event=SearchBefore(:before_use,issue.prefix,issue.command,issue.sequence,issue.reads)
    active=search_bindings(k,s,event)
    active.plans==issue.plans && active.method==issue.method && active.invalid==issue.invalid || return false
    for request in issue.requests
        id=request.old
        isnothing(id) && continue
        index=k.dependencies
        owner=get(index.owners,id,nothing)
        !isnothing(owner) && id ∉ index.invalid && haskey(k.constructions.search_frontiers,id) &&
            owner.origin.kind==:search_wait && owner.origin.problem==request.problem &&
            issubset(owner.reads,issue.reads) && isdisjoint(owner.reads,index.invalid) || return false
    end
    true
end

function freeze_search(k,obs,reader,sequence;terminal_cost=nothing)
    identity=active_search_inventory()
    use=SearchBefore(:before_use,reader.before,reader.command,sequence,reader.reads)
    snapshot=(;reader,terminal_cost,prefix=reader.before,reader.anchor,phase=:before,menu=collect(obs.available_actions),
        generation=k.dependencies.generation,protection=reader.extent,permissions=reader.reads,
        build=isempty(SEARCH_BUILD[]) ? identity.program : SEARCH_BUILD[],catalog=identity.digest)
    advance_search!(k,snapshot,use)
end

function verify_search(k,obs,record,sequence)
    required=!isnothing(SEARCH_HISTORY[]) && haskey(record,"generated_reads")
    haskey(record,SEARCH_TICKET)==required || error("Missing or unsolicited search commitment")
    if required
        cost=get(get(record[SEARCH_TICKET],:terminal,(;)),:cost,nothing)
        actual=freeze_search(k,obs,record["generated_reads"],sequence;terminal_cost=cost)
        record[SEARCH_TICKET]==actual || error("Changed search authority before dispatch")
    end
    true
end

# Only two applications of a common operation to the same real occurrence
# domain create a sharing opportunity. The root records no implementation,
# feature names, ranking, or requested number of new coordinates.
struct ObservedRefinement
    kind::Symbol
    origin::String
    issue::NamedTuple
    blocks::Vector{GeneratedReads.Fiber}
    shared::Vector{GeneratedReads.Fiber}
    streams::Dict{Int,GeneratedReads.Word}
    actual::Dict{Int,Int}
end

function search_charge(t,paid,key)
    if !isnothing(paid)
        prior=paid["costs"][key]
        return (;elapsed_ns=recorded_amount(prior,"elapsed_ns"),allocated=recorded_amount(prior,"allocated"),
            compile_ns=recorded_amount(prior,"compile_ns"))
    end
    (;elapsed_ns=round(Int,t.time*1e9),allocated=t.bytes,compile_ns=round(Int,t.compile_time*1e9))
end

function direct_search_guard(e,trial)
    # No candidate is allowed to consume this result as an input.
    baseline=GeneratedReads.refine(e.blocks,e.actual)
    if !isnothing(trial) && trial.status==:verified
        PurePrograms.refinement(e.blocks,e.actual,trial.groups)
        check_partition(trial.groups,baseline)
    end
    baseline
end

function refinement_requirement(e,s,parent,paid,conflict)
    role=(;arity=projection_arity(e.streams),domain=s.protection,anchor=s.anchor,
        equality="ordered_fibres",roles=("prior","observation"),phase="after")
    problem=semantic_hash(role)
    # All operands here belong to the original two applications. Reference
    # values are committed prior to constructing any candidate catalogue.
    origin=(;problem,e.origin,before=e.issue.prefix,conflict,
        parents=semantic_hash(parent),histories=semantic_hash([b.answers for b in e.blocks]),shared=semantic_hash(paid),
        consumed=semantic_hash([(i,e.actual[i],e.streams[i]) for i in sort!(collect(keys(e.actual)))]))
    (;role,origin,occurrence=semantic_hash(origin))
end

function find_refinement(k,s,e,root,parent,paid,trial)
    width=root.role.arity
    first_use=isempty(e.issue.plans)
    prior=first_use ? collect(1:width) : first(e.issue.plans).fields
    failed=trial.status==:conflict
    mode=search_mode()
    blocked=mode==:no_discovery || failed && mode==:no_failure || !failed && mode==:no_opportunity
    if trial.status==:overrefined
        return (;trigger="incompatible",status="waiting",keys=Vector{Int}[],reason="different_domain")
    elseif blocked
        return (;trigger="masked",status="waiting",keys=failed ? Vector{Int}[] :
            [p.fields for p in e.issue.plans],reason="comparison")
    elseif !failed && !first_use && isempty(prior)
        return (;trigger="none",status="satisfied",keys=[prior],reason="already_minimal")
    elseif first_use && isempty(e.actual)
        return (;trigger="none",status="satisfied",keys=Vector{Int}[],reason="no_distinction")
    end
    target=NativeActionCategory.labels(Int[get(e.actual,i,0) for i in eachindex(parent)])
    proof=search_minima(k,s,e.streams,parent,paid,target)
    if proof.status!=:ready
        return (;trigger="blocked",status=String(proof.status),keys=Vector{Int}[],proof,
            reason=proof.status==:pending ? "resume" : "finite_vocabulary")
    end
    fields=[p.fields for p in proof.good]
    # Suppress only the already paid projection. Legal alternatives still
    # see the same domain, original material and verifier.
    masked=length(first(fields))<length(prior) && !failed ?
        search_minima(k,s,e.streams,parent,nothing,target) : nothing
    cheaper=!isnothing(masked) && masked.status==:ready &&
        length(first(fields))<length(first(masked.good).fields)
    if !failed && !first_use && fields==[p.fields for p in e.issue.plans]
        return (;trigger="none",status="satisfied",keys=fields,proof,masked,reason="unchanged")
    end
    trigger=failed ? (first_use ? "collision" : "failure") :
        cheaper ? "opportunity" : first_use ? "none" : "refinement"
    publish=trigger!="none"
    (;trigger,status=publish ? "ready" : "satisfied",keys=publish ? fields : Vector{Int}[],
        proof,masked,reason=publish ? "verified" : "equivalent")
end

function refinement_programs!(k,s,e,root,result)
    plans=NamedTuple[]
    search_mode()==:no_retention && return plans
    for fields in result.keys
        definition=semantic_hash((root.origin.problem,fields,s.catalog,s.build))
        id="search-use/"*semantic_hash((root.occurrence,definition,e.issue.seal))
        origin=(;kind=:search_use,definition,fields,source=e.origin)
        register_consumer!(k.dependencies,id,origin;reads=[e.issue.reads;e.origin])
        birth=if result.trigger in ("failure","opportunity","collision","refinement")
            replaced=isempty(e.issue.plans) ? nothing : first(e.issue.plans).fields
            (;trigger=result.trigger,event=e.origin,occurrence=root.occurrence,replaced)
        else
            only(p.birth for p in e.issue.plans if p.fields==fields)
        end
        push!(plans,(;id,definition,fields,birth))
    end
    plans
end

function search_step!(k,s,e::ObservedRefinement)
    issue=e.issue
    e.kind==:receipt && issue.version==UNIFIED_SEARCH_VERSION && issue.reads==s.permissions && issue.prefix==last(issue.reads) &&
        first(issue.reads)==s.anchor && first(issue.command) in s.menu &&
        issue.anchor==s.anchor && issue.prefix!=s.prefix && issue.seal==semantic_hash(Base.structdiff(issue,(;seal=nothing))) &&
        issue.build==s.build && issue.catalog==s.catalog && issue.mode==String(search_mode()) &&
        issue.protection==s.protection && e.origin==s.prefix && s.phase==:after ||
        throw(ArgumentError("Mismatched observed refinement"))
    n=prod(s.protection)
    bank=k.constructions
    slot=search_slot(e.origin)
    all(i->i in 1:n,keys(e.actual)) && keys(e.streams)==keys(e.actual) ||
        throw(ArgumentError("Unaligned source streams"))
    isdisjoint(k.dependencies.invalid,(issue.reads...,e.origin)) ||
        throw(ArgumentError("Invalidated common occurrence"))
    old=get(bank.search_events,slot,nothing)
    preparation=@timed begin
        live=isnothing(old) && live_search_issue(k,s,issue)
        parent=search_parents(e.blocks,n)
        shared_parents=search_parents(e.shared,n)
        paid=Int[last(e.shared[i].answers) for i in shared_parents]
        (;parent,paid,live)
    end
    (;parent,paid,live)=preparation.value
    if !isnothing(old)
        # Idempotent replay compares original operands without invoking
        # a programme which may have been retired by this very receipt.
        root=refinement_requirement(e,s,parent,paid,old.root.origin.conflict)
        old.issue==issue.seal && old.root==root && old.receipt==get(s,:receipt,nothing) ||
            throw(ArgumentError("Changed search receipt"))
        return (;groups=GeneratedReads.refine(e.blocks,e.actual),record=deepcopy(old.record))
    end
    if !live
        # Keep the paid observation and direct result. No use, induction,
        # price credit or dependent publication can come from this ticket.
        groups=GeneratedReads.refine(e.blocks,e.actual)
        root=refinement_requirement(e,s,parent,paid,Int[])
        record=(;status="withdrawn",source=issue.seal)
        bank.search_events[slot]=(;issue=issue.seal,root,s.anchor,s.catalog,s.build,issue.sequence,
            receipt=get(s,:receipt,nothing),plans=NamedTuple[],record)
        return (;groups,record)
    end
    # The only candidate eligible for real use is one sealed BEFORE this
    # receipt. Trial keys found on this receipt first compete on the next.
    previous=isempty(issue.plans) ? nothing : first(issue.plans)
    fields=isnothing(previous) ? Int[] : previous.fields
    application=@timed apply_partition(e.blocks,parent,paid,e.streams,fields,e.actual)
    trial=application.value
    observed=@timed refinement_requirement(e,s,parent,paid,trial.status==:conflict ? collect(trial.witness) : Int[])
    root=observed.value
    real=!isnothing(previous) && trial.status==:verified && search_mode()!=:shadow
    baseline=@timed direct_search_guard(e,trial)
    comparison=@timed begin
        alternatives=NamedTuple[]
        for p in Iterators.drop(issue.plans,1)
            alternative=apply_partition(e.blocks,parent,paid,e.streams,p.fields,e.actual)
            valid=alternative.status==:verified && check_partition(alternative.groups,baseline.value)
            push!(alternatives,(;p.id,valid))
        end
        # Remove a single binding at the very same opportunity. Preserve all
        # siblings, then retest the superseded rule if the learning step had one.
        replaced=isnothing(previous) ? nothing : previous.birth.replaced
        counterfactual=if isnothing(replaced)
            nothing
        elseif replaced==fields
            trial.status==:verified
        else
            test=apply_partition(e.blocks,parent,paid,e.streams,replaced,e.actual)
            test.status==:verified && check_partition(test.groups,baseline.value)
        end
        (;alternatives,counterfactual)
    end
    probe=@timed method_test(e,parent,paid,baseline.value,trial,comparison.value.alternatives)
    # Record the actual equation before any inverse catalogue lookup.
    bank.search_events[slot]=(;issue=issue.seal,root)
    solve=@timed find_refinement(k,s,e,root,parent,paid,trial)
    result=solve.value
    restore=@timed begin
        revoked=String[p.id for p in comparison.value.alternatives if !p.valid]
        !isnothing(previous) && trial.status!=:verified && pushfirst!(revoked,previous.id)
        failed=probe.value.tested && !probe.value.valid ? [revoked;issue.method.id] : revoked
        isempty(failed) || advance_search!(k,s,SearchWithdrawal(:withdrawal,e.origin,failed))
        evidence=isempty(issue.requests) ? NamedTuple[] : settle_requests!(k,issue,s.reader,s.after,e.origin)
        terminal=settle_terminal!(k,s,issue,e.origin)
        retained=filter(key->!any(p->p.fields==key && p.id in revoked,issue.plans),result.keys)
        plans=refinement_programs!(k,s,e,root,merge(result,(;keys=retained)))
        (;plans,revoked,evidence,terminal)
    end
    (;plans,revoked,evidence,terminal)=restore.value
    induction=@timed revise_search_method!(k,s,e,root,trial,result,plans,probe.value,parent,paid,baseline.value)
    method=induction.value
    if result.status=="pending"
        bank.search_frontiers[slot]=result.proof.cursor
    end
    receipt=get(s,:recorded,nothing)
    costs=(;preparation=search_charge(preparation,receipt,"preparation"),
        application=search_charge(application,receipt,"application"),
        observed=search_charge(observed,receipt,"observed"),direct=search_charge(baseline,receipt,"direct"),
        comparison=search_charge(comparison,receipt,"comparison"),solve=search_charge(solve,receipt,"solve"),
        publish=search_charge(restore,receipt,"publish"),probe=search_charge(probe,receipt,"probe"),
        induction=search_charge(induction,receipt,"induction"))
    chosen=method.applied ? probe.value.groups : real ? trial.groups : baseline.value
    image=semantic_hash([(b.sites,b.answers) for b in chosen])
    record=(;version=UNIFIED_SEARCH_VERSION,source=issue.seal,root,previous,
        tested=fields,trial=String(trial.status),applied=real,revoked,evidence,
        alternatives=comparison.value.alternatives,counterfactual=comparison.value.counterfactual,
        original=length(e.actual),members=n,representatives=length(chosen),image,result,plans,costs,method)
    isnothing(terminal) || (record=merge(record,(;terminal)))
    bank.search_events[slot]=(;issue=issue.seal,root,s.anchor,s.catalog,s.build,issue.sequence,receipt=get(s,:receipt,nothing),
        plans,record=deepcopy(record))
    (;groups=chosen,record)
end

function settle_search!(k,issue,reader,after,event,status,paid;groups=nothing)
    history=SEARCH_HISTORY[]
    !isnothing(history) && issue.prefix==event["before_ref"] && issue.command==action_key(event["action"]) &&
        issue.sequence==event["sequence"] || error("Crossed search receipt")
    ref=event["event_id"]
    terminal_source=hasproperty(issue,:terminal) ? terminal_basis(groups,issue,ref) : nothing
    contents=(ref,issue.seal,reader.seal,status,event["response_blob"],after.guid,
        after.state,after.levels_completed,after.full_reset,[GeneratedReads.screen(f) for f in after.frames])
    receipt=semantic_hash(isnothing(terminal_source) ? contents : (contents,terminal_source))
    previous=get(k.constructions.search_events,search_slot(ref),nothing)
    if !isnothing(previous)
        previous.receipt==receipt || throw(ArgumentError("Changed paid search receipt"))
        return deepcopy(previous.record)
    end
    status=="settled" || return (;status,source=issue.seal)
    recorded=isnothing(paid) ? nothing : paid.row[SEARCH_TICKET]
    report=Ref{Any}(nothing)
    function observe(d,delta,shared,streams,actual)
        d.before==issue.prefix && delta.event==ref && delta.command==issue.command ||
            error("Changed sharing event")
        if d.anchor!=issue.anchor || GeneratedReads.source_ids(d)!=issue.reads ||
                !isdisjoint(k.dependencies.invalid,issue.reads)
            report[]=(;status="withdrawn",source=issue.seal)
            return GeneratedReads.refine(d.paths,actual)
        end
        snapshot=(;prefix=ref,d.anchor,phase=:after,reader,after,receipt,terminal_source,menu=delta.menu,generation=k.dependencies.generation,
            protection=issue.protection,permissions=issue.reads,issue.build,issue.catalog,recorded)
        use=ObservedRefinement(:receipt,ref,issue,d.paths,shared,streams,actual)
        result=advance_search!(k,snapshot,use)
        report[]=result.record
        result.groups
    end
    GeneratedReads.refresh!(history,k,after,ref;observe)
    isnothing(report[]) && return (;status="unavailable",source=issue.seal)
    report[]
end
