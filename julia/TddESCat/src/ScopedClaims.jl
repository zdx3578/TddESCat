# Every ordinary declaration already owns its prediction. Only materialize
# extra edges for served queries and for constructed expressions. This avoids
# expanding all aliases in the scalar portfolio to attach an empty audience.
const SCOPED_USE_VERSION=6

include("ScopedPrograms.jl")

include("GoalSettlements.jl")
include("MotionSettlements.jl")
include("MotionApplications.jl")

# Keep each question's exact query list on its existing owner. These rows
# reference that list and the control ports instead of coupling every alias
# with every purpose. A grant has to be checked again at settlement.
function scoped_services(contracts,adopted)
    rows=NamedTuple[]
    controlled=Set(p.question for p in adopted if get(p,:kind,nothing)==:effect)
    seen=Set{String}()
    for c in contracts
        c.question in seen && error("A served question has two contracts")
        push!(seen,c.question)
        use=get(c,:control_use,nothing)
        experiment=c.source in (:experiment,:effect_discrimination,:intervention,:operational) ||
            any(k->hasproperty(c,k),(:projected_distinction,:construction_probe,:repair_probe,
                :role_binding_probe,:residual_omission_probe,:spatial_probe))
        roles=String["service"]
        isempty(c.queries) || push!(roles,"accompanying")
        experiment && push!(roles,"experiment")
        !isnothing(use) && isnothing(use.grant) && push!(roles,"control_validation")
        (c.question in controlled || !isnothing(use) && !isnothing(use.grant)) && push!(roles,"control")
        target=isnothing(use) ? nothing : use.scope
        push!(rows,(;reader=c.question,roles,target,queries=length(c.queries)))
    end
    issubset(controlled,seen) || error("Adopted proof has no served question")
    return sort!(rows;by=r->r.reader)
end

function scoped_proof_paths(q)
    origin=get(q,:qualification_origin,nothing)
    reads=get(q,:output_reads,())
    (isempty(reads) || isnothing(origin)) && return ()
    paths=Tuple[(first(reads).definition,origin.evidence,origin.question)]
    for p in get(origin,:ancestor_evidence,())
        any(r->r.definition==p.definition,reads) || continue
        push!(paths,(p.definition,p.evidence,p.question))
    end
    return unique!(paths)
end

function freeze_scoped_uses(claims,contracts,adopted,lineage)
    services=scoped_services(contracts,adopted)
    contracts_by_id=Dict(c.question=>c for c in contracts)
    methods=Dict{Tuple,Set{String}}()
    for row in lineage
        hasproperty(row,:methods) || continue
        union!(get!(Set{String},methods,(row.query,row.definition,row.proof,row.question)),row.methods)
    end
    rows=Dict{String,NamedTuple}()
    function record(q)
        query=q.query_ref
        paths=scoped_proof_paths(q)
        isempty(paths) && return
        uses=Set{Tuple}()
        for service in services
            c=contracts_by_id[service.reader]
            if query in c.queries
                push!(uses,("accompanying",c.question,nothing))
                "experiment" in service.roles && push!(uses,("experiment",c.question,nothing))
                if !isnothing(service.target) && any(p->p.query==query,c.control_use.ports)
                    role=isnothing(c.control_use.grant) ? "control_validation" : "control"
                    push!(uses,(role,c.question,service.target))
                end
            end
            any(p->get(p,:kind,nothing)==:effect && p.query_ref==query && p.question==c.question,adopted) &&
                push!(uses,("control",c.question,service.target))
        end
        for (definition,proof,question) in paths
            invoked=get(methods,(query,definition,proof,question),())
            jobs=Iterators.flatten(((("prediction","effect",nothing),),uses,
                (("method_evaluation",m,nothing) for m in invoked)))
            for (purpose,reader,target) in jobs
                scope=scoped_claim_scope(q,purpose,reader,target)
                id=semantic_hash([query,definition,proof,question,scope])
                row=(;id,query,definition,proof,question,version=q.definition_version,scope,purpose,reader,target)
                get!(rows,id,row)==row || error("Changed the identity of a scoped obligation")
            end
        end
    end
    foreach(record,output_readers(claims))
    constructed=NamedTuple[rows[id] for id in sort!(collect(keys(rows)))]
    return (;services,constructed)
end

# The root belongs to a session-local sequence. Aliases, phases and proof
# paths may refer to that root, but none can add another intervention.
function scoped_event_root(event)
    event["completion"]=="confirmed" || error("Unconfirmed scoped receipt")
    return semantic_hash([event["sequence"],event["event_id"],event["before_ref"],event["action"],
        event["response_blob"],get(event,"request_sha256",nothing),get(event,"dispatch",nothing)])
end

