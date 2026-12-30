# An ordinary grant is a local permission. Only a predeclared use can also
# carry a numerical claim. Its ledger lives in the same dependency index as
# the grant, so that the existing checkpoint and withdrawal rules apply.
const CONTROL_RISK_PLAN="control-risk/plan/v1"
control_risk_key(scope)="control-risk/use/"*scope
control_risk_event(scope,ref)="control-risk/receipt/"*scope*"/"*ref
control_risk_ref(s)=s isa String && !isempty(s)
control_rate(x)=x isa Real && !(x isa Bool) && isfinite(x) && 0<=x<=1

"""One-sided exact binomial lower limit for a *scheduled* test.
The caller is responsible for proving that the whole-group trials are IID.
Sum the shorter tail, starting at its inner edge, without Float64 underflow.
"""
function control_accuracy_lower(k,n,alpha)
    k isa Int && n isa Int && 0<=k<=n && control_rate(alpha) && 0<alpha<1 ||
        throw(ArgumentError("Invalid control test"))
    n==0 && return nothing
    k==0 && return 0.0
    a=BigFloat(alpha)
    down(p)=max(0.0,prevfloat(Float64(p)))
    k==n && return down(a^(one(a)/n))
    # Compare the lower tail of the number of failures (or its complement)
    # to alpha. A single integer coefficient is reused across bisections.
    invert=k<=n-k
    m=invert ? k-1 : n-k
    coeff=BigFloat(binomial(big(n),m))
    lo,hi=0.0,1.0
    while true
        mid=(lo+hi)/2
        (mid==lo || mid==hi) && return down(lo)
        p=BigFloat(mid)
        q=invert ? p : 1-p
        term=coeff*q^m*(1-q)^(n-m)
        cdf=term
        for j in m:-1:1
            term=term*j*(1-q)/((n-j+1)*q)
            cdf+=term
        end
        if invert ? cdf>1-a : cdf<a
            lo=mid
        else
            hi=mid
        end
    end
end

"""Freeze one exact command, target, context, model, training and selection.
A sampling design requires a separate local attestation. A fresh receipt
identifier or a successful trial cannot establish the sampling assumption.
"""
function control_risk_claim(use;model,selection,population,checkpoints,weight,target,
                            sampling=:unknown,basis=nothing,omitted=nothing,expires=nothing)
    use.scope==response_digest(use.definition) && !isempty(use.training) &&
        all(control_risk_ref,use.training) && allunique(use.training) ||
        throw(ArgumentError("Missing control subject"))
    material=(;use.scope,command=action_key(use.definition.action),training=response_digest(sort(use.training)),
        model,selection,population,sampling,basis,checkpoints=Tuple(checkpoints),weight,target,omitted,expires)
    validate_control_risk_claim(material)
    return (;material...,seal=response_digest(material))
end

function validate_control_risk_claim(c)
    all(control_risk_ref,(c.scope,c.model,c.selection,c.population,c.training)) &&
        c.sampling in (:iid,:unknown,:dependent) &&
        (isnothing(c.basis) || control_risk_ref(c.basis)) &&
        c.checkpoints isa Tuple && !isempty(c.checkpoints) &&
        all(n->n isa Int && n>0,c.checkpoints) && issorted(c.checkpoints) && allunique(c.checkpoints) &&
        control_rate(c.weight) && c.weight>0 && control_rate(c.target) && c.target>0 &&
        (isnothing(c.omitted) || control_rate(c.omitted)) &&
        (isnothing(c.expires) || c.expires isa Int && c.expires>0) ||
        throw(ArgumentError("Invalid control risk claim"))
end

"""Commit the entire family of planned looks once, before any eligible trial.
A model change needs its own budget in this family. Installing a new version
cannot erase an observed failure or restart the sequence of looks.
"""
function install_control_risk_plan!(index,claims;version,at,alpha)
    version isa Int && version>0 && at isa Int && at>=0 &&
        control_rate(alpha) && 0<alpha<1 && !isempty(claims) && allunique(c.scope for c in claims) &&
        !haskey(index.owners,CONTROL_RISK_PLAN) && CONTROL_RISK_PLAN ∉ index.invalid ||
        throw(ArgumentError("Invalid or repeated control risk plan"))
    ordered=sort!(collect(claims);by=c->c.scope)
    for c in ordered
        validate_control_risk_claim(c)
        c.seal==response_digest(Base.structdiff(c,(seal=nothing,))) &&
            (isnothing(c.expires) || at<c.expires) && !haskey(index.owners,c.scope) &&
            !haskey(index.owners,control_risk_key(c.scope)) && c.scope ∉ index.invalid ||
            throw(ArgumentError("Changed or previously used control subject"))
    end
    sum(c->Rational{BigInt}(c.weight),ordered)<=1 || throw(ArgumentError("Overspent control test budget"))
    material=(;version,at,alpha,claims=Tuple(ordered))
    seal=response_digest(material)
    register_consumer!(index,CONTROL_RISK_PLAN,(;kind=:control_risk_plan,material,seal);reads=[seal])
    for c in ordered
        # The subject key remains registered even when a premise disappears.
        # Losing a design is never a way back to an unguarded grant.
        roots=String[CONTROL_RISK_PLAN,c.model,c.selection,c.population]
        isnothing(c.basis) || push!(roots,c.basis)
        state=(;latest=nothing,sequence=at,groups=0,successes=0,aliases=0,unknown=0,failures=0,
            reason=nothing,look=0,checkpoint=0,alpha=nothing,lower=nothing)
        origin=(;kind=:control_risk_use,plan=seal,claim=c,roots,state,seal=response_digest(state))
        register_consumer!(index,control_risk_key(c.scope),origin;reads=roots)
    end
    return seal
