# Every ordinary declaration already owns its prediction. Only materialize
# extra edges for served queries and for constructed expressions. This avoids
# expanding all aliases in the scalar portfolio to attach an empty audience.
const SCOPED_USE_VERSION=2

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
        experiment=c.source in (:experiment,:effect_discrimination,:intervention) ||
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

# A proof is a witness, not part of the scope of a guarantee. A counterexample
# to one proof cannot be erased by subsequently visiting a supporting proof.
function reduce_scoped_facts(rows)
    by_fact=Dict{String,NamedTuple}()
    support=Set{String}()
    against=Set{String}()
    proofs=Set{String}()
    unread=Set{String}()
    for r in rows
        get!(by_fact,r.id,r)==r || error("One scoped fact has contradictory encodings")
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

function scoped_revision(scope,judgment,facts)
    judgment.status==:supported && return nothing
    isempty(facts) && return nothing
    cause=judgment.status in (:conflict,:refuted) ? :counterexample : :missing_independent_read
    reasons=cause==:counterexample ? (r for r in facts if r.eligible && r.outcome==:refuted) : facts
    first_fact=argmin(r->(r.sequence,r.id),reasons)
    return (;scope,question=first_fact.question,purpose=first_fact.purpose,reader=first_fact.reader,
        since=first_fact.sequence,cause,wake=cause==:counterexample ? :new_before_attribute : :new_confirmation_group)
end

function publish_scoped_facts!(knowledge,rows)
    index=knowledge.dependencies
    grouped=Dict{String,Vector{NamedTuple}}()
    for row in rows
        fact=row.fact
        id=fact.id
        previous=get(index.owners,id,nothing)
        if !isnothing(previous)
            previous.origin.fact==fact && previous.reads==row.reads || error("Scoped replay changed a fact or proof")
        end
        push!(get!(Vector{NamedTuple},grouped,fact.scope),row)
    end
    # Validate the entire incoming batch, including duplicates, before writing
    # any edge. The surrounding cognitive transaction publishes the new head.
    unique_rows=Dict{String,NamedTuple}()
    for row in rows
        get!(unique_rows,row.fact.id,row)==row || error("Conflicting scoped fact")
    end
    for id in sort!(collect(keys(unique_rows)))
        row=unique_rows[id]
        haskey(index.owners,id) && continue
        write_construction_owner!(knowledge,id,(;kind=:scoped_fact,row.fact);reads=row.reads)
    end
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
                             learn=true,consumers=())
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
    facts=[w.fact for w in work]
    if !isnothing(prior)
        supplied=prior.origin.result
        supplied.services==services && supplied.facts==facts || error("Changed result for a settled scoped intervention")
        for row in work
            source=index.owners[row.fact.id]
            source.origin.fact==row.fact && source.reads==row.reads || error("Changed dependencies on replay")
        end
        return supplied
    end
    updates=learn ? publish_scoped_facts!(knowledge,work) : NamedTuple[]
    result=(;root,services,facts,updates)
    if learn
        origin=(;kind=:scoped_event,root,sequence,event=ref,dispatch=response_digest(frozen),result)
        write_construction_owner!(knowledge,root_key,origin;reads=[ref])
        write_construction_owner!(knowledge,"scoped-receipt/"*ref,(;kind=:scoped_receipt,sequence);reads=[root_key])
    end
    return result
end
