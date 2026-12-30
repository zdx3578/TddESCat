"""Track the first independent reuse of a failed obligation, in paid order.

The pending key belongs to a consumer and its binding, not to a particular
version of the answering program. Only the currently unresolved bindings
and counters of the current five-action window survive a checkpoint.
"""
module StepFollowup

import ..TddESCat as T

const VERSION=1
const CLOCK="clock"
const QUEUE=Dict{String,NamedTuple}

empty_counts()=(;groups=0,passed=0,failed=0,members=0,correct=0,wrong=0,improved=0,regressed=0)
function counts(n,right,bad,better,worse)
    (;groups=1,passed=Int(right==n),failed=Int(bad>0),members=n,
        correct=right,wrong=bad,improved=better,regressed=worse)
end
plus(x,y)=NamedTuple{keys(x)}(map(+,values(x),values(y)))
ratio(n,d)=iszero(d) ? nothing : n/d
function ratios(c)
    answered=c.correct+c.wrong
    judged=c.passed+c.failed
    (;c...,member_accuracy=ratio(c.correct,answered),member_coverage=ratio(answered,c.members),
        member_fulfilment=ratio(c.correct,c.members),group_accuracy=ratio(c.passed,judged),
        group_coverage=ratio(judged,c.groups),group_fulfilment=ratio(c.passed,c.groups))
end

function snapshot(b,ordinal,sequence,event,first,paid)
    header=(;version=VERSION,ordinal,sequence,event,first,paid)
    rows=sort!([b[k].seal for k in keys(b) if k!=CLOCK])
    (;header...,seal=T.semantic_hash((header,rows)))
end
book()=QUEUE(CLOCK=>snapshot(QUEUE(),0,0,nothing,empty_counts(),empty_counts()))

function key(r)
    T.semantic_hash((r.family,r.purpose,r.command,r.phase,r.head,r.binding,r.sites))
end

function save!(b,r)
    b[r.id]=(;r...,seal=T.semantic_hash(r))
end
body(r)=Base.structdiff(r,(;seal=nothing))

function verify(b)
    b isa QUEUE && haskey(b,CLOCK) || error("Missing follow-up book")
    h=b[CLOCK]
    h.ordinal isa Int && h.sequence isa Int && 0<=h.ordinal<=h.sequence &&
        (h.ordinal==0)==isnothing(h.event) || error("Invalid follow-up chronology")
    for (id,r) in b
        id==CLOCK && continue
        r.id==id==key(r) && r.seal==T.semantic_hash(body(r)) &&
            !isempty(r.sites) && issorted(r.sites) && allunique(r.sites) && first(r.sites)>0 &&
            0<r.opened<=h.ordinal &&
            all(t->isnothing(t) || r.opened<=t<=h.ordinal,
                (r.isolated,r.reproved,r.first,r.independent,r.used)) ||
            error("Changed follow-up binding")
    end
    h==snapshot(b,h.ordinal,h.sequence,h.event,h.first,h.paid) || error("Changed follow-up book")
    true
end

# Stamps refer to paid actions. A repeated failure before independent
# payment must not move the original due date or erase its prior answer.
function open!(c,family,purpose,reader,sites,head,expected;
               phase=0,binding=nothing,isolated=false,proof=nothing,generation=0)
    isempty(sites) && error("Empty follow-up binding")
    ordered=sort!(collect(Int,sites))
    allunique(ordered) && first(ordered)>0 || error("Duplicate follow-up member")
    base=(;family,purpose,command=c.command,phase,head,binding,sites=ordered)
    id=key(base)
    r=(;id,base...,reader,generation,expected,opened=c.ordinal,loss=c.event,group=c.group,
        isolated=isolated ? c.ordinal : nothing,proof,reproved=isnothing(proof) ? nothing : c.ordinal,
        first=nothing,independent=nothing,used=nothing)
    push!(c.opening,r)
end

# Opening, isolation, new evidence, the first opportunity, first paid
# use and first independent score need not coincide.
function proof!(c,id,program)
    r=body(c.next[id])
    r.proof==program && return
    fresh=merge(r,(;proof=program,reproved=c.ordinal))
    save!(c.next,fresh)
    push!(c.changes,(;action="reproved",id,loss=r.loss,program,at=c.ordinal))
