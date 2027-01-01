# One question supplier on real prefixes. The learner sees no game name,
# prior archive, progress counter or outcome of an unissued command.
using TddESCat, TOML
const T=TddESCat
const N=T.NativeActionCategory
const R=T.RecursiveWholes
const D=T.GeneratedReads
const G=T.GeneratedRoutes
const Cmd=NTuple{3,Int}
const Contexts=Dict{String,Union{Nothing,String}}

function matrix(images)
    all(row->length(row)==64,images) && length(images)==64 || error("Incomplete public image")
    permutedims(reduce(hcat,Vector{UInt8}[UInt8.(row) for row in images]))
end

function reset_whole(event,image)
    d=D.begin!(D.History(),event,image)
    book=G.Memory()
    G.align!(book,event)
    (;d,book,index=T.DependencyIndex(),groups=Contexts(),service=T.ServiceRound())
end

function propose(state,entry)
    (;d,book,index,groups,service)=state
    before=d.before
    commands=Cmd[Tuple(c) for c in entry["commands"]]
    base=Tuple(entry["base"])::Cmd
    before==entry["before"] && base in commands && allunique(commands) || error("Invalid menu")
    snap=(;prefix=before,permissions=(;mode="full"),protection=(;remaining=entry["remaining"],))
    start=N.CHANNEL[].elapsed_ns
    trial=R.proposal(book,d,commands,(;offer=nothing),groups,snap,index.invalid)
    questions=isnothing(trial) ? () : (R.ballot(before,trial),)
    ar=T.task_arbitration((;action=G.action(base),reason="coverage"),nothing,nothing,nothing,nothing;
        program=false,conditional=false,continuing_contact=false,object_probes=false,
        open_questions=questions,compatible_service_votes=true,source_routes=true,service)
    command=T.action_key(ar.choice.action)
    command in commands || error("Undeclared command")
    contracts=T.freeze_question_contracts(ar,(;action=ar.choice.action),before,(),nothing)
    admission=R.admission(isnothing(trial) ? (;before) : (;before,whole_trial=trial),ar,contracts)
    arb=(;ar.choice,ar.round,ar.ready,ar.ranking_ready,ar.served,ar.blocked,ar.endpoint_blocked,
        ar.control_blocked,ar.repair_blocked,ar.repair_bindings,ar.program_binding_offers,
        ar.scientific_readers,ar.retired_controls,contracts)
    body=(;before,selected=command,reads=D.source_ids(d),whole_trial=trial,whole_admission=admission)
    order=(;body...,seal=T.semantic_hash(body))
    if isnothing(trial)
        command==base || error("Changed without offer")
    else
        admission.without==base || error("Changed baseline")
        R.check_admission(order,arb)
    end
    evidence=(;arb...,ar.candidates,source_replay=get(ar,:source_replay,nothing))
    payload=(;order,command,ar=evidence,native_ns=N.CHANNEL[].elapsed_ns-start)
    (;payload,arb,menu=unique(first.(commands)))
end

function receive(state,round,entry)
    (;d,book,index,groups,service)=state
    order=round.payload.order
    (;before,selected)=order
    before==d.before && Tuple(entry["echo"])==selected || error("Receipt for another order")
    event=entry["event"]
    frames=Matrix{UInt8}[matrix(img) for img in entry["frames"]]
    boundary=entry["boundary"]
    start=N.CHANNEL[].elapsed_ns
    delta=T.AdjacentEffects.action_frame_diff(event,before,selected,d.frame,frames;
        menu=round.menu,boundary=Symbol(boundary))
    continuous=boundary=="continuous"
    # One issuer and one input identity, including repeated images and clicks.
    groups[event]=continuous ? T.semantic_hash((size(d.frame),vec(d.frame),selected)) : nothing
    measured=isnothing(order.whole_trial) ? nothing :
        R.payment(order,event,d.frame,(;frames,),groups,boundary)
    payment=(;event,selected,whole_trial=measured)
    echo=Dict("action"=>G.action(selected),"completion"=>"confirmed","event_id"=>event,"before_ref"=>before)
    result=T.settle_service!(service,round.arb,echo;observations=(;search_experiment=payment))
    service_status=nothing
    if !isnothing(measured) && measured.served
        answer=only(p for p in result.questions if p.question==measured.question)
        service_status=string(answer.status)
        answer.status==(measured.status in ("supported","refuted") ? :resolved : :pending) ||
            error("Wrong question payment")
    end
    if continuous
        isnothing(measured) || R.retain!(index,book,order,payment)
        D.advance!(d,delta)
        book.last=event
    else
        state=reset_whole(event,last(frames))
    end
    state,(;payment,group=groups[event],service_status,native_ns=N.CHANNEL[].elapsed_ns-start)
end

function emit(x)
    println(T.JSON.json(x))
    flush(stdout)
end

function run_panel()
    TOML.parsefile(ARGS[1])["version"]==R.VERSION || error("Unknown interface")
    state=round=nothing
    emit((;status="ready",build=ARGS[2]))
    for line in eachline(stdin)
        request=T.parse_json(line)
        mode=request["kind"]
        if mode=="start"
            isnothing(state) && isnothing(round) || error("Previous game still open")
            emit((;versions=N.CHANNEL[].versions))
        elseif mode=="anchor"
            isnothing(round) || error("Reset across outstanding question")
            state=reset_whole(request["event"],matrix(request["image"]))
            emit((;status="observed"))
        elseif mode=="offer"
            !isnothing(state) && isnothing(round) || error("Missing prefix")
            round=propose(state,request)
            emit(round.payload)
        elseif mode=="pay"
            isnothing(round) && error("Unsolicited payment")
            state,paid=receive(state,round,request)
            round=nothing
            emit(paid)
        elseif mode=="end"
            !isnothing(state) && isnothing(round) || error("Unpaid order")
            state=nothing
            emit((;status="closed"))
        else
            error("Unknown request")
        end
    end
    isnothing(round) && isnothing(state) || error("Unclosed episode")
end

N.with_backend(N.contract()) do
    run_panel()
end
