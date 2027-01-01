# Structural checks are an admission condition. These post-action rates are
# descriptive only. They cannot qualify a method, grant control, or train a
# generator. Their denominators come from a pre-action commitment.
module StepReview

import ..TddESCat as T
const G=T.GeneratedReads
const VERSION=1

function rates(total,correct,wrong;unobserved=0,unanswered=0)
    all(n->n isa Int && n>=0,(total,correct,wrong,unobserved,unanswered)) &&
        correct<=total && wrong<=total-correct && unobserved<=total-correct-wrong &&
        unanswered==total-correct-wrong-unobserved || error("Unbalanced step opportunity")
    comparable=total-unobserved
    answered=correct+wrong
    fraction(a,b)=iszero(b) ? nothing : a/b
    (;total,comparable,answered,correct,wrong,unobserved,unanswered,
        coverage=fraction(answered,comparable),accuracy=fraction(correct,answered),
        fulfillment=fraction(correct,comparable))
end

# Neither the presence of a producer record nor its version determines
# whether the producer was owed. The authority supplies the isolation fact.
function domain(obs,before,action,sequence,isolated)
    c=T.action_key(action)
    sequence isa Int && sequence>0 && isolated isa Bool && !isempty(before) &&
        action["id"] isa Int && first(c) in obs.available_actions &&
        (G.legal(c) || c==(7,-1,-1)) && obs.state=="NOT_FINISHED" ||
        error("Invalid step opportunity")
    read=!isolated && G.legal(c)
    (;before,sequence,command=c,isolated,methods=!isolated,read,route=read,
        extent=size(last(obs.frames)),image=G.screen(last(obs.frames)))
end

function require_keys(data,keys,expected)
    for key in keys
        haskey(data,key)==expected && (!expected || !isnothing(data[key])) ||
            error("Missing or unsolicited step record: "*key)
    end
end

function require_plan(record,scope)
    get(record,"step_review_version",0)===VERSION && record["before_ref"]==scope.before &&
        T.action_key(record["action"])==scope.command &&
        haskey(record,"isolated_probe")==scope.isolated || error("Wrong step owner")
    require_keys(record,("generated_methods",),scope.methods)
    require_keys(record,("generated_reads","generated_read_version","capability"),scope.read)
    require_keys(record,("generated_route",),scope.route)
    required=haskey(record,"search_experiment_version")
    !required || record["search_experiment_version"]===1 || error("Invalid search experiment version")
    require_keys(record,("search_experiment","factor_uses"),scope.route && required)
    scope.route && required && T.ExperimentSearch.checked(record["search_experiment"])
    if scope.methods
        p=record["generated_methods"]
        p.sequence===scope.sequence && p.command==scope.command && p.before==scope.before &&
            p.version===8 || error("Stale method obligation")
    end
    if scope.read
        p=record["generated_reads"]
        get(record,"scoped_use_version",0)===6 &&
            record["generated_read_version"]===G.VERSION && p.version===G.VERSION &&
            p.command==scope.command && p.before==scope.before && p.extent==scope.extent &&
            p.image==scope.image || error("Stale reader obligation")
        c=record["capability"]
        c.at===scope.sequence && c.before==scope.before && c.command==scope.command &&
            c.reads==p.reads || error("Stale capability obligation")
    end
    true
end

