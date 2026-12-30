# A separate, optional terminal prediction for a caller that actually
# failed to separate two historical responses. Never changes that answer.
const DOMAIN_RULE="inseparable_terminal/full_command_and_member_prior/unanimous_two/v1"
domain_id(body)="generated-read/domain/"*semantic_hash(body)

# A guard is sufficient for the old observations iff it hits every
# opposing measured row. Retain the complete typed domain even when
# deleting a predicate is observationally harmless on this prefix.
function domain_proof(mismatch,terminal,value)
    bad=findall(!=(value),terminal)
    masks=unique(mismatch[bad])
    !isempty(masks) && 0 ∉ masks || error("Unrefined domain conflict")
    # At most three distinct obstructions, regardless of prefix length.
    edges=[findall(k->m&(1<<(k-1))!=0,1:2) for m in masks]
    columns=[Int[1;Int[k ∉ e for e in edges]] for k in 1:2]
    keys=sort(prove_conditions(columns,edges).minimal)
    rebound=Union{Nothing,Vector{Int}}[]
    witnesses=Vector{Point}[]
    for key in keys
        mask=sum(k->1<<(k-1),key)
        all(i->mismatch[i]&mask!=0,bad) || error("Partial observational key")
        checks=Point[]
        for k in key
            i=findfirst(j->mismatch[j]&mask==1<<(k-1),bad)
            isnothing(i) && error("Missing real erasure counterexample")
            push!(checks,(k,bad[i]))
        end
        push!(witnesses,checks)
    end
    for k in 1:2
        i=findfirst(key->k ∉ key,keys)
        push!(rebound,isnothing(i) ? nothing : keys[i])
    end
    (;keys,witnesses,rebound,opponents=bad)
end

function domain_row(d,c,r,block,invalid)
    (;q,created,withdrawn)=rebound_query(d,c,block,invalid)
    q.status==r.status=="inseparable" && isnothing(r.value) &&
        r.id==required_id(block.sites,0,r.prior,nothing) && r.sites==block.sites &&
        r.path==q.path && r.support==q.active && r.causes==created.ids &&
        get(r,:withdrawn,String[])==withdrawn && r.conflict==(last(q.steps).i,last(q.steps).j) &&
        all(k->ink(d.frame,k)==r.prior,r.sites) || error("Detached terminal caller or veto")
    veto=collect(r.conflict)
    isempty(distinguishing_ports(d,veto...)) || error("Distinguishable refusal")
    # Compare all paid events in this uninterrupted prefix, including
    # those not selected by the old query path. No labels from other groups.
    mismatch=Int[]
    terminal=Int[]
    for (i,s) in pairs(d.samples)
        next=i==length(d.samples) ? d.frame : d.samples[i+1].frame
        old=ink(s.frame,first(r.sites))
        value=ink(next,first(r.sites))
        t=token(old,value)
        t==block.answers[i] && all(k->ink(s.frame,k)==old && ink(next,k)==value,r.sites) ||
            error("Broken whole-member terminal history")
        push!(mismatch,Int(s.command!=c)+2*Int(old!=r.prior))
        push!(terminal,value)
    end
    terminal[first(veto)]!=terminal[last(veto)] || error("Missing original veto")
    support=findall(iszero,mismatch)
    split=Int[]
    if length(support)>1
        i=first(support)
        k=findfirst(j->terminal[j]!=terminal[i],support)
        isnothing(k) || append!(split,(i,support[k]))
    end
    status = !isdisjoint(veto,support) ? "veto" : !isempty(split) ? "conflict" :
        isempty(support) ? "no_support" : length(support)==1 ? "singleton" : "known"
    value=status=="known" ? terminal[first(support)] : nothing
    program=semantic_hash((DOMAIN_RULE,c,r.sites,r.prior,value))
    if r.id in invalid || program in invalid
        status=r.id in invalid ? "withdrawn" : "retired"
        value=nothing
    end
    proof=isnothing(value) ? nothing : domain_proof(mismatch,terminal,value)
    (;caller=r.id,r.sites,r.prior,veto,support,split,status,program,value,proof)
