# State labels and enabled operations belong to this particular pair of task
# domains. Measurement, probability and query preservation are separately
# checked by verify_control_map, which cannot be replaced by simulation.
const PLANNING_MECHANISM=DimensionDefinition(:planning_mechanism,:successor,"task-transition";
    comparison=:simulates,frame=:task,phase=:indexed,uses=(:plan,))

"""Compare complete intervention graphs after the declared observation and
command substitutions. A synthetic root asks separately about each input
state, so one successful input cannot hide another input's counterexample.
"""
function planning_mechanism_order(low,high,alpha,rho,labels;source)
    reads=Set{String}()
    work=0
    pending(reason)=(;truth=unknown_truth,reason,work,reads,comparison=nothing)
    isempty(source) && return pending(:missing_source)
    states=sort!(collect(low.states);by=repr)
    isempty(states) && return pending(:empty_scope)
    all(s->get(alpha,s,nothing) in high.states,states) || return pending(:missing_image)
    classes=sort!(collect(high.states);by=repr)
    Set(alpha[s] for s in states)==high.states || return pending(:uncovered_image)
    left=Dict(s=>i for (i,s) in pairs(states))
    right=Dict(c=>i for (i,c) in pairs(classes))
    # The source alphabet names a fibre by its first concrete input. The
    # target alphabet uses the quotient's own slots. Their bijection is
    # reconstructed from the witnessed state map on this exact domain.
    fibre=Dict{Any,Int}()
    for s in states
        get!(fibre,alpha[s],left[s])
    end
    commands=Dict{Any,Int}()
    observations=Dict{Any,Int}()
    pairs_map=Pair{String,String}["root"=>"root"]
    for c in classes
        push!(pairs_map,"fibre/$(fibre[c])"=>"class/$(right[c])")
    end
    function graph(model,origin)
        index=origin ? left : right
        vertices=origin ? states : classes
        output(s)=origin ? "fibre/$(fibre[alpha[s]])" : "class/$(right[s])"
        edges=[(;action=-left[s],output=output(origin ? s : alpha[s]),next=index[origin ? s : alpha[s]]) for s in states]
        nodes=NamedTuple[(;id=0,observation="root",terminal=false,enabled=getproperty.(edges,:action),transitions=edges)]
        for s in vertices
            c=origin ? alpha[s] : s
            haskey(model.observations,s) && !isempty(model.observations[s]) || return nothing
            visible=Int[]
            for o in model.observations[s]
                label=origin ? get(labels,o,nothing) : o
                unresolved_mapping_value(label) && return nothing
                push!(visible,get!(observations,label,length(observations)+1))
            end
            observation="visible/"*canonical_bytes(sort!(unique!(visible)))
            push!(pairs_map,observation=>observation)
            haskey(high.enabled,c) && haskey(model.enabled,s) || return nothing
            enabled=Int[]
            transitions=NamedTuple[]
            covered=Set()
            for op in sort!(collect(high.enabled[c]);by=repr)
                actions=origin ? get(rho,(s,op),nothing) : (op,)
                (isnothing(actions) || isempty(actions)) && return nothing
                action=get!(commands,op,length(commands)+1)
                push!(enabled,action)
                successors=Set{Int}()
                for a in actions
                    a in model.enabled[s] || return nothing
                    push!(covered,a)
                    scope=transition_view(model,s,a)
                    work+=1
                    union!(reads,scope.dependencies)
                    scope.domain==proven && scope.complete && !scope.failed && !isempty(scope.states) || return nothing
                    for target in scope.states
                        push!(successors,index[target])
                    end
                end
                for slot in sort!(collect(successors))
                    push!(transitions,(;action,output=output(vertices[slot]),next=slot))
                end
            end
            covered==model.enabled[s] || return nothing
            work+=1+length(transitions)
            push!(nodes,(;id=index[s],observation,terminal=isempty(enabled),enabled,transitions))
        end
        return simulation_value(PLANNING_MECHANISM,source*(origin ? "/finer" : "/coarser"),0,nodes;
            source,complete=true)
    end
    l=graph(low,true)
    isnothing(l) && return pending(:incomplete_fine_graph)
    r=graph(high,false)
    isnothing(r) && return pending(:incomplete_parent_graph)
    mapping=OrderMapping(l,r,unique!(pairs_map);source)
    comparison=compare_dimension_scopes(l,r;mapping,use=:plan)
    a,b=comparison.forward.truth,comparison.backward.truth
    truth=disproven in (a,b) ? disproven : a==b==proven ? proven : unknown_truth
    return (;truth,reason=comparison.relation,work,reads,comparison)
end
