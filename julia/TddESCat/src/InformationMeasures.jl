"""Mutual information for a normalized prior and comparable conditional predictions."""
function model_information(prior,predictions)
    length(prior)==length(predictions) && !isempty(prior) || throw(ArgumentError("Missing model distribution"))
    isnothing(normalized_probability_total(prior)) && throw(ArgumentError("Unnormalized model prior"))
    width = length(first(predictions))
    all(p->length(p)==width && !isnothing(normalized_probability_total(p)),predictions) ||
        throw(ArgumentError("Incomparable response distributions"))
    log_mixture = [circuit_logsumexp([log(w)+log(p[j]) for (w,p) in zip(prior,predictions) if w>0 && p[j]>0]) for j in 1:width]
    return max(0.0,sum(w*p[j]*(log(p[j])-log_mixture[j]) for (w,p) in zip(prior,predictions)
        for j in eachindex(p) if w>0 && p[j]>0;init=0.0))
end

function output_projection_index(sizes,positions,at)
    offset = 0
    stride = 1
    for j in reverse(eachindex(sizes))
        at,index = divrem(at,sizes[j])
        j in positions || continue
        offset += stride*index
        stride *= sizes[j]
    end
    return offset
end

function project_output(probabilities,sizes,positions)
    projected = zeros(Float64,prod(sizes[positions];init=1))
    for (i,mass) in enumerate(probabilities)
        projected[output_projection_index(sizes,positions,i-1)+1] += mass
    end
    return projected
end

function output_information_loss(weights,forecasts,targets,projection;structure,parameter)
    isnothing(structure) && return nothing
    sizes = [length(t["domain"]) for t in targets]
    coarse = [project_output(f["probabilities"],sizes,projection) for f in forecasts]
    kept = model_information(weights,coarse)
    dropped = structure-kept
    dropped >= -1e-8 || error("Projection increased frozen structural information")
    scope = if projection isa NamedTuple
        (;quotient=projection)
    else
        (;positions=projection)
    end
    matching(r) = if projection isa NamedTuple
        q=get(r,"quotient",nothing)
        !isnothing(q) && q["position"]==projection.position && q["classes"]==projection.classes
    else
        get(r,"positions",nothing)==projection.-1
    end
    rows = [findfirst(matching,get(f,"projections",())) for f in forecasts]
    kept_parameter = if all(!isnothing,rows)
        qualified = [f["projections"][i] for (f,i) in zip(forecasts,rows)]
        if all(r->r["status"]=="supported",qualified)
            sum(w*r["parameter_information"] for (w,r) in zip(weights,qualified))
        end
    end
    lost_parameter = isnothing(kept_parameter) ? nothing : parameter-kept_parameter
    isnothing(lost_parameter) || lost_parameter >= -1e-8 || error("Projection increased frozen parameter information")
    structure_lost=max(0.0,dropped)
    parameter_lost=isnothing(lost_parameter) ? nothing : max(0.0,lost_parameter)
    joint_lost=isnothing(parameter_lost) ? nothing : structure_lost+parameter_lost
    return (;scope...,domain=sizes,structure_retained=kept,structure_lost,parameter_retained=kept_parameter,
        parameter_lost,joint_lost,unit="nats",
        target="structure_and_finite_posterior_draws")
end

function project_output(probabilities,sizes,quotient::NamedTuple)
    marginal=project_output(probabilities,sizes,[quotient.position+1])
    masses=zeros(Float64,maximum(quotient.classes)+1)
    for (c,p) in zip(quotient.classes,marginal)
        masses[c+1]+=p
    end
    return masses
end

function frozen_forecast_statistics(weights,forecasts,reference)
    width=length(reference)
    isnothing(normalized_probability_total(reference)) && return (;status="reference_unqualified")
    if any(w>0 && any(f["structural_support"][j] && isnothing(f["log_probabilities"][j])
            for j in 1:width) for (w,f) in zip(weights,forecasts))
        return (;status="model_support_unresolved")
    end
    logs=map(1:width) do j
        terms=Float64[log(w)+f["log_probabilities"][j] for (w,f) in zip(weights,forecasts)
            if w>0 && f["structural_support"][j] && !isnothing(f["log_probabilities"][j])]
        circuit_logsumexp(terms)
    end
    observed=findall(!isnothing,logs)
    entropy=-sum(exp(logs[j])*logs[j] for j in observed;init=0.0)
    outside=filter(j->iszero(reference[j]),observed)
    isempty(outside) || return (;status="reference_support_excluded",entropy,cross_entropy=nothing,
        kl=nothing,infinite=true,outside,unit="nats")
    cross=-sum(exp(logs[j])*log(reference[j]) for j in observed;init=0.0)
    cross-entropy>=-1e-8 || error("Frozen forecast and reference use different outcome carriers")
    return (;status="comparable_finite_estimates",entropy,cross_entropy=cross,kl=max(0.0,cross-entropy),unit="nats")
