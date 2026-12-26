# Only the harness sees game labels. Native role fitting receives the command
# actually issued and the already confirmed, continuous public prefix.
using TddESCat
const T=TddESCat
const V=T.V22Transfer

function seal(output,targets)
    history=V.History()
    previous=""
    current=""
    frame=nothing
    seen=Set{String}()
    games=String[]
    records=Dict{String,Vector{NamedTuple}}()
    for text in eachline(stdin)
        r=T.parse_json(text)
        game=r["game"]
        if game!=current
            haskey(records,game) && error("Interleaved source games")
            current=game
            push!(games,game)
            history=V.History()
            records[game]=history.atoms
            empty!(seen)
            previous=""
            frame=nothing
        end
        event=r["event"]
        event ∉ seen && !isempty(event) || error("Repeated source evidence")
        push!(seen,event)
        command=Tuple(r["command"])
        isempty(previous) && command!=(0,-1,-1) && error("Missing source reset")
        response=T.matrix_frame(r["frame"])
        if r["continuous"]===true
            !isnothing(frame) && 1<=first(command)<=6 && size(frame)==size(response) ||
                error("Unbound transfer evidence")
            V.advance!(history,frame,response,previous,event,command)
        else
            r["continuous"]===false || error("Invalid source boundary")
            V.cut!(history)
        end
        previous=event
        frame=response
    end
    !isempty(games) && !isempty(targets) && allunique(targets) || error("Missing training or target domain")
    plans=Dict(target=>V.seal(target,games,records;arm="sealed") for target in targets)
    T.atomic_json(output,(;games,records,plans))
end

T.NativeActionCategory.with_backend(T.NativeActionCategory.contract()) do
    seal(ARGS[1],ARGS[2:end])
end
