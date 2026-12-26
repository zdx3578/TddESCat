# Historical, fixed-action differential only. Open the following observation
# after issuing the question. Equal-score alternatives are test controls.
using TddESCat
const T=TddESCat
const V=T.V22Transfer

function questions(state,current,grid,before,cmd,alternatives)
    V.refresh!(state,(),current,before)
    Base.ScopedValues.with(V.ACTIVE=>state) do
        route=(;commands=alternatives,scores=fill((0,0),length(alternatives)),target=(),changed=false)
        plan=V.propose(grid,route,nothing)
        proposal=isnothing(plan) ? nothing : merge(plan,(;issued=cmd==plan.proposal,base=true))
        q=V.questions(state,grid,cmd)
        # Also supports the pre-GAP control implementation, for a direct
        # comparison with the exact same input at a pinned earlier commit.
        trials=q isa AbstractVector ? q : q.trials
        (;before,cmd,proposal,trials)
    end
end

function compare(sources,stream,output)
    pins=T.parse_json(read(joinpath(sources,"seal.json"),String))["packets"]
    result=NamedTuple[]
    game=before=""
    grid=state=nothing
    current=NamedTuple[]
    while !eof(stream)
        question=T.parse_json(readline(stream))
        target=question["game"]
        cmd=Tuple(question["command"])
        if target!=game
            game=target
            empty!(current)
            before=""
            path=joinpath(sources,game*"-sealed.json")
            state=V.Session(V.load_prior(path,pins[game]["sealed"],game))
        end
        if !iszero(first(cmd))
            isempty(before) && error("Missing initial target observation")
            alternatives=V.Command[Tuple(c) for c in question["alternatives"]]
            push!(result,questions(state,current,grid,before,cmd,alternatives))
        end
        receipt=T.parse_json(readline(stream))
        event=receipt["event"]
        frame=T.matrix_frame(receipt["frame"])
        if receipt["continuous"]
            push!(current,(;before,event,command=cmd,original=grid,result=frame))
        else
            empty!(current)
        end
        before=event
        grid=frame
    end
    T.atomic_json(output,result)
end

T.NativeActionCategory.with_backend(T.NativeActionCategory.contract()) do
    open(ARGS[2]) do stream
        compare(ARGS[1],stream,ARGS[3])
    end
end
