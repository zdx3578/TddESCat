"""A pre-action consumer of GeneratedReads. It receives no task identity,
labels, target coordinates or preferred action. A question describes one
observed effect at one bound port. It never confers control authority."""
module ReverseExperiments
import ..TddESCat as T
const D=T.DirectionalConditions
const G=T.GeneratedReads
const C=T.ScoreCalibration
const S=T.StructuralObligations
const N=T.NativeActionCategory
const Cmd=D.Command
const Port=G.Port
const VERSION=1

struct Switches
    numerical::Bool
    goal::Bool
    structural::Bool
    work::Int
    readers::Int
    function Switches(numerical,goal,structural,work,readers)
        all(x->x isa Bool,(numerical,goal,structural)) && T.positive_integer(work) &&
            T.positive_integer(readers) || throw(ArgumentError("Invalid experiment switches"))
        new(numerical,goal,structural,work,readers)
    end
end
flags(x)=(;x.numerical,x.goal,x.structural,x.work,x.readers)
struct Problem
    site::Int
    token::Int
    binding::String
    effect::String
    scope::String
end

mutable struct Session
    options::Switches
    anchor::String
    ledger::D.Ledger
    book::S.Book
    model::C.Model
    problem::Union{Nothing,Problem}
    contexts::Dict{String,String}
    repairs::Dict{String,D.Statement}
    paid::Set{String}
    pending::Union{Nothing,String}
    seen::Set{String}
end
Session(o::Switches)=Session(o,"",D.Ledger(),S.Book(),C.Model(),nothing,Dict(),Dict(),Set(),nothing,Set())

function begin!(s,d)
    isnothing(s.pending) || throw(ArgumentError("Unpaid prefix"))
    d.anchor==s.anchor && return
    isempty(d.anchor) && throw(ArgumentError("Empty anchor"))
    s.anchor=d.anchor
    s.ledger=D.Ledger()
    s.book=S.Book()
    s.model=C.Model()
    s.problem=nothing
    empty!(s.contexts)
    empty!(s.repairs)
end

# The first nonconstant requested cell is obtained by projecting the
# confirmed write fibres. Equal members are not presumed interchangeable.
function demand(d)
    best=nothing
    priority=nothing
    for f in d.groups
        index=findfirst(!iszero,f.answers)
        isnothing(index) && continue
        p=first(f.sites)
        key=(!allequal(f.answers),length(f.sites),-p)
        !isnothing(priority) && key<=priority && continue
        priority=key
        best=(p,f.answers[index])
    end
    isnothing(best) && return nothing
    p,t=best
    binding=T.semantic_hash(("position",size(d.frame),p))
    effect=T.semantic_hash(("write",t))
    Problem(p,t,binding,effect,T.semantic_hash((VERSION,d.anchor,binding,effect)))
end
outcomes(d,p)=Bool[get(sample.writes,p.site,0)==p.token for sample in d.samples]
reading(x)=x==G.OMIT ? nothing : x
port_name(p)=string(p[1],"/",p[2])
input_key(frame,cmd)=T.semantic_hash((size(frame),vec(frame),cmd))


# Before looking at pairs discard differences already explained by the
# command. Reopen the earliest opposite occurrence in each surviving class.
# Ports, not their historical column numbers, are the executable programs.
function basis(d,p,y,budget)
    sets=Dict{Cmd,Tuple{Int,Bool}}()
    seen=Set{Port}()
    ports=Port[]
    function add(port)
        port in seen && return true
        length(ports)<budget || return false
        push!(seen,port)
        push!(ports,port)
        true
    end
    complete=add((0,0)) && add((0,p.site))
    unresolved=nothing
    for (i,sample) in pairs(d.samples)
        j,prior=get!(sets,sample.command,(i,y[i]))
        y[i]==prior && continue
        differences=G.distinguishing_ports(d,j,i)
        isempty(differences) && isnothing(unresolved) &&
            (unresolved=(d.samples[j].event,sample.event))
        for candidate in differences
            if !add(candidate)
                complete=false
                break
            end
        end
        complete || break
    end
    (;ports,complete,unresolved)