# Count occurrences on the entire input surface before counting any claims.
# An eligible position with no previous change is not a successful prediction.
# Blank and unresolved rows have distinct reasons but neither earns a hit.
function inventory(plan,frame)
    plan.extent==size(frame) && plan.image==G.screen(frame) || error("Missing reader surface")
    n=length(frame)
    seen=falses(n)
    attempted=0
    groups=0
    for row in plan.rows
        isempty(row.sites) && error("Empty generated reader")
        for i in row.sites
            i isa Int && 1<=i<=n && !seen[i] && G.ink(frame,i)==row.prior ||
                error("Unbound or duplicate reader member")
            seen[i]=true
        end
        if row.status=="known"
            row.value isa Int && allunique(row.causes) || error("Invalid reader or duplicated proof")
            attempted+=length(row.sites)
            groups+=1
        end
    end
    plan.untouched===n-count(seen) || error("Missing reader rows")
    height,width=size(frame)
    phases=Set{NTuple{3,Int}}()
    for r in plan.phases
        r.phase isa Int && r.phase>0 && !isempty(r.members) || error("Invalid phase obligation")
        for (x,y) in r.members
            point=(x,y,r.phase)
            0<=x<width && 0<=y<height && point ∉ phases && frame[y+1,x+1]==r.prior ||
                error("Repeated, shifted or stale phase member")
            push!(phases,point)
        end
    end
    (;positions=n,untouched=plan.untouched,attempted,rows=length(plan.rows),groups,
        phase_members=length(phases),phase_groups=length(plan.phases))
end

# Restore the original partition rather than authenticating just the
# issuer's surviving rows. Omitted attempts cannot be moved to untouched.
function verify_reader(history,index,obs,before,action,plan)
    G.permissions(index,obs,before,action,plan)
    plan.reads==G.source_ids(history) || error("Changed reader source interval")
    i=0
    for block in history.groups
        all(iszero,block.answers) && continue
        i+=1
        i<=length(plan.rows) && plan.rows[i].sites==block.sites ||
            error("Changed generated member domain")
    end
    i==length(plan.rows) || error("Additional generated member domain")
    G.freeze(history,index,obs,before,action)==plan || error("Changed live reader program")
    inventory(plan,last(obs.frames))
end

# Match each paid member once for every signed causal reader. Multiple
# readers of the same position enlarge the set of duties, never the score.
const Token=Tuple{String,Int,Int}
const Outcome=Tuple{Int,Union{Nothing,Int}}
function take!(expected,row,width,phase;failed=false)
    phase isa Int && phase>=0 && !isempty(row.members) || error("Empty read settlement")
    for (x,y) in row.members
        0<=x<width && y>=0 || error("Invalid settled coordinate")
        i=G.site(width,x,y)
        value=pop!(expected,(row.id,phase,i),nothing)
        !isnothing(value) && value[1]===row.expected && value[2]===row.actual ||
            error("Missing, duplicate or false member settlement")
    end
    if !failed
        status=isnothing(row.actual) ? "unknown" : row.actual==row.expected ? "supported" : "refuted"
        row.status==status || error("False reader verdict")
    end
end

# A shortened guard is tested against its full program on the *same*
# received members. These counterfactuals are not additional colour claims.
function verify_reductions(plan,result,prior,frame,invalid)
    length(result.trials)==length(plan.trials) || error("Missing reader revisit")
    reduced=count(f->f.scope=="reduced",result.failures)
    notices=result.feedback.received
    isempty(plan.trials) && iszero(reduced) && isempty(notices) && return
    width=last(plan.extent)
    seen=Set{String}()
    obligations=Dict{String,NamedTuple}()
    for (trial,paid) in zip(plan.trials,result.trials)
        trial.id ∉ seen && trial.source in plan.reads && !isempty(trial.sites) &&
            allunique(trial.sites) && all(i->1<=i<=length(frame) && G.ink(prior,i)==trial.prior,trial.sites) ||
            error("Invalid shortened reader obligation")
        push!(seen,trial.id)
        full=trial.full ? trial.value : trial.prior
        short=trial.reduced ? trial.value : trial.prior
        other=trial.other ? trial.value : trial.prior
        actual=Int[G.ink(frame,i) for i in trial.sites]
        lost=Int[i for (i,v) in zip(trial.sites,actual) if v==full && v!=short]
        improved=count(v->v==short && v!=full,actual)
        (paid.id,paid.source,paid.sites,paid.complete,paid.removed)==
            (trial.id,trial.source,trial.sites,trial.complete,trial.removed) &&
            paid.full===full && paid.reduced===short && paid.other===other && paid.actual==actual &&
            paid.regressed===length(lost) && paid.improved===improved || error("Wrong shortened reader payment")
        isempty(lost) && continue
        id="generated-scope/"*T.semantic_hash((trial.id,plan.command,lost))
        id in invalid || error("Failed shortening remains authorized")
        obligations[id]=(;trial,lost,full,short)
    end
    length(obligations)==reduced==length(notices) || error("Unbalanced reader guard loss")
    empty!(seen)
    for failure in result.failures
        failure.scope=="reduced" || continue
        item=get(obligations,failure.id,nothing)
        !isnothing(item) && failure.id ∉ seen && failure.reason=="lost_guard" &&
            failure.expected===item.short && failure.actual===item.full &&
            failure.members==G.point.(width,item.lost) || error("Wrong shortened reader failure")
        push!(seen,failure.id)
    end
    for notice in notices
        item=pop!(obligations,notice.scope,nothing)
        !isnothing(item) && notice.loss==result.event && notice.source==item.trial.source &&
            notice.id=="generated-feedback/"*T.semantic_hash((notice.scope,result.event)) &&
            notice.command==plan.command && notice.sites==item.lost && notice.prior===item.trial.prior &&
            notice.value===item.trial.value && notice.removed==item.trial.removed ||
            error("Wrong shortened reader feedback")
    end
