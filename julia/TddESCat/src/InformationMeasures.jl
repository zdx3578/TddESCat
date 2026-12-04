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
    coarse = map(forecasts) do f
        fine=f["probabilities"]
        masses=project_output(fine,sizes,projection)
        # A certain coarse outcome can exceed one by the fine integral's roundoff.
        any(>(1),masses) && !isnothing(normalized_probability_total(fine)) && return min.(1.0,masses)
        return masses
    end
    kept = model_information(weights,coarse)
    dropped = structure-kept
    dropped >= -1e-8 || error("Projection increased frozen structural information")
    scope = if projection isa NamedTuple && hasproperty(projection,:position)
        (;quotient=projection)
    elseif projection isa NamedTuple
        (;partition=projection)
    else
        (;positions=projection)
    end
    classes = hasproperty(scope,:partition) ? output_partition_classes(sizes,projection) : nothing
    matching(r) = if hasproperty(scope,:quotient)
        q=get(r,"quotient",nothing)
        !isnothing(q) && q["position"]==projection.position && q["classes"]==projection.classes
    elseif !isnothing(classes)
        partition=get(r,"partition",nothing)
        !isnothing(partition) && get(partition,"classes",nothing)==classes
    else
        get(r,"positions",nothing)==projection.-1
    end
    rows = [findfirst(matching,get(f,"projections",())) for f in forecasts]
    kept_parameter = if !isnothing(parameter) && all(!isnothing,rows)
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
    if !hasproperty(quotient,:position)
        classes=output_partition_classes(sizes,quotient)
        masses=zeros(Float64,maximum(classes)+1)
        for (cell,mass) in zip(classes,probabilities)
            masses[cell+1]+=mass
        end
        return masses
    end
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

function frozen_event_layer(parent,child,log_debt;exact,extended=true)
    all(x->isfinite(x) || x==-Inf,(parent,child,log_debt)) ||
        throw(ArgumentError("Invalid log mass on the frozen event carrier"))
    if child>parent && (!isfinite(parent) || child-parent>16eps(max(1.0,abs(parent))))
        throw(ArgumentError("The child event has more mass than its frozen parent"))
    end
    logsum(xs) = something(circuit_logsumexp(filter(isfinite,xs)),-Inf)
    # A missing member contributes the same nonnegative mass to both events.
    # Its contribution to the child cannot exceed its contribution to the parent.
    parent_upper=logsum([parent,log_debt])
    child_upper=logsum([child,log_debt])
    conditional=isfinite(parent_upper) ?
        (min(1.0,exp(child-parent_upper)),min(1.0,exp(child_upper-parent_upper))) : nothing
    conditional_surprise=if exact && isfinite(parent)
        isfinite(child) ? max(0.0,parent-child) : extended ? "positive_infinity" : nothing
    end
    status=!exact ? "bounded_member_mass" : !isfinite(parent) ? "zero_parent" :
        !isfinite(child) ? "structural_zero" : iszero(exp(child)) ? "numeric_underflow" : "estimate"
    return (;status,mass=(min(1.0,exp(child)),min(1.0,exp(child_upper))),conditional,
        parent_log_mass=isfinite(parent) ? parent : nothing,known_log_mass=isfinite(child) ? child : nothing,
        conditional_surprise)
end

function frozen_projection_layers!(cells,sizes,partitions,fine;unread=())
    function event_index(group)
        existing=findfirst(==(group),cells)
        isnothing(existing) || return existing
        push!(cells,group)
        return length(cells)
    end
    views=map(enumerate(partitions)) do (i,mapping)
        i in unread && return (;mapping,value=nothing,event=nothing)
        classes=output_partition_classes(sizes,mapping)
        observed=unique(classes[cells[fine]])
        length(observed)==1 || return (;mapping,value=nothing,event=nothing)
        value=only(observed)
        return (;mapping,value,event=event_index(findall(==(value),classes)))
    end
    links=NamedTuple[]
    for (i,left) in enumerate(views), j in i+1:length(views)
        right=views[j]
        (isnothing(left.event) || isnothing(right.event) || left.event==right.event) && continue
        joint=event_index(intersect(cells[left.event],cells[right.event]))
        relation=joint==left.event ? "left_refines_right" :
            joint==right.event ? "right_refines_left" : "crossing"
        push!(links,(;left=i,right=j,relation,joint))
    end
    return (;views,links)
