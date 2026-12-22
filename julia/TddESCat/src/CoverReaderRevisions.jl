# A learned lower solver can expose the equal-row quotient. Its coverage
# certificate alone says nothing about existential folds or multiplicity.
# Learn the second operation from the two reads of the discrimination
# grammar (full selection and leave-one-out), keeping the uncut proof.
const COVER_READER_VERSION=1
include("ReaderDerivation.jl")

function reader_atoms(m,groups,invalid,excluded)
    m["family"]=="numeric_guard" && haskey(m,"receipt") || return nothing
    t=transfer_rows(m,groups)
    isnothing(t) && return nothing
    (;target,rows,reference)=t
    allequal(rows) && !isempty(m["reads"]) && !isempty(target.groups) &&
        isdisjoint(excluded,target.groups) &&
        isdisjoint([target.id;target.owner;target.reads;target.groups],invalid) || return nothing
    reference["status"]=="covered" && isempty(reference["unresolved"]) &&
        length(reference["selected"])==length(reference["deletion"])==1 || return nothing
    selected=only(reference["selected"])
    d=only(reference["deletion"])
    strict_integer(selected) && selected in first(rows) && strict_integer(d["column"]) &&
        d["column"]==selected && d["source"]==first(t.sources) && allunique(t.sources) ||
        error("Changed original private witness")
    all(r->all(j->strict_integer(j) && j>0,r["columns"]),reference["requirements"]) ||
        error("Invalid guard column")
    values=m["pairs"]
    length(values)==length(rows) && !isempty(first(values)) || error("Missing guard comparisons")
    for row in values
        length(row)==length(first(values)) && all(p->length(p)==2 && all(strict_integer,p),row) &&
            findall(p->!isequal(p...),row)==first(rows) || error("Guard differs from its source")
    end
    return (;target,rows,selected,proof=response_digest(reference))
end

function reader_inputs(materials,groups,invalid,excluded,n)
    blocked=Set(excluded)
    inputs=NamedTuple[]
    for m in materials
        t=reader_atoms(m,groups,invalid,blocked)
        isnothing(t) && continue
        push!(inputs,t)
        union!(blocked,t.target.groups)
        length(inputs)==n && break
    end
    return inputs
end

function reader_observations!(trials,t,witness)
    duplicate=findfirst(!=(witness),eachindex(t.rows))
    for kind in (:all,:any)
        reader=cover_reader(kind)
        for (keep,drop) in ((witness,duplicate),(nothing,witness))
            feasible=fill(false,4)
            counterexample=nothing
            for selected in ([t.selected],Int[])
                k=isnothing(keep) ? observe_rows(reader,()) : !isdisjoint(t.rows[keep],selected)
                d=!isdisjoint(t.rows[drop],selected)
                feasible[1+2*k+d]=true
                if observe_rows(reader,(k,d))!=observe_rows(reader,(k,))
                    counterexample=selected
                end
            end
            push!(trials,(;t.target.id,reader,keep,drop,feasible=Tuple(feasible),
                accepted=isnothing(counterexample),counterexample))
        end
    end
    return trials
end

function reader_trials(parent,inputs)
    body=parent.body
    response_digest(body)==parent.definition && body.solver==:learned &&
        body.rule.reader==cover_reader() || error("Expected an adopted row solver")
    trials=NamedTuple[]
    for t in inputs
        plan=apply_deletion_rule(body.rule,t.rows)
        length(plan.kept)==1 && all(==(1),plan.recovery) && isempty(plan.unsatisfied) ||
            error("Parent cannot recover the original guards")
        witness=only(plan.kept)
        reader_observations!(trials,t,witness)
    end
    return trials
end

# Keeping no witness has a different counterexample for the two consumers.
# Infer two guards separately. No permission to order or erase the original
# proof, nor to lower an implication for a different reader, is inherited.
function synthesize_reader(parent,trials)
    rules=NamedTuple[]
    for kind in (:all,:any)
        method=deletion_definition(filter(t->t.reader.kind==kind,trials))
        method.status==:generated && method.body.version===2 && method.body.scope==:equal_rows ||
            return nothing
        push!(rules,(;kind,method.body.condition,method=method.definition))
    end
    body=(;version=COVER_READER_VERSION,operation=:equal_row_fold,parent=parent.definition,rules)
    return (;body,definition=response_digest(body))
end

function checked_reader(program,parent)
    body=program.body
    response_digest(body)==program.definition && body.parent==parent.definition &&
        body.version===COVER_READER_VERSION && body.operation==:equal_row_fold &&
        getproperty.(body.rules,:kind)==[:all,:any] || error("Unbound row reader")
    for rule in body.rules
        need=Tuple(changed_readings(cover_reader(rule.kind)))
        interface=(before=(1,2),interface=(1,),after=(1,),restore=(1,2),check=(1,2),distinct=true)
        rule.condition==need && isdisjoint(need,(1,4)) &&
            rule.method==response_digest((;version=2,interface,condition=need,scope=:equal_rows)) ||
            error("Invalid reader guard")
    end
    return program
end