end

function read_verdict(plan,result,before,after,event;invalid=())
    inv=inventory(plan,last(before.frames))
    ref=event["event_id"]
    boundary=T.receipt_query_boundary(before,after).history
    status=boundary!=:continuous ? string(boundary) : ref in invalid ? "withdrawn" : "settled"
    result.event==ref && result.source==plan.seal && plan.before==event["before_ref"] &&
        after.action==event["action"] && plan.command==T.action_key(after.action) &&
        result.status==status || error("Wrong reader settlement")
    if status!="settled"
        isempty(result.uses) && isempty(result.failures) && isempty(result.trials) &&
            isempty(result.feedback.received) || error("Non-continuous payment")
        absent(n)=rates(n,0,0;unobserved=n)
        return (;status,endpoint=absent(inv.positions),groups=absent(inv.rows),
            phase=absent(inv.phase_members),phase_groups=absent(inv.phase_groups),payments=0)
    end
    all(f->size(f)==plan.extent,after.frames) || error("Changed continuous surface")
    width=last(plan.extent)
    due=Dict{Token,Outcome}()
    losses=Dict{Token,Outcome}()
    reasons=Dict{String,Tuple{Int,String}}()
    hit=won=phasehit=phasewon=missing=unknown=0
    for r in plan.rows
        r.status=="known" || continue
        local_hits=0
        sample=G.ink(last(after.frames),first(r.sites))
        split=false
        for i in r.sites
            actual=G.ink(last(after.frames),i)
            split|=sample!=actual
            item=(r.value,actual)
            for id in (isempty(r.causes) ? (r.id,) : r.causes)
                due[(id,0,i)]=item
            end
            if r.value==actual
                local_hits+=1
            else
                losses[(r.id,0,i)]=item
            end
        end
        hit+=local_hits
        won+=local_hits==length(r.sites)
        reasons[r.id]=(0,split ? "split_members" : "conflicting_output")
    end
    for r in plan.phases
        readable=r.phase<=length(after.frames)
        if !readable
            missing+=length(r.members)
            unknown+=1
        end
        complete=readable
        for (x,y) in r.members
            i=G.site(width,x,y)
            actual=readable ? Int(after.frames[r.phase][y+1,x+1]) : nothing
            key=(r.id,r.phase,i)
            due[key]=(r.value,actual)
            readable || continue
            if r.value==actual
                phasehit+=1
            else
                complete=false
                losses[key]=(r.value,actual)
            end
        end
        phasewon+=complete
        reasons[r.id]=(r.phase,"conflicting_output")
    end
    payments=length(due)
    for use in result.uses
        take!(due,use,width,use.phase)
    end
    verify_reductions(plan,result,last(before.frames),last(after.frames),invalid)
    for failure in result.failures
        failure.scope=="reduced" && continue
        phase,reason=get(reasons,failure.id,(-1,""))
        failure.scope==(iszero(phase) ? "endpoint" : "phase") && failure.reason==reason ||
            error("Wrong reader failure cause")
        take!(losses,failure,width,phase;failed=true)
    end
    isempty(due) && isempty(losses) || error("Unresolved read settlement")
    endpoint=rates(inv.positions,hit,inv.attempted-hit;unanswered=inv.positions-inv.attempted)
    groups=rates(inv.rows,won,inv.groups-won;unanswered=inv.rows-inv.groups)
    phase=rates(inv.phase_members,phasehit,inv.phase_members-phasehit-missing;unobserved=missing)
    phase_groups=rates(inv.phase_groups,phasewon,inv.phase_groups-phasewon-unknown;unobserved=unknown)
    (;status,endpoint,groups,phase,phase_groups,payments)