end

function joint_conflict_views(views,cells,support)
    isempty(support) && return Int[]
    read=findall(v->!isnothing(v.event),views)
    fibres=Dict(i=>BitSet(cells[views[i].event]) for i in read)
    excluded=zeros(Int,length(first(cells)))
    for fibre in values(fibres), cell in support
        cell ∉ fibre && (excluded[cell]+=1)
    end
    any(i->iszero(excluded[i]),support) && return Int[]
    # Try to remove finer views first. A view that uniquely excludes some
    # supported assignment remains necessary after any further removals.
    sort!(read;by=i->(length(fibres[i]),-i))
    keep=Int[]
    for i in read
        fibre=fibres[i]
        if any(cell->cell ∉ fibre && excluded[cell]==1,support)
            push!(keep,i)
        else
            for cell in support
                cell ∉ fibre && (excluded[cell]-=1)
            end
        end
    end
    return sort!(keep)
end

function frozen_joint_output_conflict(qualified,views,cells,log_at,whole_log,fine_log;extended)
    support=BitSet()
    for m in qualified
        union!(support,findall(identity,m.forecast["structural_support"]))
    end
    indices=joint_conflict_views(views,cells,support)
    length(indices)>=3 || return nothing  # Smaller witnesses already have their own scores.
    group(i)=cells[views[i].event]
    joint=intersect(group.(indices)...)
    joint_log=log_at(joint)
    score(parent,child)=frozen_event_layer(parent,child,-Inf;exact=true,extended)
    event=score(whole_log,joint_log)
    event.status=="structural_zero" || error("Joint refutation did not exclude the frozen support")
    parents=map(indices) do omitted
        parent=intersect(group.(filter(!=(omitted),indices))...)
        parent_log=log_at(parent)
        isfinite(parent_log) || error("A retained output view was not necessary for the joint conflict")
        (;omitted,cardinality=length(parent),event=score(whole_log,parent_log),
            joint_given_parent=score(parent_log,joint_log))
    end
    return (;views=indices,cardinality=length(joint),event,parents,
        observed_given_joint=score(joint_log,fine_log))
end

"""Compile observed coordinates and the declared output maps on the same frozen carrier."""
function nested_circuit_mass(members,targets,actual;partitions=nothing,joint_conflicts=false,unread=(),extended=true)
    length(actual)==length(targets) || throw(ArgumentError("Receipt differs from the frozen output columns"))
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
    fine=length(cells)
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
    mapped=isnothing(partitions) ? nothing : frozen_projection_layers!(cells,sizes,partitions,fine;unread)
    active = [m for m in members if m["weight_status"]!="excluded"]
    weights = [m["weight"] for m in active]
    identities = [m["id"] for m in active]
    if any(isnothing,weights) || isempty(weights) || isnothing(normalized_probability_total(weights))
        return (;status="unresolved_design_weights",positions,unresolved_members=identities,layers=[])
    end
    qualified = NamedTuple[]
    unresolved = NamedTuple[]
    for (m,w) in zip(active,weights)
        w>0 || continue
        f = m["forecast"]
        readable = if f["status"]=="supported"
            support,probabilities=f["structural_support"],f["log_probabilities"]
            length(support)==length(probabilities)==length(first(cells)) ||
                throw(ArgumentError("Forecast changed its frozen output carrier"))
            all(i->!support[i] || probabilities[i] isa Real && isfinite(probabilities[i]),eachindex(support))
        else
            false
        end
        if !readable
            push!(unresolved,(;id=m["id"],weight=w))
            continue
        end
        push!(qualified,(;forecast=f,log_weight=get(m,"log_weight",log(w))))
    end
    log_at(group)=logsum([m.log_weight+logsum([Float64(m.forecast["log_probabilities"][i]) for i in group
        if m.forecast["structural_support"][i]]) for m in qualified])
    logs=log_at.(cells)
    log_debt = logsum([log(m.weight) for m in unresolved])
    score(from,to)=frozen_event_layer(logs[from],logs[to],log_debt;exact=isempty(unresolved),extended)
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
    result=(;status=isempty(unresolved) ? "finite_posterior_estimate" : "bounds_on_frozen_member_estimates",
        unresolved_members=unresolved,layers,refinement)
    isnothing(mapped) && return result
    views=map(mapped.views) do view
        mapping,value=view.mapping,view.value
        isnothing(view.event) && return (;mapping,value,status="unread")
        return (;mapping,value,status="read",cardinality=length(cells[view.event]),
            event=score(1,view.event),observed_given_view=score(view.event,fine))
    end
    links=map(mapped.links) do link
        (;left,right,relation,joint)=link
        return (;left,right,relation,cardinality=length(cells[joint]),
            joint_given_left=score(mapped.views[left].event,joint),joint_given_right=score(mapped.views[right].event,joint),
            observed_given_joint=score(joint,fine))
    end
    joint = joint_conflicts && isempty(unresolved) && !isfinite(logs[fine]) && isfinite(first(logs)) ?
        frozen_joint_output_conflict(qualified,mapped.views,cells,log_at,first(logs),logs[fine];extended) : nothing
    graph=isnothing(joint) ? (;views,links) : (;views,links,joint_conflict=joint)
    return merge(result,(;mapped=graph))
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

