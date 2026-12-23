# State interpretation over the original order of fold occurrences. Each
# step goes through the continuation of ExtensibleEffects.StateHandler.
using ExtensibleEffects
include("layers.jl")

function handle_layer(rows,deliver)
    function advance(i)
        request=effect(State() do state
            token=i==0 ? "." : rows[i]
            @assert state.position==i
            keys=token in (".","-") ? state.keys : union(state.keys,(token,))
            return i<n+1 ? (i+1,(;keys,position=i+1,events=[state.events;"F"*token])) : error("Overflow")
        end)
        i==n && return request
        return ExtensibleEffects.TypeClasses.flatmap(advance,request)
    end
    rows=reverse(rows)
    n=length(rows)
    start=(;keys=Set{String}(),position=0,events=String[])
    last,state=runhandlers(StateHandler(start),advance(0))
    @assert last==state.position==n+1
    deliver("state",state.keys,state.events)
end

each_layer(handle_layer,ARGS)
