"""The isolated known-program and production controls for one prefix at a time."""
module MatchedControls
using TddESCat
import JSON
include(joinpath(ARGS[1],"tests","bench","v22_revision_prefixes.jl"))
const T = TddESCat
const F = T.FiniteTransports
const D = T.GeneratedReads
const G = T.GeneratedRoutes
const N = T.NativeActionCategory
const R = T.RevisionTrials
const RP = RevisionPrefixes

function supports(frame)
    s = Dict{Int,Vector{F.Point}}()
    for y in axes(frame,1), x in axes(frame,2)
        k = Int(frame[y,x])
        push!(get!(Vector{F.Point},s,k),(x-1,y-1))
    end
    s
end

function known(memory, s, cmd, programs)
    outcomes = Dict{Int,Any}()
    for (k,points) in s
        samples = get(memory,(cmd,k),nothing)
        isnothing(samples) && continue
        model = F.fit(samples)
        status, result = model.status == :finite ? F.advance(model,points,programs) : (model.status,nothing)
        answer = isnothing(result) ? nothing : sort([(y,x) for (x,y) in result])
        carriers = [(c.axis,c.size,c.step,c.first,c.last) for c in model.carriers]
        outcomes[k] = (;status=String(status),answer,carriers,samples=length(samples),model.constraints)
    end
    outcomes
end

function prepare(d,book,groups,index,menu,remaining,cmd)
    plan = RP.prospect(d,book,groups,index,menu,remaining)
    selection = RP.dispatch(d,plan,cmd)
    choice = selection.selected
    row = isnothing(plan) ? nothing : only_or_none([a for a in plan.predictions if a.command==cmd])
    # A different policy choice never receives this action's payment.
    # Score only the consensus commitment that was made for the common command.
    edits = isnothing(row) ? nothing : sort!(collect(R.endpoints(d.frame,row.forecast)),by=first)
    cells = isnothing(edits) ? nothing : [(i-1,v) for (i,v) in edits]
    id = isnothing(row) ? nothing : row.prediction
    issue = choice == cmd ? selection.issue : nothing
    (;choice,cells,id),issue
end
only_or_none(v) = isempty(v) ? nothing : only(v)
frame(s,h,w) = permutedims(reshape(hex2bytes(s),w,h))

function reply(x)
    println(JSON.json(x))
    flush(stdout)
end

# The service receipt seals the discrete commitments. The outer client
# separately seals the complete JSON stream, including ranking scores.
ballot_key(x)=T.semantic_hash((x.before,x.panel,x.selected,x.baseline,x.served,x.changed,x.queries,
    x.order.choice.question,x.order.served,x.order.round,x.order.ranking_ready))
function arbitrate(q,d,service)
    baseline=Tuple(Int.(q["base"]))::F.Command
    mask=Int(q["mask"])
    @assert mask & (1<<first(baseline)) != 0
    offers=NamedTuple[]
    queries=NamedTuple[]
    if !isnothing(q["probe"])
        p=q["probe"]
        cmd=Tuple(Int.(p["command"]))::F.Command
        @assert D.legal(cmd) && (mask & (1<<first(cmd))) != 0
        label=Int(p["fibre"])
        @assert label in d.frame
        alternatives=String.(p["answers"])
        @assert length(alternatives)>=2 && allunique(alternatives)
        scope=(String(q["panel"]),label,cmd,alternatives)
        definition=T.semantic_hash(scope)
        identity=("finite_relation",label,cmd,definition)
        for answer in alternatives
            query_ref=T.semantic_hash((d.before,definition,answer))
            push!(queries,(;query_ref,definition,answer,label,holds=true,command=cmd))
        end
        push!(offers,(;action=G.action(cmd),identity,definition,reason="test_constructed_effect_output"))
    end
    ar=T.task_arbitration((;action=G.action(baseline),reason="coverage"),nothing,nothing,nothing,nothing;
        program=false,conditional=false,continuing_contact=false,object_probes=false,
        open_questions=Tuple(offers),compatible_service_votes=true,source_routes=true,service)
    selected=T.action_key(ar.choice.action)
    @assert selected==baseline || (!isempty(offers) && selected==first(queries).command)
    forecasts=isempty(queries) || first(queries).command!=selected ? () : ((;claims=queries),)
    contracts=T.freeze_question_contracts(ar,(;action=ar.choice.action,forecasts),d.before,(),nothing)
    test=filter(c->c.reason=="test_constructed_effect_output",contracts)
    if !isempty(test)
        @assert length(test)==1 && length(only(test).queries)==length(queries)
    else
        @assert selected==baseline
    end
    order=(;ar.choice,ar.round,ar.ready,ar.ranking_ready,ar.served,ar.blocked,ar.endpoint_blocked,
        ar.control_blocked,ar.repair_blocked,ar.repair_bindings,ar.program_binding_offers,
        ar.scientific_readers,ar.retired_controls,contracts,ar.candidates)
    data=(;before=d.before,panel=q["panel"],selected,baseline,order,queries,
          served=!isempty(test),changed=baseline!=selected)
    (;data,seal=ballot_key(data))
