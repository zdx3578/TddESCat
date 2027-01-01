"""Independent, pinned engineering comparison. Nothing in this file is
supplied to the discovery-only group. Read a receipt only after forecasting."""
module DirectionPrefixes
using TddESCat, SHA
const T=TddESCat
const N=T.NativeActionCategory
const D=T.DirectionalConditions
const Fact=Tuple{Int,String,Int}
const Edit=NTuple{4,Int}
const Sample=NamedTuple{(:facts,:command,:event,:actual),Tuple{Set{Fact},D.Command,String,Int}}

function features(history)
    terms=Set{Fact}()
    for (lag,edits) in enumerate(Iterators.reverse(history)), (x,y,old,new) in edits
        for pair in (("column",x),("row",y),("old",old),("new",new),("change",old*256+new))
            push!(terms,(lag,pair...))
        end
    end
    terms
end

function stream(before!,after!)
    manifest=T.parse_json(read(joinpath(@__DIR__,"v22_direction_samples.json"),String))
    for source in manifest
        file=joinpath(@__DIR__,"..","..",source["path"])
        raw=read(file)
        bytes2hex(sha1(vcat(codeunits("blob $(length(raw))\0"),raw)))==source["blob"] ||
            error("Wrong public archive")
        batch=source["batch"]
        io=T.CodecZlib.GzipDecompressorStream(IOBuffer(raw))
        history=Vector{Edit}[]
        prior=nothing
        pending=nothing
        try
            for line in eachline(io)
                item=T.parse_json(line)
                if item["kind"]=="reset"
                    @assert isnothing(pending)
                    prior=nothing
                    empty!(history)
                elseif item["kind"]=="dispatch"
                    @assert isnothing(pending) && !isnothing(prior)
                    command=Tuple(Int.(item["value"]["action"]))::D.Command
                    menu=D.Command[(i,-1,-1) for i in sort!(Int.(prior["available_actions"]))]
                    @assert command in menu && all(c->1<=c[1]<=4,menu)
                    frame=last(prior["frame"])
                    pixels=permutedims(reduce(hcat,[UInt8.(r) for r in frame]))
                    number=Int(item["number"])
                    event=string(batch,"/",number)
                    ready=length(history)==2
                    ticket=if ready
                        facts=features(history)
                        key=(pixels,command,(history[1],history[2]),menu)
                        before!((;batch,number,event,command,menu,key,facts))
                    end
                    pending=(;ticket,command,number,ready)
                elseif item["kind"]=="receipt"
                    current=item["value"]
                    if !isnothing(pending)
                        @assert pending.number==item["number"]
                        @assert current["action_input"]==Dict("id"=>pending.command[1],"data"=>Dict())
                        comparable=!current["full_reset"] && prior["state"]==current["state"]=="NOT_FINISHED" &&
                            prior["levels_completed"]==current["levels_completed"]
                        if comparable
                            b,a=last(prior["frame"]),last(current["frame"])
                            @assert length(b)==length(a) && all(length.(b).==length.(a))
                            edits=Edit[(x-1,y-1,b[y][x],a[y][x]) for y in eachindex(b) for x in eachindex(b[y])
                                       if b[y][x]!=a[y][x]]
                            push!(history,edits)
                            length(history)>2 && popfirst!(history)
                        else
                            empty!(history)
                        end
                        pending.ready && after!(pending.ticket,comparable ? edits : nothing)
                        pending=nothing
                    end
                    prior=current
                elseif !(item["kind"] in ("settlement","window"))
                    error("Unknown record")
                end
            end
            @assert isnothing(pending)
        finally
            close(io)
        end
    end
end

vocabulary(rows)=sort!(collect(union((r.facts for r in rows)...)))
columns(rows,keys)=[BitVector(k in r.facts for r in rows) for k in keys]
query(facts,keys)=BitVector(k in facts for k in keys)
sample(q,y)=Sample((q.facts,q.command,q.event,y))

function dictionary(rows)
    keys=vocabulary(rows)
    d=D.distinctions(columns(rows,keys),getproperty.(rows,:actual))
    (;keys,d...)
end

function train(rows,menu)
    keys=vocabulary(rows)
    cols=columns(rows,keys)
    allrules=D.candidates(menu,cols,getproperty.(rows,:actual);schema=T.semantic_hash(keys),limit=1_000_000)
    @assert allrules.complete
    evidence=D.Counts(allrules)
    for r in rows
        votes=D.test_conditions(allrules,r.command,query(r.facts,keys))
        D.observe!(evidence,allrules,votes,r.actual,r.event)
    end
    family=D.filter_family(allrules,D.retained(evidence))
    (;keys,family,generated=length(allrules.rules))
end

