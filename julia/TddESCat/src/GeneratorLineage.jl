# Only a committed, later receipt can promote a comparison. The two
# reductions form a finite extension order (equal rows, then implication).
# This does not establish that the procedure learning them improved.
const GENERATOR_LINEAGE_VERSION=1

original_lineage()=(;generator=cover_generator(),claims=String[],reads=String[],groups=String[])
lineage_material(l)=(;l.generator,l.claims)
same_lineage(c,l)=response_digest(c["active"])==response_digest(lineage_material(l))

function revise_generator(parent,rule)
    b=parent.body
    response_digest(b)==parent.definition || throw(ArgumentError("Changed generator parent"))
    if b.solver!=:original
        b.solver==:learned && b.rule.version==2 && rule.version==1 || return nothing
    end
    body=merge(b,(;solver=:learned,rule))
    return (;body,definition=response_digest(body))
end

# Recompile from typed evidence, never evaluate an arbitrary serialized body.
function revision_candidate(record,groups,current)
    material=revision_materials(record["discovery"]["sources"],record["interventions"])
    return propose_cover_revision(material,groups,revision_scope(record);lineage=current)
end

function transfer_rows(m,groups)
    haskey(m,"receipt") && !haskey(m["receipt"],"role_cover") &&
        m["family"] in ("numeric_guard","count_decoder") || return nothing
    requirements=m["proof"]["requirements"]
    2<=length(requirements)<=64 || return nothing
    rows=[Int[r["columns"]...] for r in requirements]
    all(row->!isempty(row) && first(row)>0 && issorted(row) && allunique(row),rows) || return nothing
    reads=unique(String[m["event"];m["reads"]])
    origins=unique([confirmation_group(groups,e) for e in reads])
    nothing in origins && return nothing
    id=response_digest(m)
    target=(;id,owner=method_owner(m["family"],id),reads,groups=sort!(String[origins...]))
    return (;target,rows,sources=[r["source"] for r in requirements],reference=m["proof"])
end

function transfer_applicable(rows,parent,child)
    distinct=unique(rows)
    length(distinct)<length(rows) && parent.body.solver==:original && return true
    child.body.rule.version==1 || return false
    return any(a->any(b->length(a)<length(b) && issubset(a,b),distinct),distinct)
end

# The lower conversion has a separate set of arguments: no task-specific
# learned grammar is read. Check the entire proof including the restoration
# and first private source, not just the selected columns.
function transfer_arm(generator,t)
    memo=CoverSolves()
    b=generator.body
    cost=@timed checked_cover_solve!(memo,t.rows,t.sources,b.solver,get(b,:rule,nothing))
    witness=only(memo.receipts)
    supplied=witness.mode==:original ? length(t.rows) : length(witness.minima)
    return (;generator=generator.definition,supplied,call=witness,
        elapsed_ns=compression_ns(cost),allocated=cost.bytes)
end

# Eligibility uses reads and the shape of requirements, never the answer or
# a timing measurement. A shared earlier knowledge source is irrelevant
# only for this pure lower solver and remains excluded for grammar transfer.
function select_transfer(load,ledger,active,groups,invalid,game,observed)
    eligible=current_cover_revisions(ledger,invalid)
    isempty(eligible) && return nothing
    materials=revision_materials((),observed)
    for entry in eligible
        claim=entry.claim
        record=load(claim["record"])
        c=record["discovery"]["generator"]
        c["version"]===3 && c["parent"]==active.generator.definition &&
            c["proposal"]["id"]==claim["id"] && claim["window"]==record["id"] || continue
        verify_cover_proposal(record,groups,invalid,game;lineage=active)==:comparison || continue
        p=revision_candidate(record,groups,active)
        blocked=union(active.groups,[g for r in p.roots for g in r.groups])
        for m in materials
            t=transfer_rows(m,groups)
            isnothing(t) && continue
            target=t.target
            isdisjoint(blocked,target.groups) && isdisjoint([target.id;target.owner;target.reads;target.groups],invalid) ||
                continue
            transfer_applicable(t.rows,active.generator,p.child) || continue
            return (;claim,p,t,blocked,proposed=record)
        end
    end
    return nothing