end

function domain_reads(d,plan,invalid)
    any(r->r.status=="inseparable",plan.rows) || return nothing
    plan.anchor==d.anchor && plan.before==d.before && plan.reads==source_ids(d) &&
        plan.extent==size(d.frame) && plan.image==screen(d.frame) && legal(plan.command) &&
        isdisjoint(plan.reads,invalid) && allunique(plan.reads) &&
        plan.seal==semantic_hash(Base.structdiff(plan,(;seal=nothing))) ||
        error("Disconnected or withdrawn domain inputs")
    # Use the caller's position block as-is. Its edit history was already
    # grouped by the original learner. Never mine another group for a task.
    blocks=Dict(first(g.sites)=>g for g in d.groups)
    rows=NamedTuple[]
    for r in plan.rows
        r.status=="inseparable" || continue
        block=get(blocks,first(r.sites),nothing)
        isnothing(block) && error("Undeclared domain members")
        push!(rows,domain_row(d,plan.command,r,block,invalid))
    end
    allunique(r.caller for r in rows) || error("Duplicated domain request")
    body=(;version=1,control=false,source=plan.seal,plan.before,plan.command,rows)
    id=domain_id(body)
    id ∉ invalid || error("Retired domain binding")
    (;body...,id)
end

function domain_permissions(plan,claim,invalid)
    expected=filter(r->r.status=="inseparable",plan.rows)
    isempty(expected) && return isnothing(claim)
    !isnothing(claim) && claim.version==1 && claim.control===false &&
        claim.id ∉ invalid && claim.source==plan.seal && claim.before==plan.before &&
        claim.command==plan.command && length(expected)==length(claim.rows) &&
        plan.seal==semantic_hash(Base.structdiff(plan,(;seal=nothing))) &&
        isdisjoint(plan.reads,invalid) &&
        claim.id==domain_id(Base.structdiff(claim,(;id=nothing))) || return false
    for (r,k) in zip(expected,claim.rows)
        k.caller==r.id && k.sites==r.sites && k.veto==collect(r.conflict) &&
            k.prior==r.prior && k.status in ("known","withdrawn","retired","veto","conflict","no_support","singleton") &&
            (k.status=="withdrawn")==(r.id in invalid) &&
            (k.status=="retired")==(r.id ∉ invalid && k.program in invalid) &&
            (k.status=="known")==(!isnothing(k.value))==(!isnothing(k.proof)) || return false
        if k.status=="known"
            length(k.support)>=2 && allunique(k.support) && isdisjoint(k.veto,k.support) &&
                isempty(k.split) && all(i->1<=i<length(plan.reads),k.support) &&
                k.program==semantic_hash((DOMAIN_RULE,plan.command,k.sites,k.prior,k.value)) || return false
        end
    end
    true
end

function settle_domain!(index,plan,claim,after,ref;publish=true)
    domain_permissions(plan,claim,index.invalid) && ref ∉ plan.reads ||
        error("Late or changed domain issue")
    isnothing(claim) && return nothing
    isnothing(after) || size(after)==plan.extent || error("Misaligned terminal observation")
    uses=NamedTuple[]
    active=!isnothing(after) && ref ∉ index.invalid
    reads=String[plan.reads;ref]
    for row in claim.rows
        row.status=="known" || continue
        actual=active ? Int[ink(after,k) for k in row.sites] : nothing
        status=!active ? "unknown" : all(==(row.value),actual) ? "supported" : "refuted"
        push!(uses,(;row.caller,row.program,status,actual))
        append!(reads,(row.caller,row.program))
    end
    result=(;id=claim.id,event=ref,uses)
    existing=get(index.owners,claim.id,nothing)
    if !isnothing(existing)
        existing.origin.result==result || error("Changed domain receipt")
    elseif publish && active && !isempty(uses)
        register_consumer!(index,claim.id,(;kind=:domain_read,source=ref,control=false,plan=plan.seal,result);reads)
    end
    result
end
