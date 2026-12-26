# Rerun the single native owner of transfer on the signed historical route.
# No response or earlier transfer answer is part of the current question.
using TddESCat
const T=TddESCat
const V=T.V22Transfer

function inputs(raw)
    bindings=[(;status=Symbol(b["status"]),held=Tuple.(b["held"])) for b in raw["bindings"]]
    sweeps=[(;axis=Tuple(d)) for d in raw["axes"]]
    h=raw["heading"]
    heading=isnothing(h) ? nothing :
        (;origin=Tuple(h["origin"]),step=Tuple(h["step"]),output=Tuple.(h["output"]))
    programs=(;bindings,sweeps,heading,exterior=raw["exterior"] ? true : nothing)
    trace=(;removed=Tuple.(raw["removed"]),programs)
    prediction=(;quotient=(;held=Tuple.(raw["held"])))
    domain=raw["visible"]
    registration=isnothing(domain) ? nothing :
        (;mode=:visible,source=domain["source"],shift=Tuple(domain["shift"]),
          visibility=[(;common=c["common"],entered=c["entered"]) for c in domain["visibility"]])
    original=(;expects_empty=raw["empty"])
    base=Set(V.Edit[Tuple(e) for e in raw["base"]])
    (;generated=(;trace,prediction),registration,original,base)
end

function answer(state,cmd,frame,trials,raw,seal)
    (;generated,registration,original,base)=inputs(raw)
    r=V.resolve(trials,original,base,generated,registration,frame)
    program=V.digest((seal,state.archived,state.table))
    (;version=2,library=seal,program,before=state.before,command=cmd,arm=state.prior.contract["arm"],
      active=V.digest(state.events),archived=state.archived,levels=state.table,trials,
      r.reasons,r.items,r.extra,prior=V.digest(sort!(collect(base))),reads=sort!(r.reads))
end

function decide(state,frame,q,seal)
    cmd=Tuple(q["command"])
    commands=V.Command[Tuple(c) for c in q["commands"]]
    route=(;commands,scores=Tuple.(q["scores"]),changed=q["changed"],target=q["target"])
    plan=V.propose(frame,route,q["coverage"])
    probe=isnothing(plan) ? nothing : merge(plan,(;issued=plan.proposal==cmd,base=q["base_owner"]))
    trials=V.issued_trials(state,frame,cmd)
    issued=merge(answer(state,cmd,frame,trials,q["primary"],seal),(;probe))
    other=q["alternate"]
    alternate=isnothing(other) ? nothing : answer(state,cmd,frame,trials,other,seal)
    (;issued,alternate)
end

function replay(stream,prior,seal;freeze=decide,pay=false)
    state=V.Session(prior)
    before=""
    frame=nothing
    level=-1
    current=NamedTuple[]
    archive=Dict{NTuple{3,Int},Vector{NamedTuple}}()
    output=NamedTuple[]
    while !eof(stream)
        q=T.parse_json(readline(stream))
        cmd=Tuple(q["command"])
        if haskey(q,"primary")
            isempty(before) && error("No signed predecessor")
            earlier=NamedTuple[]
            if prior.contract["arm"]=="sealed"
                for k in sort!(collect(keys(archive)))
                    k[1]<level && append!(earlier,archive[k])
                end
            end
            V.refresh!(state,earlier,current,before)
            result=Base.ScopedValues.with(V.ACTIVE=>state) do
                freeze(state,frame,q,seal)
            end
            push!(output,result)
        end
        # The image for this command becomes readable only here.
        receipt=T.parse_json(readline(stream))
        event=receipt["event"]
        result=T.matrix_frame(receipt["frame"])
        if pay && haskey(q,"primary")
            paid=T.transport_settlement(last(output).issued,[result],receipt["continuous"])
            output[end]=merge(last(output),(;paid))
        end
        if receipt["continuous"]
            row=(;before,event,command=cmd,original=frame,result)
            push!(current,row)
            push!(get!(Vector{NamedTuple},archive,(level,size(frame)...)),row)
        else
            empty!(current)
        end
        frame=result
        before=event
        level=receipt["level"]
    end
    output
end

if abspath(PROGRAM_FILE)==@__FILE__
    T.NativeActionCategory.with_backend(T.NativeActionCategory.contract()) do
        packet,seal,game,path,result=ARGS
        prior=V.load_prior(packet,seal,game)
        records=open(path) do stream
            replay(stream,prior,seal)
        end
        T.atomic_json(result,records)
    end
end