end

function frozen_event_layer(parent,child,log_debt;exact)
    logsum(xs) = something(circuit_logsumexp(filter(isfinite,xs)),-Inf)
    # A missing member contributes the same nonnegative mass to both events.
    # Its contribution to the child cannot exceed its contribution to the parent.
    parent_upper=logsum([parent,log_debt])
    child_upper=logsum([child,log_debt])
    conditional=isfinite(parent_upper) ?
        (min(1.0,exp(child-parent_upper)),min(1.0,exp(child_upper-parent_upper))) : nothing
    conditional_surprise=exact && isfinite(parent) && isfinite(child) ? max(0.0,parent-child) : nothing
    status=!exact ? "bounded_member_mass" : !isfinite(parent) ? "zero_parent" :
        !isfinite(child) ? "structural_zero" : iszero(exp(child)) ? "numeric_underflow" : "estimate"
    return (;status,mass=(min(1.0,exp(child)),min(1.0,exp(child_upper))),conditional,
        parent_log_mass=isfinite(parent) ? parent : nothing,known_log_mass=isfinite(child) ? child : nothing,
        conditional_surprise)
end

"""Compile observed coordinates and the public response map on the same frozen carrier."""
function nested_circuit_mass(members,targets,actual)
    logsum(xs) = something(circuit_logsumexp(filter(isfinite,xs)),-Inf)
    sizes = [length(t["domain"]) for t in targets]
    positions = sort!([i for i in eachindex(actual) if !isnothing(actual[i])];
        by=i->(targets[i]["kind"]!="response",i))
    isempty(positions) && return nothing
    observed = Dict(i=>findfirst(==(actual[i]),targets[i]["domain"]) for i in positions)
    any(isnothing,values(observed)) && return (;status="outside_frozen_output_domain",layers=[])
    cells = [collect(1:prod(sizes))]
    strides=[prod(sizes[i+1:end];init=1) for i in eachindex(sizes)]
    digit(k,i)=mod(div(k-1,strides[i]),sizes[i])+1
    for i in positions
        push!(cells,filter(k->digit(k,i)==observed[i],last(cells)))
    end
    fiber=public_response_fiber(targets,actual)
    common = if !isnothing(fiber)
        r=fiber.position
        others=filter(!=(r),positions)
        within(k)=targets[r]["domain"][digit(k,r)] in fiber.values
        pub=filter(within,first(cells))
        effects=filter(k->all(i->digit(k,i)==observed[i],others),first(cells))
        joint=filter(within,effects)
        # Both independent views refer to the same assignments. The full
        # observation must be nested in their intersection.
        all(k->within(k) && all(i->digit(k,i)==observed[i],others),last(cells)) ||
            error("Output mappings do not describe the same observation")
        start=length(cells)
        append!(cells,[pub,effects,joint])
        (;fiber,other_positions=others,public_index=start+1,effect_index=start+2,joint_index=start+3)
    end
    active = [m for m in members if m["weight_status"]!="excluded"]
    weights = [m["weight"] for m in active]
    identities = [m["id"] for m in active]
    if any(isnothing,weights) || isempty(weights) || isnothing(normalized_probability_total(weights))
        return (;status="unresolved_design_weights",positions,unresolved_members=identities,layers=[])
    end
    known = Vector{Vector{Float64}}()
    unresolved = NamedTuple[]
    for (m,w) in zip(active,weights)
        w>0 || continue
        f = m["forecast"]
        if f["status"]!="supported" || any(i->f["structural_support"][i] &&
                isnothing(f["log_probabilities"][i]),first(cells))
            push!(unresolved,(;id=m["id"],weight=w))
            continue
        end
        weight = get(m,"log_weight",log(w))
        push!(known,[weight+logsum([Float64(f["log_probabilities"][i]) for i in group
            if f["structural_support"][i]]) for group in cells])
    end
    logs = [logsum([row[i] for row in known]) for i in eachindex(cells)]
    log_debt = logsum([log(m.weight) for m in unresolved])
    score(from,to)=frozen_event_layer(logs[from],logs[to],log_debt;exact=isempty(unresolved))
    layers = NamedTuple[]
    for (i,position) in enumerate(positions)
        push!(layers,(;positions=positions[1:i],position,cardinality=length(cells[i+1]),score(i,i+1)...))
    end
    refinement = if !isnothing(common)
        (;fiber,other_positions) = common
        event_relation = [Any[j==fiber.position ? findfirst(==(value),targets[j]["domain"])-1 :
                isnothing(actual[j]) ? nothing : observed[j]-1 for j in eachindex(targets)]
                for value in fiber.values]
        a,b,c=common.public_index,common.effect_index,common.joint_index
        (;fiber,other_positions,event_relation=(;disjoint=event_relation),
            public_event=score(1,a),effects_event=score(1,b),
            joint_given_public=score(a,c),joint_given_effects=score(b,c),
            exact_given_joint=score(c,length(positions)+1))
    end
    return (;status=isempty(unresolved) ? "finite_posterior_estimate" : "bounds_on_frozen_member_estimates",
        unresolved_members=unresolved,layers,refinement)