end

function control_risk_posted(index,key,entry)
    key ∉ index.invalid && !isempty(entry.reads) && isdisjoint(entry.reads,index.invalid) &&
        all(ref->key in get(index.readers,ref,()),entry.reads)
end

function control_risk_design(index,c,at)
    c.sampling===:dependent && return :dependent_sampling
    c.sampling===:iid || return :unknown_sampling
    isnothing(c.basis) && return :missing_sampling_proof
    entry=get(index.owners,c.basis,nothing)
    (isnothing(entry) || !control_risk_posted(index,c.basis,entry)) && return :missing_sampling_proof
    d=entry.origin
    get(d,:kind,nothing)===:control_sampling_design && get(d,:unit,nothing)===:confirmation_root &&
        get(d,:holdout,false)===true && get(d,:at,nothing) isa Int && 0<=d.at<=at &&
        all(k->get(d,k,nothing)==getproperty(c,k),(:scope,:model,:selection,:population,:sampling)) ||
        return :missing_sampling_proof
    return nothing
end

function control_risk_checkpoint(state,policy,c)
    i=findfirst(==(state.groups),c.checkpoints)
    (isnothing(i) || i<=state.look || !isnothing(state.reason)) && return state
    # One fixed look uses its entire share. Repeated looks use the summable
    # 1/(i*(i+1)) schedule, independently of the control failure budget.
    divisor=length(c.checkpoints)==1 ? 1 : i*(i+1)
    alpha=Rational{BigInt}(policy.alpha)*Rational{BigInt}(c.weight)/divisor
    lower=control_accuracy_lower(state.successes,state.groups,alpha)
    return merge(state,(;look=i,checkpoint=state.groups,alpha=Float64(alpha),lower))
end

# Ownerless inputs such as a frame are legal leaves of DependencyIndex.
# A registered control receipt is never such a leaf. Check the actual
# chain before promoting a bound, including postings lost during restore.
function control_risk_receipts_live(index,r)
    id=r.state.latest
    remaining=r.state.groups+r.state.aliases
    roots=Set{String}()
    last_sequence=nothing
    while !isnothing(id)
        entry=get(index.owners,id,nothing)
        (isnothing(entry) || id in index.invalid || remaining<=0) && return false
        x=entry.origin
        get(x,:kind,nothing)===:control_risk_receipt && x.plan==r.plan && x.scope==r.claim.scope &&
            id==control_risk_event(x.scope,x.ref) && isnothing(x.reason) && x.state.latest==id &&
            x.state.groups+x.state.aliases==remaining &&
            (isnothing(last_sequence) || x.state.sequence<last_sequence) &&
            (isnothing(x.previous) || x.previous in x.required_reads) &&
            x.ref in x.required_reads && x.group in x.required_reads || return false
        live=ref->ref ∉ index.invalid && id in get(index.readers,ref,())
        all(live,x.required_reads) && any(path->!isempty(path) && all(live,path),x.proof_paths) || return false
        push!(roots,x.group)
        id=x.previous
        last_sequence=x.state.sequence
        remaining-=1
    end
    return remaining==0 && length(roots)==r.state.groups
end

function control_risk_status(index,key,entry,cutoff)
    control_risk_posted(index,key,entry) || return :withdrawn
    r=entry.origin
    c,s=r.claim,r.state
    plan=get(index.owners,CONTROL_RISK_PLAN,nothing)
    (isnothing(plan) || !control_risk_posted(index,CONTROL_RISK_PLAN,plan)) && return :missing_plan
    p=plan.origin
    p.seal==r.plan==response_digest(p.material) && c in p.material.claims &&
        key==control_risk_key(c.scope) && r.seal==response_digest(s) || return :changed_plan
    !isnothing(cutoff) && s.sequence>cutoff && return :future
    !isnothing(c.expires) && something(cutoff,s.sequence)>c.expires && return :expired
    isnothing(s.latest) && return :no_opportunity
    hit=get(index.owners,s.latest,nothing)
    !isnothing(hit) && s.latest in entry.reads && hit.origin.state==s &&
        hit.origin.scope==c.scope && hit.origin.plan==r.plan || return :missing_receipt
    !isnothing(s.reason) && return s.reason
    proof=control_risk_design(index,c,p.material.at)
    isnothing(proof) || return proof
    isnothing(c.omitted) && return :unknown_omission
    s.look>0 || return :pending_checkpoint
    control_risk_receipts_live(index,r) || return :missing_receipt
    return 1-BigFloat(s.lower)+BigFloat(c.omitted)<=1-BigFloat(c.target) ? :qualified : :insufficient_accuracy
