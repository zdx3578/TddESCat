"""Structural diagnostic for the fixed-vocabulary engineering control.
Freeze *all* relevant directions, then trace the first paid refutation.
No correction is selected by the value of the next answer."""
module StructuralPrefix
using TddESCat
include("v22_directional_prefixes.jl")
const P=DirectionPrefixes
const T=TddESCat
const D=T.DirectionalConditions
const R=T.StructuralObligations

name(key)=T.semantic_hash(("member",key))

function capture(c,prior,groups,q,frozen)
    keys=c.model.keys
    ids=[p.event for p in prior]
    labels=[p.actual==c.goal for p in prior]
    vectors=[P.query(p.facts,keys) for p in prior]
    current=P.query(q.facts,keys)
    joint=T.MotionRevisions.partition([vectors;[current]])
    nodes=[R.node("input",String[],joint[1:end-1],last(joint);selectable=false)]
    for (j,k) in pairs(keys)
        push!(nodes,R.node(name(k),["input"],[Int(v[j]) for v in vectors],Int(current[j])))
    end
    graphs=Dict{String,NamedTuple}()
    for p in c.programs
        test(v)=Int(v[p.table.column]==(p.table.present==c.goal))
        signed=R.node("condition",[name(p.atom)],test.(vectors),test(current);selectable=false)
        side=Bool(signed.current) ? :sufficient : :necessary
        key=D.claim_key(p.q,side)
        graph=R.snapshot(c.ledger,frozen.ticket,key,q.command,"frame",ids,groups,labels,[nodes;signed],"condition")
        graphs[key]=(;graph,p,side)
    end
    graphs
end

function compare()
    prior=P.Sample[]
    seen=Set{Tuple}()
    groups=String[]
    retries=NamedTuple[]
    book=R.Book()
    c=repair=receipt=nothing
    tested=undecided=0
    reasons=Dict{String,Int}()
    function before(q)
        isnothing(receipt) && q.batch=="final" && q.command[1] in (3,4) || return nothing
        if isnothing(c)
            return (;q,state=:seed)
        end
        if isnothing(repair)
            frozen=P.forecast_comparison(c,q)
            graphs=capture(c,prior,groups,q,frozen)
            return (;q,state=:compare,frozen,graphs)
        end
        r=repair
        t=book.trials[r.trial]
        q.command==t.command || return nothing
        attributes=Dict(name(k)=>Int(k in q.facts) for k in c.model.keys)
        result=R.retry(book,r.trial,t.scope,t.binding,q.command,attributes)
        guess=result.status==:defined ? Bool(result.outcome) : nothing
        offer=D.Opportunity(r.statement,q.command,t.binding,guess)
        before=T.semantic_hash((size(first(q.key)),vec(first(q.key))))
        f=D.freeze!(c.ledger,before,T.semantic_hash(q.key[3]),q.menu,[offer])
        old=(r.atom in q.facts)==r.positive
        (;q,state=:retry,result,guess,f,old)
    end
    function after(row,edits)
        isnothing(row) && return
        q=row.q
        y=isnothing(edits) ? nothing : length(edits)
        paid=if row.state==:compare
            P.pay_comparison(c,row.frozen,q,edits)
        elseif row.state==:retry
            D.settle!(c.ledger,row.f,row.f.data.before,row.f.data.history,q.command,q.command,
                q.event,P.input_group(q),(k,m)->y==c.goal;comparable=!isnothing(y))
        end
        isnothing(y) && return
        q.key in seen && return
        push!(seen,q.key)
        if row.state==:retry
            tested+=1
            push!(retries,(;q.event,row.guess,row.old,actual=y==c.goal,status=row.result.status))
            key=string(row.result.status)
            reasons[key]=get(reasons,key,0)+1
            if isnothing(row.guess)
                undecided+=1
            else
                receipt=(;q.event,guess=row.guess,actual=y==c.goal,old=row.old,
                    earned=any(p->p.independent && p.outcome==:supported,paid.facts),
                    lost=any(p->p.outcome==:refuted,paid.facts))
            end
            return
        end
        if row.state==:compare && !isempty(paid.revoked)
            # Every failed direction must have an antecedent graph.
            for key in sort!(collect(keys(row.graphs)))
                key in c.ledger.revoked || continue
                (;graph,p,side)=row.graphs[key]
                result=R.trace_structural_obligations!(book,c.ledger,graph,q.event)
                !isnothing(result.trial) || error("No complete correction $(result.reason)")
                statement=R.register!(c.ledger,book,result.trial,p.q)
                isempty(D.active(c.ledger,key)) || error("Prior claim is still active")
                repair=(;q.event,statement,result.trial,p.atom,positive=p.table.present==c.goal,side,
                        losses=result.losses,programs=length(result.proof.alternatives))
            end
        end
        push!(prior,P.sample(q,y))
        push!(groups,P.input_group(q))
        if q.number==6
            c=P.first_comparison(P.dictionary(prior),prior,filter(x->x[1] in (3,4),q.menu))
        end
    end
    P.stream(before,after)
    (;repair,receipt,tested,undecided,reasons,retries)
end
end