end

function finish!(c,id,cause)
    r=pop!(c.next,id)
    push!(c.changes,(;action=cause,id,loss=r.loss,opened=r.opened,first=r.first,
        independent=r.independent,used=r.used))
end

function pressure(b,now)
    waiting=unseen=unpaid=0
    oldest=0
    for (key,r) in b
        key==CLOCK && continue
        oldest=max(oldest,now-r.opened)
        if r.opened==now
            waiting+=1
        elseif isnothing(r.first)
            unseen+=1
        else
            unpaid+=1
        end
    end
    (;total=length(b)-1,not_due=waiting,no_opportunity=unseen,unsettled=unpaid,oldest)
end

function publish!(c)
    h=c.next[CLOCK]
    n=c.ordinal
    start=5*fld(n-1,5)+1
    initial=n==start
    first=initial ? empty_counts() : h.first
    paid=initial ? empty_counts() : h.paid
    for row in c.changes
        row.action=="opportunity" || continue
        row.first_independent && (first=plus(first,row.counts))
        row.closed && (paid=plus(paid,row.counts))
    end
    window=(;start,stop=n,complete=n%5==0,first=ratios(first),paid=ratios(paid))
    header=snapshot(c.next,n,c.sequence,c.event,first,paid)
    c.next[CLOCK]=header
    pending=pressure(c.next,n)
    (;version=VERSION,c.ordinal,c.sequence,c.event,c.group,c.command,c.before,
        c.boundary,c.changes,window,pending,previous=h.seal,header.seal)
end

# Only eligible bindings have a lookup table. All members of an old
# group must qualify together, even if the new reader has split it.
site(width,p)=1+first(p)+width*last(p)
slot(family,purpose,phase,head,member)=(family,purpose,phase,head,member)
slot(r,n)=slot(r.family,r.purpose,r.phase,r.head,n)
function eligible(c,r)
    r.command==c.command || return false
    if r.family=="method" && r.purpose!="terminal"
        k=(Symbol(r.purpose),r.head)
        haskey(c.requests,k) || return false
        r.purpose=="aggregate" && r.binding!=c.profile && return false
        return all(n->insorted(n,c.requests[k]),r.sites)
    end
    all(n->T.revision_at(c.frame,n)==r.head,r.sites)
end

function offer!(c,k,reader,version,predicted,actual)
    k in c.need || return
    haskey(c.offers,k) && error("Duplicate payment of one follow-up member")
    c.offers[k]=(;reader,version,predicted,actual)
end

# A missing answer cannot be counted as a use. A real answer without
# an observable outcome remains open. Keep aliases and missing roots
# observable but never give them independent credit.
function evidence(c,r)
    T.confirmation_group(c.groups,r.loss)==r.group || error("Changed original confirmation root")
    !isnothing(c.group) && !isempty(c.group) && r.group==c.group && return "same_root"
    (isnothing(c.group) || isnothing(r.group) || isempty(c.group) || isempty(r.group) ||
        c.group in c.invalid ||
        r.group in c.invalid || c.event in c.invalid || r.loss in c.invalid) && return "unknown_root"
    c.group==c.event ? "independent" : "other_alias"
end