function scoped_service_results(expected,questions,controls,components)
    answers=Dict(q.question=>q for q in questions)
    length(answers)==length(questions)==length(expected) || error("Incomplete scoped question settlement")
    linked=Dict(c.question=>c for c in components)
    length(linked)==length(components) && issubset(keys(linked),keys(controls)) ||
        error("Unpaired scoped control component")
    return map(expected) do service
        reader=service.reader
        row=answers[reader]
        length(row.queries)==service.queries || error("Changed scoped question arity")
        measured=get(controls,reader,nothing)
        successor=get(linked,reader,nothing)
        isnothing(measured)==isnothing(service.target) || error("Missing or additional control result")
        if !isnothing(measured)
            measured.scope==service.target && measured.event==row.event || error("Changed scoped control result")
            !isnothing(successor) && (successor.scope!=service.target || successor.event!=row.event) &&
                error("Changed scoped control successor")
        end
        roles=map(service.roles) do purpose
            outcome=if purpose=="service"
                row.status
            elseif purpose=="experiment"
                row.status==:resolved ? :observed : :unresolved
            elseif purpose=="accompanying"
                # The individual statuses remain on the original ordered port
                # checks. Resolving the question is not evidence for every port.
                :port_checks
            elseif isnothing(measured)
                :no_goal_receipt
            elseif measured.scope_conflict
                :conflict
            elseif measured.status!=:supported
                measured.status
            elseif !measured.source_outside
                :dependent
            elseif purpose=="control_validation"
                :validated
            elseif measured.participation!=:dispatch || isnothing(measured.grant)
                :not_adopted
            elseif isnothing(successor)
                :unread
            elseif successor.continuation_status!=:not_requested
                :awaiting_successor
            else
                :immediate_target_supported
            end
            (;purpose,outcome)
        end
        (;reader,roles)
    end
end

function scoped_fact_outcome(edge,status,services)
    purpose=edge.purpose
    purpose in ("prediction","method_evaluation","accompanying") && return status
    answer=services[edge.reader]
    result=only(r.outcome for r in answer.roles if r.purpose==purpose)
    purpose=="experiment" && return result
    result==:refuted && return :refuted
    result in (:validated,:immediate_target_supported) && status==:supported && return :supported
    return result
end

# Query the actual relation of the live facts. Local ids preserve equality
# within each column, never control or source authority across uses. Reader,
# scope, purpose and order are observed only when a successor cites an edge.
function native_scoped_facts(by_fact)
    facts=collect(values(by_fact))
    ids=String[r.id for r in facts]
    positions=Dict(id=>i for (i,id) in enumerate(ids))
    scopes=Dict{String,Int}()
    readers=Dict{String,Int}()
    groups,proofs=String[],String[]
    group_ids,proof_ids=Dict{String,Int}(),Dict{String,Int}()
    function slot!(table,labels,value)
        get!(table,value) do
            push!(labels,value)
            length(labels)
        end
    end
    linked=any(r->hasproperty(r,:resolves),facts)
    rows=NTuple{9,Int}[]
    for r in facts
        outcome=r.outcome===:supported ? 1 : r.outcome===:refuted ? -1 :
            r.outcome===:awaiting_successor ? 2 : 0
        group=isnothing(r.group) ? 0 : slot!(group_ids,groups,r.group)
        proof=slot!(proof_ids,proofs,r.proof)
        if linked
            scope=get!(scopes,r.scope,length(scopes)+1)
            reader=get!(readers,r.reader,length(readers)+1)
            purpose=r.purpose=="control" ? 1 : r.purpose=="motion_return" ? 2 : 0
            previous=hasproperty(r,:resolves) ? get(positions,r.resolves,-1) : 0
            push!(rows,(scope,proof,purpose,reader,r.sequence,group,Int(r.eligible),outcome,previous))
        else
            push!(rows,(1,proof,0,1,0,group,Int(r.eligible),outcome,0))
        end
    end
    isempty(rows) && push!(rows,ntuple(_->0,9))
    w=NativeActionCategory.CHANNEL[]
    answer=lock(w.kernel.guard) do
        process_running(w.kernel.process) || error("Missing native scoped facts worker")
        get!(w.ledger.scoped_facts,rows) do
            result=authority_request(14,rows).reply
            length(result)>=6 && result[1]==14 && result[2] in 0:3 &&
                all(n->0<=n<=length(facts),result[3:6]) && sum(result[3:6])+6==length(result) ||
                error("Malformed native claim reduction")
            result
        end
    end
    offset=6
    function read_column(labels,n)
        indices=@view answer[offset+1:offset+n]
        offset+=n
        issorted(indices) && allunique(indices) && all(in(eachindex(labels)),indices) ||
            error("Unknown native claim witness")
        sort!(labels[indices])
    end
    status=(:unresolved,:supported,:refuted,:conflict)[answer[2]+1]
    support=read_column(groups,answer[3])
    against=read_column(groups,answer[4])
    accepted=read_column(proofs,answer[5])
    unread=read_column(ids,answer[6])
    return (;status,support,against,proofs=accepted,unread)
end

