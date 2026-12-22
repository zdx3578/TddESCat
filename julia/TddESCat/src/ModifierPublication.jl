# The learner, parent generator and emitted per-call edit have independent
# identities. Neither a timing win nor the answer in a training window
# grants authority to replace a production on that window.
function modifier_basis(lineage,program,claims)
    return (;parent=lineage.generator.definition,ancestors=lineage.claims,program,claims)
end

function read_modifier(p)
    program=cover_modifier(Symbol.(p["body"]["steps"]);version=p["body"]["version"])
    response_digest(program)==response_digest(p) || error("Changed cover modifier")
    checked_modifier(program)
    return program
end

# Observe just the membership questions actually asked. On rejection the
# first invalid prerequisite is a sufficient witness. Its disappearance
# must wake this calculation even if the old result was "no program".
function modifier_eligible(reads,invalid,access)
    isnothing(access) && return isdisjoint(reads,invalid)
    for key in reads
        retired=key in invalid
        access.membership[key]=retired
        retired && return false
    end
    return true
end

function modifier_state(lineage,ledger,invalid;version=COVER_MODIFIER_VERSION,access=nothing)
    claims=String[]
    groups=copy(lineage.groups)
    program=cover_modifier(;version)
    reads=sort!(unique([lineage.reads;lineage.generator.definition;program.definition]))
    installed=[parse_json(v) for (k,v) in ledger if startswith(k,"installed/")]
    for use in sort!(installed;by=r->(r["sequence"],r["id"]))
        use["status"]=="adopted" && modifier_eligible(use["reads"],invalid,access) || continue
        key="edit/"*use["id"]
        value=ledger[key]
        isnothing(access) || (access.edits[key]=value)
        claim=parse_json(value)
        claim["status"]=="comparison" && claim["sequence"]<use["sequence"] &&
            modifier_eligible(claim["reads"],invalid,access) && claim["basis"]==response_digest(modifier_basis(lineage,program,claims)) ||
            continue
        next=read_modifier(claim["next"])
        use["definition"]==next.definition && next.body.version==version && Base.front(next.body.steps)==program.body.steps ||
            error("Modifier lost its executable predecessor")
        program=next
        groups=String[use["groups"]...]
        reads=String[use["reads"]...]
        push!(claims,use["id"])
    end
    return (;active=modifier_basis(lineage,program,claims),groups,reads)
end

function pending_modifiers(state,ledger,invalid)
    basis=response_digest(state.active)
    pending=Any[]
    for (k,v) in ledger
        startswith(k,"edit/") || continue
        edit=parse_json(v)
        k=="edit/"*edit["id"] || error("Changed modifier key")
        edit["basis"]==basis && edit["status"]=="comparison" && isdisjoint(edit["reads"],invalid) &&
            !haskey(ledger,"installed/"*edit["id"]) && push!(pending,edit)
    end
    return sort!(pending;by=r->(r["sequence"],r["id"]))
end

modifier_reads(r)=[r.id;r.cohort;r.before;r.source;r.answer;r.groups]

function modifier_search(menu,lineage,state,ledger,invalid,scope,open;all_pending=false)
    active=state.active
    code=active.program
    version=code.body.version
    prefix=(;version,active,scope)
    !isempty(open) && return (;prefix...,status=:open_receipts)
    isdisjoint(state.reads,invalid) || return (;prefix...,status=:invalid_parent)
    pending_all=pending_modifiers(state,ledger,invalid)
    pending=isempty(pending_all) ? nothing : first(pending_all)
    tasks=modifier_inputs(menu,active.parent;version,training=isnothing(pending))
    rows=filter(x->isdisjoint(modifier_reads(x),invalid),tasks)
    if isnothing(pending)
        evidence=fit_modifier(code,rows,state.groups)
        evidence.status==:generated || return (;prefix...,evidence,status=evidence.status)
        proposal=(;prefix...,evidence,status=:proposed,permission=:comparison)
        return (;proposal...,id=response_digest(proposal))
    end
    if all_pending
        schedule=modifier_opportunities(tasks,pending_all,active,invalid)
        request=(;prefix...,claim=schedule.claim,candidates=schedule.candidates)
        isnothing(schedule.target) && return (;request...,status=:no_independent_target)
        trial=compare_modifiers(lineage.generator,code,schedule.challenger,schedule.target)
        return (;request...,trial,status=:compared)
    end
    next=read_modifier(pending["next"])
    # Eligibility is decided on arguments and prior provenance. Do not
    # preselect only those examples where the answer would be unchanged.
    request=(;prefix...,claim=pending["id"])
    for x in rows
        isdisjoint(x.groups,pending["groups"]) || continue
        # A new branch must actually apply here. An unchanged inherited
        # branch cannot supply the comparison for an appended operation.
        (last(next.body.steps)==:unresolved)==isempty(x.columns) || continue
        isnothing(specialize_cover(next,[x.columns])) && continue
        trial=compare_modifiers(lineage.generator,code,next,x)
        return (;request...,trial,status=:compared)
    end
    return (;request...,status=:no_independent_target)