# Apply the projection only inside the Boolean fold. Original ordered rows
# remain the sole input to membership, deletion, identity and transport.
function reader_projection(program,rows,reader)
    reader.threshold===1 && length(rows)>=2 && allequal(rows) || return nothing
    rule=findfirst(r->r.kind==reader.kind,program.body.rules)
    isnothing(rule) && return nothing
    guard=program.body.rules[rule]
    guard.condition==Tuple(changed_readings(reader)) && isdisjoint(guard.condition,(1,4)) ||
        error("Incompatible row consumer")
    return 1:1
end

function reader_fold(grammar,evidence,program)
    rows=evidence.proof.requirements
    columns=getproperty.(rows,:columns)
    keep=reader_projection(program,columns,cover_reader())
    isnothing(keep) && return nothing
    reader_projection(program,columns,cover_reader(:any))==keep || error("Missing second grammar reader")
    reduced=merge(evidence,(proof=merge(evidence.proof,(requirements=view(rows,keep),)),))
    return filter(p->explains_prepared_cover(p,reduced),grammar)
end

function prepared_answers(grammar,evidence,id,reader)
    if !isnothing(reader) && !isnothing(evidence)
        trial=@timed reader_fold(grammar,evidence,reader.program)
        if !isnothing(trial.value)
            push!(reader.calls,(;id,program=reader.program.definition,answers=trial.value,
                rows=length(evidence.proof.requirements),supplied=1,
                original=response_digest(evidence.proof),elapsed_ns=compression_ns(trial),allocated=trial.bytes))
            return trial.value
        end
    end
    return filter(p->explains_prepared_cover(p,evidence),grammar)
end

reader_deps(t)=[t.target.id;t.target.owner;t.target.reads;t.target.groups]
reader_parent(lineage)=response_digest(lineage_material(lineage))
function reader_pool(lineage,ledger,invalid)
    parent=reader_parent(lineage)
    pending=Any[]
    for key in sort!(collect(keys(ledger)))
        startswith(key,"reader/") || continue
        claim=parse_json(ledger[key])
        claim["basis"]==parent && claim["status"]=="comparison" &&
            isdisjoint(claim["reads"],invalid) || continue
        id=claim["id"]
        adopted=get(ledger,"fold/"*id,nothing)
        if !isnothing(adopted)
            proof=parse_json(adopted)
            proof["status"]=="adopted" && isdisjoint(proof["reads"],invalid) &&
                claim["sequence"]<proof["sequence"] && proof["basis"]==parent || continue
            return (;claim,proof)
        end
        push!(pending,claim)
    end
    claim=isempty(pending) ? nothing : argmin(c->(c["sequence"],c["id"]),pending)
    return (;claim,proof=nothing)
end

function typed_reader(record,parent)
    stored=record["discovery"]["reader_revision"]["program"]
    rules=[(;kind=Symbol(r["kind"]),condition=Tuple(r["condition"]),method=r["method"])
        for r in stored["body"]["rules"]]
    body=(;version=COVER_READER_VERSION,operation=:equal_row_fold,parent=parent.definition,rules)
    program=checked_reader((;body,definition=stored["definition"]),parent)
    response_digest(stored)==response_digest(program) || error("Changed stored reader operation")
    return program
end

function reader_context(load,lineage,ledger,invalid)
    active=(;program=nothing,claim=nothing,proof=nothing,calls=NamedTuple[])
    (isempty(lineage.claims) || !isdisjoint([lineage.reads;lineage.claims;lineage.generator.definition],invalid)) &&
        return active
    (;claim,proof)=reader_pool(lineage,ledger,invalid)
    isnothing(claim) && return active
    record=load(claim["record"])
    p=record["discovery"]["reader_revision"]
    p["status"]=="proposed" && claim["id"]==p["id"]==response_digest(
        Dict(k=>v for (k,v) in p if k ∉ ("price","id"))) && p["basis"]==reader_parent(lineage) &&
        record["source_sequence"]<claim["sequence"] || error("Detached reader proposal")
    program=typed_reader(record,lineage.generator)
    program.definition==claim["definition"] || error("Changed executable reader")
    if !isnothing(proof)
        heldout=load(proof["record"])
        test=heldout["discovery"]["reader_revision"]
        test["status"]=="verified" && test["claim"]==p["id"] && test["basis"]==p["basis"] &&
            claim["sequence"]<heldout["source_sequence"]<proof["sequence"] &&
            proof["definition"]==program.definition || error("Lost independent reader comparison")
    end
    return (;program,claim,proof,active.calls)
end

# A transfer has to reproduce the complete local choice of programs, not
# just one downstream Boolean. Reinstating the original must do so again.
function reader_arm(t,program)
    proof=(;requirements=[(;columns=r) for r in t.rows],selected=[t.selected],deletion=[(;column=t.selected)])
    evidence=(;op=:different,proof)
    grammar=cover_grammar()
    cost=@timed if isnothing(program)
        filter(p->explains_prepared_cover(p,evidence),grammar)
    else
        reader_fold(grammar,evidence,program)
    end
    reduced=!isnothing(program)
    return (;method=reduced ? program.definition : nothing,supplied=reduced ? 1 : length(t.rows),
        answers=cost.value,elapsed_ns=compression_ns(cost),allocated=cost.bytes)