# The same action may be tested outside a learned command subset. Do
# not silently shrink the comparison domain after learning the subset.
function audit(worker,family,counts,inputs,outputs,ids)
    tests=map(eachindex(family.rules)) do i
        r=family.rules[i]
        condition=[x[i] for x in inputs]
        effect=outputs .== r.goal
        scope=T.semantic_hash((family.schema,family.commands,r.column,r.positive,r.goal,Int(r.commands)))
        (;scope,ids,condition,effect)
    end
    certificates=N.predicate_regions!(worker,tests)
    for (i,c) in pairs(certificates)
        truth=counts.truth[i]
        @assert c.complete && length(c.support)==truth[1] && length(c.untriggered)==truth[4]
        @assert length(c.necessary_counterexamples)==truth[3]
        @assert length(c.sufficient_counterexamples)==truth[2]
        @assert (isempty(c.necessary_counterexamples) ? "" : first(c.necessary_counterexamples))==counts.first_necessary[i]
        @assert (isempty(c.sufficient_counterexamples) ? "" : first(c.sufficient_counterexamples))==counts.first_sufficient[i]
    end
    (;programs=length(certificates),images=length(unique(c.image for c in certificates)),
      instances=length(ids)*length(certificates))
end

function first_comparison(model,rows,menu;forecast=true)
    ledger=D.Ledger()
    goal=minimum(r.actual for r in rows)
    roots=[r.event for r in rows]
    scope=T.semantic_hash(("comparison-menu",menu))
    programs=map(model.programs) do r
        atom=model.keys[r.column]
        q=D.Statement(scope,"edit-count","1",T.semantic_hash((atom,r.present,r.absent)),string(goal))
        for side in D.SIDES
            forecast && D.support!(ledger,q,side,roots)
        end
        (;q,atom,table=r)
    end
    (;ledger,goal,programs,model,forecast)
end

function forecast_comparison(c,q)
    # In the control, disable the original count predictor entirely.
    # Only its frozen signed condition and the distinct frame reader remain.
    outputs=c.forecast ? D.predict(c.model.programs,query(q.facts,c.model.keys)) : Int[]
    options=[D.Opportunity(r.q,cmd,"frame",(r.atom in q.facts)==(r.table.present==c.goal))
             for r in c.programs for cmd in q.menu if cmd[1] in (3,4)]
    before=T.semantic_hash((size(first(q.key)),vec(first(q.key))))
    history=T.semantic_hash(q.key[3])
    ticket=D.freeze!(c.ledger,before,history,q.menu,options)
    preimage=T.regress_observable_goal(c.ledger,ticket;binding="frame",effect=string(c.goal))
    goal=only(r for r in preimage.commands if r.cmd==q.command)
    (;ticket,before,history,outputs,goal)
end

input_group(q)=T.semantic_hash((size(first(q.key)),vec(first(q.key)),q.command,q.key[3],q.menu))

function pay_comparison(c,f,q,edits)
    get_effect=(binding,effect)->begin
        @assert binding=="frame" && effect==string(c.goal)
        length(edits)==c.goal
    end
    paid=D.settle!(c.ledger,f.ticket,f.before,f.history,q.command,q.command,q.event,input_group(q),
                   get_effect;comparable=!isnothing(edits))
    revoked=NamedTuple[]
    for p in c.programs
        any(side->D.claim_key(p.q,side) in paid.denied,D.SIDES) || continue
        n=D.judgment(c.ledger,p.q,:necessary)
        s=D.judgment(c.ledger,p.q,:sufficient)
        push!(revoked,(;p.atom,necessary=n.refuted,sufficient=s.refuted,
            last_sufficient=last(c.ledger.facts[s.key]).outcome))
    end
    (;q.event,forecasts=f.outputs,actual=isnothing(edits) ? nothing : length(edits),
        revoked,paid.readings,votes=count(r->r.voted,paid.facts),goal=f.goal.status,
        support=length(f.goal.witnesses),excluded=length(f.goal.ruled_out),open=length(f.goal.open))
end