function measure!(c,id)
    r=body(c.next[id])
    refs=String[]
    versions=Int[]
    n=issued=known=correct=better=worse=0
    for i in (r.family=="availability" ? (1,) : r.sites)
        n+=1
        k=r.family in ("guard","availability") ? (r.family,r.binding,i) : slot(r,i)
        x=get(c.offers,k,nothing)
        isnothing(x) && continue
        if x.reader ∉ refs
            push!(refs,x.reader)
            push!(versions,x.version)
        end
        isnothing(x.predicted) && continue
        issued+=1
        isnothing(x.actual) && continue
        known+=1
        ok=x.predicted==x.actual
        correct+=ok
        if !isnothing(r.expected)
            better+=ok && r.expected!=x.actual
            worse+=!ok && r.expected==x.actual
        end
    end
    root=evidence(c,r)
    independent=root=="independent"
    first_independent=independent && isnothing(r.independent)
    first=isnothing(r.first) ? c.ordinal : r.first
    used=issued==n && isnothing(r.used) ? c.ordinal : r.used
    fresh=merge(r,(;first,used,independent=first_independent ? c.ordinal : r.independent))
    closed=independent && known==n
    status=issued==0 ? "unused" : issued<n ? "partial" : known<n ? "unconfirmed" : "paid"
    changed=any(!=(r.reader),refs) || any(!=(r.generation),versions)
    paired=r.family=="guard" ? "frozen_contrast" : isnothing(r.expected) ? "unpaired" : "prior_claim"
    score=counts(n,correct,known-correct,better,worse)
    elapsed=(;to_first=first-r.opened,to_use=isnothing(used) ? nothing : used-first,
        to_payment=closed ? c.ordinal-used : nothing)
    push!(c.changes,(;action="opportunity",id,r.family,r.purpose,r.reader,r.loss,r.opened,r.group,
        r.isolated,r.proof,r.reproved,first,used,elapsed,first_independent,root,status,issued,
        paired,changed,r.generation,readers=refs,versions,counts=score,closed))
    closed ? delete!(c.next,id) : save!(c.next,fresh)
end

# Only a paid, issued read is a use. More than one proof may have
# justified the same prediction. Such aliases carry one physical value.
function read_offers!(c,plan,result)
    wanted=Set{Tuple{Int,Int}}((k[3],k[5]) for k in c.need if first(k)=="read")
    isempty(wanted) && return
    width=size(c.frame,2)
    paid=Dict{Tuple{Int,Int},Tuple{Int,Union{Int,Nothing}}}()
    for u in result.uses, p in u.members
        i=site(width,p)
        (u.phase,i) in wanted || continue
        u.status==(isnothing(u.actual) ? "unknown" : u.expected==u.actual ? "supported" : "refuted") ||
            error("Changed follow-up verdict")
        pair=(u.expected,u.actual)
        get!(paid,(u.phase,i),pair)==pair || error("Conflicting read receipts")
    end
    for r in Iterators.flatten((plan.rows,plan.phases))
        get(r,:status,"known")=="known" || continue
        phase=get(r,:phase,0)
        sites=phase==0 ? r.sites : (site(width,p) for p in r.members)
        for n in sites
            k=slot("read","colour",phase,r.prior,n)
            k in c.need || continue
            expected,actual=paid[(phase,n)]
            observed=phase>length(c.frames) ? nothing :
                T.revision_at(phase==0 ? last(c.frames) : c.frames[phase],n)
            expected==r.value && actual==observed || error("Unbound follow-up value")
            offer!(c,k,r.id,plan.version,expected,actual)
        end
    end
end

function feedback_offers!(c,plan,result)
    for u in result.feedback.reused
        t=only(x for x in plan.feedback.use if x.notice==u.notice)
        t.revision==u.revision && t.sites==u.sites && t.predicted==u.predicted &&
            t.without==u.without && u.event==c.event && length(u.actual)==length(t.sites) ||
            error("Unbound correction use")
        for (i,n) in pairs(t.sites)
            observed=T.revision_at(last(c.frames),n)
            u.actual[i]==observed || error("Changed correction outcome")
            offer!(c,("guard",u.notice,n),t.revision,plan.version,t.predicted,observed)
        end
    end
    a=get(result,:phase_availability,nothing)
    isnothing(a) && return
    for u in a.uses
        u.mode in ("read","defer") || continue
        p=plan.phase_availability
        t=only(x for x in p.trials if x.notice==u.notice)
        program=p.programs[t.program]
        t.mode==u.mode && u.issue==p.id && u.event==c.event &&
            u.present===(t.phase<=length(c.frames)) && program.value===(u.mode=="read") ||
            error("Unbound observation use")
        offer!(c,("availability",u.notice,1),program.id,p.version,Int(program.value),Int(u.present))
    end
end

