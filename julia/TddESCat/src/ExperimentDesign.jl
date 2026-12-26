function distinguish_predictions(predictions; max_work=nothing)
    isnothing(max_work) || positive_integer(max_work) || throw(ArgumentError("Invalid experiment budget"))
    witnesses = []
    separated = 0
    work = 0
    for left in eachindex(predictions), right in left+1:length(predictions)
        first, second = predictions[left],predictions[right]
        queries = sort!(collect(intersect(keys(first),keys(second))))
        work == max_work && return (;witnesses,separated,complete=false,work)
        work += 1
        for key in queries
            work == max_work && return (;witnesses,separated,complete=false,work)
            work += 1
            a,b = first[key],second[key]
            (isnothing(a) || isnothing(b) || a === unknown_truth || b === unknown_truth) && continue
            isequal(a,b) && continue
            push!(witnesses,(;left,right,query=key,values=[a,b]))
            separated += 1
            break
        end
    end
    return (;witnesses,separated,complete=true,work)
end

literal_reader(p) = response_digest((;p.family,p.channel,p.operand,p.layout,p.reader))

"""Exact compatible model sets after each readable column.

Rows with an unclaimed value survive every symbol. State 0 denotes an
empty set. The first incoming arc fixes each nonempty state's number.
Keeping all arcs (including parallel arcs) preserves every possible word.
"""
function joint_survivor_graph(outputs, choices; max_states=4096, max_edges=65536, max_reads=1048576)
    isempty(outputs) && throw(ArgumentError("Empty model census"))
    current=[collect(eachindex(outputs))]
    paths=BigInt[1]
    layers=Vector{Vector{Int}}[]
    edges=reads=0
    for (column, symbols) in enumerate(choices)
        isempty(symbols) && throw(ArgumentError("Missing joint reader domain"))
        width=length(symbols)
        (length(current) <= (max_edges-edges) ÷ width &&
            sum(length,current) <= (max_reads-reads) ÷ width) || return nothing
        edges+=length(current)*width
        reads+=sum(length,current)*width
        destinations=Dict{Vector{Int},Int}()
        next=Vector{Int}[]
        counts=BigInt[]
        matrix=Vector{Int}[]
        for (i,live) in enumerate(current)
            arcs=zeros(Int,width)
            for (j,symbol) in enumerate(symbols)
                compatible=Int[]
                for id in live
                    value=outputs[id].values[column]
                    (isnothing(value) || value==symbol) && push!(compatible,id)
                end
                isempty(compatible) && continue
                target=get(destinations,compatible,0)
                if target==0
                    length(next)<max_states || return nothing
                    push!(next,compatible)
                    push!(counts,0)
                    target=length(next)
                    destinations[compatible]=target
                end
                arcs[j]=target
                counts[target]+=paths[i]
            end
            push!(matrix,arcs)
        end
        isempty(next) && throw(ArgumentError("Joint reader domain excluded the entire census"))
        push!(layers,matrix)
        current,paths=next,counts
    end
    return (;version=1,layers,terminals=current,paths_hex=string(sum(paths);base=16),edges,reads)
end