end

# Atoms are observed inverse images. Work on their joint historical and
# current signatures once, retaining executable alternatives for every
# column. A different live value reopens the equivalence class.
function literals(d,y,ports,menu)
    aliases=Vector{NTuple{3,Int}}[]
    seen=Dict{Vector{Int},Int}()
    columns=Vector{D.Truth}[]
    current=Vector{D.Truth}[]
    for port in ports
        history=G.column(d,port)
        live=[G.read_now(d,c,port) for c in menu]
        for v in sort!(unique(history))
            v==G.OMIT && continue
            test(x)=x==G.OMIT ? T.unknown_truth : D.value(x==v)
            column=test.(history)
            query=test.(live)
            key=Int.(vcat(column,query))
            k=get!(seen,key) do
                push!(aliases,NTuple{3,Int}[])
                push!(columns,column)
                push!(current,query)
                length(aliases)
            end
            push!(aliases[k],(port...,v))
        end
    end
    (;aliases,columns,current)
end

function propose!(s,d,p,menu,ys,events,groups)
    b=basis(d,p,ys,s.options.readers)
    atoms=literals(d,ys,b.ports,menu)
    fit=D.propose(atoms.columns,ys,events;limit=s.options.work)
    training=unique([events;groups])
    rules=NamedTuple[]
    for h in fit.candidates
        terms=[(aliases=atoms.aliases[t.column],required=t.required) for t in h.expression]
        formula=(;necessary=h.side==:necessary,terms)
        predicate=T.semantic_hash(formula)
        q=D.Statement(p.scope,"endpoint",string(VERSION),predicate,p.effect)
        key=D.claim_key(q,h.side)
        key in s.ledger.revoked && continue
        haskey(s.ledger.proofs,key) || D.support!(s.ledger,q,h.side,training)
        isempty(D.active(s.ledger,key)) && continue
        test(columns,i)=D.evaluate(h,[c[i] for c in columns])
        prior=[test(atoms.columns,i) for i in eachindex(ys)]
        live=[test(atoms.current,j) for j in eachindex(menu)]
        used=unique(Port[(a,b) for term in terms for (a,b,_) in term.aliases])
        push!(rules,(;q,side=h.side,prior,live,key,used,formula))
    end
    lookup=Set(b.ports)
    for id in sort!(collect(keys(s.repairs)))
        trial=s.book.trials[id]
        trial.binding==p.binding && trial.reader==p.effect && trial.command in menu || continue
        id in s.book.withdrawn && continue
        qs=s.repairs[id]
        any(side->!isempty(D.active(s.ledger,D.claim_key(qs,side))),D.SIDES) || continue
        ports=Port[Tuple(parse.(Int,split(k,'/'))) for k in trial.names]
        union!(lookup,ports)
        vals=Dict(port_name(k)=>reading(G.read_now(d,trial.command,k)) for k in ports)
        decision=S.retry(s.book,id,trial.scope,p.binding,trial.command,vals;limit=s.options.work)
        ok=decision.status==:defined
        guess=ok ? D.value(Bool(decision.outcome)) : T.unknown_truth
        push!(rules,(;q=qs,side=:revision,command=trial.command,key=id,status=decision.status,guess))
    end
    (;rules,ports=sort!(collect(lookup)),complete=b.complete && fit.complete,b.unresolved,
        conflicting=length(fit.conflicts),variants=sum(length,atoms.aliases;init=0),
        signatures=length(atoms.columns),checked=fit.checked)
end


