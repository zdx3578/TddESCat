# A subgoal is the unsatisfied input of a particular learned operation.
# Its already satisfied inputs are protected throughout the preparation.
function antecedent(frame,caller,e)
    all=sort!(unique!(Clause[[(p...,e.prior) for p in e.members];e.guards]))
    wanted=Clause[]
    holds=Clause[]
    for c in all
        push!(visible(frame,c) ? holds : wanted,c)
    end
    (;caller,e,wanted,holds)
end

function support_index(predictions)
    by_clause=Dict{Clause,Vector{Int}}()
    by_point=Dict{Point,Vector{NamedTuple}}[]
    for (i,t) in pairs(predictions)
        points=Dict{Point,Vector{NamedTuple}}()
        push!(by_point,points)
        for e in t.effects, p in e.members
            push!(get!(Vector{NamedTuple},points,p),e)
            e.phase==0 || continue
            for a in e.evidence
                push!(get!(Vector{Int},by_clause,(p...,a.value)),i)
            end
        end
    end
    (;by_clause,by_point)
end

# Join projections by occurrence rather than crossing marginal values. A
# missing hold is deliberately unknown. A known transient loss closes the
# route even if the terminal picture would have put the guard back.
function witnesses(index,needed,holds)
    points=[needed;holds]
    columns=Dict{String,Vector{Union{Nothing,Int}}}()
    for (j,p) in pairs(points)
        for e in get(index,p[1:2],())
            if j>length(needed) && any(a->a.value!=p[3],e.evidence)
                return (;damage=true,rows=Vector{Union{Nothing,Int}}[],sources=String[])
            end
            e.phase==0 || continue
            for a in e.evidence, s in a.sources
                row=get!(columns,s) do
                    fill!(Vector{Union{Nothing,Int}}(undef,length(points)),nothing)
                end
                isnothing(row[j]) || row[j]==a.value || error("Disagreeing historical successor")
                row[j]=a.value
            end
        end
    end
    sources=sort!(collect(keys(columns)))
    rows=unique([columns[s] for s in sources])
    (;damage=false,rows,sources)
end

# Coverage is a statement about this command in the observed prefix,
# never a generalization to an untried click. A hold lost and restored
# within one response is still a loss.
function originals(observations)
    groups=Dict{Command,Vector{Int}}()
    for (i,o) in pairs(observations)
        push!(get!(Vector{Int},groups,o.command),i)
    end
    (;groups,observations)
end
function source_coverage(records,commands,frame,d,evidence)
    seen=String[]
    width=size(frame,2)
    for command in commands
        rows=get(records.groups,command,())
        isempty(rows) && return (;covered=false,damage=false)
        for i in rows
            s=records.observations[i]
            all(p->at(s.frame,p[1:2]...)==at(frame,p[1:2]...),Iterators.flatten((d.wanted,d.holds))) || continue
            any(p->haskey(s.words,1+p[1]+p[2]*width),d.holds) && return (;covered=false,damage=true)
            push!(seen,s.event)
        end
    end
    (;covered=!isempty(seen) && sort!(seen)==evidence.sources,damage=false)
end

function build_plans!(plans,offered,predictions,demands,frame;observations=nothing)
    idx=support_index(predictions)
    needs=NamedTuple[]
    dictionary=Dict{Clause,Int}()
    right=NTuple{2,Int}[]
    for row in demands,e in row.effects
        e.phase==0 && e.prior!=e.value || continue
        d=antecedent(frame,only(row.commands),e)
        isempty(d.wanted) && continue
        push!(needs,d)
        # Every possible predecessor must satisfy the rarest missing input.
        # Match on it before reading the rest of any command's projections.
        rare=argmin(c->length(get(idx.by_clause,c,())),d.wanted)
        key=get!(dictionary,rare,length(dictionary)+1)
        push!(right,(key,length(needs)))
    end
    left=NTuple{2,Int}[]
    for (c,key) in dictionary, i in get(idx.by_clause,c,())
        push!(left,(i,key))
    end
    relation=compose(sort!(unique!(left)),right)
    incoming=Dict{Int,Vector{Int}}()
    for (i,k) in relation.image
        push!(get!(Vector{Int},incoming,k),i)
    end
    memo=Dict{Vector{Vector{Int}},NamedTuple}()
    records=isnothing(observations) || isempty(incoming) ? nothing : originals(observations)
    conflicts=0
    unknown=length(relation.right_open)
    for (k,d) in pairs(needs)
        haskey(incoming,k) || continue
        ids=incoming[k]
        evidence=[witnesses(idx.by_point[i],d.wanted,d.holds) for i in ids]
        access=map(w->!w.damage,evidence)
        covered=trues(length(ids))
        if !isnothing(records)
            for (j,i) in pairs(ids)
                access[j] || continue
                profile=source_coverage(records,predictions[i].commands,frame,d,evidence[j])
                access[j]=!profile.damage
                covered[j]=profile.covered
            end
        end
        rows=[w.rows for w in evidence]
        target=last.([d.wanted;d.holds])
        full=preimage(access,rows,target;covered,memo)
        n=length(d.wanted)
        # Conditional preparations are permitted as experiments only. They
        # make no claim that unmeasured protected inputs remain unchanged.
        changes=isempty(d.holds) ? full :
            preimage(access,[[v[1:n] for v in a] for a in rows],target[1:n];covered,memo)
        if isempty(changes.possible)
            isempty(changes.conflict) ? (unknown+=1) : (conflicts+=1)
            continue
        end
        unfold(indices)=sort!(Command[c for i in indices for c in predictions[ids[i]].commands])
        plan=(;caller=d.caller,wanted=d.wanted,holds=d.holds,candidates=unfold(changes.possible),
            possible=unfold(full.possible),universal=unfold(full.universal),unknown=unfold(full.unknown),
            blocked=unfold(findall(!,access)),sources=sort!(unique!(String[d.e.sources;
                [s for i in changes.possible for s in evidence[i].sources]])))
        if !isnothing(records)
            # An object's own input is consumed by the second command.
            # External guards retain their original value until its end.
            protected=Clause[q for q in d.holds if q[1:2] ∉ d.e.members]
            plan=merge(plan,(;covered=unfold(findall(access .& covered)),
                             negative=unfold(full.negative),protected))
        end
        push!(plans,plan)
        for i in changes.possible
            c=first(predictions[ids[i]].commands)
            push!(offered,proposal("prepare",c,d.e;plan))
        end
    end
    (;demands=length(needs),reachable=length(plans),paths=length(relation.witnesses),conflicts,unknown)