end

# The generated comparison is tested against an independent post-receipt
# observation. Only the verifier sees the full frame. The generating program
# still has to prove and pay its own input slice.
function finite_verdict(plan,result,before,after,event;invalid=())
    command=T.action_key(event["action"])
    callers=T.portfolio_dispatch(plan,event["before_ref"],command)
    ref=event["event_id"]
    result.event==ref && result.before==plan.before && result.seal==plan.seal &&
        result.definition==plan.proof.definition && plan.at===event["sequence"] &&
        after.action==event["action"] && length(result.uses)==length(callers) ||
        error("Different finite commitment")
    for (caller,use) in zip(callers,result.uses)
        caller.reader==use.reader && use.id==T.portfolio_application(caller,plan.before,command) ||
            error("Wrong use or repeated finite payment")
    end
    frame=last(before.frames)
    n=length(frame)
    continuous=T.receipt_query_boundary(before,after).history==:continuous
    allowed=ref ∉ invalid && isdisjoint(plan.reads,invalid) && isdisjoint(plan.proof.sources,invalid)
    if !(continuous && allowed)
        result.status==(continuous ? "withdrawn" : "boundary") &&
            isnothing(result.errors) && isnothing(result.values) && isnothing(result.revision) &&
            all(u->u.status=="unreadable" && isnothing(u.answer),result.uses) && result.delta===0 ||
            error("Unqualified finite receipt")
        absent=rates(n,0,0;unobserved=n)
        return (;result.status,first=absent,second=absent,chosen=absent,missed_joint=nothing)
    end
    a,b=T.portfolio_image.(Ref(frame),plan.edits)
    observed=last(after.frames)
    size(observed)==size(frame) || error("Different finite action extent")
    first_only=second_only=both_wrong=0
    for i in 1:n
        actual=G.ink(observed,i)
        first_only+=a[i]==actual && b[i]!=actual
        second_only+=a[i]!=actual && b[i]==actual
        both_wrong+=a[i]!=actual && b[i]!=actual
    end
    bad_a=second_only+both_wrong
    bad_b=first_only+both_wrong
    selected=isnothing(plan.selected) ? nothing : plan.selected==1 ? bad_a : bad_b
    result.errors==[bad_a,bad_b,selected] && result.revision.positions===n ||
        error("Changed predictor errors")
    if isempty(callers)
        result.status=="learning" && isnothing(result.values) && result.delta===0 ||
            error("Unexpected finite verdict before synthesis")
    else
        truth=(first_only,second_only,both_wrong)
        values=result.values
        length(values.totals)==3 && length(values.open)==2 || error("Missing finite outputs")
        for (k,(_,ports)) in pairs(T.PORTFOLIO_CALLERS)
            use=result.uses[k]
            missing=values.open[k]
            missing isa Int && 0<=missing<=n && use.answer.missing===missing &&
                use.status==(iszero(missing) ? "supported" : "unreadable") &&
                length(use.answer.counts)==length(ports) || error("Wrong finite coverage")
            for (j,p) in pairs(ports)
                count=values.totals[p]
                count isa Int && use.answer.counts[j]===count && 0<=count<=truth[p] &&
                    truth[p]-count<=missing || error("Unsupported finite comparison")
            end
        end
        result.status==(all(iszero,values.open) ? "settled" : "partial") &&
            result.delta===(iszero(values.open[1]) ? first_only-second_only : 0) ||
            error("False selection credit")
    end
    score(bad)=isnothing(bad) ? rates(n,0,0;unanswered=n) : rates(n,n-bad,bad)
    (;result.status,first=score(bad_a),second=score(bad_b),chosen=score(selected),missed_joint=both_wrong)