function native_check(rules,events,ys)
    requests=[(;scope=r.key,ids=events,condition=r.prior,effect=ys)
                for r in rules if r.side!=:revision]
    isempty(requests) && return NamedTuple[]
    isnothing(N.CHANNEL[]) && error("Missing native witness for conditional experiment")
    proofs=N.predicate_regions!(N.CHANNEL[],requests)
    for (proof,r) in zip(proofs,filter(r->r.side!=:revision,rules))
        rejected=r.side==:necessary ? proof.necessary_counterexamples : proof.sufficient_counterexamples
        isempty(rejected) && !isempty(proof.support) || error("Unverified directed training hypothesis")
    end
    proofs
end

function freeze_conditions!(s,d,p,fit,menu,groups,commands)
    ops=D.Opportunity[]
    for r in fit.rules
        if r.side==:revision
            push!(ops,D.Opportunity(r.q,r.command,p.binding,r.guess))
        else
            for (j,c) in pairs(commands)
                push!(ops,D.Opportunity(r.q,c,p.binding,r.live[j]))
            end
        end
    end
    D.freeze!(s.ledger,d.before,T.semantic_hash((d.anchor,groups)),menu,ops)
end

# Online calibration uses a smoothed frequency for the two possible
# outcomes and a learned residual per observed action. This score has its
# own sources. It cannot replace, or veto, a predicate proof.
function calibrate(s,d,p,c,menu,ys,events,groups)
    key=string("command/",G.code(c))
    inputs=C.Input[]
    for y in (true,false)
        n=count(==(y),ys)
        m=count(i->ys[i]==y && d.samples[i].command==c,eachindex(ys))
        push!(inputs,C.input(string(y),p.scope,log((n+1)/(length(ys)+2));
            terms=[string(y)=>1.,key*"/"*string(y)=>1.0,"support"=>m/(1+n)],
            dependencies=unique([events;groups])))
    end
    C.prepare(s.model,d.before,p.scope,c,menu,inputs)
end

function support_graph(d,r,c)
    history=Vector{S.Datum}[reading.(G.column(d,k)) for k in c.ports]
    now=S.Datum[reading(G.read_now(d,c.cmd,k)) for k in c.ports]
    # Equality of the joint reading is only an observed partition, not a
    # durable sample identity or an additional predictive feature.
    past=[Tuple(col[i] for col in history) for i in eachindex(d.samples)]
    joint=T.MotionRevisions.partition([past;[Tuple(now)]])
    nodes=[S.node("joint",String[],joint[1:end-1],last(joint);selectable=false)]
    for (j,port) in pairs(c.ports)
        push!(nodes,S.node(port_name(port),["joint"],history[j],now[j]))
    end
    bit(x)=x==T.unknown_truth ? nothing : Int(x==T.proven)
    push!(nodes,S.node("condition",port_name.(r.used),bit.(r.prior),bit(r.live[c.index]);selectable=false))
    nodes
end

function facts_for_menu(s,commands,p,ticket)
    goals=s.options.goal ? T.regress_observable_goal(s.ledger,ticket;binding=p.binding,
        effect=p.effect,max_work=s.options.work) : nothing
    by_command=Dict{Cmd,NamedTuple}()
    for c in commands
        rows=[r for r in ticket.data.records if r.command==c]
        matched=isnothing(goals) ? nothing : findfirst(x->x.cmd==c,goals.commands)
        branches=isnothing(matched) ? nothing : goals.commands[matched]
        status=!s.options.goal ? :disabled : isnothing(branches) ? :unbound : branches.status
        pos=count(r->r.expects,rows)
        neg=count(r->r.excludes,rows)
        disputed=pos>0 && neg>0
        prediction=disputed || iszero(pos+neg) ? nothing : pos>0
        by_command[c]=(;status,pos,neg,disputed,prediction,
            open=isnothing(branches) ? 0 : length(branches.open))
    end
    (;goals,by_command)
end

