# Load the unmodified function from the specified formal checkout.
const Pixel=Tuple{Int,Int}
include(joinpath(abspath(ARGS[1]),"julia","TddESCat","src","PermutationPlans.jl"))
numbers()=parse.(Int,split(readline()))
function evaluate()
    slots,controls,classes,instances,loss=numbers()
    sites=Pixel[Tuple(numbers()) for _ in 1:slots]
    laws=[(;sites,move=numbers()) for _ in 1:controls]
    targets=sites[numbers()]
    edges=[numbers() for _ in 1:controls]
    @assert all(length(row)==classes for row in edges)
    for index in 1:instances
        category,remaining,binding...=numbers()
        inverse=invperm(binding)
        start=sites[numbers()]
        function advance(action,extra)
            after=edges[inverse[action]][only(extra)]
            after==loss ? nothing : [after]
        end
        ordinary=shortest_slot_path(start,targets,laws;measured=true)
        held=shortest_slot_path(start,targets,laws;measured=true,context=(;initial=[category],advance))
        @assert ordinary.status=="reached"
        @assert remaining>=0 ? held.status=="reached" && length(held.path)==remaining :
            held.status in ("guard_pending","unreachable")
        for (purpose,result) in [("terminal",ordinary),("maintained",held)]
            println(join((index-1,purpose,result.status,result.states,result.expanded,result.generated,
                result.blocked,(result.path.-1)...)," "))
        end
    end
end
evaluate()