end

function control_empirical_test(index,scope;cutoff=nothing)
    key=control_risk_key(scope)
    entry=get(index.owners,key,nothing)
    empty_result(status)=(;scope,status,numerical=false,lower=nothing,target=nothing,failure_bound=nothing,
        groups=0,successes=0,failures=0,unknown=0,aliases=0,look=0,checkpoint=0,alpha=nothing,
        latest=nothing,plan=nothing)
    if isnothing(entry)
        plan=get(index.owners,CONTROL_RISK_PLAN,nothing)
        required=key in index.invalid || !isnothing(plan) && any(c->c.scope==scope,plan.origin.material.claims)
        return empty_result(required ? :missing_plan : :undeclared)
    end
    r=entry.origin
    c,s=r.claim,r.state
    # Even descriptive counts can reveal a later outcome to an older reader.
    !isnothing(cutoff) && s.sequence>cutoff && return empty_result(:future)
    status=scope in index.invalid ? :withdrawn : control_risk_status(index,key,entry,cutoff)
    usable=status in (:qualified,:insufficient_accuracy)
    lower=usable ? s.lower : nothing
    upper=usable ? min(1.0,Float64(1-BigFloat(lower)+BigFloat(c.omitted),RoundUp)) : nothing
    return (;scope,status,numerical=status===:qualified,lower,c.target,failure_bound=upper,
        s.groups,s.successes,s.failures,s.unknown,s.aliases,s.look,s.checkpoint,s.alpha,s.latest,r.plan)
end

"""Return the joint verdict. A missing policy licenses no numeric estimate.
The latest receipt links to every earlier trial, including aliases and gaps.
"""
function control_risk_admission(index,scope;cutoff=nothing)
    test=control_empirical_test(index,scope;cutoff)
    if test.numerical && isnothing(active_control_grant(index,scope;cutoff))
        return merge(test,(status=:missing_structure,numerical=false,lower=nothing,failure_bound=nothing))
    end
    return test
end

# An event is append-only. The minimum proof stores original references,
# not another copy of observations, model inputs or control obligations.
function record_control_risk!(index,rows,use,evidence,event;compatible,learn,joint)
    key=control_risk_key(use.scope)
    entry=get(index.owners,key,nothing)
    (isnothing(entry) || !learn) && return
    r=entry.origin
    c,s=r.claim,r.state
    ref=evidence.event
    id=control_risk_event(use.scope,ref)
    n=event["sequence"]
    group=evidence.group
    audience=map(rows) do row
        u=row.use
        (;u.question,u.training,u.grant,u.participation)
    end
    seal=response_digest((;evidence,compatible,joint,n,response=event["response_blob"],use.before_ref,use.cutoff,audience))
    prior=get(index.owners,id,nothing)
    if !isnothing(prior)
        prior.origin.seal==seal && prior.origin.plan==r.plan || error("Changed control risk replay")
        return
    end
    key in index.invalid && return
    policy=index.owners[CONTROL_RISK_PLAN].origin.material
    s.sequence<=use.cutoff<n && policy.at<=use.cutoff || error("Out-of-order control risk observation")
    group_key=control_risk_ref(group) ? "control-risk/root/"*use.scope*"/"*group : nothing
    alias=!isnothing(group_key) && haskey(index.readers,group_key)
    before_key="control-risk/before/"*use.scope*"/"*use.before_ref
    # Negative evidence takes precedence over unread members and over all
    # earlier hits. An alias can refute a premise but cannot add a trial.
    reason=if evidence.status===:refuted
        :refuted
    elseif !compatible
        :scope_conflict
    elseif !joint
        :missing_joint_receipt
    elseif use.participation!==:dispatch
        :not_selected
    elseif !all(x->response_digest(x.use.training)==c.training,rows)
        :changed_training
    elseif isnothing(group_key)
        :missing_group
    elseif !alias && haskey(index.readers,before_key)
        :reused_prefix
    elseif !evidence.source_outside || isempty(evidence.proof_paths)
        :shared_source
    elseif evidence.status!==:supported
        :unread
    elseif isnothing(c.omitted)
        :unknown_omission
    else
        control_risk_design(index,c,policy.at)
    end
    eligible=isnothing(reason)
    bad=evidence.status===:refuted
    cause=bad || isnothing(s.reason) ? reason : s.reason
    state=merge(s,(;latest=id,sequence=n,groups=s.groups+(!alias && !isnothing(group_key)),
        successes=s.successes+(!alias && eligible),aliases=s.aliases+alias,
        failures=s.failures+bad,unknown=s.unknown+(!bad && !eligible),reason=cause))
    state=control_risk_checkpoint(state,policy,c)
    dependencies=String[ref,use.before_ref,event["response_blob"],before_key]
    isnothing(group_key) || append!(dependencies,(group_key,group))
    isnothing(s.latest) || push!(dependencies,s.latest)
    paths=eligible ? [copy(p.reads) for p in evidence.proof_paths if isdisjoint(p.reads,index.invalid)] : Vector{String}[]
    eligible && isempty(paths) && error("Missing live control risk proof")
    receipt=(;kind=:control_risk_receipt,r.plan,use.scope,ref,group,previous=s.latest,reason,alias,state,seal,
        proof_paths=paths)
    register_consumer!(index,id,receipt;reads=dependencies)
    register_consumer!(index,key,merge(r,(;state,seal=response_digest(state)));reads=[r.roots;id])
    return