"""Partition the frozen model census by the outcomes a single receipt can distinguish."""
function joint_distinction_certificate(records,reader_contracts;before_ref,action,max_branches=4096,compact=false)
    isempty(records) && return nothing
    original=first(records)
    model_cases=map(r->literal_prediction_cases(r.request),records)
    any(isnothing,model_cases) && return nothing
    census=sort!(collect(keys(first(model_cases))))
    length(census)>=2 || return nothing
    evidence(r)=(r.before_ref,get(r,:cutoff,nothing),r.context,get(r.request.premise,:history,nothing))
    all(r->r.action==action && r.before_ref==before_ref && evidence(r)==evidence(original),records) &&
        all(cases->Set(keys(cases))==Set(census),model_cases) || return nothing
    readers=sort!(unique(r for cases in model_cases for ports in values(cases) for r in keys(ports) if haskey(reader_contracts,r)))
    isempty(readers) && return nothing
    contracts=[merge((;reader=r),reader_contracts[r]) for r in readers]
    domains=[Dict{String,Any}() for _ in readers]
    outputs=map(census) do model
        values=map(enumerate(readers)) do (i,reader)
            predictions=Dict{String,Any}()
            for cases in model_cases
                value=get(cases[model],reader,nothing)
                isnothing(value) || (predictions[response_digest(value.value)]=value.value)
            end
            # A deterministic model with conflicting declarations has no qualified joint outcome.
            length(predictions)>1 && return :inconsistent
            isempty(predictions) && return nothing
            merge!(domains[i],predictions)
            return only(keys(predictions))
        end
        (;model,values)
    end
    questions=sort!(unique(response_digest.(records)))
    domain=(;original.before_ref,cutoff=get(original,:cutoff,nothing),original.context,
        history=get(original.request.premise,:history,nothing),census)
    inputs=(;domain,action,readers=contracts,questions,outputs,unit=:excluded_models)
    any(row->:inconsistent in row.values,outputs) && return merge(inputs,(;status=:inconsistent_prediction,
        branches=NamedTuple[],guaranteed=nothing,conditional=nothing))
    # Group the complete predicted signatures first. Wildcards are never discarded.
    # If an outcome uses a value unknown to all models in a column, only wildcard
    # models survive it, a subset of those surviving a known value in that column.
    choices=[isempty(d) ? Nothing[nothing] : sort!(collect(keys(d))) for d in domains]
    if prod(big(length(v)) for v in choices)>max_branches
        graph=compact ? joint_survivor_graph(outputs,choices) : nothing
        isnothing(graph) && return merge(inputs,(;status=:branch_limit,
            branches=NamedTuple[],guaranteed=nothing,conditional=nothing))
        conditional=length(census)-maximum(length,graph.terminals)
        unread=any(c->!get(c,:required,false),contracts)
        return merge(inputs,(;status=:compared,branches=NamedTuple[],survivor_graph=graph,
            unread_models=unread ? census : String[],conditional,guaranteed=unread ? 0 : conditional))
    end
    branches=NamedTuple[]
    for values in Iterators.product(choices...)
        members=[r.model for r in outputs if all(isnothing(v) || v==x for (v,x) in zip(r.values,values))]
        isempty(members) || push!(branches,(;values,members))
    end
    conditional=length(census)-maximum(length(b.members) for b in branches)
    whole_unread=any(c->!get(c,:required,false),contracts)
    guaranteed=whole_unread ? 0 : conditional
    return merge(inputs,(;status=:compared,branches,unread_models=whole_unread ? census : String[],conditional,guaranteed))
end

"""Worst-case information for a single frozen, jointly readable command.

The exact log2 argument is persisted instead of a rounded floating score.
Absent an independently certified control partition, all model pairs
can still disagree on control. The resulting pair bound is conservative.
"""
function joint_read_bound(cert)
    isnothing(cert) && return nothing
    cert.status==:compared || return (;status=cert.status)
    census=cert.domain.census
    n=length(census)
    n==0 && return (;status=:empty_census)
    allunique(census) || error("Missing joint model identity")
    sizes=hasproperty(cert,:survivor_graph) ? length.(cert.survivor_graph.terminals) :
        [length(b.members) for b in cert.branches]
    !isempty(sizes) && all(k->0<k<=n,sizes) || error("No consistent joint answer")
    readable=maximum(sizes)
    unread=any(c->!c.required,cert.readers)
    cert.unread_models==(unread ? census : String[]) || error("Missing unread joint outcome")
    worst=unread ? n : readable
    (n-worst,n-readable)==(cert.guaranteed,cert.conditional) || error("Incorrect exclusion count")
    return (;status=:compared,population=n,worst,guaranteed=n-worst,readable,unread,
        worst_pairs_upper=binomial(worst,2),bits_log2=[n,worst],additional_commands=1)
end

function literal_prediction_cases(request)
    request.premise.comparison==:distinguish_concrete_effects && get(request,:window,nothing)==:final &&
        get(request,:phase,nothing)==-1 || return nothing
    cases=Dict{String,Dict{String,NamedTuple}}()
    for h in request.hypotheses
        h.scope in (:bound,:replicated) || return nothing
        model=response_digest((;h.mechanism,h.definition,h.scope,h.conditions))
        ports=Dict{String,NamedTuple}()
        for p in h.ports
            r=p.reader
            r.complete && isnothing(r.expected_rows) && !isnothing(p.operand) || continue
            p.family in (:pigment,:translation,:count,:measurement,:selection) || continue
            p.family in (:count,:measurement) && isnothing(r.numeric) && continue
            value=h.expected[p.channel]
            exact=p.family in (:translation,:selection) ?
                value isa Union{Tuple,AbstractVector} && length(value)==2 && all(strict_integer,value) : strict_integer(value)
            exact || continue
            key=literal_reader(p)
            haskey(ports,key) && return nothing
            ports[key]=(;p.family,p.channel,value)
        end
        existing=get!(cases,model,ports)
        existing===ports || response_digest(existing)==response_digest(ports) || return nothing
    end
    return cases