function open_reads!(c,plan,result)
    failed=Set(x.id for x in result.failures if x.scope in ("endpoint","phase"))
    if !isempty(failed)
        for r in Iterators.flatten((plan.rows,plan.phases))
            r.id in failed || continue
            phase=get(r,:phase,0)
            sites=phase==0 ? r.sites : [site(size(c.frame,2),p) for p in r.members]
            open!(c,"read","colour",r.id,sites,r.prior,r.value;phase,generation=plan.version)
        end
    end
    for r in result.feedback.received
        r.loss==c.event && r.scope in c.invalid || error("Unisolated failed projection")
        open!(c,"guard","reduced",r.scope,r.sites,r.prior,r.value;
            binding=r.id,isolated=true,generation=plan.version)
    end
    a=get(result,:phase_availability,nothing)
    isnothing(a) && return
    for r in a.received
        # The first absent phase is a new question, not a failed
        # availability forecast. Colour claims never answer this question.
        old=isnothing(r.parent) ? nothing : Int(length(c.frames)<r.phase)
        owner=isnothing(r.parent) ? r.issuer : r.failure
        open!(c,"availability","observability",owner,r.sites,r.prior,old;
            phase=r.phase,binding=r.id,isolated=!isnothing(r.parent),generation=r.generation)
    end
end

# An admitted invocation, a screened alternative and an unserved
# request have different rights. Only actual calls enter this lookup.
function methods!(c,plan,result)
    if !any(k->first(k)=="method",c.need) && !any(u->u.status===:refuted,result.uses) &&
            (!hasproperty(result,:fibre) || !any(u->u.status===:refuted,result.fibre.uses))
        return
    end
    paid=Dict{Tuple{String,Int},NamedTuple}()
    for u in result.uses, n in u.members
        k=(u.id,n)
        haskey(paid,k) && error("Repeated revision payment")
        paid[k]=u
    end
    for call in plan.calls
        purpose=String(call.purpose)
        head=first(call.inputs)
        failed=Int[]
        for n in call.members
            u=pop!(paid,(call.id,n))
            u.expected==call.expected && u.purpose==call.purpose && u.method==call.method &&
                u.generation==call.generation || error("Unbound revision payment")
            u.status===(isnothing(u.actual) ? :unknown : u.actual==u.expected ? :supported : :refuted) ||
                error("Changed revision verdict")
            k=slot("method",purpose,0,head,n)
            offer!(c,k,u.id,u.generation,u.expected,u.actual)
            u.status===:refuted && push!(failed,n)
        end
        isempty(failed) && continue
        withdrawn=any(x->x.id==call.id && x.cause===:refutation &&
            issubset(failed,x.members),result.withdrawn)
        withdrawn || error("Unisolated refuted revision")
        j=findfirst(result.repairs) do x
            x.purpose==call.purpose && x.parent==call.method && !isnothing(x.failure) &&
                x.failure.event==c.event && x.failure.expected==call.expected && issubset(failed,x.members)
        end
        proof=isnothing(j) ? nothing : result.repairs[j].id
        open!(c,"method",purpose,call.id,failed,head,call.expected;isolated=true,proof,
            generation=call.generation,binding=call.purpose===:aggregate ? c.profile : nothing)
    end
    isempty(paid) || error("Unsolicited revision payment")
    if hasproperty(plan,:fibre)
        fibre=result.fibre
        for (call,u) in zip(plan.fibre.calls,fibre.uses)
            call.call==u.call && call.source==u.source && call.answer==u.answer &&
                call.member==u.member && call.generation==u.generation || error("Unbound generator payment")
            u.status===(isnothing(u.answer) ? :open : isnothing(u.actual) ? :unknown :
                u.actual==u.answer ? :supported : :refuted) || error("Changed generator verdict")
            purpose=String(call.purpose)
            k=slot("method",purpose,0,call.head,call.member)
            offer!(c,k,u.source,u.generation,u.answer,u.actual)
            u.status===:refuted || continue
            changed=only(r for r in fibre.revisions if r.scope==call.scope && r.parent==call.source)
            open!(c,"method",purpose,call.source,[call.member],call.head,u.answer;
                isolated=true,proof=changed.id,generation=u.generation)
        end
        length(plan.fibre.calls)==length(fibre.uses) || error("Missing generator payment")
    end
end

