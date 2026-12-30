module WaitingBranch
using TddESCat
const T=TddESCat
const G=T.GeneratedRoutes
const A=T.AdjacentEffects
const D=T.GeneratedReads
const N=T.NativeActionCategory

function observation(row)
    frames=[permutedims(reshape(hex2bytes(frame),64,64)) for frame in row["frames"]]
    T.PublicObservation("anonymous","episode",frames,row["state"],row["levels"],row["win"],
        G.action(Tuple(Int.(row["command"]))),Int.(row["menu"]),row["reset"])
end

function emit(value)
    println(T.JSON.json(value))
    flush(stdout)
end
take()=T.parse_json(readline())

function decide(book,d,obs,menu,remaining)
    N.begin_dispatch!()
    G.align!(book,d.anchor)
    commands=G.Command[Tuple(Int.(a)) for a in menu]
    forecasts=T.discovery_forecasts(d,obs,d.before,commands)
    needs=remaining>1 ? T.discovery_requirements(d,obs,d.before) : ()
    route=G.prepare(book,obs,d.before,commands,forecasts,needs,remaining;observations=d.samples)
    base=(;action=G.action(first(commands)),reason="coverage")
    run(offers)=T.task_arbitration(base,nothing,nothing,nothing,nothing;program=false,conditional=false,
        continuing_contact=false,object_probes=false,generated_offers=offers,compatible_service_votes=true,
        remaining_actions=remaining,source_routes=true)
    without=T.action_key(run(()).choice.action)
    without==first(commands) || error("Changed scheduled alternative")
    ar=run(route.offers)
    order=G.freeze(route,ar)
    selected=order.selected
    selected in commands || error("Closed command domain")
    isnothing(order.without) || order.without==without || error("Divergent deletion opponent")
    ballot=(;selected,without,changed=selected!=without)
    summary=(;before=d.before,anchor=d.anchor,route.offer,order.served,order.question,
        route.rebind,route.reads,route.joins,ballot)
    (;route,needs,forecasts,order,summary)
end

function advance!(d,obs,row)
    after=observation(row["response"])
    event=row["event"]
    key=T.action_key(after.action)
    if T.receipt_query_boundary(obs,after).history==:continuous
        D.advance!(d,A.action_frame_diff(event,d.before,key,last(obs.frames),after.frames))
    else
        D.begin!(d,event,last(after.frames))
    end
    after
end

function branch(book,origin,obs,initial,watch,payment,remaining)
    d=deepcopy(origin)
    paid=advance!(d,obs,payment)
    event=d.before
    earlier=(;event=Dict("event_id"=>origin.before),observation=obs)
    received=Dict("event_id"=>event,"before_ref"=>origin.before,"action"=>paid.action,"completion"=>"confirmed")
    actual=(;event=received,observation=paid)
    result=G.settle!(book,initial.order,earlier,actual)
    result.selected==watch.selected || error("Crossed first commands")
    guard=(;result.boundary,result.handoff,result.outside,result.progress,damage=length(result.damage))
    if result.boundary!="continuous" || isempty(payment["commands"])
        return (;guard,later=nothing,monitor=nothing)
    end
    next=decide(book,d,paid,payment["commands"],remaining-1)
    caller=watch.use.consumer
    slot=findfirst(r->r.command==caller,next.forecasts)
    predicted=if !isnothing(slot)
        next.forecasts[slot]
    elseif G.admissible(caller,paid)
        only(T.discovery_forecasts(d,paid,event,[caller]))
    else
        (;command=caller,before=event,reads=[watch.reads;event],effects=NamedTuple[])
    end
    check(withdrawn)=G.revisit_wait(watch,earlier,actual,predicted,remaining-1;
        ticket=payment["ticket"],withdrawn)
    outcome=check(Set{String}())
    one=check(Set([first(watch.refs)]))
    all=check(Set(watch.reads))
    one.status=="withdrawn" && all.status=="withdrawn" ||
        error("A missing source retained its continuation")
    old=next.order.offer
    holds=next.order.served && old.kind=="prepare" ? old.plan.holds : G.Clause[]
    carried=next.order.served && old.kind=="continue"
    preserves=if !outcome.ready
        false
    elseif isempty(holds)
        true
    else
        table=G.support_index([predicted]).by_point[1]
        G.protected_inputs(table,holds)
    end
    admitted=outcome.ready && (caller==next.order.selected || (!carried && preserves))
    selected=admitted ? caller : next.order.selected
    monitor=(;outcome,holds,carried,preserves,admitted,selected,single=one.status,complete=all.status)
    (;guard,later=next.summary,monitor)
end

function episode(initial)
    d=D.History()
    book=G.Memory()
    obs=observation(initial["initial"])
    D.begin!(d,initial["event"],last(obs.frames))
    for line in eachline(stdin)
        request=T.parse_json(line)
        haskey(request,"end") && return
        # Anchor to the neutral journal. Only a private copy receives the
        # hypothetical service and only after the selected first action is paid.
        n=Int(request["remaining"])
        choice=decide(book,d,obs,request["commands"],n)
        groups=Dict(s.event=>s.event for s in d.samples)
        watch=G.waiting(choice.route,choice.needs,last(obs.frames),d.samples,groups,choice.order.selected,n)
        emit((;choice.summary,watch))
        if !isnothing(watch)
            payment=take()
            haskey(payment,"abort") && return
            emit(branch(deepcopy(book),d,obs,choice,watch,payment,n))
        end
        neutral=take()
        haskey(neutral,"abort") && return
        T.action_key(G.action(Tuple(Int.(neutral["response"]["command"]))))==
            first(choice.route.menu) || error("Alternative action leaked into traversal")
        earlier=(;event=Dict("event_id"=>d.before),observation=obs)
        before=d.before
        obs=advance!(d,obs,neutral)
        selected=T.action_key(obs.action)
        forecasts=[r for r in choice.forecasts if r.command==selected]
        length(forecasts)==1 || error("No unique neutral forecast")
        order=(;version=3,before,selected,served=false,question=nothing,choice.route.offer,predictions=forecasts)
        received=Dict("event_id"=>d.before,"before_ref"=>before,"action"=>obs.action,"completion"=>"confirmed")
        receipt=G.settle!(book,order,earlier,(;event=received,observation=obs))
        emit((;d.before,d.anchor,receipt.boundary))
    end
end

function run()
    for line in eachline(stdin)
        episode(T.parse_json(line))
    end
end
N.with_backend(run,N.contract())
end