end

function revision_trial(arms,reference)
    expected=response_digest(reference)
    restored=[response_digest(a.call.answer)==expected for a in arms]
    worker=NativeActionCategory.CHANNEL[]
    if isnothing(worker)
        isnothing(LIVE_AUTHORITY[]) || error("Missing generator review")
        return !all(restored) ? :regression : arms[2].supplied<arms[1].supplied==arms[3].supplied ?
            :fewer_rows : :no_reduction
    end
    input=IOBuffer()
    println(input,"53 ",length(arms))
    for (i,arm) in pairs(arms)
        print(input,arm.supplied,' ',Int(restored[i]),' ')
    end
    println(input)
    code=only(NativeActionCategory.exchange(worker,input,"revision_trial"))
    code in 1:3 || error("Unknown revision outcome")
    (:regression,:fewer_rows,:no_reduction)[code]
end

function measure_transfer(active,selected)
    (;claim,p,t)=selected
    parent=active.generator
    arms=[transfer_arm(g,t) for g in (parent,p.child,parent)]
    status=revision_trial(arms,t.reference)
    return (;status,claim,t.target,arms)
end

function compare_live_revision(load,ledger,active,groups,invalid,game,observed)
    selected=select_transfer(load,ledger,active,groups,invalid,game,observed)
    isnothing(selected) && return (;status=:no_independent_target)
    return measure_transfer(active,selected)
end

# Timing cannot be replayed. Require each price dimension, then compare
# every other field with a fresh, independent invocation.
function transfer_evidence(x)
    v=parse_json(JSON.json(x))
    for a in v["arms"]
        for (obj,fields) in ((a,("elapsed_ns","allocated")),(a["call"],a["call"]["mode"]=="original" ?
                ("elapsed_ns",) : ("reduction_ns","solve_ns","restore_check_ns")))
            for field in fields
                cost=pop!(obj,field)
                strict_integer(cost) && cost>=0 || throw(ArgumentError("Invalid transfer cost"))
            end
        end
    end
    return response_digest(v)
end

function adopted_dependency(active,claim,transfer,ref)
    t=transfer["target"]
    return union(active.reads,claim["reads"],[claim["id"],claim["record"],ref,t["id"],t["owner"]],
        t["reads"],t["groups"])
end

# Re-evaluate the same publication rule before installing a child and
# after restoring it. Keep only reads that intersect a protected output.
function lineage_permission(ledger,active,claim,proposed,proof,ref,claimed,sequence,id,definition)
    prior=isempty(active.claims) ? 0 : parse_json(ledger["adopt/"*last(active.claims)])["sequence"]
    clock=(prior,proposed["source_sequence"],claim["sequence"],proof["source_sequence"],sequence)
    all(t->strict_integer(t) && t>=0,clock) || return false
    candidate=proposed["discovery"]["generator"]["proposal"]
    witness=proof["discovery"]["generator"]
    trial=witness["transfer"]
    tokens=(claim["id"],claim["record"],ref,claim["claimed"],claimed)
    earlier=claim["reads"]
    target=trial["target"]["reads"]
    versions=(active.generator.definition,candidate["parent"],witness["parent"],
        candidate["child"]["definition"],definition)
    ids=(candidate["id"],trial["claim"]["id"],id)
    if !goal_authority_active()
        return 0<clock[2]<clock[3]<clock[4]<clock[5] && prior<=clock[2] &&
            versions[1]==versions[2]==versions[3] && versions[4]==versions[5]!=versions[1] &&
            allunique(tokens) && all(==(claim["id"]),ids) && isdisjoint(tokens,earlier) &&
            ref ∉ target && claimed ∉ target
    end
    names=Dict{String,Int}()
    slot(s)=get!(names,s,length(names)+1)
    mask(reads)=sum(1<<(i-1) for (i,t) in pairs(tokens) if t in reads;init=0)
    rows=(clock,map(slot,versions),map(slot,tokens),(map(slot,ids)...,mask(earlier),mask(target)))
    result=authority_request(31,rows).reply
    length(result)==2 && result[1]==31 && result[2] in 0:1 || error("Invalid lineage permission")
    return result[2]==1