# A proof is a witness, not part of the scope of a guarantee. A counterexample
# to one proof cannot be erased by subsequently visiting a supporting proof.
function reduce_scoped_facts(rows)
    by_fact=Dict{String,NamedTuple}()
    for r in rows
        get!(by_fact,r.id,r)==r || error("One scoped fact has contradictory encodings")
    end
    if !isnothing(NativeActionCategory.CHANNEL[])
        return native_scoped_facts(by_fact)
    end
    isnothing(LIVE_AUTHORITY[]) || error("Live scope reduction lost the native owner")
    support=Set{String}()
    against=Set{String}()
    proofs=Set{String}()
    unread=Set{String}()
    replaced=Dict{String,String}()
    for r in values(by_fact)
        hasproperty(r,:resolves) || continue
        original=by_fact[r.resolves]
        original.scope==r.scope && original.proof==r.proof && original.purpose==r.purpose &&
            r.purpose in ("control","motion_return") &&
            original.reader==r.reader && original.sequence<r.sequence && original.outcome==:awaiting_successor &&
            get!(replaced,r.resolves,r.id)==r.id || error("Invalid or duplicate successor edge")
    end
    for r in values(by_fact)
        haskey(replaced,r.id) && continue
        if !r.eligible || !(r.outcome in (:supported,:refuted))
            push!(unread,r.id)
        elseif r.outcome==:refuted
            push!(against,r.group)
        else
            push!(support,r.group)
            push!(proofs,r.proof)
        end
    end
    status=isempty(against) ? (isempty(support) ? :unresolved : :supported) :
        isempty(support) ? :refuted : :conflict
    return (;status,support=sort!(collect(support)),against=sort!(collect(against)),
        proofs=sort!(collect(proofs)),unread=sort!(collect(unread)))
end

scoped_claim_key(scope)="scoped-claim/"*scope
scoped_fact_key(event,edge)="scoped-fact/"*semantic_hash([event,edge])
scoped_root_key(sequence)="scoped-event/"*string(sequence)

function current_scoped_claim(index,scope)
    owner=get(index.owners,scoped_claim_key(scope),nothing)
    isnothing(owner) && return nothing
    return reduce_scoped_facts(index.owners[id].origin.fact for id in owner.origin.facts if id ∉ index.invalid)
end

function scoped_qualified(index,claim)
    isnothing(index) && return true
    isempty(get(claim,:output_reads,())) && return true
    for (definition,proof,_) in scoped_proof_paths(claim)
        (definition in index.invalid || proof in index.invalid) && return false
    end
    scope=scoped_claim_scope(claim,"prediction","effect",nothing)
    result=current_scoped_claim(index,scope)
    return isnothing(result) || result.status==:supported
end

function scoped_claim_scope(q,purpose,reader,target)
    return semantic_hash([q.definition,q.definition_version,q.qualification,q.action,string(q.window),
        q.phase,q.port,string(q.semantics),purpose,reader,target])
end

function scoped_implication(q,purpose,reader,target,predicate,effect)
    base=scoped_claim_scope(q,purpose,reader,target)
    DirectionalConditions.Statement(base,purpose,string(q.definition_version),predicate,effect)
end

function scoped_revision(scope,judgment,facts)
    judgment.status==:supported && return nothing
    isempty(facts) && return nothing
    cause=judgment.status in (:conflict,:refuted) ? :counterexample : :missing_independent_read
    reasons=cause==:counterexample ? (r for r in facts if r.eligible && r.outcome==:refuted) :
        (r for r in facts if insorted(r.id,judgment.unread))
    first_fact=argmin(r->(r.sequence,r.id),reasons)
    wake=cause==:counterexample ? :new_before_attribute : :new_confirmation_group
    if hasproperty(first_fact,:resolves) && cause!=:counterexample
        state=first_fact.outcome
        if state in (:suspended,:switched,:withdrawn,:unread,:conflict,:interrupted)
            cause=state
            wake=state==:interrupted ? :rebind_new_attempt : state==:withdrawn ? :new_authorization : state==:switched ? :new_primary_selection :
                state==:suspended ? :new_eligible_offer : state==:unread ? :readable_successor : :distinct_binding
        end
    end
    return (;scope,question=first_fact.question,purpose=first_fact.purpose,reader=first_fact.reader,
        since=first_fact.sequence,cause,wake)
end

function scoped_fact_inputs(owner,row)
    owner.origin.fact==row.fact || return false
    paths=get(row,:proof_paths,())
    isempty(paths) && return !hasproperty(owner.origin,:proof_paths) && owner.reads==row.reads
    return get(owner.origin,:proof_paths,nothing)==paths &&
        get(owner.origin,:required_reads,nothing)==row.reads &&
        owner.reads==sort!(union(row.reads,Iterators.flatten(paths)))
end

