# Each arm and episode opens with an empty model. Only the client owns the SDK.
using TddESCat, TOML
include("v22_reverse_round.jl")
const T=TddESCat
const R=T.ReverseExperiments
const M=ReverseRound
const G=M.D
const N=T.NativeActionCategory
const Cmd=R.Cmd

function matrix(pixels)
    rows=Vector{UInt8}[UInt8.(row) for row in pixels]
    length(rows)==64 && all(r->length(r)==64,rows) || error("Wrong public extent")
    permutedims(reduce(hcat,rows))
end

function record(round)
    h=round.issued.plan.header
    p=round.issued.plan.payload
    order=round.issued.order
    selected=round.selected
    receipt=(;header=h,order,status="frozen")
    proof=(;receipt...,seal=T.semantic_hash(receipt))
    trace=(;command=selected,issue=proof,arbitration=round.evidence)
    isnothing(p) && return trace
    definitions=map(p.fit.rules) do r
        r.side==:revision && return (;id=r.key,mode="revision",r.status,r.command)
        (;id=r.key,mode=string(r.side),r.formula)
    end
    cases=isnothing(p.goals) ? nothing : p.goals.commands
    scores=G.legal(selected) ? p.ranking.tickets[selected] : nothing
    calibration=isnothing(scores) ? nothing :
        (;scores.data,sources=T.ScoreCalibration.record.(scores.inputs))
    graphs=[(;key,seal=round.issued.graphs[key].graph.seal) for key in sort!(collect(keys(round.issued.graphs)))]
    (;trace...,definitions,cases,calibration,graphs,conditions=p.ticket.data,
        domains=[(;r.seal,r.image,r.projection,r.arrows) for r in p.proofs])
end

function emit(x)
    println(T.JSON.json(x))
    flush(stdout)
end
function serve(arm)
    settings=TOML.parsefile(ARGS[1])
    build=ARGS[2]
    arms=Set(settings["study"]["arms"])
    ledger=history=round=service=nothing
    emit((;status="open",arm,versions=N.CHANNEL[].versions))
    for line in eachline(stdin)
        input=T.parse_json(line)
        mode=input["kind"]
        if mode=="begin"
            isnothing(round) && isnothing(ledger) || error("Episode already open")
            mask=Int(input["arm"])
            arm==mask && mask in arms || error("Unknown experimental arm")
            config=copy(settings["direction"])
            for (i,k) in enumerate(("numerical","goal","structural"))
                config[k]=isodd(mask>>(i-1))
            end
            ledger=R.Session(R.configuration(config))
            history=G.History()
            service=T.ServiceRound()
            emit((;status="started",options=R.flags(ledger.options)))
        elseif mode=="reset"
            isnothing(round) && !isnothing(ledger) || error("Reset across proposal")
            G.begin!(history,input["event"],matrix(input["image"]))
            service=T.ServiceRound()
            emit((;status="observed"))
        elseif mode=="offer"
            !isnothing(ledger) && isnothing(round) && history.before==input["before"] ||
                error("Crossed public prefixes")
            menu=Cmd[Tuple(c) for c in input["commands"]]
            baseline=Tuple(input["base"])::Cmd
            remaining=input["remaining"]::Int
            start=N.CHANNEL[].elapsed_ns
            round=M.offer(ledger,history,menu,baseline;service,build,remaining)
            emit((;record(round)...,native_ns=N.CHANNEL[].elapsed_ns-start))
        elseif mode=="pay"
            isnothing(round) && error("No pending occurrence")
            frames=Matrix{UInt8}[matrix(image) for image in input["frames"]]
            boundary=Symbol(input["boundary"])
            start=N.CHANNEL[].elapsed_ns
            result=M.receive(ledger,history,round,input["event"],Tuple(input["echo"]),frames;boundary)
            emit((;result,native_ns=N.CHANNEL[].elapsed_ns-start,remaining=length(service.remaining),version=ledger.model.version))
            round=nothing
        elseif mode=="end"
            !isnothing(ledger) && isnothing(round) || error("Incomplete experiment")
            emit((;status="closed",receipts=length(ledger.paid)))
            ledger=history=service=nothing
        elseif mode=="close"
            isnothing(round) && isnothing(ledger) || error("Unsettled arm")
            return
        else
            error("Unknown message")
        end
    end
    error("Unexpected EOF in trial arm")
end

emit((;status="ready",build=ARGS[2]))
for line in eachline(stdin)
    arm=T.parse_json(line)["open"]::Int
    N.with_backend(N.contract()) do
        serve(arm)
    end
    emit((;status="released"))
end