function rankings(s,d,p,menu,commands,ys,events,groups,lookup)
    tickets=Dict{Cmd,NamedTuple}()
    rows=NamedTuple[]
    for c in commands
        t=calibrate(s,d,p,c,menu,ys,events,groups)
        tickets[c]=t
        v=t.probabilities[only(findall(==("true"),t.data.labels))]
        h=lookup[c]
        priority=h.status==:guaranteed_in_family ? 3 : h.status==:possible_only ? 2 :
            h.status==:impossible_in_family ? 0 : 1
        # A separation question takes precedence over a possible positive
        # example. The continuous term only orders ties inside that tier.
        tier=(h.disputed,priority)
        push!(rows,(;cmd=c,h...,tier,probability=v,version=t.data.version))
    end
    # Use stable, complete commands to break exact ties.
    order=sortperm(rows;by=x->(x.tier,x.probability),rev=true)
    raw=sortperm(rows;by=x->x.tier,rev=true)
    no_goal=sortperm(rows;by=x->(x.disputed,x.probability),rev=true)
    (;rows,tickets,order,raw,no_goal)
end


struct Step
    kind::Symbol
    origin::String
    data::NamedTuple
end

function T.search_step!(s::Session,snapshot,e::Step)
    snapshot.prefix==e.origin && !snapshot.permissions.control && snapshot.catalog==VERSION ||
        throw(ArgumentError("Unbound experiment event"))
    e.kind==:before_use && return propose(s,snapshot,e.data.history,e.data.invalid)
    e.kind==:receipt && return settle!(s,snapshot,e.data)
    throw(ArgumentError("Unexpected event"))
end

function prepare!(s,d,menu,build,remaining;invalid=Set{String}())
    isnothing(s.pending) && allunique(menu) && !isempty(menu) && !isempty(build) && remaining>0 &&
        all(c->c isa Cmd && (G.legal(c) || c==(7,-1,-1)),menu) ||
        throw(ArgumentError("Invalid experimental boundary"))
    begin!(s,d)
    image=T.semantic_hash((size(d.frame),vec(d.frame)))
    snapshot=(;prefix=d.before,d.anchor,phase=:before,menu=sort!(collect(menu)),generation=length(d.samples),
        protection=(;image,remaining),permissions=(;control=false),build,catalog=VERSION)
    T.advance_search!(s,snapshot,Step(:before_use,d.before,(;history=d,invalid)))
end

function row_record(r)
    (;r.cmd,goal=string(r.status),r.pos,r.neg,r.open,r.disputed,r.prediction,
        probability=bitstring(r.probability),r.version)
end
problem(p)=(;p.site,p.token,p.binding,p.effect,p.scope)
function propose(s,snapshot,d,invalid)
    (;prefix,menu,protection,build)=snapshot
    source=G.source_ids(d)
    body=(;before=prefix,d.anchor,menu,protection,build,inputs=source,options=flags(s.options))
    function seal(data;payload=nothing)
        header=(;body...,data...)
        digest=T.semantic_hash(header)
        s.pending=digest
        (;header,seal=digest,payload)
    end
    commands=filter(G.legal,menu)
    if !isdisjoint(source,invalid)
        withdraw!(s,invalid)
        return seal((;status="withdrawn"))
    end
    isempty(commands) && return seal((;status="isolated"))
    isnothing(s.problem) && (s.problem=demand(d))
    p=s.problem
    isnothing(p) && return seal((;status="no_effect"))
    ys=outcomes(d,p)
    events=String[r.event for r in d.samples]
    groups=String[get!(s.contexts,r.event) do
            input_key(r.frame,r.command)
        end for r in d.samples]
    fit=S.grouped() do
        propose!(s,d,p,commands,ys,events,groups)
    end
    proofs=native_check(fit.rules,events,ys)
    ticket=freeze_conditions!(s,d,p,fit,menu,groups,commands)
    lookup=facts_for_menu(s,commands,p,ticket)
    ranking=rankings(s,d,p,menu,commands,ys,events,groups,lookup.by_command)
    rows=ranking.rows
    recommendation=isempty(fit.rules) ? nothing : rows[first(ranking.order)].cmd
    payload=(;ticket,fit,proofs,goals=lookup.goals,ranking,events,groups,commands,ys,p)
    # Frozen caller-visible summary. Full executable rows and reply maps
    # stay local until payment, not in the question sent to arbitration.
    data=(;status=isnothing(recommendation) ? "no_predicate" : "proposed",target=problem(p),
        fit.complete,fit.variants,fit.signatures,fit.checked,fit.conflicting,fit.unresolved,
        ports=fit.ports,programs=[r.key for r in fit.rules],sources=groups,
        certificate=[r.seal for r in proofs],directions=ticket.seal,
        scores=[ranking.tickets[c].seal for c in commands],
        predictions=row_record.(rows),ranking.order,ranking.raw,ranking.no_goal,recommendation)
    seal(data;payload)