end

function settle_round!(service,ballot,cmd,d,n,frames,continuous)
    x=ballot.data
    @assert ballot_key(x)==ballot.seal && cmd==x.selected && x.before==d.before
    checks=NamedTuple[]
    if x.served && continuous
        next=supports(last(frames))
        for r in x.queries
            @assert r.command==cmd
            image=sort([(b,a) for (a,b) in get(next,r.label,F.Point[])])
            observed=T.semantic_hash(image)
            status=observed==r.answer ? :supported : :refuted
            push!(checks,(;r.query_ref,status,observed))
        end
    end
    receipt=Dict("action"=>G.action(cmd),"completion"=>"confirmed","event_id"=>"public/"*string(n),
        "before_ref"=>d.before)
    result=T.settle_service!(service,x.order,receipt;checks)
    valid=!isempty(checks)
    if valid
        @assert any(q->q.status==:resolved && q.reason==:constructed_output_observed,result.questions)
    end
    (;ballot.seal,checks,valid,result.questions)
end

function run(contract)
    reply((;ready=true,versions=contract["versions"],program=contract["program"]))
    memory = Dict{Tuple{F.Command,Int},Vector{F.Trial}}()
    programs = Dict{Int,F.Normalizer}()
    d, book, index = D.History(), G.Memory(), T.DependencyIndex()
    groups = Dict{String,Union{Nothing,String}}()
    s = Dict{Int,Vector{F.Point}}()
    cmd = service = ballot = nothing
    issue = nothing
    n = 0
    begun = false
    for line in eachline(stdin)
        q = JSON.parse(line)
        op = q["op"]
        if op=="end"
            @assert isnothing(cmd) && isnothing(ballot)
            reply((;closed=n))
            return
        elseif op=="start"
            @assert isnothing(cmd) && !begun
            empty!(memory)
            empty!(programs)
            empty!(groups)
            book, index = G.Memory(), T.DependencyIndex()
            D.begin!(d,"public/"*string(n),frame(q["data"],q["height"],q["width"]))
            G.align!(book,d.anchor)
            s = supports(d.frame)
            begun = true
            service=T.ServiceRound()
            reply((;started=true))
        elseif op=="propose"
            @assert isnothing(ballot) && isnothing(cmd) && begun && q["event"]==n+1
            ballot=arbitrate(q,d,service)
            reply(ballot)
        elseif op=="finish"
            @assert isnothing(ballot) && isnothing(cmd) && begun
            begun=false
            reply((;closed=n))
        elseif op=="select"
            @assert isnothing(cmd) && begun
            n += 1
            cmd = Tuple(Int.(q["command"]))
            isnothing(ballot) || @assert ballot.data.selected==cmd && ballot.seal==q["seal"]
            mask = Int(q["mask"])
            @assert !iszero(mask & (1<<first(cmd))) && q["event"]==n
            t = time_ns()
            special = first(cmd)==7 ? nothing : known(memory,s,cmd,programs)
            u = time_ns()
            production, issue = first(cmd)==7 ? (nothing,nothing) :
                prepare(d,book,groups,index,mask,Int(q["remaining"]),cmd)
            v = time_ns()
            reply((;event=n,special,production,known_ns=u-t,production_ns=v-u))
        elseif op=="pay"
            @assert !isnothing(cmd) && q["event"]==n
            h,w = size(d.frame)
            used = false
            answer = nothing
            frames = [frame(raw,h,w) for raw in q["frames"]]
            outcome=isnothing(ballot) ? nothing : settle_round!(service,ballot,cmd,d,n,frames,q["continuous"])
            ballot=nothing
            t = u = v = time_ns()
            if q["continuous"]
                @assert first(cmd)!=7
                event = "public/"*string(n)
                next = supports(last(frames))
                for (k,points) in s
                    row = F.Trial(event,cmd,(h,w),k,points,get(next,k,F.Point[]))
                    push!(get!(Vector{F.Trial},memory,(cmd,k)),row)
                end
                s = next
                u = time_ns()
                delta = T.AdjacentEffects.action_frame_diff(event,d.before,cmd,d.frame,frames)
                groups[event] = all(isempty,delta.windows) ? nothing : event
                if !isnothing(issue)
                    settled = RP.receipt!(d,book,groups,index,event,issue,cmd,frames)
                    used = true
                    prediction = settled.revision.prediction
                    answer = isnothing(prediction) ? nothing : prediction.status
                end
                D.advance!(d,delta)
                book.last = event
                v = time_ns()
            else
                begun = false
            end
            cmd = issue = nothing
            reply((;event=n,used,answer,outcome,known_ns=u-t,production_ns=v-u))
        else
            error("invalid control request")
        end
    end
    error("unterminated control stream")
end
identity_contract = N.contract()
N.with_backend(identity_contract) do
    run(identity_contract)
end
end
