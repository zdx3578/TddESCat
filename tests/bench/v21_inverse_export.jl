# Export only learned bindings and their finite preimages. The independent
# CAP and SDK programs never enter the solver's process or read its state.
using TddESCat, JSON, SHA
const T=TddESCat
const G=T.CommonControl
const A=T.AdjacentEffects
include("v21_common_history.jl")

function export_stage(history,reference,public_plan)
    model=A.common_model(history,reference,last(history.events).menu)
    q=only(G.goals(history,model,reference))
    moves=getproperty.(model.maps,:move)
    inverse=invperm.(moves)
    search=G.inverse_search(model,q;keep_graph=true)
    graph=search.graph
    graph.complete || error("incomplete domain")
    @assert public_plan.path==search.path && public_plan.moves==moves
    @assert public_plan.question.start==q.start && public_plan.question.targets==q.targets
    joint=[(;state,distance=graph.distance[i],count=string(graph.counts[i]),
        edges=[(k,graph.states[j]) for (k,j) in graph.edges[i]]) for (i,state) in pairs(graph.states)]
    partial=NamedTuple[]
    for t in G.role_targets(q)
        entry=G.first_arrivals(moves,inverse,q,t)
        stable=G.stable_path(graph,graph.index[q.start],t)
        held=G.reverse_layers(moves,inverse,q;hold=(t,))
        @assert held.complete
        holding=[(;state,distance=held.distance[i]) for (i,state) in pairs(held.states)]
        reach=[(;state,distance=G.first_arrivals(moves,inverse,merge(q,(;start=state)),t).distance)
            for state in graph.states]
        push!(partial,(;t.role,t.site,first=entry.distance,stable,holding,reach))
    end
    view=G.hold_view!(history,model,q)
    policy=isnothing(view) ? nothing : view.cache.summary
    policy_states=isnothing(view) ? nothing : view.cache.domain.states
    policy_attributes=isnothing(view) ? nothing : view.cache.attributes
    (;q.start,q.targets,moves,search.path,search.baseline,search.count,joint,partial,policy,
        policy_states,policy_attributes)
end

function export_inverse(file,forecast,output)
    ispath(output) && error("immutable output")
    frozen=JSON.parse(read(forecast,String))
    @assert bytes2hex(open(sha256,file))==frozen.source
    stages=Dict{String,Any}()
    for (name,n) in (("initial",4),("joint",36))
        prefix=load_history(file,n)
        for bound in (false,true)
            key=bound ? name*"_rebound" : name
            reference=bound ? first(prefix.history.events).frame : prefix.frame
            stages[key]=export_stage(prefix.history,reference,frozen.stages[key])
        end
    end
    sha=bytes2hex(open(sha256,forecast))
    write(output,JSON.json((;forecast=sha,stages)))
    println(JSON.json((;forecast=sha,output=bytes2hex(open(sha256,output)),
        lengths=Dict(k=>length(v.joint) for (k,v) in stages))))
end

abspath(PROGRAM_FILE)==(@__FILE__) && export_inverse(ARGS...)