function publish_scoped_facts!(knowledge,rows;withdraw=nothing)
    index=knowledge.dependencies
    grouped=Dict{String,Vector{NamedTuple}}()
    for row in rows
        fact=row.fact
        id=fact.id
        previous=get(index.owners,id,nothing)
        if !isnothing(previous)
            scoped_fact_inputs(previous,row) || error("Scoped replay changed a fact or proof")
        end
        push!(get!(Vector{NamedTuple},grouped,fact.scope),row)
    end
    # Validate the entire incoming batch, including duplicates, before writing
    # any edge. The surrounding cognitive transaction publishes the new head.
    unique_rows=Dict{String,NamedTuple}()
    for row in rows
        get!(unique_rows,row.fact.id,row)==row || error("Conflicting scoped fact")
    end
    cuts=isnothing(withdraw) ? String[] : withdraw isa String ? [withdraw] : withdraw
    cuts isa AbstractVector{String} && (isnothing(withdraw) || !isempty(cuts)) &&
        allunique(cuts) && all(id->haskey(unique_rows,id),cuts) ||
        error("Cannot withdraw a duplicate or different scoped intervention")
    for id in sort!(collect(keys(unique_rows)))
        row=unique_rows[id]
        haskey(index.owners,id) && continue
        origin=(;kind=:scoped_fact,row.fact)
        hasproperty(row,:proof_paths) && (origin=merge(origin,(;row.proof_paths)))
        write_construction_owner!(knowledge,id,origin;reads=row.reads)
    end
    isempty(cuts) || invalidate_dependents!(index,cuts)
    updates=NamedTuple[]
    for scope in sort!(collect(keys(grouped)))
        key=scoped_claim_key(scope)
        old=get(index.owners,key,nothing)
        prior=isnothing(old) ? String[] : old.origin.facts
        facts=sort!(union(prior,[r.fact.id for r in grouped[scope]]))
        live=[index.owners[id].origin.fact for id in facts if id ∉ index.invalid]
        judgment=reduce_scoped_facts(live)
        revision=scoped_revision(scope,judgment,live)
        origin=(;kind=:scoped_claim,scope,facts,judgment,revision)
        # The container is an index of historical witnesses, never a proof
        # requiring all witnesses together. Read-time permission filters them.
        if isnothing(old) || old.origin!=origin
            write_construction_owner!(knowledge,key,origin;reads=String[])
        end
        if !isnothing(revision) && hasproperty(knowledge,:constructions)
            bank=knowledge.constructions
            task=get(bank.tasks,revision.question,nothing)
            if !isnothing(task) && revision.question ∉ bank.queue
                push!(bank.queue,revision.question)
                mark_cognitive_write!(:knowledge)
            end
        end
        push!(updates,(;scope,judgment,revision))
    end
    return updates
end