end

# A failed member refutes the universal claim for the original call.
# Distinguish screened alternatives, unanswered members and unobservable
# outcomes. The latter are not evidence for or against the caller.
function method_counts(calls,uses;unanswered=0)
    positions=Dict{Tuple{String,Int},Int}()
    good=bad=unseen=0
    for u in uses
        !isempty(u.members) || error("Empty paid method")
        status=isnothing(u.actual) ? :unknown : u.expected==u.actual ? :supported : :refuted
        u.status===status || error("Wrong method result")
        code=status===:supported ? 1 : status===:refuted ? -1 : 0
        for i in u.members
            key=(u.id,i)
            haskey(positions,key) && error("Duplicate method payment")
            positions[key]=code
            good+=code==1
            bad+=code==-1
            unseen+=code==0
        end
    end
    yes=no=pending=0
    for call in calls
        !isempty(call.members) || error("Empty method obligation")
        result=1
        for i in call.members
            v=pop!(positions,(call.id,i),nothing)
            isnothing(v) && error("Missing method payment")
            result=min(result,v)
        end
        yes+=result==1
        no+=result==-1
        pending+=result==0
    end
    isempty(positions) || error("Unissued method payment")
    (;members=rates(good+bad+unseen+unanswered,good,bad;unobserved=unseen,unanswered),
        groups=rates(length(calls),yes,no;unobserved=pending))
end

function method_verdict(plan,result,ref)
    plan.seal==result.seal && result.event==ref && result.version===plan.version &&
        result.unknown===plan.unknown || error("Changed method receipt")
    served=method_counts(plan.calls,result.uses;unanswered=plan.unknown)
    screened=method_counts(plan.challenges,result.challenges)
    family=plan.fibre
    rows=result.fibre.uses
    family.eligible==family.skipped+family.unserved+length(family.probes)+length(family.calls) &&
        length(rows)==length(family.calls) || error("Incomplete generated method sample")
    good=bad=unavailable=unanswered=0
    for (p,r) in zip(family.calls,rows)
        p.call==r.call && p.member==r.member && p.answer===r.answer || error("Shifted method sample")
        status=isnothing(p.answer) ? :open : isnothing(r.actual) ? :unknown :
            p.answer==r.actual ? :supported : :refuted
        status===r.status || error("Changed descendant result")
        good+=status===:supported
        bad+=status===:refuted
        unavailable+=status===:unknown
        unanswered+=status===:open
    end
    eligible=family.eligible-family.skipped-length(family.probes)
    fibre=rates(eligible,good,bad;unobserved=unavailable,unanswered=unanswered+family.unserved)
    (;served,screened,plan.skipped,fibre,probes=length(family.probes),repeated=family.skipped)
end

# A ticket is bound to the independently known mode and next command.
# The header records the required domains, not duplicate copies of plans.
function signature(record,key)
    p=get(record,key,nothing)
    isnothing(p) ? nothing : p.seal
end

