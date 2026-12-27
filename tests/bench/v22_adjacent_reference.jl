# Direct finite oracle. Keep uncompressed commands and positions. Do not
# read the GAP image table or use its owner or ranking results to regrade.
function reference_adjacent(previous,forecasts,observed)
    function exclusive(command,edit)
        all(r->r.command==command || (0,edit...) ∉ r.edits,forecasts) &&
            all(p->p[1]==command || last(p)!=edit,observed)
    end
    positive=[[e for e in r.confirmed if exclusive(r.command,Base.tail(e))] for r in forecasts]
    scores=[(length(w),length(r.confirmed),-r.conflicts) for (w,r) in zip(positive,forecasts)]
    chosen=any(!isempty,positive) ? argmax(scores) : 1
    result=(;chosen,scores,target=positive[chosen],promotion=nothing)
    (chosen!=1 || !isempty(result.target) || isnothing(previous)) && return result
    reference=first(forecasts)
    rival=get(reference,:quotient,nothing)
    function contrary(e)
        reference.expects_empty || (!isnothing(rival) && (rival.enabled || e[1:2] in rival.held)) ||
            any(a->a[1]==0 && a[2:3]==e[1:2] && a[5]!=e[4],reference.edits)
    end
    ranked=NamedTuple[]
    for (i,r) in pairs(forecasts)
        haskey(r,:quotient) || continue
        edits=[e for e in r.quotient.eligible if exclusive(r.command,e)]
        isempty(edits) && continue
        undo=[e for e in edits if (e[1],e[2],e[4],e[3]) in previous.endpoint]
        goal=isempty(undo) ? edits : undo
        delta=0
        if previous.command[1]==6 && any(d->d.target in goal,r.quotient.distinctions)
            delta=sum(abs.(r.command[2:3].-previous.command[2:3]))
        end
        contra=i!=1 && all(contrary,goal)
        rank=(!isempty(undo),contra,delta>0,-delta,i==1)
        push!(ranked,(;rank,index=i,goal,contra))
    end
    isempty(ranked) && return result
    selection=argmax(x->x.rank,ranked)
    selection.index==1 && return result
    control=argmax(x->x.rank[[1,2,5]],ranked)
    targets=[(0,e...) for e in selection.goal]
    promotion=(;selection.index,reason=selection.contra ? :quotient_contrast : :quotient_experiment,
        without_distinction=forecasts[control.index].command,targets)
    merge(result,(;promotion))
end

function test_adjacent_decision(worker)
    rng=MersenneTwister(3117)
    choices=[(6,0,0),(6,1,1),(6,5,2),(3,-1,-1),(1,-1,-1)]
    menu=[(x,2,1,c) for x in 0:4 for c in 2:3]
    subset(s)=filter(_->rand(rng,Bool),s)
    counts=Dict{Symbol,Int}()
    for t in 1:1024
        previous=t%13==0 ? nothing : (command=rand(rng,choices),
            endpoint=[(e[1],e[2],e[4],e[3]) for e in subset(menu)])
        commands=rand(rng,choices,rand(rng,1:5))
        forecasts=map(commands) do command
            net=subset(menu)
            edits=[(0,e...) for e in net]
            confirmed=t%3==0 ? subset(edits) : empty(edits)
            push!(edits,(1,rand(rng,menu)...))
            base=(;command,expects_empty=rand(rng,Bool),edits,confirmed,
                proven=length(confirmed),conflicts=rand(rng,0:5))
            rand(rng,1:5)==1 && return base
            eligible=subset(net)
            distinctions=[(;target=x) for x in subset(eligible)]
            isempty(distinctions) || push!(distinctions,first(distinctions))
            held=[e[1:2] for e in subset(menu)]
            (;base...,quotient=(;eligible,distinctions,held,enabled=rand(rng,Bool)))
        end
        observed=[(rand(rng,choices),e) for e in subset(menu)]
        duplicate=vcat(observed,observed)
        expected=reference_adjacent(previous,forecasts,duplicate)
        actual=Effects.adjacent_decision(worker,previous,forecasts,duplicate)
        @test actual==expected
        outcome=isnothing(actual.promotion) ? (isempty(actual.target) ? :none : :confirmed) : actual.promotion.reason
        counts[outcome]=get(counts,outcome,0)+1
    end
    # The menu has one kind, while every distinct position is a proposal.
    for size in (8,28,512)
        large=[(;command=(6,x%64,x÷64),expects_empty=false,confirmed=[],conflicts=0,proven=0,
            edits=[(0,x%64,x÷64,3,4)],quotient=(eligible=[(x%64,x÷64,3,4)],
                distinctions=[],held=[],enabled=false)) for x in 0:size-1]
        anchor=(command=(6,0,0),endpoint=[(last(large).command[2:3]...,4,3)])
        actual=Effects.adjacent_decision(worker,anchor,large,[])
        @test actual==reference_adjacent(anchor,large,[])
        @test actual.promotion.index==size
    end
    @test Set(keys(counts))==Set([:none,:confirmed,:quotient_contrast,:quotient_experiment])
end