"""Map each assignment of the frozen output carrier into a deterministic class."""
function output_partition_classes(sizes, mapping)
    position = response_field(mapping, :position)
    classes = response_field(mapping, :classes)
    positions = response_field(mapping, :positions)
    parts = response_field(mapping, :parts)
    matches = response_field(mapping, :matches)
    width = prod(sizes; init=1)
    if !isnothing(matches)
        columns=[response_field(r,:position) for r in matches]
        values=[response_field(r,:value) for r in matches]
        !isempty(matches) && allunique(columns) &&
            all(p in eachindex(sizes) && v in 0:sizes[p]-1 for (p,v) in zip(columns,values)) ||
            throw(ArgumentError("Invalid query on the frozen output carrier"))
        strides=[prod(sizes[p+1:end];init=1) for p in columns]
        return [Int(all(mod(div(cell,stride),sizes[p])==v for (p,v,stride) in zip(columns,values,strides)))
            for cell in 0:width-1]
    elseif !isnothing(parts)
        isempty(parts) && throw(ArgumentError("A common refinement needs at least one partition"))
        columns = [output_partition_classes(sizes, part) for part in parts]
        groups = Dict{Tuple,Int}()
        return [get!(groups, Tuple(column[i] for column in columns), length(groups)) for i in 1:width]
    elseif !isnothing(positions)
        issorted(positions) && allunique(positions) && all(i -> i in eachindex(sizes), positions) ||
            throw(ArgumentError("Invalid frozen output projection positions"))
        return [output_projection_index(sizes, positions, i-1) for i in 1:width]
    end
    expected = if isnothing(position)
        width
    else
        position+1 in eachindex(sizes) || throw(ArgumentError("Invalid frozen output quotient position"))
        sizes[position+1]
    end
    !isnothing(classes) && !isempty(classes) && length(classes) == expected &&
        all(c -> c isa Integer && !(c isa Bool) && 0 <= c < expected, classes) &&
        length(unique(classes)) == maximum(classes)+1 ||
        throw(ArgumentError("Invalid frozen output partition classes"))
    isnothing(position) && return classes
    stride = prod(sizes[position+2:end]; init=1)
    return [classes[mod(div(i-1, stride), expected)+1] for i in 1:width]
end

function projected_output_logs(logs, classes)
    groups = [Float64[] for _ in 0:maximum(classes)]
    for (value, class) in zip(logs, classes)
        isnothing(value) || push!(groups[class+1], value)
    end
    return circuit_logsumexp.(groups)
end

"""Compare predictions on the same output carrier and conditional fibres."""
function projected_predictive_change(before, after, classes, fine)
    coarse_before = projected_output_logs(before, classes)
    coarse_after = projected_output_logs(after, classes)
    outcome = compared_log_distributions(coarse_before, coarse_after)
    conditional = if outcome.status == "support_excluded"
        (;status="zero_updated_condition", kl=nothing)
    elseif fine.status == "support_excluded"
        (;status="support_excluded", kl=nothing)
    else
        within = sum(exp(a) * ((a-coarse_before[c+1]) - (b-coarse_after[c+1]))
            for (a,b,c) in zip(before, after, classes) if !isnothing(a); init=0.0)
        within >= -1e-8 && isapprox(fine.kl, outcome.kl+within; atol=1e-8, rtol=1e-8) ||
            error("Predictive divergence changed its frozen projection carrier")
        (;status="finite_estimate", kl=max(0.0, within))
    end
    return (;outcome, conditional)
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