function claim(record,scope,read,route,risk)
    require_plan(record,scope)
    require_keys(record,("generated_objects",),scope.read)
    !isnothing(read)==scope.read && !isnothing(route)==scope.route ||
        error("Incomplete step manifest")
    scope.route && record["generated_route"].version!==5 && error("Unreviewed route")
    body=(;version=VERSION,scope,read,route,risk,
        capability=signature(record,"capability"),reader=signature(record,"generated_reads"),
        methods=signature(record,"generated_methods"),objects=signature(record,"generated_objects"))
    get(record,"search_experiment_version",0)===1 &&
        (body=merge(body,(;experiment=signature(record,"search_experiment"),
            factors=signature(record,"factor_uses"))))
    haskey(record,"reverse_experiment") &&
        (body=merge(body,(;directed=signature(record,"reverse_experiment"))))
    (;body...,seal=T.response_digest(body))
end

function risks(index,grants,sequence)
    # Grants are already restricted to providers concerned in the actual
    # vote or recheck. Multiple consumers can share the same grant.
    scopes=sort!(unique!([k for (k,_) in grants]))
    NamedTuple[T.control_risk_admission(index,k;cutoff=sequence-1) for k in scopes]
end

Base.@nospecializeinfer function bind!(record,index,obs,sequence,isolated;
        route=nothing,grants=())
    scope=domain(obs,record["before_ref"],record["action"],sequence,isolated)
    require_plan(record,scope)
    read=scope.read ? inventory(record["generated_reads"],last(obs.frames)) : nothing
    record["step_review"]=claim(record,scope,read,route,risks(index,grants,sequence))
end

Base.@nospecializeinfer function checked_order(@nospecialize(ticket),before,action,obs,sequence)
    record=ticket.decision_record
    isolated=!isnothing(get(ticket,:cognitive_independence,nothing))
    scope=domain(obs,before,action,sequence,isolated)
    require_plan(record,scope)
    m=record["step_review"]
    expected=claim(record,scope,m.read,m.route,m.risk)
    m==expected && record["command_id"]==T.command_id(sequence) ||
        error("Changed step obligation")
    m
end

Base.@nospecializeinfer function authorize(index,@nospecialize(ticket),obs,before,action,sequence,history)
    order=checked_order(ticket,before,action,obs,sequence)
    record=ticket.decision_record
    gate=ticket.dispatch_scope
    risks(index,gate.grants,sequence)==order.risk || error("Changed empirical authority")
    reads=order.scope.read ? G.source_ids(history) : String[]
    if order.scope.read
        plan=record["generated_reads"]
        order.read==verify_reader(history,index,obs,before,action,plan) ||
            error("Incomplete pre-dispatch reader")
        T.GeneratedObjects.permissions(history,index,obs,before,plan,record["generated_objects"]) ||
            error("Incomplete object contract")
    end
    T.GeneratedRoutes.check_route_permission(index,record,ticket.arbitration,obs,before,action,
        order.route;required=order.scope.route,reads,remaining=gate.remaining)
    true
end

Base.@nospecializeinfer function settle!(@nospecialize(state),@nospecialize(ticket),check,entry,resulting,groups)
    event=resulting.event
    record=ticket.decision_record
    obs=entry.observation
    after=resulting.observation
    ref=event["event_id"]
    order=checked_order(ticket,event["before_ref"],event["action"],obs,event["sequence"])
    index=state.knowledge.dependencies
    require_keys(check,("generated_reads","generated_objects","capability","generated_route"),order.scope.read)
    require_keys(check,("generated_methods",),order.scope.methods)
    methods=order.scope.methods ? method_verdict(record["generated_methods"],check["generated_methods"],ref) : nothing
    read=finite=route=nothing
    if order.scope.read
        read=read_verdict(record["generated_reads"],check["generated_reads"],obs,after,event;
            invalid=index.invalid)
        finite=finite_verdict(record["capability"],check["capability"],obs,after,event;
            invalid=index.invalid)
        route=T.GeneratedRoutes.route_receipt(record["generated_route"],order.route,
            check["generated_route"],entry,resulting;book=state.generated_routes)
    end
    check["step_review_version"]=VERSION
    check["step_review"]=(;version=VERSION,event=ref,seal=order.seal,read,finite,route,methods)
    check["step_followup"]=T.StepFollowup.settle!(state.step_followup,state.knowledge,record,check,
        event,groups;before=obs,after)
end

end