function regime(worker)
    seed=Sample[]
    fit=counts=early=fixed=pilot=off=nothing
    base=Sample[]
    partitions=NTuple{4,Int}[]
    sizes=Pair{Int,Int}[]
    seen=Dict{Tuple,Int}()
    short_seen=Set{Tuple}()
    exact_sets=Dict{Int,Set{Vector{Edit}}}()
    pilot_log=NamedTuple[]
    disabled_log=NamedTuple[]
    snapshots=Dict{Int,Vector{Int}}()
    tests=Dict("without_row"=>0,"without_group"=>0,"outside"=>0)
    inputs=Vector{T.Truth}[]
    outputs=Int[]
    ids=String[]
    results=Dict{Int,NTuple{3,Int}}()
    started=missing=tail=correct=distinct=disagreements=0
    function before!(q)
        started+=1
        selected=q.command[1] in (3,4) # separate, restricted replication
        compare=isnothing(pilot) || !selected || q.batch!="final" || q.number>11 ? nothing :
            forecast_comparison(pilot,q)
        disabled=isnothing(compare) ? nothing : forecast_comparison(off,q)
        guesses=isnothing(fixed) || !selected ? nothing :
            D.predict(fixed.programs,query(q.facts,fixed.keys))
        previous=isnothing(guesses) ? nothing : D.predict(early.programs,query(q.facts,early.keys))
        votes=isnothing(fit) ? nothing : D.test_conditions(fit.family,q.command,query(q.facts,fit.keys))
        if !isnothing(fit)
            @assert q.menu==fit.family.commands
        end
        answers=Dict{Int,T.Truth}()
        if haskey(snapshots,11)
            frozen=D.filter_family(fit.family,snapshots[11])
            for goal in unique(r.goal for r in frozen.rules)
                answers[goal]=D.consensus(frozen,votes[snapshots[11]],goal)
            end
        end
        # These two deletion controls never enter proposal or scoring.
        control=((1,"row",63) in q.facts,q.command[1] in (3,4))
        (;q,selected,compare,disabled,guesses,previous,votes,answers,control)
    end
    function after!(record,edits)
        (;q,selected,compare,guesses,votes,answers)=record
        isnothing(compare) || push!(pilot_log,pay_comparison(pilot,compare,q,edits))
        isnothing(compare) || push!(disabled_log,pay_comparison(off,record.disabled,q,edits))
        if isnothing(edits)
            missing+=1
            return
        end
        y=length(edits)
        short=(q.key[1],q.command)
        if q.batch=="final" && q.number<=25
            if selected
                push!(short_seen,short)
                push!(base,sample(q,y))
            end
            # A prefix ends on a dispatch number, even if that dispatch is
            # outside the restricted comparison domain.
            if q.number in (4,6,11,25)
                model=dictionary(base)
                push!(partitions,(q.number,length(model.keys),length(model.groups),length(model.programs)))
                if q.number==6
                    early=model
                    domain=filter(c->c[1] in (3,4),q.menu)
                    pilot=first_comparison(model,base,domain)
                    off=first_comparison(model,base,domain;forecast=false)
                elseif q.number==25
                    fixed=model
                end
            end
        elseif selected && short ∉ short_seen
            push!(short_seen,short)
            disagreements+=Int(!allequal(record.previous))
            distinct+=1
            correct+=Int(!isempty(guesses) && all(==(y),guesses))
            push!(get!(exact_sets,y,Set{Vector{Edit}}()),edits)
        end
        if haskey(seen,q.key)
            @assert seen[q.key]==y
            return
        end
        seen[q.key]=y
        if q.batch=="final" && q.number<=6
            push!(seed,sample(q,y))
            if q.number==6
                fit=train(seed,q.menu)
                counts=D.Counts(fit.family)
                snapshots[6]=collect(eachindex(fit.family.rules))
                push!(sizes,6=>length(snapshots[6]))
            end
            return
        end
        row,command=record.control
        tests["without_group"]+=Int(row && y!=pilot.goal)
        tests["without_row"]+=Int(command && y!=pilot.goal)
        tests["outside"]+=Int(!command)
        push!(inputs,votes)
        push!(outputs,y)
        push!(ids,q.event)
        D.observe!(counts,fit.family,votes,y,q.event)
        if q.batch=="final" && q.number<=11
            # A count may not have re-triggered since training, so require
            # absence of a counterexample, not a second positive witness.
            snapshots[q.number]=findall(c->c[2]==c[3]==0,counts.truth)
            push!(sizes,q.number=>length(snapshots[q.number]))
        else
            tail+=1
            for (goal,response) in answers
                index=response==T.unknown_truth ? 3 : (response==T.proven)==(y==goal) ? 1 : 2
                t=get(results,goal,(0,0,0))
                results[goal]=Base.setindex(t,t[index]+1,index)
            end
        end
    end
    stream(before!,after!)
    states=Dict{Tuple{Symbol,Symbol},Int}()
    for c in counts.truth
        key=Tuple(D.status(c))
        states[key]=get(states,key,0)+1
    end
    function masks(step,atom)
        sort!([Int(r.commands) for r in fit.family.rules[snapshots[step]]
               if r.positive && r.goal==pilot.goal && fit.keys[r.column]==atom])
    end
    function evidence(atom)
        i=only([i for (i,r) in pairs(fit.family.rules)
            if r.positive && r.goal==pilot.goal && fit.keys[r.column]==atom && r.commands==12])
        (;counts=counts.truth[i],first_necessary=counts.first_necessary[i],first_sufficient=counts.first_sufficient[i])
    end
    atom=(1,"row",63)
    contrasts=(;row=evidence(atom),col=evidence((1,"column",63)),tests)
    progression=[masks(k,atom) for k in [6,7,11]]
    native=audit(worker,fit.family,counts,inputs,outputs,ids)
    (;started,unique_keys=length(seen),missing,training=length(seed),fit.generated,sizes,states,
      tail,results,partitions,correct,distinct,disagreements,edits=Dict(g=>length(s) for (g,s) in exact_sets),pilot_log,
      progression,contrasts,disabled_log,native)
end
end