end

function modifier_diagnosis(menu,lineage,state,ledger,invalid,scope,open,lookup;all_pending=false)
    work=@timed modifier_search(menu,lineage,state,ledger,invalid,scope,open;all_pending)
    price=(;lookup,elapsed_ns=compression_ns(work),allocated=work.bytes)
    return (;work.value...,price)
end

function modifier_evidence(report)
    evidence=parse_json(JSON.json(report))
    if haskey(evidence,"trial")
        for arm in evidence["trial"]["arms"]
            for k in ("elapsed_ns","allocated")
                n=pop!(arm,k)
                strict_integer(n) && n>=0 || error("Invalid modifier cost")
            end
        end
    end
    return response_digest(evidence)
end

function publish_modifier!(next,results,ledger,lineage,record,ref,event,invalid)
    discovery=record["discovery"]
    report=get(discovery,"modifier",nothing)
    isnothing(report) && return
    report["status"] in ("proposed","compared") && record["phase"]=="settled" &&
        same_lineage(discovery["generator"],lineage) &&
        !record["frozen"] && record["game"]==event["version_refs"]["game"] && isempty(record["cognition"]["open"]) ||
        return
    version=report["version"]
    strict_integer(version) && version in (1,2) || error("Unknown modifier revision")
    state=modifier_state(lineage,ledger,invalid;version)
    basis=response_digest(state.active)
    basis==response_digest(report["active"]) || return
    # Rerun generation or all three pure arms. Observed times and bytes
    # cannot be replayed. No other difference is admissible.
    observed=copy(report)
    price=pop!(observed,"price")
    for row in (price,price["lookup"]), field in ("elapsed_ns","allocated")
        strict_integer(row[field]) && row[field]>=0 || error("Invalid modifier cost")
    end
    full=get(get(discovery,"factors",Dict()),"version",1)===2
    expected=modifier_search(discovery["menu"],lineage,state,ledger,invalid,revision_scope(record),();all_pending=full)
    modifier_evidence(observed)==modifier_evidence(expected) || return
    commit=(;record=ref,window=record["id"],claimed=event["event_id"],sequence=event["sequence"])
    if expected.status==:proposed
        id=expected.id
        key="edit/"*id
        haskey(next,key) && return
        rows=[r.row for r in expected.evidence.roots]
        groups=sort!(unique([state.groups;[g for r in rows for g in r.groups]]))
        child=expected.evidence.next
        reads=sort!(unique([state.reads;ref;id;child.definition;[v for r in rows for v in modifier_reads(r)]]))
        isdisjoint(reads,invalid) || return
        next[key]=JSON.json((;commit...,id,basis,reads,groups,status=:comparison,next=child))
        push!(results,(;id,record=ref,kind=:modifier,status=:comparison))
    elseif expected.status==:compared && expected.trial.status==:reduced
        id=expected.claim
        key="installed/"*id
        haskey(next,key) && return
        claim=parse_json(ledger["edit/"*id])
        claim["sequence"]<record["source_sequence"]<event["sequence"] || return
        target=expected.trial.target
        groups=sort!(unique([String[claim["groups"]...];target.groups]))
        reads=sort!(unique([String[claim["reads"]...];ref;modifier_reads(target)]))
        isdisjoint(reads,invalid) || return
        next[key]=JSON.json((;commit...,id,reads,groups,status=:adopted,definition=claim["next"]["definition"]))
        push!(results,(;id,record=ref,kind=:modifier_adoption,status=:adopted))
    end
end