function settle_scoped_uses!(knowledge,decision,contracts,claims,checks,event,groups,settlement,controls,components;
                             learn=true,consumers=(),withdrawal=nothing,continuation=nothing,followup=nothing,
                             before=nothing,after=nothing,adjacent=nothing,invention=nothing,capability=nothing)
    frozen=decision["scoped_uses"]
    expected=scoped_services(contracts,decision["adopted_proofs"])
    expected==frozen.services || error("Scoped receipt changed the original service list")
    root=scoped_event_root(event)
    ref=event["event_id"]
    settlement.event==ref || error("Service belongs to another receipt")
    sequence=event["sequence"]
    index=knowledge.dependencies
    root_key=scoped_root_key(sequence)
    prior=get(index.owners,root_key,nothing)
    previous=get(index.owners,"scoped-receipt/"*ref,nothing)
    !isnothing(previous) && previous.origin.sequence!=sequence && error("Scoped receipt changed its sequence")
    if !isnothing(prior)
        prior.origin.root==root && prior.origin.dispatch==response_digest(frozen) ||
            error("Scoped intervention reused a sequence with different material")
    end
    all(q->q.event==ref,settlement.questions) || error("Scoped question received another intervention")
    services=scoped_service_results(expected,settlement.questions,controls,components)
    outcomes=Dict(r.reader=>r for r in services)
    work=NamedTuple[]
    if !isempty(frozen.constructed)
        # A published construction may have training roots that are absent
        # from a flattened output read. Require both frozen lineages.
        independent=Dict{String,Bool}()
        for c in consumers
            c.event==ref || error("Construction belongs to another intervention")
            for use in c.applications
                independent[use]=get(independent,use,true) && c.independent
            end
        end
        published=Set((r.query,r.definition,r.question,r.proof) for r in get(decision,"construction_use_lineage",()))
        needed=Set(r.query for r in frozen.constructed)
        by_query=Dict(q.query_ref=>q for q in claims if q.query_ref in needed)
        readings=Dict(c.query_ref=>c for c in checks if c.query_ref in needed)
        group=confirmation_group(groups,ref)
        for edge in frozen.constructed
            q=by_query[edge.query]
            q.before_ref==event["before_ref"] && q.action==event["action"] && q.definition_version==edge.version &&
                (edge.definition,edge.proof,edge.question) in scoped_proof_paths(q) &&
                edge.scope==scoped_claim_scope(q,edge.purpose,edge.reader,edge.target) ||
                error("Scoped claim changed its command, binding or source")
            check=get(readings,edge.query,nothing)
            !isnothing(check) && check.event!=ref && error("Scoped query received another receipt")
            status=isnothing(check) ? :unread : check.status
            outcome=scoped_fact_outcome(edge,status,outcomes)
            if get(decision,"scoped_use_version",0)>=3 && edge.purpose in ("control","control_validation") &&
                    outcome in (:awaiting_successor,:validated,:immediate_target_supported,:supported)
                component=only(c for c in components if c.question==edge.reader)
                measured=any(p->p.query==edge.query && p.status==:supported,component.ports)
                # Even when the whole service succeeds, an alternative port
                # outside the observed branch cannot inherit its payment.
                status==:supported && measured || (outcome=status==:refuted ? :refuted : :unread)
            end
            sources=filter(!=(event["before_ref"]),q.reads)
            lineage=(edge.query,edge.definition,edge.question,edge.proof)
            eligible=q.guard=="proven" && q.holds===true && !isempty(sources) &&
                outside_confirmation_sources(groups,ref,sources) &&
                (lineage ∉ published || get(independent,edge.id,false))
            id=scoped_fact_key(ref,edge.id)
            fact=(;id,event=ref,sequence,edge.scope,edge.proof,edge.question,edge.purpose,edge.reader,
                group,eligible,outcome)
            reads=String[ref,edge.query,edge.version,edge.proof,edge.definition]
            append!(reads,sources)
            edge.purpose=="method_evaluation" && push!(reads,edge.reader)
            push!(work,(;fact,reads=sort!(unique!(reads))))
        end
    end
    extra=(;)
    if get(decision,"scoped_use_version",0)>=3 && learn
        request=scoped_control_services!(work,contracts,controls,components,outcomes,event,root,continuation;
            boundaries=decision["scoped_use_version"]>=4)
        payment=scoped_goal_payment!(work,index,event,root,groups,contracts,controls,components,
            get(decision,"goal_offer",nothing),followup,request)
        isnothing(request) || (extra=merge(extra,(;request)))
        isnothing(payment) || (extra=merge(extra,(;payment)))
        if get(decision,"motion_experiment_version",0)>=2
            extra=merge(extra,scoped_motion!(work,index,event,root,groups,contracts,controls,components,before,after))
            application=get(decision,"motion_application_version",0)
            if application in (1,2,3)
                extra=merge(extra,scoped_application!(work,contracts,event,root,groups,before,after;
                    alternatives=application>=2))
            end
        end
    end
    if get(decision,"scoped_use_version",0) in (5,6)
        applications=scoped_program_receipts(decision,event,adjacent,invention,before,after;capability)
        extra=merge(extra,(;applications))
    end
    facts=[w.fact for w in work]
    selector=scoped_withdrawal(withdrawal)
    withdraw=scoped_withdrawal_ids(selector,sequence,ref,extra,frozen.constructed,learn)
    if !isnothing(prior)
        supplied=prior.origin.result
        get(supplied,:withdraw,nothing)==withdraw || error("Scoped withdrawal changed during recovery")
        supplied.services==services && supplied.facts==facts &&
            all(k->get(supplied,k,nothing)==get(extra,k,nothing),(:request,:payment,:motion_request,:motion_payment,:motion_application,:applications)) ||
            error("Changed result for a settled scoped intervention")
        for row in work
            source=index.owners[row.fact.id]
            scoped_fact_inputs(source,row) || error("Changed dependencies on replay")
        end
        return supplied
    end
    updates=learn ? publish_scoped_facts!(knowledge,work;withdraw) : NamedTuple[]
    if hasproperty(extra,:payment)
        p=extra.payment
        write_construction_owner!(knowledge,scoped_payment_key(p.request),
            (;kind=:scoped_payment,p.request,p.event,p.id);reads=sort!([p.previous,p.event]))
        apply_scoped_stops!(knowledge,p)
    end
    hasproperty(extra,:motion_payment) && record_motion_payment!(knowledge,extra.motion_payment)
    result=(;root,services,facts,updates,extra...)
    isnothing(withdraw) || (result=merge(result,(;withdraw)))
    if learn
        origin=(;kind=:scoped_event,root,sequence,event=ref,dispatch=response_digest(frozen),result)
        write_construction_owner!(knowledge,root_key,origin;reads=[ref])
        write_construction_owner!(knowledge,"scoped-receipt/"*ref,(;kind=:scoped_receipt,sequence);reads=[root_key])
    end
    return result
end

# Reuse is proved only for an actual frozen reader with a surviving source.
# Opening an alternative or comparing a candidate does not count.
function scoped_prior_reads(index,frozen)
    rows=NamedTuple[]
    scopes=Set{String}(r.scope for r in frozen.constructed)
    for service in frozen.services
        "control" in service.roles && !isnothing(service.target) || continue
        push!(scopes,control_service_scope(service.reader,service.target))
    end
    for scope in sort!(collect(scopes))
        owner=get(index.owners,scoped_claim_key(scope),nothing)
        isnothing(owner) && continue
        sources=[id for id in owner.origin.facts if id ∉ index.invalid]
        result=reduce_scoped_facts(index.owners[id].origin.fact for id in sources)
        push!(rows,(;scope,sources,result.status))
    end
    return rows
end

function attach_scoped_history!(decision,index)
    prior=scoped_prior_reads(index,decision["scoped_uses"])
    isempty(prior) || (decision["scoped_history"]=prior)
    return decision
end

