include("LiftSuccessors.jl")
include("LiftTrajectories.jl")

# A lifted command is admissible only on the intersection of the
# per-state realizations of the abstract operation. A diagnostic command
# instead belongs to the common *public* intervention scope.
function lift_core_evidence(choices,core)
    common(ids)=reduce(intersect,(choices[s] for s in ids))
    inputs=[(;state,commands=sort!(collect(choices[state]);by=repr)) for state in core]
    deletion=[(;state,commands=sort!(collect(common(filter(!=(state),core)));by=repr))
        for state in core if length(core)>1]
    return (;core,inputs,deletion)
end

function lift_choice_identity(choices,states,source)
    return semantic_hash(parse_json(JSON.json((;source,
        choices=[(;s,actions=sort!(collect(choices[s]);by=repr)) for s in states]))))
end

function lift_obstruction_family(choices;limit=128,resume=nothing,source=nothing)
    states=sort!(collect(keys(choices));by=repr)
    # Assign ordinal indices so generic states need no total ordering.
    # Remove later states first as in the original single-core reduction.
    reverse_states=reverse(states)
    common(ids)=reduce(intersect,(choices[reverse_states[i]] for i in ids))
    inspect(ids)=isempty(common(ids)) ? :conflict : :solved
    identity=lift_choice_identity(choices,states,source)
    family=policy_core_family(inspect,eachindex(reverse_states);limit,resume,identity,retain=true,partition=!isnothing(source))
    cores=[lift_core_evidence(choices,reverse_states[reverse(c)]) for c in family.cores]
    return (;states,cores,family.status,family.examined,family.cursor,family.slices,identity)
end

function lift_response(model,state,action)
    support=observable_successors(model,[state],action)
    labels=collect(keys(support.branches))
    complete=support.complete && !isempty(labels) && !any(unresolved_mapping_value,labels)
    return (;state,complete,labels=sort!(labels;by=repr),reads=sort!(collect(support.dependencies)))
end

function lift_probe(model,family,action)
    support=[lift_response(model,s,action) for s in family.states]
    reads=sort!(unique([r for row in support for r in row.reads]))
    labels=sort!(unique([o for row in support for o in row.labels if !unresolved_mapping_value(o)]);by=repr)
    function branch(outcome)
        survivors=[r.state for r in support if !r.complete || outcome in r.labels]
        remaining=findall(c->issubset(c.core,survivors),family.cores)
        return (;outcome,survivors,remaining)
    end
    branches=branch.(labels)
    # Missing rows are compatible with *all* outcomes, including one never
    # seen. Missing replies leave the original obligation intact. Never
    # turn partial enumeration into a guarantee or a permission to act.
    closed=family.status==:closed && all(r->r.complete,support) && !isempty(branches)
    n=length(family.cores)
    worst=closed ? maximum(b->length(b.remaining),branches) : nothing
    best=closed ? minimum(b->length(b.remaining),branches) : nothing
    usable=closed && best<n && all(c->length(c.core)>1,family.cores)
    return (;action,support,reads,branches,worst,best,unread=n,usable)
end

function lift_probe_family(model,choices,token,interventions;limit=128,context=nothing)
    states=sort!(collect(keys(choices));by=repr)
    source=slot=resume=scope=nothing
    if !isnothing(context)
        slot=semantic_hash((;context.target,token,states))
        scope=merge(context.scope(),(trajectory_version=1,))
        source=semantic_hash(parse_json(JSON.json((;slot,scope))))
        prior=get(context.cursors,slot,nothing)
        if !isnothing(prior) && prior["body"]["identity"]==lift_choice_identity(choices,states,source)
            resume=prior
        end
    end
    family=lift_obstruction_family(choices;limit,resume,source)
    domains=[(;state,commands=sort!(collect(intersect(get(model.enabled,state,empty(choices[state])),
            get(interventions,state,empty(choices[state]))));by=repr)) for state in family.states]
    common=reduce(intersect,(Set(x.commands) for x in domains))
    probes=[lift_probe(model,family,a) for a in sort!(collect(common);by=repr)]
    # Keep open and non-distinguishing actions in the audit census.
    if isnothing(context)
        sort!(probes;by=p->(!p.usable,something(p.worst,typemax(Int)),length(p.reads),repr(p.action)))
    else
        probes=assess_lift_successors(model,family,probes,scope.proof,scope.prefix)
        sort!(probes;by=lift_probe_order,alg=Base.Sort.MergeSort)
    end
    inputs=[(;state,commands=sort!(collect(choices[state]);by=repr)) for state in family.states]
    result=(;version=1,token,inputs,domains,family.status,family.examined,family.cores,probes)
    isnothing(context) && return result
    search=(;slot,limit,family.slices,family.cursor,family.identity)
    ready=merge(result,(;version=2,scope,search))
    future=future_lift_distinctions(model,family,interventions,probes,scope)
    return isnothing(future) ? ready : merge(ready,(trajectory=future,))
end