function qualified_change_rate(ticket)
    rate=response_field(ticket,:change_rate)
    isnothing(rate) && return nothing
    response_field(rate,:before_ref)==response_field(ticket,:before_ref) &&
        response_field(rate,:model_ref)==response_field(ticket,:model_ref) &&
        response_field(rate,:status)=="qualified" || return nothing
    probability=response_field(rate,:probability)
    return valid_probability(probability) ? Float64(probability) : nothing
end

function circuit_change_weight_logs(members,reference; legacy=false)
    (isnothing(reference) || response_field(reference,:status)!="declared") && return nothing
    ids=[response_field(m,:id) for m in members]
    allunique(ids) || return nothing
    alternatives=response_field(reference,:members)
    changed=Dict(response_field(m,:id)=>response_field(m,:log_weight) for m in alternatives)
    length(changed)==length(alternatives) || return nothing
    old=Union{Float64,Nothing}[]
    reset=Union{Float64,Nothing}[]
    for m in members
        id=response_field(m,:id)
        if legacy
            weight=response_field(m,:weight)
            b=get(changed,id,nothing)
            haskey(changed,id) && valid_probability(weight) &&
                (isnothing(b) || b isa Real && isfinite(b)) || return nothing
            push!(old,iszero(weight) ? nothing : log(weight))
            push!(reset,b)
            continue
        end
        status=response_field(m,:weight_status)
        forecast=response_field(m,:forecast)
        if status=="excluded" && forecast["status"]=="excluded_by_evidence" && !haskey(changed,id)
            push!(old,nothing)
            push!(reset,nothing)
            continue
        end
        a=response_field(m,:log_weight)
        b=get(changed,id,nothing)
        status=="supported" && forecast["status"]=="supported" &&
            a isa Real && isfinite(a) && b isa Real && isfinite(b) || return nothing
        push!(old,a)
        push!(reset,b)
    end
    (legacy ? length(ids) : count(!isnothing,reset))==length(changed) || return nothing
    for weights in (old,reset)
        total=circuit_logsumexp(Float64[w for w in weights if !isnothing(w)])
        (isnothing(total) || abs(total)>1e-6) && return nothing
    end
    return (;old,reset)
end

function circuit_change_terms(old,changed,probability)
    steady=probability==1 || isnothing(old) ? nothing : log1p(-probability)+old
    reset=probability==0 || isnothing(changed) ? nothing : log(probability)+changed
    return (;reset,total=circuit_logsumexp(Float64[value for value in (steady,reset) if !isnothing(value)]))
end

function variational_structure_prior(ticket)
    members=response_field(ticket,:members)
    ids=[response_field(m,:id) for m in members]
    allunique(ids) || return nothing
    if !isnothing(response_field(ticket,:change_rate))
        probability=qualified_change_rate(ticket)
        isnothing(probability) && return nothing
        prior=circuit_change_weight_logs(members,response_field(ticket,:change_hypothesis))
        isnothing(prior) && return nothing
        logs=[circuit_change_terms(a,b,probability).total for (a,b) in zip(prior.old,prior.reset)]
    else
        logs=Union{Float64,Nothing}[]
        for member in members
            status=response_field(member,:weight_status)
            weight=response_field(member,:log_weight)
            if status=="excluded" && isnothing(weight)
                push!(logs,nothing)
                continue
            end
            weight isa Real && !(weight isa Bool) && isfinite(weight) &&
                (status=="supported" || status=="numeric_unknown" && iszero(exp(weight))) || return nothing
            push!(logs,weight)
        end
    end
    finite=[(;id,log_weight) for (id,log_weight) in zip(ids,logs) if !isnothing(log_weight)]
    total=circuit_logsumexp([m.log_weight for m in finite])
    (isnothing(total) || abs(total)>1e-6) && return nothing
    return finite
end