# Resolve the diagnostic only after the application has been paid. It may
# remove a prediction, never manufacture the alternative or erase the action.
function scoped_withdrawal_ids(selector,sequence,ref,extra,constructed,learn)
    (isnothing(selector) || sequence!=selector.sequence) && return nothing
    learn || error("Frozen session cannot withdraw a use")
    if startswith(selector.use,"motion-")
        a=get(extra,:motion_application,nothing)
        paths=isnothing(a) ? String[] : get(a,:supports,String[])
        !isempty(paths) && valid_motion_supports(a) && a.event==ref ||
            error("Expected a paid motion application with a disjoint pair")
        return selector.use=="motion-selected" ? paths[1:1] :
            selector.use=="motion-alternate" ? paths[2:end] : copy(paths)
    end
    any(e->(e isa NamedTuple ? e.id : e["id"])==selector.use,constructed) ||
        error("No matching scoped use on this receipt")
    return scoped_fact_key(ref,selector.use)
end

function check_scoped_cut(index,selector,entry,constructed)
    expected=scoped_withdrawal_ids(selector,entry.sequence,entry.event,entry.result,constructed,true)
    get(entry.result,:withdraw,nothing)==expected || error("Changed scoped withdrawal on recovery")
    isnothing(expected) && return
    cuts=expected isa String ? [expected] : expected
    all(id->id in index.invalid,cuts) || error("A withdrawn payment returned on recovery")
    if expected isa Vector
        a=entry.result.motion_application
        issubset(a.supports,index.invalid) && a.control ∉ index.invalid &&
            error("Control survived without a paid prediction")
    end
    return
end

function scoped_withdrawal(selector)
    isnothing(selector) && return nothing
    selector isa String || throw(ArgumentError("Expected scoped sequence and use ID"))
    value=match(r"^([1-9][0-9]*)/([0-9a-f]{64}|motion-selected|motion-alternate|motion-both)\z",selector)
    isnothing(value) && throw(ArgumentError("Invalid scoped withdrawal"))
    seq=tryparse(Int,value.captures[1])
    isnothing(seq) && throw(ArgumentError("Invalid scoped withdrawal sequence"))
    return (;sequence=seq,use=String(value.captures[2]))
end

# A snapshot is only a shortcut to the confirmed public prefix. Reopen all
# referenced original receipts on recovery, never on the ordinary hot path.
function check_scoped_dispatch(record,ticket)
    version=get(record,"scoped_use_version",0)
    version isa Int && version in 0:SCOPED_USE_VERSION &&
        get(ticket,"scoped_use_version",0)===version || error("Scoped dispatch protocol changed")
    version in (5,6) && verify_program_dispatch(ticket)
    for key in ("capability","generated_reads","generated_methods","generated_route","effect_invention","quotient_bindings","quotient_path_version","scoped_uses","scoped_history","construction_use_lineage","observation_service_version","observation_forecast","member_forecast","frontier_forecast","unclaimed_version","exact_response","exact_response_version")
        key=="construction_use_lineage" && version==0 && continue
        haskey(record,key)==haskey(ticket,key) || error("Lost frozen field $key")
        haskey(ticket,key) || continue
        parse_json(JSON.json(ticket[key]))==record[key] || error("Changed frozen field $key")
    end
    if version in (5,6)
        haskey(record,"adjacent_effect")==haskey(ticket,"adjacent_effect") &&
            get(record,"adjacent_effect",nothing)==parse_json(JSON.json(get(ticket,"adjacent_effect",nothing))) ||
            error("Changed adjacent readers on recovery")
    end
    (version>0)==haskey(ticket,"scoped_uses") || error("Missing or unversioned scoped dispatch")
    version>=3 && check_goal_ticket(record,ticket)
    return version
end