end

function ballot(plan)
    h=plan.header
    h.status=="proposed" || return nothing
    command=h.recommendation
    identity=("reverse_experiment",h.target.scope,command)
    question=T.service_question_key(:effect_discrimination,identity)
    reverse_probe=(;question,h.before,command,problem=h.target.scope,h.target.binding,plan.seal)
    (;action=T.GeneratedRoutes.action(command),identity,definition=h.target.scope,
      reason="test_directed_effect",reverse_probe)
end


function admission(plan,ar,contracts)
    selected=T.action_key(ar.choice.action)
    selected in plan.header.menu || throw(ArgumentError("Selected command outside frozen menu"))
    probes=findall(p->hasproperty(p,:reverse_probe),ar.candidates)
    paid=filter(c->hasproperty(c,:reverse_probe),contracts)
    replay=get(ar,:source_replay,nothing)
    cuts=isnothing(replay) ? () : filter(c->c.source===:reverse_experiment,replay.contrasts)
    offer=ballot(plan)
    if isnothing(offer)
        isempty(probes) && isempty(cuts) && isempty(paid) || error("Foreign experiment")
        return (;selected,served=false,ranked=false,changed=false,changed_question=false,without=selected,question=nothing)
    end
    probe=offer.reverse_probe
    question=probe.question
    index=only(probes)
    p=ar.candidates[index]
    cut=only(cuts)
    ranked=question in ar.ranking_ready
    served=question in ar.served
    without=T.action_key(cut.replay.choice.action)
    changed=selected!=without
    changed_question=ar.choice.question!=cut.replay.choice.question
    p.reverse_probe==probe && p.question==question && p.action==offer.action && p.ready && !p.control &&
        cut.removed==[index] && cut.changed_command==changed && cut.changed_question==changed_question &&
        length(paid)==Int(served) && (!served || (question in ar.ready && selected==probe.command &&
            only(paid).reverse_probe==probe)) || error("Invalid experiment competition")
    (;selected,served,ranked,changed,changed_question,without,question)
end

function checked(s,plan)
    s.pending==plan.seal==T.semantic_hash(plan.header) && plan.header.options==flags(s.options) &&
        plan.header.anchor==s.anchor || throw(ArgumentError("Detached experiment"))
end

function graphs!(s,plan,d,cmd)
    result=Dict{String,NamedTuple}()
    data=plan.payload
    s.options.structural && !isnothing(data) && G.legal(cmd) || return result
    (;fit,ticket,p,events,groups,ys)=data
    index=only(findall(==(cmd),data.commands))
    for r in fit.rules
        r.side==:revision && continue
        c=r.live[index]
        (r.side==:necessary ? c==T.disproven : c==T.proven) || continue
        nodes=support_graph(d,r,(;fit.ports,index,cmd))
        graph=S.snapshot(s.ledger,ticket,r.key,cmd,p.binding,events,groups,ys,nodes,"condition")
        result[r.key]=(;graph,r.q)
    end
    result
end