function frozen_variational_contract(ticket)
    response_field(ticket,:extended_surprise_contract,0)==2 || return nothing
    response_field(ticket,:provenance)=="live_decision" || error("A variational contract requires a live prediction")
    prior=isnothing(response_field(ticket,:change_rate)) ? "frozen_structure_prior" : "propagated_structure_prior"
    models=variational_structure_prior(ticket)
    return (family="uniform_on_nonempty_structure_subsets/v1",prior,
        status=isnothing(models) ? "unresolved_prior" : "declared",
        members=isnothing(models) ? String[] : [m.id for m in models])
end

function variational_free_energy(ticket,feedback)
    contract=get(ticket,"variational_contract",nothing)
    if get(ticket,"extended_surprise_contract",0)!=2
        status,reason=isnothing(contract) ? ("inapplicable","no_variational_model_or_objective") :
            ("unsupported","missing_verified_optimum")
        return (;entry=(;status,reason,value=nothing,unit=nothing,scope=nothing),proof=nothing)
    end
    scope=contract["prior"]
    unavailable(reason;status="incomplete") =
        (;entry=(;status,reason,value=nothing,unit=nothing,scope),proof=nothing)
    contract["status"]=="declared" || return unavailable("unresolved_structure_prior")
    positions=findall(!isnothing,response_field(feedback,:actual))
    isempty(positions) && return unavailable("unread_observation")
    outcomes=response_field(feedback,:members)
    [response_field(o,:id) for o in outcomes]==[m["id"] for m in ticket["members"]] ||
        error("Variational scoring changed the frozen candidate order")
    by_id=Dict(response_field(o,:id)=>o for o in outcomes)
    joint=NamedTuple{(:id,:log_mass),Tuple{String,Float64}}[]
    for model in variational_structure_prior(ticket)
        outcome=by_id[model.id]
        status=response_field(outcome,:status)
        status=="structural_conflict" && continue
        likelihood=response_field(outcome,:log_probability)
        if status!="scored" || !(likelihood isa Real && !(likelihood isa Bool) && isfinite(likelihood))
            failed=status in ("failed","execution_error","worker_error")
            return unavailable("unresolved_observation_likelihood";status=failed ? "failed" : "incomplete")
        end
        log_mass=model.log_weight+likelihood
        isfinite(log_mass) || return unavailable("unresolved_joint_log_mass")
        push!(joint,(;model.id,log_mass))
    end
    isempty(joint) && return unavailable("zero_observation_support")

    # At each support size, exchanging any lower joint mass for a higher one
    # can only reduce the objective. Zero-mass terms yield infinite objectives.
    sort!(joint;by=m->(-m.log_mass,m.id))
    peak=first(joint).log_mass
    offsets=[m.log_mass-peak for m in joint]
    mean_offset=0.0
    relative_scores=Float64[]
    for (k,offset) in enumerate(offsets)
        mean_offset+=(offset-mean_offset)/k
        push!(relative_scores,log(k)+mean_offset)
    end
    best=argmax(relative_scores)
    relative_log_evidence=circuit_logsumexp(offsets)
    objectives=[-peak-score for score in relative_scores]
    neg_log_evidence=-peak-relative_log_evidence
    all(isfinite,objectives) && isfinite(neg_log_evidence) || return unavailable("unresolved_joint_log_mass")
    proof=(method="top_k_uniform_support/v1",read_positions=positions,winner=[m.id for m in joint[1:best]],
        size_objectives=objectives,neg_log_evidence,posterior_gap=max(0.0,relative_log_evidence-relative_scores[best]),
        exact_posterior_in_family=all(iszero,offsets))
    entry=(status="qualified",reason="verified_finite_optimum",value=objectives[best],unit="nats",scope)
    return (;entry,proof)
end

function circuit_change_probability(ticket,comparison)
    prior=qualified_change_rate(ticket)
    isnothing(prior) && return (change_probability=nothing,change_probability_status="no_qualified_change_rate")
    terms=circuit_change_terms(comparison.old,comparison.changed,prior)
    isnothing(terms.total) && return (change_probability=nothing,change_log_probability=nothing,
        change_probability_status="zero_observation_support")
    isnothing(terms.reset) && return (change_probability=0.0,change_log_probability=nothing,
        change_probability_status="zero_change_prior")
    log_probability=min(0.0,terms.reset-terms.total)
    probability=exp(log_probability)
    return (change_probability=probability,change_log_probability=log_probability,
        change_probability_status=iszero(probability) ? "numeric_underflow" : "qualified")
