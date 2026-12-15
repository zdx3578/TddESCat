# A belief contains pairs (world, current state). The world and its initial
# label are never recomputed from a successor. Only the observation can route
# the policy. This graph is a finite declared model, never a game simulator.
function family_actions(tasks,belief)
    sets=map(collect(belief)) do (i,s)
        task=tasks[i]
        available=get(task.model.enabled,s,())
        hasproperty(task,:commands) || return Set(available)
        return Set(a for (a,b) in task.commands if b in available)
    end
    return reduce(intersect,sets)
end

function family_step(tasks,belief,command)
    branches=Dict{Any,Set{Tuple{Int,Any}}}()
    reads=Set{Tuple{Int,String,String}}()
    for (i,s) in belief
        task=tasks[i]
        model=task.model
        action=hasproperty(task,:commands) ? task.commands[command] : command
        view=observable_successors(model,(s,),action)
        view.complete || return nothing
        for ref in view.dependencies
            haskey(model.versions,ref) || return nothing
            push!(reads,(i,ref,model.versions[ref]))
        end
        for (raw,targets) in view.branches
            label=get(task,:observe,identity)(raw)
            unresolved_mapping_value(label) && return nothing
            out=get!(Set{Tuple{Int,Any}},branches,label)
            union!(out,((i,t) for t in targets))
        end
    end
    return (;branches,reads)
end

"""Solve a family of finite models with a common public action and memory.
A fixed suffix constrains the experiment language. A masked first observation
is pooled only at the root, with the same action and the same possible worlds.
Ranks are shortest worst-case completion times in the supplied complete graph."""
function solve_public_family(tasks;purpose=:control,suffix=nothing,mask=nothing,max_work=10000)
    purpose in (:control,:identify,:locate) || throw(ArgumentError("Unknown family objective"))
    work=DiscoveryWork(max_work)
    blocked(status)=(;status,work=work.used,policy=nothing)
    (isempty(tasks) || any(t->isempty(t.roots),tasks)) && return blocked(:empty_domain)
    all(t->issubset(t.roots,t.model.states),tasks) || throw(ArgumentError("Root outside model"))
    if purpose==:identify && any(t->unresolved_mapping_value(t.label),tasks)
        return blocked(:incomplete)
    end
    function done(belief)
        purpose==:identify && return allequal(tasks[i].label for (i,s) in belief)
        purpose==:locate && return allequal(get(tasks[i],:locate,identity)(s) for (i,s) in belief)
        return all(s in tasks[i].goal for (i,s) in belief)
    end
    initial=Set{Tuple{Int,Any}}((i,s) for (i,t) in pairs(tasks) for s in t.roots)
    # Position is memory only for a registered experiment. Without a fixed
    # suffix a loop in the belief graph must not generate an infinite queue.
    keys_seen=Dict{Any,Int}()
    vertices=NamedTuple[]
    edges=Vector{NamedTuple}[]
    ranks=Dict{Int,Int}()
    function intern(belief,position)
        get!(keys_seen,(belief,position)) do
            push!(vertices,(;belief,position))
            push!(edges,NamedTuple[])
            length(vertices)
        end
    end
    intern(initial,0)
    missing=false
    for (index,v) in enumerate(vertices)
        if done(v.belief)
            ranks[index]=0
            continue
        end
        !isnothing(suffix) && v.position>=length(suffix) && continue
        commands=family_actions(tasks,v.belief)
        if !isnothing(suffix)
            intersect!(commands,[suffix[v.position+1]])
        end
        for action in sort!(collect(commands);by=repr)
            discovery_step!(work) || return blocked(:work_limit)
            step=family_step(tasks,v.belief,action)
            if isnothing(step)
                missing=true
                continue
            end
            position=isnothing(suffix) ? 0 : v.position+1
            children=Dict(label=>intern(step.branches[label],position)
                for label in sort!(collect(keys(step.branches));by=repr))
            masked=Int[]
            if index==1 && !isnothing(mask)
                pooled=Dict{Any,Set{Tuple{Int,Any}}}()
                for (label,states) in step.branches
                    coarse=mask(label)
                    unresolved_mapping_value(coarse) && return blocked(:incomplete)
                    union!(get!(Set{Tuple{Int,Any}},pooled,coarse),states)
                end
                masked=[intern(pooled[k],position) for k in sort!(collect(keys(pooled));by=repr)]
            end
            push!(edges[index],(;action,children,masked,step.reads))
        end
    end
    choices=Dict{Int,NamedTuple}()
    while true
        found=Dict{Int,Int}()
        for i in eachindex(vertices)
            haskey(ranks,i) && continue
            for e in edges[i]
                discovery_step!(work) || return blocked(:work_limit)
                all(j->haskey(ranks,j),values(e.children)) || continue
                found[i]=1+maximum(ranks[j] for j in values(e.children))
                choices[i]=e
                break
            end
        end
        isempty(found) && break
        merge!(ranks,found)
    end
    haskey(ranks,1) || return blocked(missing ? :incomplete : :no_policy_in_scope)
    function cost(nodes)
        isempty(nodes) && return nothing
        all(i->haskey(ranks,i),nodes) || return missing ? :unresolved : :infeasible
        return 1+maximum(ranks[i] for i in nodes)
    end
    front=map(edges[1]) do edge
        visible=cost(values(edge.children))
        hidden=cost(edge.masked)
        gain=missing || !(visible isa Int) ? nothing : hidden isa Int ? hidden-visible :
            hidden==:infeasible ? :enables_completion : nothing
        (;edge.action,visible,hidden,gain)
    end
    # Reconstruct on original scopes, including branches which were not
    # preferred in any individual task. Never output a local oracle action.
    pending=[1]
    policy=Dict{Int,NamedTuple}()
    for i in pending
        haskey(policy,i) && continue
        v=vertices[i]
        if ranks[i]==0
            done(v.belief) || error("Invalid public terminal")
            policy[i]=(;rank=0,action=nothing,children=Dict(),reads=[])
            continue
        end
        e=choices[i]
        original=family_step(tasks,v.belief,e.action)
        !isnothing(original) && original.reads==e.reads && keys(original.branches)==keys(e.children) &&
            all(vertices[j].belief==original.branches[label] && ranks[j]<ranks[i] for (label,j) in e.children) ||
            error("Failed to reconstruct the common policy")
        policy[i]=(;rank=ranks[i],e.action,e.children,reads=sort!(collect(e.reads)))
        append!(pending,values(e.children))
    end
    return (;status=:solved,policy,front,rank=ranks[1],complete=!missing,work=work.used)
end