function commit!(s,plan,d,ar,contracts)
    checked(s,plan)
    h=plan.header
    d.before==h.before && G.source_ids(d)==h.inputs &&
        h.protection.image==T.semantic_hash((size(d.frame),vec(d.frame))) ||
        throw(ArgumentError("History changed before proposal"))
    a=admission(plan,ar,contracts)
    graphs=graphs!(s,plan,d,a.selected)
    signatures=[(k,graphs[k].graph.seal) for k in sort!(collect(keys(graphs)))]
    group=input_key(d.frame,a.selected)
    body=(;plan.seal,a...,group,signatures)
    order=(;body...,id=T.semantic_hash(body))
    s.pending=order.id
    (;order,plan,graphs)
end

function authorize(s,issued,before,cmd,arb;invalid=Set{String}())
    (;order,plan,graphs)=issued
    h=plan.header
    a=Base.structdiff(order,(;id=nothing))
    h.before==before && cmd==a.selected && h.options==flags(s.options) &&
        T.semantic_hash(h)==plan.seal==a.seal && T.semantic_hash(a)==order.id==s.pending &&
        s.anchor==h.anchor && (h.status=="withdrawn" || isdisjoint(h.inputs,invalid)) &&
        a.signatures==[(k,S.signature(graphs[k].graph.identity,graphs[k].graph.nodes)) for k in sort!(collect(keys(graphs)))] ||
        throw(ArgumentError("Stale experimental order"))
    data=plan.payload
    isnothing(data)==!hasproperty(h,:target) || throw(ArgumentError("Missing directed program"))
    if !isnothing(data)
        t=data.ticket
        problem(data.p)==h.target && data.commands==filter(G.legal,h.menu) &&
            T.semantic_hash(t.data)==t.seal==h.directions==s.ledger.pending &&
            t.data.before==h.before && t.data.menu==h.menu || throw(ArgumentError("Detached reader"))
        if G.legal(cmd)
            i=only(findall(==(cmd),data.commands))
            score=data.ranking.tickets[cmd]
            row=data.ranking.rows[i]
            row.cmd==cmd && row_record(row)==h.predictions[i] &&
                C.seal(score.data,score.inputs)==score.seal==h.scores[i] &&
                bitstring.(score.probabilities)==score.data.forecast && score.data.command==cmd &&
                score.data.version==s.model.version && score.data.parameters==C.identifier(s.model.parameters) ||
                throw(ArgumentError("Stale calibration"))
            for r in t.data.records
                r.command==cmd || continue
                for (scope,paths) in ((r.needs,r.paths.necessary),(r.ensures,r.paths.sufficient))
                    D.active(s.ledger,scope)==paths && all(p->isdisjoint(p,invalid),paths) ||
                        throw(ArgumentError("Withdrawn directed support"))
                end
            end
        end
    end
    paid=filter(c->hasproperty(c,:reverse_probe),arb.contracts)
    b=ballot(plan)
    a.question==(isnothing(b) ? nothing : b.reverse_probe.question) &&
        a.served==(a.question in arb.served) && a.ranked==(a.question in arb.ranking_ready) &&
        a.changed==(cmd!=a.without) && length(paid)==Int(a.served) &&
        (!a.served || (only(paid).reverse_probe==b.reverse_probe && b.reverse_probe.command==cmd)) ||
        throw(ArgumentError("Service mismatch"))
    true
end

function withdraw!(s,roots)
    ids=String[r for r in roots if !startswith(r,"implication/")]
    retired=S.withdraw!(s.book,s.ledger,ids)
    removed=isempty(ids) ? String[] : C.withdraw!(s.model,ids).removed
    (;retired,removed)
end


function revise!(s,issued,event,paid)
    (;plan,graphs)=issued
    traces=NamedTuple[]
    for row in paid.facts
        row.outcome==:refuted && haskey(graphs,row.scope) || continue
        (;graph,q)=graphs[row.scope]
        trace=S.trace_structural_obligations!(s.book,s.ledger,graph,event;limit=s.options.work)
        if !isnothing(trace.trial)
            s.repairs[trace.trial]=S.register!(s.ledger,s.book,trace.trial,q)
        end
        push!(traces,(;trace.scope,reason=string(trace.reason),trace.trial,trace.losses,trace.affected,
                      evidence=graph.identity.events,graph=graph.seal))
    end
    traces