function verify_scoped_prefix(store,state,sources,through;frozen,version=nothing,paths_version=0,application_version=0,paid_version=0,exact_version=0,withdrawal=nothing)
    selector=scoped_withdrawal(withdrawal)
    index=state.knowledge.dependencies
    events=Set{String}()
    expected=Set{String}()
    counts=Dict{String,Int}()
    members=nothing
    previous=nothing
    for row in sources
        prior=previous
        event=row.event
        sequence=event["sequence"]
        sequence>through && break
        previous=row
        if event["action"]["id"]==0
            if version in (4,5,6) && !frozen
                verify_goal_boundary(store,index,event,expected,counts)
                verify_motion_boundary(store,index,event,expected,counts)
            end
            continue
        end
        ref=event["event_id"]
        ref ∉ events || error("Repeated service on recovery")
        push!(events,ref)
        name=event["command_ref"]*".json"
        path=store_path(store,"decisions",name)
        content_hash_file(path)==event["dispatch"]["decision_sha256"] || error("Recovered decision seal changed")
        decision=read_json(path)
        version=something(version,get(decision,"scoped_use_version",0))
        version in (2,3,4,5,6) && get(decision,"scoped_use_version",0)===version || error("Different scoped decision protocol")
        get(decision,"motion_application_version",0)===application_version ||
            error("Recovered another applied motion protocol")
        get(decision,"paid_check_version",0)===paid_version || error("Changed payment contract")
        get(decision,"quotient_path_version",0)===paths_version || error("Changed quotient path contract")
        check_path=store_path(store,"checks",name)
        digest=if paid_version===PAID_CHECK_VERSION
            paths=paid_paths(store,event["command_ref"])
            !ispath(paths.staged) || error("Duplicate check on recovery")
            verify_payment(paths.seal,event,event["dispatch"]["decision_sha256"],content_hash_file(check_path))
        end
        recorded=read_json(check_path)
        get(decision,"exact_response_version",0)===exact_version || error("Changed response circuit contract")
        if exact_version==0
            !haskey(decision,"exact_response") && !haskey(recorded,"exact_response") ||
                error("Unversioned response circuit")
        else
            !frozen && exact_version===EXACT_RESPONSE_VERSION && get(decision,"unclaimed_version",0)>=9 ||
                error("Missing response circuit ledger")
        end
        check=recorded["scoped_settlement"]
        if version in (5,6)
            !isnothing(prior) && prior.event["event_id"]==event["before_ref"] || error("Missing program prefix")
            uses=scoped_program_receipts(decision,event,get(recorded,"adjacent_effect",nothing),
                get(recorded,"effect_invention",nothing),prior.observation,row.observation;
                capability=get(recorded,"capability",nothing))
            if version==6
                prior_use=get(state.knowledge.constructions.capability_history,ref,nothing)
                (haskey(decision,"capability")==haskey(recorded,"capability")==!isnothing(prior_use)) &&
                    (isnothing(prior_use) || program_digest(prior_use.result)==program_digest(recorded["capability"])) ||
                    error("Restored capability lost its unique payment")
            end
            program_digest(uses)==program_digest(check["applications"]) ||
                error("Recovered the wrong program results")
        end
        closure=state.intervention_closure
        final=get(closure.verdicts,ref,nothing)
        if !isnothing(final)
            proof=parse_json(String(read_blob(store,final.proof)))
            proof["check"]==(isnothing(digest) ? content_hash_file(check_path) : digest) &&
                proof["decision"]==event["dispatch"]["decision_sha256"] &&
                proof["scoped"]==parse_json(JSON.json(scoped_verdict(check,event))) ||
                error("Scoped verdict lost its original paid receipt")
        else
            haskey(closure.unfinished,ref) || error("Scoped intervention lost both work and verdict")
        end
        root=scoped_event_root(event)
        recorded["event_ref"]==ref && check["root"]==root || error("Recovered another intervention")
        frozen && continue
        if haskey(decision,"unclaimed_version") || haskey(recorded,"unclaimed")
            !isnothing(prior) && prior.event["event_id"]==event["before_ref"] ||
                error("Observation preceding receipt differs")
            check_observation_record!(index,prior.observation,event,decision,recorded,expected,counts)
            if get(decision,"unclaimed_version",0)>=5
                isnothing(members) && (members=member_history())
                verify_member_record!(members,prior.observation,row.observation,event,decision,recorded)
                exact_version==0 || verify_exact_record!(members,prior.observation,row.observation,event,decision,recorded)
            elseif haskey(decision,"member_forecast") || haskey(recorded,"member_concepts")
                error("Unversioned member claims in restored record")
            end
        end
        root_id=scoped_root_key(sequence)
        receipt_id="scoped-receipt/"*ref
        push!(expected,root_id,receipt_id)
        link=index.owners[receipt_id]
        link.origin.sequence==sequence && link.reads==[root_id] || error("Receipt sequence changed in storage")
        entry=index.owners[root_id]
        r=entry.origin
        r.sequence==sequence && r.event==ref && r.root==root && entry.reads==[ref] &&
            r.dispatch==response_digest(decision["scoped_uses"]) &&
            parse_json(JSON.json(r.result))==check || error("Restored scoped settlement disagrees with the original")
        if version>=3
            verify_goal_evidence(index,r,decision,recorded,event)
            get(decision,"motion_experiment_version",0)>=2 &&
                verify_motion_evidence(index,r,decision,recorded,event,expected)
            application_version in (1,2,3) && verify_application_evidence(index,r,decision,event,prior,row)
            application_version>=2 && check_scoped_cut(index,selector,r,decision["scoped_uses"]["constructed"])
            hasproperty(r.result,:payment) && push!(expected,scoped_payment_key(r.result.payment.request))
        end
        for fact in r.result.facts
            fact.id ∉ expected || error("Duplicate restored scope")
            push!(expected,fact.id)
            owner=index.owners[fact.id]
            owner.origin.fact==fact && ref in owner.reads && fact.proof in owner.reads &&
                all(input->fact.id in get(index.readers,input,()),owner.reads) ||
                error("Incomplete restored scoped dependencies")
            key=scoped_claim_key(fact.scope)
            push!(expected,key)
            fact.id in index.owners[key].origin.facts || error("Omitted restored scoped fact")
            counts[key]=get(counts,key,0)+1
        end
    end
    if version>=3 && !frozen && hasproperty(state,:goal_pending)
        last=isnothing(previous) ? nothing : scoped_receipt(index,previous.event["event_id"])
        request=isnothing(last) ? nothing : get(last.result,:request,nothing)
        expected_link=isnothing(request) ? nothing : request.link
        actual=hasproperty(state.goal_pending,:link) ? state.goal_pending.link : nothing
        expected_link==actual || error("Recovered session changed the last pending goal")
    end
    verify_member_index(index,members)
    events==state.service.receipts || error("Service receipts differ from the restored prefix")
    for (id,owner) in index.owners
        kind=get(owner.origin,:kind,nothing)
        kind in (:scoped_event,:scoped_receipt,:scoped_claim,:scoped_fact,:scoped_payment,:motion_payment,:scoped_boundary,:observation_question,:observation_fact) || continue
        id in expected || error("Foreign scoped receipt in checkpoint")
        if kind in (:scoped_claim,:observation_question)
            length(owner.origin.facts)==counts[id] && allunique(owner.origin.facts) ||
                error("Unexpected proof in restored claim")
        end
    end
    return length(events)