end

function reader_revision(lineage,ctx,materials,groups,invalid,scope,open;derive=false)
    prefix=(;version=COVER_READER_VERSION,basis=reader_parent(lineage),scope)
    !isempty(open) && return (;prefix...,status=:open_receipts)
    isempty(lineage.claims) && return (;prefix...,status=:missing_parent)
    isdisjoint([lineage.reads;lineage.claims;lineage.generator.definition],invalid) ||
        return (;prefix...,status=:withdrawn)
    if isnothing(ctx.claim)
        inputs=reader_inputs(materials,groups,invalid,lineage.groups,2)
        roots=[(;t.target,t.proof) for t in inputs]
        length(inputs)==2 || return (;prefix...,roots,status=:insufficient_roots)
        parent=lineage.generator
        trials=reader_trials(parent,inputs)
        result=derive ? derive_reader(parent,trials) : (;program=synthesize_reader(parent,trials))
        (isnothing(result) || isnothing(result.program)) && return (;prefix...,roots,status=:incomplete_condition)
        checked_reader(result.program,parent)
        p=(;prefix...,roots,trials,result...,status=:proposed,permission=:comparison)
        id=response_digest(p)
        isdisjoint([id;result.program.definition],invalid) || return (;prefix...,roots,status=:withdrawn)
        return (;p...,id)
    end
    request=(;prefix...,claim=ctx.claim["id"])
    if !isnothing(ctx.proof)
        return (;request...,status=:adopted,validation=ctx.proof["record"],calls=ctx.calls)
    end
    inputs=reader_inputs(materials,groups,invalid,ctx.claim["groups"],1)
    isempty(inputs) && return (;request...,status=:no_independent_target)
    t=only(inputs)
    arms=[reader_arm(t,p) for p in (nothing,ctx.program,nothing)]
    complete=all(a->a.answers==first(arms).answers,arms) &&
        any(a->a.outer==:any,first(arms).answers) && arms[2].supplied<arms[1].supplied==arms[3].supplied
    return (;request...,t.target,t.proof,arms,status=complete ? :verified : :regression)
end

function reader_evidence(report)
    data=parse_json(JSON.json(report))
    if haskey(data,"price")
        price=pop!(data,"price")
        length(price)==2 && all(k->strict_integer(price[k]) && price[k]>=0,("elapsed_ns","allocated")) ||
            error("Invalid reader revision cost")
    end
    for arm in get(data,"arms",())
        for field in ("elapsed_ns","allocated")
            v=pop!(arm,field)
            strict_integer(v) && v>=0 || error("Invalid fold comparison price")
        end
    end
    return response_digest(data)
end

function publish_reader!(next,results,load,ledger,lineage,record,ref,event,groups,invalid;guard_memo=nothing,derive=nothing)
    stored=get(record["discovery"],"reader_revision",nothing)
    (isnothing(stored) || stored["status"] ∉ ("proposed","verified")) && return
    record["phase"]=="settled" && !record["frozen"] && isempty(record["cognition"]["open"]) &&
        record["game"]==event["version_refs"]["game"] &&
        same_lineage(record["discovery"]["generator"],lineage) || return
    if stored["status"]=="proposed" && !isnothing(derive)
        derive===haskey(stored,"derivation") || error("Changed reader synthesis protocol")
    end
    ctx=reader_context(load,lineage,ledger,invalid)
    materials=revision_materials((),record["interventions"])
    actual=reader_revision(lineage,ctx,materials,groups,invalid,revision_scope(record),();
        derive=haskey(stored,"derivation"))
    actual.status in (:proposed,:verified) && reader_evidence(actual)==reader_evidence(stored) || return
    now=event["event_id"]
    sequence=event["sequence"]
    if actual.status==:proposed
        id=actual.id
        key="reader/"*id
        deps=reduce(union,reader_deps.(actual.roots))
        blocked=sort!(union(lineage.groups,[g for r in actual.roots for g in r.target.groups]))
        definition=actual.program.definition
        reads=union(lineage.reads,lineage.claims,[lineage.generator.definition,id,definition,ref],deps)
        status,kind=:comparison,:reader
    else
        ctx.claim["sequence"]<record["source_sequence"] || return
        id=actual.claim
        key="fold/"*id
        blocked=sort!(union(ctx.claim["groups"],actual.target.groups))
        definition=ctx.program.definition
        reads=union(ctx.claim["reads"],[ref],reader_deps(actual))
        status,kind=:adopted,:reader_adoption
    end
    (haskey(next,key) || !isdisjoint(reads,invalid)) && return
    receipt=(;id,record=ref,status)
    next[key]=JSON.json((;receipt...,actual.basis,definition,groups=blocked,reads,claimed=now,sequence))
    if kind==:reader_adoption && !isnothing(guard_memo)
        admit_receipt_guard!(guard_memo,ctx,parse_json(next[key]),ledger,next,groups,invalid,record["game"])
    end
    push!(results,(;receipt...,kind))
end