end

function pay!(s,issued,delta,arb;invalid=Set{String}())
    h=issued.plan.header
    cmd=delta.command
    authorize(s,issued,delta.before,cmd,arb;invalid)
    event=delta.event
    event ∉ s.paid && !isempty(event) && event!=h.before && delta.initial isa Matrix{UInt8} &&
        h.protection.image==T.semantic_hash((size(delta.initial),vec(delta.initial))) &&
        (isempty(delta.menu) || first(cmd) in delta.menu) || throw(ArgumentError("Crossed public receipt"))
    snapshot=(;prefix=event,h.anchor,phase=:after,h.menu,generation=length(h.inputs),h.protection,
        permissions=(;control=false),h.build,catalog=VERSION)
    after=T.AdjacentEffects.replay(delta)
    comparable=delta.boundary==:continuous && G.legal(cmd) && !isnothing(delta.endpoint) &&
        size(after)==size(delta.initial)
    T.advance_search!(s,snapshot,Step(:receipt,event,(;issued,after,delta,comparable)))
end

function settle!(s,snapshot,data)
    (;issued,after,delta,comparable)=data
    (;order,plan)=issued
    (;payload,header)=plan
    event=delta.event
    (;selected,group)=order
    roots=String[]
    measured=prediction=binding=problem_id=nothing
    paid=nothing
    score=(;status=:unavailable)
    traces=NamedTuple[]
    retry=NamedTuple[]
    if !isnothing(payload)
        (;p,ticket,ranking,fit)=payload
        problem_id=p.scope
        binding=p.binding
        if comparable
            # The effect is defined independently of whether a hypothesis ran.
            token=G.token(G.ink(delta.initial,p.site),G.ink(after,p.site))
            measured=token==p.token
        end
        effect=(k,m)->begin
            (k,m)==(binding,p.effect) || error("Changed effect reader")
            measured
        end
        paid=D.settle!(s.ledger,ticket,header.before,ticket.data.history,selected,delta.command,
            event,group,effect;comparable)
        traces=S.grouped() do
            revise!(s,issued,event,paid)
        end
        roots=paid.denied
        if G.legal(selected)
            index=only(findall(==(selected),payload.commands))
            prediction=ranking.rows[index].prediction
            scores=ranking.tickets[selected]
            outcome=isnothing(measured) ? nothing : string(measured)
            score=T.pullback_scores!(s.model,scores,header.before,selected,delta.command,
                event,group,outcome;comparable,enabled=s.options.numerical)
            for r in fit.rules
                r.side==:revision && r.command==selected || continue
                t=s.book.trials[r.key]
                guess=r.guess==T.unknown_truth ? nothing : r.guess==T.proven
                record=only(x for x in ticket.data.records if x.command==selected &&
                    x.needs==D.claim_key(r.q,:necessary))
                active=record.expects || record.excludes
                independent=active && comparable && group ∉ t.groups && group ∉ s.seen
                isnothing(guess) || active || (guess=nothing)
                push!(retry,(;trial=r.key,status=string(r.status),guess,independent,
                    hit=isnothing(guess) || !comparable ? nothing : guess==measured))
            end
        end
    end
    s.contexts[event]=group
    fresh=group ∉ s.seen
    push!(s.seen,group)
    push!(s.paid,event)
    s.pending=nothing
    (;event,header.before,order.seal,order.selected,order.served,order.question,
        order.changed,order.ranked,order.without,order.changed_question,binding,
        problem=problem_id,group,fresh,comparable,measured,prediction,denied=roots,traces,retry,
        readings=isnothing(paid) ? 0 : paid.readings,unissued=isnothing(paid) ? 0 : paid.skipped,
        facts=isnothing(paid) ? NamedTuple[] : paid.facts,score)
end

include("ReverseJournal.jl")
end