function advance!(c,order,check)
    prior=String[]
    for id in sort!(collect(keys(c.next)))
        id==CLOCK && continue
        r=c.next[id]
        if c.boundary!="continuous"
            finish!(c,id,"boundary")
        elseif r.family in ("guard","availability") && r.binding in c.invalid
            finish!(c,id,"withdrawn")
        elseif eligible(c,r)
            push!(prior,id)
            for n in (r.family=="availability" ? (1,) : r.sites)
                push!(c.need,r.family in ("guard","availability") ? (r.family,r.binding,n) : slot(r,n))
            end
        end
    end
    c.boundary=="continuous" || return
    readers=get(order,"generated_reads",nothing)
    if !isnothing(readers)
        result=check["generated_reads"]
        result.event==c.event && readers.seal==result.source && readers.before==c.before &&
            readers.command==c.command || error("Changed read claim")
        if result.status=="settled"
            read_offers!(c,readers,result)
            feedback_offers!(c,readers,result)
            for r in result.feedback.processed
                for (id,x) in c.next
                    id==CLOCK && continue
                    x.family=="guard" && x.binding==r.notice && proof!(c,id,r.revision)
                end
            end
        end
    end
    methods=get(order,"generated_methods",nothing)
    if !isnothing(methods)
        result=check["generated_methods"]
        result.event==c.event && methods.seal==result.seal && methods.before==c.before &&
            methods.command==c.command && methods.sequence==c.sequence && result.group==c.group ||
            error("Changed repair claim")
        methods!(c,methods,result)
    end
    for id in prior
        measure!(c,id)
    end
    if !isnothing(readers) && check["generated_reads"].status=="settled"
        open_reads!(c,readers,check["generated_reads"])
    end
    # A failed new answer can close one debt and open its successor at
    # the same binding. Never spend the new debt on this very response.
    for r in c.opening
        haskey(c.next,r.id) && continue
        save!(c.next,r)
        push!(c.changes,(;action="opened",item=r))
    end
end

"""Settle once after reader and method payments, before publishing the check."""
Base.@nospecializeinfer function settle!(b,knowledge,@nospecialize(order),@nospecialize(check),
        event,groups;before,after)
    h=b[CLOCK]
    h==snapshot(b,h.ordinal,h.sequence,h.event,h.first,h.paid) || error("Missing follow-up rows")
    seq=event["sequence"]
    ref=event["event_id"]
    previous=event["before_ref"]
    command=T.action_key(event["action"])
    seq isa Int && seq>h.sequence && first(command) in 1:7 && h.event!=ref && ref!=previous &&
        event["completion"]=="confirmed" && previous==order["before_ref"] &&
        order["action"]==event["action"]==after.action || error("Unbound or repeated follow-up")
    boundary=String(T.receipt_query_boundary(before,after).history)
    haskey(order,"isolated_probe") && (boundary="isolated_probe")
    frame=last(before.frames)
    need_clients=any(((id,r),)->id!=CLOCK && r.family=="method" && r.command==command &&
        r.purpose!="terminal",b)
    methods=get(check,"generated_methods",nothing)
    if !isnothing(methods)
        need_clients|=any(u->u.status===:refuted && u.purpose===:aggregate,methods.uses)
    end
    requests,profile=need_clients ? T.revision_clients(order,previous,command,frame) :
        (Dict{Tuple,Vector{Int}}(),nothing)
    c=(;next=copy(b),ordinal=h.ordinal+1,sequence=seq,event=ref,before=previous,command,
        frame,frames=after.frames,requests,profile=isnothing(profile) ? nothing : profile.binding,
        groups,group=T.confirmation_group(groups,ref),invalid=knowledge.dependencies.invalid,boundary,
        opening=NamedTuple[],changes=NamedTuple[],need=Set{Tuple}(),offers=Dict{Tuple,NamedTuple}())
    # A reset may have occurred between two paid actions.
    if h.ordinal>0 && previous!=h.event
        for id in sort!(collect(keys(c.next)))
            id==CLOCK || finish!(c,id,"interrupted")
        end
    end
    advance!(c,order,check)
    result=publish!(c)
    T.mark_cognitive_write!(:step_followup)
    empty!(b)
    merge!(b,c.next)
    result
end

end