end

# The source and target diagrams have a common signature of member -> site,
# input, phase and output. Only the member enumeration can be permuted; the
# public colours, locations, time coordinates and consumer are fixed.
function rebind_effect(a,b)
    bad=(;status="rejected",failures=NTuple{4,Int}[],missing=Int[])
    length(a.members)==length(b.members) && Set(a.members)==Set(b.members) || return bad
    n=length(a.members)
    target=Dict(p=>i for (i,p) in pairs(b.members))
    parts=NamedTuple[(;image=[target[p] for p in a.members],size=n)]
    signature=NTuple{2,Int}[]
    arrows=NamedTuple[]
    for (slot,(left,right)) in enumerate(((a.members,b.members),(fill(a.prior,n),fill(b.prior,n)),
            (fill(a.phase,n),fill(b.phase,n)),(fill(a.value,n),fill(b.value,n))))
        labels=N.labels([left;right])
        size=maximum(labels)
        push!(parts,(;image=collect(1:size),size))
        push!(signature,(1,length(parts)))
        push!(arrows,(;slot,left=labels[1:n],right=labels[n+1:end]))
    end
    result=transport(parts,signature,arrows)
    status=a.id==b.id ? string(result.status) : "rejected"
    (;status,result.failures,result.missing)
end

function continue_plan!(offered,book,predictions,before,frame,allowed,invalid)
    live=book.live
    isnothing(live) && return (;status="absent")
    live.event==before || return (;status="expired",live.event)
    isempty(intersect(invalid,live.sources)) || return (;status="withdrawn",live.event)
    p=live.plan
    p.caller in allowed || return (;status="unavailable",live.event)
    all(c->visible(frame,c),[p.wanted;p.holds]) || return (;status="lost",live.event)
    last=(;status="missing",live.event)
    for r in predictions
        p.caller in r.commands || continue
        for e in r.effects
            e.phase==live.effect.phase && e.members==live.effect.members || continue
            proof=rebind_effect(live.effect,e)
            last=merge(proof,(;live.event))
            proof.status=="natural" || continue
            push!(offered,proposal("continue",p.caller,e;plan=p,opened=live.event))
            return last
        end
    end
    last
end


# One real preparation and its real successor can settle more than one
# question. Only exact, uncontested inverses on the same complete members
# qualify. No extra service, prediction score or causal authority is minted.
plain(e)=e.phase==0 && e.prior!=e.value && isempty(e.rivals) && isempty(e.guards)

function matched(order,checks)
    paid=Set(c.id for c in checks if c.matched===true)
    [e for r in order.predictions if r.command==order.selected for e in r.effects if plain(e) && e.id in paid]
end

function finish!(book,live,order,checks,event)
    for e in matched(order,checks)
        first=get(live.leg,e.members,nothing)
        isnothing(first) && continue
        first.prior==e.value && first.value==e.prior || continue
        book.returned[(live.command,order.selected,e.id)]=
            (;opened=live.event,event,predecessor=first.id)
    end
end

# Restrict only the search for unanswered experiments, not the set of
# reachable plans. Missing witnesses or a new guard, rival or member split
# make this a new question. Check both source events in the live projection.
function resolved!(book,offered,predictions,domain)
    answered=NamedTuple[]
    (isempty(book.returned) || isempty(offered)) && return answered
    index=Dict((first(t.commands),e.id)=>e for t in predictions for e in t.effects if plain(e))
    function unresolved(p)
        p.kind=="prepare" && isempty(p.plan.holds) && isempty(p.effect.rivals) || return true
        e=p.effect
        caller=p.plan.caller
        w=get(book.returned,(p.command,caller,e.id),nothing)
        isnothing(w) && return true
        step=get(index,(p.command,w.predecessor),nothing)
        isnothing(step) && return true
        w.opened in domain && w.event in domain && w.opened in step.sources && w.event in e.sources &&
            step.members==e.members && step.prior==e.value && step.value==e.prior &&
            e.guards==[(q...,e.prior) for q in e.members] || return true
        push!(answered,(;p.command,caller,p.scope,program=e.id,w...))
        false
    end
    filter!(unresolved,offered)
    answered
end