end

# A single occurrence cannot take the place of a missing member. Each
# reachable alternative has its own joint binding, even when two alternatives
# happen to use the same port. The group is defined before reading the reply.
function complete_control_bindings(use)
    d=use.definition
    length(d.ports)==length(use.ports) || return false
    all(zip(d.ports,use.ports)) do (required,actual)
        required.kind===actual.kind && control_risk_ref(actual.query)
    end || return false
    successor=get(d.target,:successor,nothing)
    if !hasproperty(successor,:branches)
        return allunique(p.query for p in use.ports)
    end
    covered=Set{Int}()
    for branch in successor.branches
        ids=branch.indices
        !isempty(ids) && all(i->i isa Int && i in eachindex(use.ports),ids) &&
            allunique(use.ports[i].query for i in ids) && isdisjoint(covered,ids) || return false
        union!(covered,ids)
    end
    return !isempty(covered) && length(covered)==length(use.ports)
end

"""Bound the longest jointly supported prefix. The planning reader supplies
the independent branch census and the actual grant bindings. A whole-group
scope is charged once per step even when several readers share it. Repeated
steps incur fresh risk. No branch probabilities or independence are assumed.
"""
function control_risk_prefix(index,steps;cutoff,target)
    cutoff isa Int && cutoff>=0 && control_rate(target) && target>0 ||
        throw(ArgumentError("Invalid control prefix requirement"))
    spent=zero(BigFloat)
    accepted=0
    function verdict(status)
        (;status,accepted,blocked=status===:qualified ? nothing : accepted+1,
            failure_bound=accepted==0 ? nothing : Float64(spent,RoundUp))
    end
    isempty(steps) && return verdict(:no_opportunity)
    for step in steps
        all(k->get(step,k,false)===true,(:complete,:legal,:preserved,:recoverable,:handoff)) ||
            return verdict(:incomplete_obligation)
        control_rate(get(step,:omitted,nothing)) || return verdict(:unknown_omission)
        expected=get(step,:expected,())
        actual=get(step,:branches,())
        !isempty(expected) && length(expected)==length(actual) && allunique(b.id for b in expected) &&
            allunique(b.id for b in actual) || return verdict(:incomplete_branches)
        branches=Dict(b.id=>b.uses for b in actual)
        worst=zero(BigFloat)
        for branch in expected
            uses=get(branches,branch.id,())
            !isempty(branch.scopes) && issetequal(branch.scopes,(u.scope for u in uses)) ||
                return verdict(:incomplete_group)
            due=zero(BigFloat)
            paid=Dict{String,String}()
            for u in uses
                if haskey(paid,u.scope)
                    paid[u.scope]==u.grant || return verdict(:changed_grant)
                    continue
                end
                g=active_control_grant(index,u.scope;cutoff)
                !isnothing(g) && g.id==u.grant || return verdict(:changed_grant)
                risk=control_empirical_test(index,u.scope;cutoff)
                risk.numerical || return verdict(risk.status)
                c=index.owners[control_risk_key(u.scope)].origin.claim
                get(step,:command,nothing)==c.command || return verdict(:changed_command)
                paid[u.scope]=g.id
                due+=BigFloat(risk.failure_bound)
            end
            worst=max(worst,due)
        end
        cost=worst+BigFloat(step.omitted)
        spent+cost<=1-BigFloat(target) || return verdict(:exhausted_risk)
        spent+=cost
        accepted+=1
    end
    return verdict(:qualified)
end
