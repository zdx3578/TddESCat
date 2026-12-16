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
            policy[i]=(;rank=0,action=nothing,children=Dict(),reads=[],v.belief)
            continue
        end
        e=choices[i]
        original=family_step(tasks,v.belief,e.action)
        !isnothing(original) && original.reads==e.reads && keys(original.branches)==keys(e.children) &&
            all(vertices[j].belief==original.branches[label] && ranks[j]<ranks[i] for (label,j) in e.children) ||
            error("Failed to reconstruct the common policy")
        policy[i]=(;rank=ranks[i],e.action,e.children,reads=sort!(collect(e.reads)),v.belief)
        append!(pending,values(e.children))
    end
    return (;status=:solved,policy,front,rank=ranks[1],complete=!missing,work=work.used)
end

# Return to the existing concrete cursor. Labels of the original worlds
# may constrain the proof, but cannot be used to route a real observation.
function restore_family_policy(model::PlanningModel{S,A,O},solution,roots,goal) where {S,A,O}
    nodes=Dict{Int,PolicyNode{S,A,O}}()
    for i in sort!(collect(keys(solution.policy));by=i->solution.policy[i].rank)
        rule=solution.policy[i]
        belief=Set{S}(s for (_,s) in rule.belief)
        children=Dict{O,PolicyNode{S,A,O}}()
        deps=Dict{String,String}()
        for (_,ref,version) in rule.reads
            get(model.versions,ref,nothing)==version || return nothing
            deps[ref]=version
        end
        if isnothing(rule.action)
            rule.rank==0 && issubset(belief,goal) && isempty(rule.children) || return nothing
        else
            view=observable_successors(model,belief,rule.action)
            view.complete && keys(view.branches)==keys(rule.children) &&
                Set(view.dependencies)==keys(deps) || return nothing
            for (label,j) in rule.children
                haskey(nodes,j) && nodes[j].belief==view.branches[label] && solution.policy[j].rank<rule.rank ||
                    return nothing
                children[label]=nodes[j]
                merge!(deps,nodes[j].dependencies)
            end
        end
        nodes[i]=PolicyNode{S,A,O}(belief,rule.action,children,deps)
    end
    root=nodes[1]
    root.belief==roots && finite_policy_certificate(model,root,roots,goal) || return nothing
    return root
end

"""Jointly plan across the original projected roots. Measure the need for
the first observation by solving again with its answers pooled, keeping
the physical command fixed. Only the unmasked, recertified tree can run."""
function family_control(model,roots,goal;max_work=10000)
    tasks=[(;model,roots=(s,),goal) for s in sort!(collect(roots);by=repr)]
    plan=solve_public_family(tasks;purpose=:control,mask=_ -> :unobserved,max_work)
    plan.status==:solved || return (;plan.status,plan.work,policy=nothing)
    policy=restore_family_policy(model,plan,roots,goal)
    isnothing(policy) && return (;status=:uncertified,plan.work,policy)
    return (;status=:solved,plan.rank,plan.work,plan.complete,plan.front,policy)
end

# Freeze each subtree once. Descendants precede parents, so an independent
# reader can replay the tree without trusting the recorded depth.
function family_tree(root)
    nodes=NamedTuple[]
    seen=IdDict{Any,Int}()
    function visit(node)
        haskey(seen,node) && return seen[node]
        branches=[(;label,child=visit(node.branches[label])) for label in sort!(collect(keys(node.branches));by=repr)]
        push!(nodes,(;belief=sort!(collect(node.belief);by=repr),node.action,branches,node.dependencies))
        return seen[node]=length(nodes)
    end
    isnothing(root) || visit(root)
    return nodes
end

# Retain the certified incumbent on an equal rank if calibrated weights
# are available. An incomplete search can never exclude an old solution.
function joint_goal_policy(model,roots,goal,incumbent;max_work=10000)
    start=time_ns()
    joint=family_control(model,roots,goal;max_work)
    old=incumbent.policy
    valid=!isnothing(old) && finite_policy_certificate(model,old,roots,goal)
    rank=isnothing(old) ? nothing : projected_rank(old)
    weighted=any(!isnothing(t.weights) for t in values(model.effects))
    certified=joint.status==:solved
    reason=!certified ? (valid ? :retained_after_failure : :no_certified_policy) :
        isnothing(old) ? :first_solution : !valid ? :invalid_incumbent :
        joint.rank<rank ? :shorter : joint.rank>rank ? :longer :
        weighted ? :retained_weighted_tie : :unweighted_tie
    chosen=reason in (:first_solution,:invalid_incumbent,:shorter,:unweighted_tie)
    outcome=(;scope=:declared_model,joint.status,joint.work,limit=max_work,weighted,reason,certified,
        feasible=certified || joint.status==:uncertified,prior=family_tree(old),prior_valid=valid,prior_rank=rank)
    if certified
        outcome=merge(outcome,(;joint.rank,joint.front,joint.complete,command=joint.policy.action,
            certified_tree=family_tree(joint.policy)))
    end
    evidence=merge(outcome,(;chosen,elapsed_ns=Int(time_ns()-start)))
    result=chosen ? merge(incumbent,(;status=joint.rank==0 ? "achieved" : "policy",joint.policy,joint.rank)) :
        valid || isnothing(old) ? incumbent : merge(incumbent,(status="incomplete",policy=nothing,rank=nothing))
    return merge(result,(;work=incumbent.work+joint.work,family=evidence))
end

# Record the attempt at the planning boundary. A rejected offer can never
# be reconstructed from the arbitration winner alone.
function register_family_search!(decision,goal,proof,family)
    projection=semantic_hash(proof)
    index=length(decision.family_searches)+1
    identity=(before=decision.family_before,goal=goal,projection=projection,index=index)
    task=semantic_hash(identity)
    decision.family_proofs[projection]=proof
    push!(decision.family_searches,task)
    push!(decision.discovery_obligations,(;kind=:family_control,identity...,task,family))
    return task
end

function freeze_family_searches!(record,decision,arb,policy)
    record["family_audit_version"]=1
    record["family_searches"]=decision.family_searches
    isempty(decision.family_searches) && return
    extra=Dict(k=>v for (k,v) in decision.family_proofs if !haskey(arb.planning_proofs,k))
    isempty(extra) || (record["family_proofs"]=extra)
    for (i,row) in pairs(decision.discovery_obligations)
        get(row,:kind,nothing)==:family_control || continue
        questions=sort!([p.question for p in arb.candidates if get(p,:family_task,nothing)==row.task])
        direct=!isnothing(policy) && get(policy,"family_task",nothing)==row.task
        selected=direct || arb.goal_ticket_question in questions
        ready=row.family.chosen || row.family.prior_valid
        stage=!ready ? :not_certified : selected ? :selected :
            isempty(questions) ? :not_nominated : :not_selected
        ready || isempty(questions) && !direct || error("An uncertified family was nominated")
        decision.discovery_obligations[i]=merge(row,(service=(;stage,questions,direct),))
    end
end