end

function bound_literal_plan(record)
    cases=literal_prediction_cases(record.request)
    (isnothing(cases) || length(cases)<2) && return nothing
    census=sort!(collect(keys(cases)))
    reference=first(census)
    shared=intersect((keys(cases[id]) for id in census)...)
    model_width=ndigits(length(census)-1;base=2)
    literals=NamedTuple[]
    for reader in sort!(collect(shared))
        predictions=[cases[id][reader] for id in census]
        values=Dict(response_digest(p.value)=>p.value for p in predictions)
        length(values)>1 || continue
        for stamp in sort!(collect(keys(values)))
            port=first(predictions)
            bit=model_width+length(literals)
            push!(literals,(;bit,reader,port.family,port.channel,value=values[stamp]))
        end
    end
    isempty(literals) && return nothing
    layout=(order=collect(0:(model_width+length(literals)-1)),style="balanced")
    bits=0:(model_width-1)
    rows=map(enumerate(census)) do (i,model)
        observed=[(p.bit,response_digest(cases[model][p.reader].value)==response_digest(p.value)) for p in literals]
        (;op="cube",literals=[bit_literals(bits,i-1);observed])
    end
    formula=factor_or(rows)
    target=(;op="cube",literals=bit_literals(bits,0))
    domain=(;kind="bound_effect_literal_count",record.before_ref,record.context,
        history=get(record.request.premise,:history,nothing),census,reference)
    return (;layout,formula,target,rows,literals,domain)
end

function count_measure(total,joint)
    exact(n,d)=iszero(d) ? nothing : begin
        value=BigInt(n)//BigInt(d)
        (string(numerator(value)),string(denominator(value)))
    end
    return (;total=exact(total,1),joint=exact(joint,1),conditional=exact(joint,total))
end

function count_bound_literal_rows(plan)
    rows=plan.rows
    unconditional=count_measure(length(rows),1)
    literals=map(plan.literals) do literal
        bit=literal.bit
        matches=[row.literals[bit+1][2] for row in rows]
        yes=count(identity,matches)
        (;bit,negative=count_measure(length(rows)-yes,first(matches) ? 0 : 1),
            positive=count_measure(yes,first(matches) ? 1 : 0))
    end
    return parse_json(JSON.json((;semiring="natural_count",unconditional,literals)))
end

function scored_bound_literal(row,model_count)
    function quantities(cell)
        total,joint=(parse(BigInt,cell[k][1]) for k in ("total","joint"))
        all(k->cell[k][2]=="1",("total","joint")) && 0<=joint<=total<=model_count &&
            parse_json(JSON.json(count_measure(total,joint)))==cell ||
            error("Literal count has inconsistent joint or normalized values")
        return (;total,joint)
    end
    no,yes=quantities(row["negative"]),quantities(row["positive"])
    no.total+yes.total==model_count && no.joint+yes.joint==1 ||
        error("Literal partitions do not conserve the frozen model census")
    # Count opposite answers between the reference model and its rivals.
    return Int(yes.joint*(no.total-no.joint)+no.joint*(yes.total-yes.joint))
end

const LITERAL_MEANING=CapabilityMeaning(:natural_count,:distinct_model,:frozen_hypotheses,
    :complete,:unscored,:both_partitions,:experimental_ranking)