end

# Bind the classification and consumer chain to the original service and
# independent confirmation groups. An observation alone conveys no gain.
function scoped_verdict(settlement,event)
    isnothing(settlement) && return nothing
    root=scoped_event_root(event)
    response_field(settlement,:root)==root || error("Wrong scoped verdict root")
    updates=response_field(settlement,:updates)
    facts=response_field(settlement,:facts)
    scopes=sort!(unique([response_field(f,:scope) for f in facts]))
    statuses=Set(string(response_field(response_field(u,:judgment),:status)) for u in updates)
    classification=isempty(facts) ? :no_constructed_use : isempty(updates) ? :frozen_read :
        !isdisjoint(statuses,("conflict","refuted")) ? :requires_revision :
        "supported" in statuses ? :published : :unresolved
    verdict=(;root,scopes,classification,settlement=semantic_hash(parse_json(JSON.json(settlement))))
    application=response_field(settlement,:motion_application,nothing)
    if !isnothing(application)
        paid=(;control=response_field(application,:control),resolution=response_field(application,:resolution),
            result=response_field(application,:control_outcome),selected=response_field(application,:selected))
        verdict=merge(verdict,(;application=paid))
    end
    request=response_field(settlement,:request,nothing)
    payment=response_field(settlement,:payment,nothing)
    isnothing(request) && isnothing(payment) && return verdict
    goal=(;pending=isnothing(request) ? nothing : response_field(request,:id),
        settled=isnothing(payment) ? nothing : response_field(payment,:request),
        result=isnothing(payment) ? nothing : response_field(payment,:result),
        resolutions=isnothing(payment) ? 0 : length(response_field(payment,:resolutions)))
    return merge(verdict,(;goal))
end

# Keep the evidence checks independent of the session's immutable learning
# mode. A proof set is not a value for the frozen-evaluation switch.
function check_scoped_permission(index,record,contracts=get(record,"question_contracts",());obs=nothing)
    verify_program_dispatch(record)
    uses=record["scoped_uses"]
    active=get(record,"motion_application_version",0) in (1,2,3)
    members=get(record,"unclaimed_version",0)>=8 ? get(record,"member_forecast",nothing) : nothing
    for row in contracts
        use=get(row,:control_use,nothing)
        isnothing(use) || check_motion_application(index,use,active;members,obs,repaint=get(record,"motion_application_version",0)==3)
    end
    get(record,"scoped_history",NamedTuple[])==scoped_prior_reads(index,uses) ||
        error("Scoped consumer changed before dispatch")
    for c in uses.services
        "control" in c.roles && !isnothing(c.target) || continue
        if get(record,"motion_experiment_version",0)>=2
            owner=get(index.owners,c.target,nothing)
            saved=isnothing(owner) ? nothing : get(owner.origin,:spatial_use,nothing)
            pos=findfirst(row->row.question==c.reader,contracts)
            use=isnothing(pos) ? nothing : get(contracts[pos],:control_use,nothing)
            required=hasproperty(saved,:motion_experiment) && saved.motion_experiment.version>=2
            if required || hasproperty(use,:return_receipt)
                grant=active_control_grant(index,c.target)
                payment=isnothing(grant) ? nothing : motion_return_read(index,grant)
                required && !isnothing(payment) && hasproperty(use,:return_receipt) &&
                    use.question==c.reader && use.scope==c.target && use.grant==grant &&
                    use.return_receipt==payment || error("Control lost its independent return receipt")
            end
        end
        result=current_scoped_claim(index,control_service_scope(c.reader,c.target))
        !isnothing(result) && result.status in (:conflict,:refuted) && error("Control service lost its scope")
    end
    for edge in uses.constructed
        edge.purpose=="control" || continue
        result=current_scoped_claim(index,edge.scope)
        (edge.proof in index.invalid || edge.definition in index.invalid ||
            !isnothing(result) && result.status in (:conflict,:refuted)) &&
            error("Scoped control proof lost before dispatch")
    end
    return nothing
end