end

# Every forecast and update uses the same ordered receipt carrier. Do not
# turn an unread observation or an underflowed probability into a support zero.
function propagated_surprise(ticket,feedback)
    probability=qualified_change_rate(ticket)
    isnothing(probability) && return nothing
    members=ticket["members"]
    prior=circuit_change_weight_logs(members,get(ticket,"change_hypothesis",nothing);
        legacy=!haskey(ticket["change_rate"],"source"))
    isnothing(prior) && return nothing
    mixed=[circuit_change_terms(a,b,probability).total for (a,b) in zip(prior.old,prior.reset)]
    weights=[isnothing(v) ? 0.0 : exp(v) for v in mixed]
    incomplete=(;logp=nothing,weights,posterior=nothing,mass_status="unresolved")
    length(members)==length(feedback.members) || return incomplete
    terms=Union{Float64,Nothing}[]
    for (m,o,w) in zip(members,feedback.members,mixed)
        m["id"]==o.id || return incomplete
        if isnothing(w) || o.status=="structural_conflict"
            push!(terms,nothing)
        elseif o.status=="scored" && o.log_probability isa Real && isfinite(o.log_probability)
            push!(terms,w+o.log_probability)
        else
            return incomplete
        end
    end
    event=circuit_logsumexp(Float64[t for t in terms if !isnothing(t)])
    isnothing(event) && return merge(incomplete,(mass_status="structural_zero",))
    logp=min(0.0,event)
    mass_status=iszero(exp(logp)) ? "numeric_underflow" : "supported"
    post=[isnothing(t) ? nothing : t-event for t in terms]
    forecasts=[m["forecast"] for m in members]
    width=prod(length(t["domain"]) for t in ticket["targets"])
    for (f,w,old) in zip(forecasts,mixed,prior.old)
        isnothing(w) && isnothing(old) && continue
        length(get(f,"structural_support",()))==length(get(f,"log_probabilities",()))==width &&
            all(i->!f["structural_support"][i] || f["log_probabilities"][i] isa Real &&
                isfinite(f["log_probabilities"][i]),1:width) ||
            return (;logp,weights,mass_status,posterior=nothing)
    end
    retained=findall(!isnothing,post)
    updated=[receipt_conditioned_forecast(members[i],feedback.members[i]) for i in retained]
    full = get(ticket,"receipt_parameter_conditioning",false) && all(!isnothing,updated)
    predictions = full ? circuit_predictive_logs(post[retained],updated,width) : circuit_predictive_logs(post,forecasts,width)
    prediction_scope = full ? "structure_and_parameters_on_original_input" : "same_input_frozen_parameters"
    compare(logs)=begin
        structure=compared_log_distributions(logs,post)
        prediction=compared_log_distributions(circuit_predictive_logs(logs,forecasts,width),predictions)
        (;structure,prediction)
    end
    return (;logp,weights,mass_status,posterior=(old=compare(prior.old),mixed=compare(mixed)),prediction_scope)
end

function numeric_effect_quantity(channel)
    startswith(channel,"translation-") && return (;kind="pixel_displacement",unit="pixel")
    startswith(channel,"count-") && return (;kind="component_count",unit="component")
    startswith(channel,"measurement-") && return (;kind="meter_occupancy",unit=METER_UNIT)
    return nothing
end

function numeric_effect_value(cell,kind)
    cell isa AbstractString || return nothing
    # The response schema uses the type-preserving encoding of raw effect measurements.
    pattern=kind=="pixel_displacement" ? r"^\[i(-?[0-9]+);i(-?[0-9]+);\]$" : r"^i([0-9]+);$"
    matched=match(pattern,cell)
    isnothing(matched) && return nothing
    values=tryparse.(Int,matched.captures)
    return any(isnothing,values) ? nothing : Int[values...]
end