end

function circuit_logsumexp(xs)
    isempty(xs) && return nothing
    peak = maximum(xs)
    return peak+log(sum(exp(v-peak) for v in xs))
end

function normalized_log_weights(losses)
    finite=[v for v in values(losses) if isfinite(v)]
    isempty(finite) && return Dict(k=>NaN for k in keys(losses))
    peak=maximum(finite)
    center=log(sum(exp(v-peak) for v in finite))
    return Dict(k=>(v-peak)-center for (k,v) in losses)
end

function compared_log_distributions(before,after)
    dropped = [i for i in eachindex(before,after) if !isnothing(before[i]) && isnothing(after[i])]
    isempty(dropped) || return (;status="support_excluded",kl=nothing,outside=dropped)
    change = sum(exp(a)*(a-b) for (a,b) in zip(before,after) if !isnothing(a);init=0.0)
    change >= -1e-6 || error("Predictive comparison is not on a normalized outcome domain")
    return (;status="finite_estimate",kl=max(0.0,change),outside=dropped)
end

function circuit_predictive_logs(weights,forecasts,width)
    return [circuit_logsumexp(Float64[w+f["log_probabilities"][i] for (w,f) in zip(weights,forecasts)
        if !isnothing(w) && f["structural_support"][i]]) for i in 1:width]
end

function input_partition_information(rows)
    isempty(rows) && throw(ArgumentError("Input information requires a fixed population"))
    allunique(row.event for row in rows) || throw(ArgumentError("Duplicate intervention in input partition"))
    all(row->row.weight isa Real && !(row.weight isa Bool) && isfinite(row.weight) && row.weight>=0,rows) ||
        throw(ArgumentError("Invalid intervention weight"))
    total=sum(row->Float64(row.weight),rows)
    isfinite(total) && total>0 || throw(ArgumentError("Invalid total intervention weight"))
    gaps=NamedTuple[]
    for row in rows, field in (:fine,:old,:refined,:action,:output)
        value=getproperty(row,field)
        (ismissing(value) || isnothing(value)) && push!(gaps,(;row.event,field))
    end
    isempty(gaps) || return (;complete=false,gaps,total_weight=total)
    projections=Dict()
    old_cells=Dict()
    for row in rows
        get!(projections,row.fine,(row.old,row.refined))==(row.old,row.refined) &&
            get!(old_cells,row.refined,row.old)==row.old ||
            throw(ArgumentError("Input partitions are not nested on the fixed fine carrier"))
    end
    function entropy(field)
        masses=Dict{Tuple,Float64}()
        outputs=Dict{Tuple,Float64}()
        for row in rows
            row.weight==0 && continue
            cell=(getproperty(row,field),row.action)
            masses[cell]=get(masses,cell,0.0)+row.weight
            joint=(cell,row.output)
            outputs[joint]=get(outputs,joint,0.0)+row.weight
        end
        return sum((n/total)*(log(masses[first(key)])-log(n)) for (key,n) in outputs)
    end
    fine,old,refined=entropy(:fine),entropy(:old),entropy(:refined)
    tolerance=1e-10
    before,after=old-fine,refined-fine
    min(after,before-after)>=-tolerance || error("History information violated its frozen partition refinement")
    before=max(0.0,before)
    after=clamp(after,0.0,before)
    return (;complete=true,total_weight=total,before,after,recovered=before-after,tolerance)
end