# A proposal is speculative until the command is confirmed. The exact
# continuation from the frozen ticket, including a completed search, is
# committed on the same receipt as the other projection observations.
function settle_lift_searches!(memory,obligations)
    for row in obligations
        gap=response_field(row,:gap)
        response_field(gap,:reason)=="joint_lift_conflict" || continue
        query=response_field(gap,:query)
        search=response_field(query,:search)
        isnothing(search) && continue
        slot=response_field(search,:slot)
        cursor=response_field(search,:cursor)
        if isnothing(cursor)
            delete!(memory.lift_cursors,slot)
        else
            cursor["seal"]==semantic_hash(cursor["body"]) &&
                cursor["body"]["identity"]==response_field(search,:identity) ||
                error("Unbound pending lift search")
            memory.lift_cursors[slot]=deepcopy(cursor)
        end
    end
end


# Bind the discharged task separately from the actually dispatched
# command. Preparation can take several receipts and must keep this ID.
function lift_experiments(problem)
    routes=get(problem,:trajectory,nothing)
    any(p->p.usable,problem.probes) || !isnothing(routes) && routes.status==:separable || return NamedTuple[]
    digest=semantic_hash(parse_json(JSON.json(problem)))
    origin=[r.state for r in problem.inputs]
    length(origin)>2 || error("Joint probe needs a group")
    function witness(p,route=nothing)
        members=isnothing(route) ? origin : route.states
        cores=[r.core for r in (isnothing(route) ? problem.cores : route.cores)]
        marker=Dict{String,Any}("version"=>problem.version,"problem"=>digest,"members"=>members,
            "cores"=>cores,"action"=>p.action,"worst"=>p.worst,"best"=>p.best,"unread"=>p.unread)
        if problem.version>=2
            marker["after"]=parse_json(JSON.json(p.after))
            marker["versions"]=copy(problem.scope.proof.versions)
        end
        if !isnothing(route)
            marker["route"]=route.index
            marker["trail"]=parse_json(JSON.json([problem.scope.prefix;route.path]))
            marker["origin"]=origin
        end
        return (;state=members[1],other=members[2],p.action,p.support,lift_probe=marker)
    end
    isnothing(routes) && return [witness(p) for p in problem.probes if p.usable]
    candidates=[(;route,p) for route in routes.tested for p in route.probes if p.usable]
    sort!(candidates;by=c->future_lift_order(c.route,c.p),alg=Base.Sort.MergeSort)
    return [witness(c.p,c.route) for c in candidates]
end

function matching_lift_outcomes(support,comparisons)
    length(support)==length(comparisons) && all(zip(support,comparisons)) do (old,row)
        old.complete && row["complete"] && old.state==row["state"] && old.reads==row["reads"] &&
            Set(old.labels)==Set(semantic_hash(s) for s in row["successors"])
    end
end

function settle_lift_probe(probe,comparisons,verdicts,direct;successor=nothing)
    members=probe["members"]
    length(members)==length(comparisons)==length(verdicts)==length(direct) &&
        members==[r["state"] for r in comparisons] || error("Joint experiment changed its members")
    survivors=[s for (s,v) in zip(members,verdicts) if v!="counterexample"]
    rejected=findall(==("counterexample"),verdicts)
    unexplained=isempty(survivors)
    unread="unknown" in verdicts
    # A reply outside the whole family reopens the task. No member
    # surviving does not prove that a common command now exists.
    remaining=unexplained ? collect(eachindex(probe["cores"])) : findall(c->issubset(c,survivors),probe["cores"])
    resolved=!unread && !unexplained && !isempty(rejected) && isempty(remaining)
    result=Dict{String,Any}("problem"=>probe["problem"],"direct"=>direct,"unexplained"=>unexplained,
        "survivors"=>survivors,"remaining"=>remaining,"unread"=>unread,"resolved"=>resolved)
    if get(probe,"version",1)>=2
        after=probe["after"]
        branch=if !unexplained && !unread && !isnothing(successor)
            label=semantic_hash(successor)
            only(b for b in after["branches"] if b["mask"]==7 && b["labels"]==[label])
        end
        if !isnothing(branch)
            branch["survivors"]==survivors && branch["remaining"]==remaining ||
                error("Different joint survivors after dispatch")
        end
        cell=isnothing(branch) ? nothing : after["cells"][branch["cell"]]
        result["continuation"]=isnothing(cell) ? nothing : Dict("cell"=>branch["cell"],
            "status"=>cell["status"],"rank"=>cell["rank"],"conflicts"=>cell["conflicts"],
            "successors"=>cell["states"],"first"=>isempty(cell["tree"]) ? nothing : last(cell["tree"])["action"])
        result["control_achieved"]=nothing
    end
    return result
end

# A pair-derived feature can leave another refuted interpretation in the
# same cell. Publish it for reuse only if every rejection supports it.
function common_abstraction_separator(rows,verdicts)
    rejected=findall(==("counterexample"),verdicts)
    isempty(rejected) && return nothing
    feature=abstraction_separator((first(rows),rows[first(rejected)]))
    isnothing(feature) && return nothing
    # Verify the proposed split once per member, including each
    # survivor. The first pair alone does not license generalization.
    for (row,v) in zip(rows,verdicts)
        matches=if feature["kind"]=="history_suffix"
            a=row["history"]
            last(a,min(length(a),feature["width"]))==feature["value"]
        elseif feature["kind"]=="legal_actions"
            row["source_actions"]==feature["value"]
        else
            collect(get(row["public_roles"],feature["role"],()))==feature["value"]
        end
        matches==(v=="compatible") || return nothing
    end
    return feature
end