function typed_numeric_surprise(ticket,actual,weights)
    isnothing(normalized_probability_total(weights)) && return NamedTuple[]
    forecasts=[m["forecast"] for m in ticket["members"]]
    sizes=[length(t["domain"]) for t in ticket["targets"]]
    active=findall(>(0),weights)
    all(i->forecasts[i]["status"]=="supported" &&
        !isnothing(normalized_probability_total(forecasts[i]["probabilities"])),active) || return NamedTuple[]
    errors=NamedTuple[]
    for port in ticket["numeric_ports"]
        position=port["position"]
        measured=numeric_effect_value(actual[position],port["kind"])
        isnothing(measured) && continue
        probabilities=sum(weights[i].*project_output(forecasts[i]["probabilities"],sizes,[position]) for i in active)
        prediction=sum(p.*x for (p,x) in zip(probabilities,port["values"]))
        residual=measured.-prediction
        push!(errors,(;channel=port["channel"],unit=port["unit"],absolute_error=sum(abs,residual),
            squared_error=sum(abs2,residual)))
    end
    return errors
end

function surprise_catalog(ticket,feedback)
    field(r,k,d=nothing)=isnothing(r) ? d : response_field(r,k,d)
    entries=Dict{String,NamedTuple}()
    function save(key,status,reason,value=nothing;unit=nothing,scope=nothing)
        entries[key]=(;status,reason,value,unit,scope)
    end
    status=feedback.mass_status
    old=feedback.log_probability
    propagated=propagated_surprise(ticket,feedback)
    change=feedback.change_comparison
    numeric=field(ticket,:numeric_encoding)
    ports=get(ticket,"numeric_ports",())
    # Categorical response IDs have no metric. A numeric encoding must name a
    # physical unit and one value per member of the frozen output carrier.
    full=length(feedback.actual)==1 ? only(feedback.actual) : nothing
    target=length(ticket["targets"])==1 ? only(ticket["targets"]) : nothing
    errors=String[field(m,:status,"") for m in feedback.members]
    failure=any(in(("failed","execution_error","worker_error")),errors)
    missing_status=failure ? "failed" : "incomplete"
    joint_prediction = field(feedback,:parameter_predictive_update)
    predictive = field(joint_prediction,:status)=="supported" ? joint_prediction : feedback.postdictive_update
    for variant in ("mixed","old")
        mixed=variant=="mixed"
        rate_missing=mixed && isnothing(propagated)
        logp=mixed && !rate_missing ? propagated.logp : old
        mass_status=mixed && !rate_missing ? propagated.mass_status : status
        numeric_errors = if !isempty(ports) && !rate_missing
            weights=mixed ? propagated.weights : [m["weight"] for m in ticket["members"]]
            typed_numeric_surprise(ticket,feedback.actual,weights)
        else
            ()
        end
        for key in ("absolute_error","squared_error")
            id=key*"."*variant
            if !isempty(ports)
                if rate_missing
                    save(id,"unsupported","no_qualified_change_rate")
                elseif isempty(numeric_errors)
                    save(id,missing_status,"unresolved_numeric_event_or_model")
                else
                    values=[(;r.channel,value=getproperty(r,Symbol(key)),unit=key=="absolute_error" ? r.unit : r.unit*"^2")
                        for r in numeric_errors]
                    save(id,"qualified","frozen_typed_effect_expectation",values;scope="per_typed_effect_port")
                end
            elseif isnothing(numeric)
                save(id,"inapplicable","categorical_carrier_has_no_numeric_encoding")
            elseif rate_missing
                save(id,"unsupported","no_qualified_change_rate")
            elseif isnothing(full) || isnothing(target) || mass_status ∉ ("supported","numeric_underflow")
                save(id,missing_status,"unresolved_numeric_event_or_model")
            else
                domain=target["domain"]
                values=field(numeric,:values)
                index=findfirst(==(full),domain)
                unit=field(numeric,:unit)
                if isnothing(values) || length(values)!=length(domain) || isnothing(index) || isnothing(unit) ||
                        !all(v->v isa Real && !(v isa Bool) && isfinite(v),values)
                    save(id,"unsupported","undeclared_numeric_domain_or_unit")
                else
                    weights=mixed ? propagated.weights : [m["weight"] for m in ticket["members"]]
                    mean=sum(w*sum(v*p for (v,p) in zip(values,m["forecast"]["probabilities"]))
                        for (w,m) in zip(weights,ticket["members"]) if w>0)
                    delta=values[index]-mean
                    save(id,"qualified","frozen_numeric_expectation",key=="absolute_error" ? abs(delta) : delta^2;
                        unit=key=="absolute_error" ? unit : string(unit,"^2"))
                end
            end
        end
        save("unsigned_reward_error."*variant,isnothing(field(ticket,:reward_contract)) ? "inapplicable" : "unsupported",
            isnothing(field(ticket,:reward_contract)) ? "no_public_reward_value_discount_contract" : "missing_verified_reward_read")
        for key in ("shannon","state_prediction_error")
            id=key*"."*variant
            if rate_missing
                save(id,"unsupported","no_qualified_change_rate")
            elseif mass_status=="structural_zero"
                save(id,"qualified","structural_zero",key=="shannon" ? "positive_infinity" : 1;
                    unit=key=="shannon" ? "nats" : "probability_error")
            elseif mass_status in ("supported","numeric_underflow") && !isnothing(logp)
                save(id,"qualified",mass_status,key=="shannon" ? -logp : -expm1(logp);
                    unit=key=="shannon" ? "nats" : "probability_error")
            else
                save(id,missing_status,"unresolved_frozen_event_mass")
            end
        end
        for (key,comparison,measure) in (("bayesian",feedback.bayesian_update,:kl),
                                          ("postdictive",field(predictive,:prediction),:kl))
            id=key*"."*variant
            if rate_missing
                save(id,"unsupported","no_qualified_change_rate")
            elseif !isnothing(propagated)
                result=field(field(propagated.posterior,Symbol(variant)),key=="bayesian" ? :structure : :prediction)
                kl=field(result,:kl)
                why=field(result,:status,"unresolved_propagated_posterior")
                extended=why=="support_excluded"
                save(id,!isnothing(kl) || extended ? "qualified" : missing_status,why,extended ? "positive_infinity" : kl;
                    unit="nats",scope=key=="bayesian" ? "structure_only" : field(propagated,:prediction_scope))
            else
                value=field(comparison,measure)
                scope=key=="postdictive" ? field(predictive,:scope) : field(comparison,:scope)
                why=field(comparison,:status,"missing_update_on_original_input")
                if !isnothing(value)
                    save(id,"qualified",why,value;unit="nats",scope)
                elseif why=="support_excluded"
                    save(id,"qualified",why,"positive_infinity";unit="nats",scope)
                else
                    save(id,isnothing(comparison) && status=="supported" ? "unsupported" : missing_status,why)
                end
            end
        end
    end
    for ref in (:uniform,:reset)
        c=field(feedback.confidence_comparison,ref)
        id="confidence_corrected."*String(ref)
        v=field(c,:structural_and_parameter_kl)
        if !isnothing(v)
            save(id,"qualified",field(c,:joint_qualification,"reference_posterior"),v;unit="nats",scope="structure_and_parameters")
        elseif !isnothing(field(field(c,:structure),:kl))
            structure=field(c,:structure)
            reason=field(structure,:status)=="support_excluded" ? "support_excluded" : "structure_marginal"
            save(id,"qualified",reason,field(structure,:kl);unit="nats",scope="structure_only")
        else
            save(id,isnothing(field(ticket,:confidence_references)) ? "unsupported" : missing_status,
                field(c,:status,"missing_qualified_reference_prior"))
        end
    end
    layers=field(change,:layers,())
    factor=isempty(layers) ? nothing : field(last(layers),:log_bayes_factor)
    if isnothing(factor)
        save("bayes_factor",isnothing(field(ticket,:change_hypothesis)) ? "unsupported" : missing_status,
            field(change,:status,"missing_same_domain_model_comparison"))
    else
        # A log representation also identifies ratios outside the floating range.
        save("bayes_factor","qualified","changed_over_old",factor;unit="log_ratio")
    end
    fit=variational_free_energy(ticket,feedback)
    entries["minimized_free_energy"]=fit.entry
    catalog=(;version="surprise-definitions/v1",before=ticket["before_ref"],prediction=feedback.prediction,
        model=ticket["model_ref"],command=ticket["command"],targets=ticket["targets"],weight_version=ticket["weight_version"],
        comparison="original_action_conditional_prediction",entries)
    return isnothing(fit.proof) ? catalog : merge(catalog,(variational_fit=fit.proof,))
end