end

function activate_transfer!(next,results,load,ledger,record,ref,event,groups,invalid,active)
    c=record["discovery"]["generator"]
    t=c["transfer"]
    t["status"]=="fewer_rows" && record["phase"]=="settled" && !record["frozen"] &&
        isempty(record["cognition"]["open"]) && record["game"]==event["version_refs"]["game"] &&
        c["parent"]==active.generator.definition && same_lineage(c,active) || return
    id=t["claim"]["id"]
    key="adopt/"*id
    haskey(next,key) && return
    selected=select_transfer(load,ledger,active,groups,invalid,record["game"],record["interventions"])
    isnothing(selected) && return
    claim=selected.claim
    lineage_permission(ledger,active,claim,selected.proposed,record,ref,event["event_id"],
        event["sequence"],id,selected.p.child.definition) || return
    proposal=selected.proposed["discovery"]["generator"]["proposal"]
    claim["reads"]==union(proposal_reads(proposal),active.reads) || return
    reads=adopted_dependency(active,claim,t,ref)
    isdisjoint(reads,invalid) || return
    transfer_evidence(measure_transfer(active,selected))==transfer_evidence(t) || return
    dependencies=sort!(union(selected.blocked,t["target"]["groups"]))
    receipt=(;id,record=ref,status=:adopted)
    next[key]=JSON.json((;receipt...,reads,groups=dependencies,ancestors=active.claims,
        definition=selected.p.child.definition,parent=active.generator.definition,
        claimed=event["event_id"],sequence=event["sequence"]))
    push!(results,receipt)
end

function active_lineage(load,ledger,groups,invalid,game)
    current=original_lineage()
    adopted=Dict{String,Any}[]
    for (key,v) in ledger
        startswith(key,"adopt/") || continue
        a=parse_json(v)
        key=="adopt/"*a["id"] && strict_integer(a["sequence"]) && push!(adopted,a)
    end
    for a in sort!(adopted;by=r->(r["sequence"],r["id"]))
        a["status"]=="adopted" && isdisjoint(a["reads"],invalid) &&
            a["ancestors"]==current.claims && a["parent"]==current.generator.definition || continue
        haskey(ledger,"claim/"*a["id"]) || continue
        claim=parse_json(ledger["claim/"*a["id"]])
        claim["status"]=="comparison" && isdisjoint(claim["reads"],invalid) || continue
        proposed=load(claim["record"])
        claim["id"]==a["id"] && claim["window"]==proposed["id"] || continue
        proof=load(a["record"])
        proof["phase"]=="settled" && !proof["frozen"] && isempty(proof["cognition"]["open"]) &&
            proof["game"]==game || continue
        c=proof["discovery"]["generator"]
        t=c["transfer"]
        t["status"]=="fewer_rows" && same_lineage(c,current) && t["claim"]==claim &&
            c["parent"]==current.generator.definition || continue
        lineage_permission(ledger,current,claim,proposed,proof,a["record"],a["claimed"],
            a["sequence"],a["id"],a["definition"]) || continue
        # Rebuild this claim alone. Later proposals are not witnesses for
        # an earlier adoption. The target must still be independently present.
        eligible=Dict("claim/"*a["id"]=>ledger["claim/"*a["id"]])
        selected=select_transfer(load,eligible,current,groups,invalid,game,proof["interventions"])
        isnothing(selected) && continue
        p=selected.p
        p.id==claim["id"] && p.child.definition==a["definition"] &&
            claim["reads"]==union(proposal_reads(proposed["discovery"]["generator"]["proposal"]),current.reads) ||
            continue
        reads=adopted_dependency(current,claim,t,a["record"])
        blocked=sort!(union(selected.blocked,t["target"]["groups"]))
        reads==a["reads"] && blocked==a["groups"] || continue
        transfer_evidence(measure_transfer(current,selected))==transfer_evidence(t) || continue
        current=(;generator=p.child,claims=[current.claims;p.id],reads,groups=blocked)
    end
    return current
end