function literal_backend(record,plan,worker)
    required=("compile_bool","count_literals","release")
    operations=isnothing(worker) || isnothing(worker.capabilities) ? nothing : worker.capabilities["operations"]
    enabled=!isnothing(operations) && issubset(required,operations)
    # A closed generation still owes its original request. It cannot change
    # the declared capability set in order to select the reference evaluator.
    reason=isnothing(worker) ? :local : enabled ? :declared_kernel : :missing_operations
    inputs=enabled ? (:problem,:kernel) : (:problem,)
    book=ComputeCapabilities()
    valid=(out,args...)->out isa NamedTuple && hasproperty(out,:answer) && hasproperty(out,:response)
    register_capability!(book,:factor_kernel,:literal_counts,(:problem,:kernel),count_literal_kernel,valid;
        meaning=LITERAL_MEANING)
    register_capability!(book,:finite_rows,:literal_counts,(:problem,),
        p->(;answer=count_bound_literal_rows(p.plan),response=nothing),valid;meaning=LITERAL_MEANING)
    proof=resolve_capability(book,:literal_counts,inputs;requirements=(:literal_counts=>LITERAL_MEANING,))
    selected=only(proof.steps)
    request=response_digest(record)
    problem=(;plan,request,cutoff=record.before_ref)
    args=enabled ? (;problem,kernel=worker) : (;problem)
    absent=isnothing(worker) ? String[] : [op for op in required if isnothing(operations) || op ∉ operations]
    route=(;version=1,request,before=problem.cutoff,backend=string(selected.name),reason,absent,
        meaning=LITERAL_MEANING,domain=response_digest(plan.domain))
    return (;proof,args,route)
end

function count_literal_kernel(problem,worker)
    (;plan,request,cutoff)=problem
    bits=getproperty.(plan.literals,:bit)
    active=unique(bits)
    response=factor_literal_counts!(worker,request,plan.layout,plan.formula,plan.target,
        active;evidence_cutoff=cutoff)
    compute_has_value(response) || return (;answer=nothing,response)
    answer=response.value
    rows=answer["literals"]
    [row["bit"] for row in rows]==active || error("Changed literal kernel request order")
    if length(active)!=length(bits)
        # The backend receipt covers only distinct bits. Rebind each consumer
        # to its own answer without changing the returned receipt or its scope.
        bybit=Dict(bit=>row for (bit,row) in zip(active,rows))
        answer=merge(Dict(answer),Dict("literals"=>[deepcopy(bybit[bit]) for bit in bits]))
    end
    return (;answer,response)
end

function bound_literal_comparison(record,worker;routes=nothing)
    meter=ordinary_query_meter(record.before_ref)
    plan=bound_literal_plan(record)
    isnothing(plan) && return nothing
    started=time_ns()
    (;proof,args,route)=literal_backend(record,plan,worker)
    id=route.request
    calls=NamedTuple[]
    computed=route.backend=="factor_kernel"
    query_mark!(meter,:generate)
    query=()->execute_capability(proof,args)
    run=computed ? Base.ScopedValues.with(query,FACTOR_COST_CALLS=>calls) : nothing
    query_mark!(meter,:worker)
    if !computed
        run=query()
    end
    values,queried=run.answer,run.response
    # Compare only a returned value. This read has no authority to supply
    # an answer if the selected plan failed, even for an identical question.
    reference=computed && !isnothing(values) ? count_bound_literal_rows(plan) : nothing
    query_mark!(meter,:finite)
    observed_digest=isnothing(values) ? nothing : compute_digest(values)
    reference_digest=isnothing(reference) ? nothing : compute_digest(reference)
    conflict=computed && !isnothing(reference) && observed_digest!=reference_digest
    if isnothing(values) || conflict
        problem=conflict ? :disagreement : :unavailable
        step=conflict ? "verify" : queried.requested_scope["operation"]
        failure=(;route,status=problem,stage=step,execution=queried.execution_status,
            completeness=queried.completeness,semantic=queried.semantic_status,scope=queried.requested_scope,
            compiled=get(queried,:compiled,()),answer=values,reference,calls,
            elapsed_ns=Int(time_ns()-started),owed=:literal_counts)
        isnothing(routes) || (routes[id]=failure)
        if !isnothing(meter)
            query_mark!(meter,:verify_and_score)
            origin=(;worker.generation,worker.startup_ns,worker.startup_allocated,
                worker.pin,worker.config_digest,peak_bytes=worker_peak_bytes(worker))
            detail=(;request=id,output=response_digest(failure),values=nothing,trial=nothing,
                reference=nothing,route.backend,calls,worker=origin,failure=problem)
            publish_query_cost!(meter,"literal_batch",detail)
        end
        return nothing
    end
    trial=computed && !isnothing(meter) ? next_query_trial!(COMPRESSION_RUN[].query_costs,:literal_batch) : nothing
    isnothing(routes) || (routes[id]=(;route,status=:delivered))
    count=length(plan.rows)
    values["semiring"]=="natural_count" && values["unconditional"]==parse_json(JSON.json(count_measure(count,1))) &&
        [row["bit"] for row in values["literals"]]==getproperty.(plan.literals,:bit) ||
        error("Literal evaluation changed its frozen domain or semiring")
    scores=[scored_bound_literal(row,count) for row in values["literals"]]
    best=argmax(scores)
    compile_inputs=[response_digest((;layout=plan.layout,formula)) for formula in (plan.formula,plan.target)]
    result=(;plan.domain,layout=plan.layout,formula=response_digest(plan.formula),target=response_digest(plan.target),
        compile_inputs,semantics="one_per_frozen_model",literals=plan.literals,values,bit=plan.literals[best].bit,
        separation=scores[best],backend=computed ? "factor_kernel" : "finite_rows",
        computation=computed ? (scope=queried.requested_scope,compiled=queried.compiled) : nothing)
    if !isnothing(meter)
        query_mark!(meter,:verify_and_score)
        origin=isempty(calls) ? nothing : (;worker.generation,worker.startup_ns,worker.startup_allocated,
            worker.pin,worker.config_digest,peak_bytes=worker_peak_bytes(worker))
        detail=(;request=id,output=response_digest(result),values=observed_digest,trial,
            reference=reference_digest,verified=computed,
            result.backend,calls,worker=origin)
        publish_query_cost!(meter,"literal_batch",detail)
    end
    return result
end

function possible_goal_states(model,goal,frontier=empty(model.states))
    # A state is certainly lost only if there is no path even with perfect
    # information. Open transitions seed the possible set, never a loss.
    possible=union(Set(goal),frontier)
    reverse_edges=Dict{eltype(model.states),Set{eltype(model.states)}}()
    for state in model.states, action in get(model.enabled,state,())
        step=transition_view(model,state,action)
        (!step.complete || step.domain!=proven || step.failed) && push!(possible,state)
        for target in step.states
            push!(get!(Set{eltype(model.states)},reverse_edges,target),state)
        end
    end
    pending=collect(possible)
    for target in pending, state in get(reverse_edges,target,())
        state in possible && continue
        push!(possible,state)
        push!(pending,state)
    end
    return possible
end

"""Classify the original conflict cores under a jointly visible successor.

A missing or out-of-model answer cannot pay off a distinction. The
all-missing branch dominates any partial read for *old-core survival*.
A new successor still needs its own joint policy, independent of that count.
"""
function control_distinction_front(model,refinement,goal,probes,graph)
    (isempty(probes) || graph.interrupted || graph.missing || haskey(graph.nodes,1)) && return NamedTuple[]
    roots=refinement.roots
    cores=[g.result.core for g in refinement.groups if g.result.status==:conflict]
    isempty(cores) && return NamedTuple[]
    possible=possible_goal_states(model,goal)
    read=policy_core_reader(model,goal)
    actions=Set(p.action for p in probes)
    front=NamedTuple[]
    for edge in graph.edges[1]
        action=edge.action
        action in actions || continue
        visible=Dict(label=>Set{eltype(roots)}() for label in keys(edge.children))
        for state in roots, next in transition_view(model,state,action).states, label in model.observations[next]
            push!(visible[label],state)
        end
        branches=NamedTuple[]
        for label in sort!(collect(keys(visible));by=repr)
            live=visible[label]
            child=edge.children[label]
            next=graph.beliefs[child]
            retained=findall(core->issubset(core,live),cores)
            rank=get(graph.ranks,child,nothing)
            lost=sort!(collect(setdiff(next,possible)))
            push!(branches,(;label,survivors=sort!(collect(live)),successors=sort!(collect(next)),rank,retained,lost))
        end
        conditional=length(cores)-maximum(b->length(b.retained),branches)
        conflicts=successor_conflicts(model,roots,action,branches,read)
        separation=control_pair_separation(conflicts.old,roots,branches)
        ordinary=!conflicts.lost && all(b->isempty(b.lost),branches)
        worst=maximum(b->(Int(isnothing(b.rank)),length(b.retained),length(b.survivors)),branches)
        push!(front,(;action,branches,ordinary,worst,conditional,conflicts,separation,guaranteed=0,
            unread=(;survivors=sort(roots),retained=collect(eachindex(cores)),rank=nothing)))
    end
    return sort!(front;by=policy_front_order)
end
