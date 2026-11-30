mutable struct HistoryLearning
    job::Union{Nothing,Task}
    submitted::Int
    needed::Bool
    scope::Union{Nothing,String}
    model::Union{Nothing,Dict{String,Any}}
    pending::Any
end

HistoryLearning() = HistoryLearning(nothing,0,false,nothing,nothing,nothing)

response_digest(value) = compute_digest(parse_json(JSON.json(value)))

mutable struct ResponseLearning
    job::Union{Nothing,Task}
    submitted::Int
    summaries::Vector{Any}
    scope::Union{Nothing,String}
    history::HistoryLearning
    level::Int
    dimensions::Tuple
    contrasts::Dict{Tuple{String,Int},Dict{Int,Set{Int}}}
    history_feature::Bool
    roles::Vector{String}
    role_contrasts::Dict{Tuple{String,Tuple},Dict{String,Set{Int}}}
    revision::Int
    observations::Dict{String,NamedTuple}
    coordinates::Bool
    schema::Vector{NamedTuple}
    frontier::BigInt
    circuit_ref::Union{Nothing,String}
    history_ref::Union{Nothing,String}
    spectral::Any
    worker::Any
    training_checkpoint::Any
    checkpoint_ref::Union{Nothing,String}
    catalogue::Vector{NamedTuple}
    targets::Vector{Int}
    pending::Any
end

ResponseLearning() = ResponseLearning(nothing,0,Any[],nothing,HistoryLearning(),-1,(7,4),Dict(),false,
    String[],Dict(),0,Dict(),false,NamedTuple[],big(0),nothing,nothing,nothing,nothing,nothing,nothing,NamedTuple[],Int[],nothing)

function response_class(row)
    row.state == "GAME_OVER" && return 3
    row.advanced && return 2
    return row.unchanged ? 0 : 1
end

response_action(row) = row.effects.action["id"]
history_action(action) = join(action_key(action),":")
history_response(row) = string(response_class(row),':',row.next_context)
function history_step(agenda,index)
    row = agenda.samples[index]
    scope = history_scope(agenda,row.next_context)
    output = if refined_history(scope)
        cell = public_history_cell(agenda,row.next_context,index;scope)
        response_digest((response=history_response(row),cell.definition,cell.value))
    else
        history_response(row)
    end
    return (input=history_action(row.effects.action),output,event=relation_ref(row))
end

function response_history_task(agenda,level)
    starts = Dict{Tuple{Int,Int},Vector{NamedTuple}}()
    origins = Dict{Tuple{Int,Int},String}()
    for (index,row) in enumerate(agenda.samples)
        row.level == level || continue
        key = (row.attempt,row.level)
        get!(origins,key,row.context)
        steps = get!(Vector{NamedTuple},starts,key)
        push!(steps,history_step(agenda,index))
    end
    isempty(starts) && return nothing
    active = (last(agenda.samples).attempt,level)
    haskey(origins,active) || return nothing
    scope = origins[active]
    episodes = [(;origin=scope,steps=starts[key]) for key in sort!(collect(keys(starts)))
        if origins[key] == scope]
    length(episodes) >= 2 || return nothing
    return (;episodes)
end

function invalidate_response_scores!(memory)
    memory.revision += 1
    empty!(memory.summaries)
    memory.scope = nothing
    memory.circuit_ref = nothing
end

function update_response_role_domain!(memory,agenda,row,outcome)
    isnothing(row.binding) && return false
    key = (row.context,relation_history_key(agenda,row.context,row.preceding))
    contrasts = get!(Dict{String,Set{Int}},memory.role_contrasts,key)
    outcomes = get!(Set{Int},contrasts,row.binding.appearance)
    push!(outcomes,outcome)
    stable = [role for (role,observations) in contrasts if length(observations) == 1]
    length(unique(only(contrasts[role]) for role in stable)) > 1 || return false
    admitted = sort!(union(memory.roles,stable))
    admitted == memory.roles && return false
    memory.roles = admitted
    return true
end

response_field(row,key,default=nothing) = row isa AbstractDict ? get(row,string(key),default) : get(row,key,default)

function frozen_response_features(event,declarations,checks)
    pre = Dict{String,Union{Nothing,Int}}()
    post = Dict{String,Union{Nothing,String}}()
    reads = Set{String}()
    channels = Set{Tuple{String,String}}()
    for group in declarations, claim in response_field(group,:claims,())
        def = string(response_field(claim,:definition))
        guard = string(response_field(claim,:guard))
        value = guard == "proven" ? 1 : guard == "disproven" ? 0 : nothing
        predicate = string(response_field(claim,:predicate,def))
        pre[predicate] = get(pre,predicate,value) == value ? value : nothing
        union!(reads,response_field(claim,:reads,String[]))
        push!(channels,(def,string(response_field(claim,:channel))))
    end
    for row in checks
        response_field(row,:event) == event || throw(ArgumentError("Response check belongs to another intervention"))
        def,channel = string(response_field(row,:definition)),string(response_field(row,:channel))
        (def,channel) in channels || continue
        actual = response_field(row,:actual)
        isnothing(actual) && continue
        value = sprint(compute_wire,parse_json(JSON.json(actual)))
        post[channel] = get(post,channel,value) == value ? value : nothing
    end
    return (;pre,post,reads=sort!(collect(reads)))
end

response_variable(kind,id,domain;phase="before") = (;kind,id,domain,phase)
function response_schema(memory,agenda)
    active = [row for row in agenda.samples if row.level == memory.level]
    schema = NamedTuple[response_variable("action","public-action",collect(1:7))]
    memory.history_feature && push!(schema,response_variable("last_action","previous-public-action",collect(0:7)))
    isempty(memory.roles) || push!(schema,response_variable("role","selected-component-profile",copy(memory.roles)))
    if memory.coordinates
        for axis in ("x","y")
            push!(schema,response_variable(axis,"public-click-"*axis,collect(0:63)))
        end
    end
    for context in sort!(collect(keys(agenda.history_scopes)))
        refined_history(history_scope(agenda,context)) || continue
        cells = [public_history_cell(agenda,context,row.preceding) for row in active if row.context == context]
        isempty(cells) && continue
        push!(schema,response_variable("public_history",first(cells).definition,
            sort!(unique(response_digest(cell.value) for cell in cells))))
    end
    observations = [memory.observations[relation_ref(row)] for row in active if haskey(memory.observations,relation_ref(row))]
    pre = sort!(unique([id for o in observations for id in keys(o.pre)]))
    for id in pre
        push!(schema,response_variable("predicate",id,[0,1]))
    end
    post = sort!(unique([id for o in observations for id in keys(o.post)]))
    for id in post
        domain = sort!(unique([o.post[id] for o in observations if !isnothing(get(o.post,id,nothing))]))
        isempty(domain) || push!(schema,response_variable("effect",id,domain;phase="receipt"))
    end
    push!(schema,response_variable("response","public-action-response",collect(0:3);phase="receipt"))
    return schema
end

function observe_response!(memory,agenda;refinement=nothing,declarations=(),checks=())
    row = last(agenda.samples)
    event = relation_ref(row)
    observed = frozen_response_features(event,declarations,checks)
    if haskey(memory.observations,event)
        memory.observations[event] == observed || error("Conflicting frozen evidence for a confirmed event")
        return nothing
    end
    memory.observations[event] = observed
    level_changed = row.level != memory.level
    if level_changed
        memory.level = row.level
        memory.history_feature = false
        memory.coordinates = false
        empty!(memory.roles)
        empty!(memory.contrasts)
        empty!(memory.role_contrasts)
        memory.history.needed = false
        memory.history.model = nothing
        memory.history.scope = nothing
        memory.history_ref = nothing
        memory.spectral = nothing
    end
    id = response_action(row)
    histories = get!(Dict{Int,Set{Int}},memory.contrasts,(row.context,id))
    previous = first(previous_key(agenda,row.preceding))
    outcome = response_class(row)
    push!(get!(Set{Int},histories,previous),outcome)
    had_history,had_coordinates = memory.history_feature,memory.coordinates
    memory.history_feature |= length(unique(only(s) for s in values(histories) if length(s) == 1)) > 1
    roles_changed = update_response_role_domain!(memory,agenda,row,outcome)
    # The command fixes every public parameter before a reply. Non-click rows
    # leave both coordinates unbound rather than using a background pixel.
    memory.coordinates |= id == 6
    old = memory.schema
    novel_feature = any(!any(v->v.kind=="predicate" && v.id==id,old) for id in keys(observed.pre)) ||
        any(!isnothing(value) && !any(v->v.kind=="effect" && v.id==id && value in v.domain,old) for (id,value) in observed.post)
    scope = history_scope(agenda,row.context)
    novel_history = if refined_history(scope)
        cell = public_history_cell(agenda,row.context,row.preceding)
        !any(v->v.id==cell.definition && response_digest(cell.value) in v.domain,old)
    else
        false
    end
    if level_changed || roles_changed || had_history != memory.history_feature || had_coordinates != memory.coordinates ||
            novel_feature || novel_history || !isnothing(refinement)
        memory.schema = response_schema(memory,agenda)
    end
    memory.dimensions = Tuple(length(v.domain) for v in memory.schema)
    if old != memory.schema || row.advanced
        invalidate_response_scores!(memory)
        if old != memory.schema
            memory.frontier = big(0)
            memory.checkpoint_ref = nothing
            memory.training_checkpoint = nothing
            empty!(memory.catalogue)
        end
    end
    if !isnothing(memory.scope)
        row_encoding = response_encoding(memory,agenda,row)
        valid_response_support(memory.summaries,row_encoding,memory.targets,memory.dimensions) || invalidate_response_scores!(memory)
    end
    memory.history.needed |= memory.history_feature || !isnothing(refinement)
    if !isnothing(memory.history.model)
        if !isnothing(refinement) || current_history_state(memory.history.model,agenda,row.next_context).status == :contradicted
            memory.history.model = nothing
            memory.history.scope = nothing
            memory.history_ref = nothing
            memory.history.needed = true
        end
    end
    return nothing
end

function response_conditions(schema,agenda,context,preceding,action,role,predicates)
    id,x,y = action_key(action)
    return map(schema) do v
        value = if v.kind == "action"
            id
        elseif v.kind == "last_action"
            first(previous_key(agenda,preceding))
        elseif v.kind == "role"
            role
        elseif v.kind == "x" || v.kind == "y"
            id == 6 ? (v.kind == "x" ? x : y) : nothing
        elseif v.kind == "public_history"
            cell = public_history_cell(agenda,context,preceding)
            cell.definition == v.id ? response_digest(cell.value) : nothing
        elseif v.kind == "predicate"
            get(predicates,v.id,nothing)
        end
        i = findfirst(isequal(value),v.domain)
        isnothing(i) ? nothing : i-1
    end
end

function response_encoding(memory,agenda,row)
    schema = memory.schema
    observed = get(memory.observations,relation_ref(row),(pre=Dict(),post=Dict(),reads=String[]))
    role = isnothing(row.binding) ? nothing : row.binding.appearance
    input = filter(v->v.phase=="before",schema)
    before = response_conditions(input,agenda,row.context,row.preceding,row.effects.action,role,observed.pre)
    after = map(filter(v->v.phase=="receipt",schema)) do v
        value = v.kind == "response" ? response_class(row) : get(observed.post,v.id,nothing)
        i = findfirst(isequal(value),v.domain)
        isnothing(i) ? nothing : i-1
    end
    return (;event=relation_ref(row),values=[before;after],conditions=before,context=row.context,
        previous=first(previous_key(agenda,row.preceding)),action=action_key(row.effects.action),role,reads=observed.reads)
end

circuit_leaf(i) = (;kind="category",variable=i-1)
circuit_product(xs) = isempty(xs) ? (;kind="one") : length(xs)==1 ? only(xs) : (;kind="product",children=xs)
circuit_mixture(xs) = (;kind="sum",children=xs)

# Pair/list codes enumerate every finite ordered tree. The global cursor and all
# decoded structures use integer coordinates, so each search slice is resumable.
function circuit_unpair(n)
    k = (isqrt(8n+1)-1)÷2
    b = n-k*(k+1)÷2
    return k-b,b
end

function decode_circuit(code,dimensions)
    tag,rest = mod(code,5),code÷5
    tag == 0 && return iszero(rest) ? (;kind="one") : nothing
    if tag == 1
        return rest < length(dimensions) ? circuit_leaf(Int(rest)+1) : nothing
    elseif tag == 2
        v,k = circuit_unpair(rest)
        v < length(dimensions) && k < dimensions[Int(v)+1] || return nothing
        return (;kind="indicator",variable=Int(v),value=Int(k))
    end
    children = NamedTuple[]
    while rest > 0
        child,rest = circuit_unpair(rest-1)
        part = decode_circuit(child,dimensions)
        isnothing(part) && return nothing
        push!(children,part)
    end
    length(children)>=2 || return nothing
    return (;kind=tag==3 ? "sum" : "product",children)
end

function circuit_scope(node)
    node.kind == "one" && return Set{Int}()
    node.kind == "shared" && return circuit_scope(node.child)
    node.kind in ("category","indicator") && return Set([node.variable])
    children = circuit_scope.(node.children)
    any(isnothing,children) && return nothing
    scope = union(children...)
    if node.kind == "sum"
        all(==(scope),children) || return nothing
    else
        all(!isempty,children) && sum(length,children)==length(scope) || return nothing
    end
    return scope
end

# Compare joint versus single-variable empirical conditional log loss. Only
# completely measured interventions enter this directional structure proposal.
function response_joint_residual(rows,i,j,target)
    cells = Dict{Tuple,Dict{Int,Int}}()
    left = Dict{Int,Dict{Int,Int}}()
    right = Dict{Int,Dict{Int,Int}}()
    for row in rows
        a,b,y = row.values[i],row.values[j],row.values[target]
        any(isnothing,(a,b,y)) && continue
        for (table,key) in ((cells,(a,b)),(left,a),(right,b))
            counts = get!(Dict{Int,Int},table,key)
            counts[y] = get(counts,y,0)+1
        end
    end
    loss(table) = sum(n*log(sum(values(counts))/n) for counts in values(table) for n in values(counts);init=0.0)
    return min(loss(left),loss(right))-loss(cells)
end

function context_split(dimensions,variables;sharing=Dict(),target=lastindex(dimensions))
    branches = NamedTuple[]
    for values in Iterators.product((0:dimensions[i]-1 for i in variables)...)
        factors = NamedTuple[(kind="indicator",variable=i-1,value=v) for (i,v) in zip(variables,values)]
        for i in eachindex(dimensions)
            i in variables && continue
            leaf = circuit_leaf(i)
            if i==target && haskey(sharing,values)
                leaf = (;kind="shared",id=sharing[values],child=leaf)
            end
            push!(factors,leaf)
        end
        push!(branches,circuit_product(factors))
    end
    return length(branches)>1 ? circuit_mixture(branches) : only(branches)
end

function repeated_subdistributions(rows,variables,target,width)
    cells = Dict{Tuple,Vector{Int}}()
    for row in rows
        key=Tuple(row.values[i] for i in variables)
        y=row.values[target]
        (isnothing(y) || any(isnothing,key)) && continue
        get!(() -> zeros(Int,width),cells,key)[y+1]+=1
    end
    groups = Dict{Tuple,Vector{Tuple}}()
    for (cell,counts) in cells
        profile = Tuple(counts .÷ reduce(gcd,counts))
        push!(get!(Vector{Tuple},groups,profile),cell)
    end
    return Dict(cell=>response_digest((target,profile)) for (profile,cells) in groups for cell in cells if length(cells)>1)
end

function response_structures(schema,cursor,budget;training=(),target=length(schema))
    dims = length.(getproperty.(schema,:domain))
    full = circuit_product(circuit_leaf.(eachindex(schema)))
    structures = NamedTuple[]
    function admit(tree,source,prior)
        any(s->s.tree==tree,structures) || push!(structures,(;tree,source,prior))
    end
    # Each named family has explicit prior mass; additional frontier candidates
    # draw from a separate prefix-code prior, independent of how many are ready.
    admit(full,"independent",1/2)
    admit(circuit_mixture([full,full]),"latent-split",1/4)
    # The work page bounds search effort. Shared latent arity increases without
    # prescribing a maximum number of mechanisms or an application-specific class.
    arity = 2+ndigits(cursor÷budget+1;base=2)-1
    arity>2 && admit(circuit_mixture(fill(full,arity)),"latent-split-"*string(arity),exp2(-arity-3))
    pre = findall(v->v.kind in ("predicate","role","public_history"),schema)
    if !isempty(pre)
        active = pre[1+Int(mod(cursor÷budget,length(pre)))]
        admit(context_split(dims,[active]),"pre-action-context-split",1/8)
    end
    if !isempty(training)
        variables = findall(v->v.phase=="before" && length(v.domain)>1,schema)
        pairs = [(i,j) for i in variables for j in variables if i<j && dims[i]*dims[j]<=budget]
        if !isempty(pairs)
            pair = argmax(ij->response_joint_residual(training,ij...,target),pairs)
            if response_joint_residual(training,pair...,target)>sqrt(eps())
                subset = collect(pair)
                admit(context_split(dims,subset),"joint-conditional-residual",1/16)
                sharing = repeated_subdistributions(training,subset,target,dims[target])
                isempty(sharing) || admit(context_split(dims,subset;sharing,target),"shared-response-factors",1/32)
            end
        end
    end
    scope = Set(0:length(schema)-1)
    for rank in cursor:cursor+budget-1
        tree = decode_circuit(rank,dims)
        isnothing(tree) || circuit_scope(tree) != scope || admit(tree,"grammar-"*string(rank),exp2(-2log2(Float64(rank+2))-4))
    end
    return structures,cursor+budget
end
function circuit_table(worker,snapshot,models,conditions,width,targets)
    isempty(conditions) && return Dict{Tuple,Any}()
    evidence = [Any[condition...;fill(nothing,width-length(condition))] for condition in conditions]
    by_model = map(models) do m
        result = compute_request!(worker,snapshot,"query_circuit",
            (;artifact=m["artifact"],evidence,target=targets.-1))
        compute_has_value(result) || return nothing
        rows = result.value["rows"]
        length(rows) == length(conditions) || error("Circuit query lost conditions")
        return [r["status"] == "supported" && !isnothing(normalized_probability_total(r["probabilities"])) ?
            Float64.(r["probabilities"])./sum(r["probabilities"]) : nothing for r in rows]
    end
    any(isnothing,by_model) && return Dict{Tuple,Any}()
    return Dict(Tuple(c)=>[model[i] for model in by_model] for (i,c) in enumerate(conditions)
        if all(model->!isnothing(model[i]),by_model))
end

function outcome_category(row,targets,dimensions)
    n = 0
    for i in targets
        value = row.values[i]
        isnothing(value) && return nothing
        n = n*dimensions[i]+value
    end
    return n+1
end

# A positive, surprising stochastic observation remains evidence for the next
# frozen fit. An impossible observation invalidates the competing posterior.
function valid_response_support(summaries,row,targets,dimensions)
    isempty(targets) && return true
    category = outcome_category(row,targets,dimensions)
    isnothing(category) && return true
    return all(s->s.context!=row.context || s.action!=row.action || s.conditions!=row.conditions ||
        all(p->p[category]>0,s.probabilities),summaries)
end

function response_log_weights(prior,losses)
    logits = log.(prior) .- losses
    maximum(logits) == -Inf && return nothing
    exp_weights = exp.(logits .- maximum(logits))
    return exp_weights ./ sum(exp_weights)
end

function score_response_models(worker,snapshot,models,structures,training,validation,schema,targets)
    dimensions = length.(getproperty.(schema,:domain))
    input = filter(v->v.phase=="before",schema)
    role_index = findfirst(v->v.kind=="role",input)
    optional = findall(v->v.kind=="predicate",input)
    # Missing preconditions are marginalized; missing outputs are never negative instances.
    stripped(c,indices) = [i in indices ? nothing : v for (i,v) in enumerate(c)]
    witnessed = unique([Tuple(row.conditions) for row in [training;validation]])
    conditions = unique(Tuple[witnessed;[Tuple(stripped(c,optional)) for c in witnessed]])
    axes = findall(v->v.kind in ("x","y"),input)
    if !isnothing(role_index)
        union!(conditions,[Tuple(stripped(c,axes)) for c in conditions])
        union!(conditions,[Tuple(stripped(c,[role_index;axes])) for c in conditions])
    end
    predictions = circuit_table(worker,snapshot,models,conditions,length(schema),targets)
    baseline = ones(prod(dimensions[targets]))
    for row in training
        target = outcome_category(row,targets,dimensions)
        isnothing(target) || (baseline[target] += 1)
    end
    baseline ./= sum(baseline)
    prior = getproperty.(structures,:prior)
    prior ./= sum(prior)
    weights = copy(prior)
    losses = zeros(length(models))
    evaluations = NamedTuple[]
    for row in validation
        distributions = get(predictions,Tuple(row.conditions),nothing)
        target = outcome_category(row,targets,dimensions)
        (isnothing(distributions) || isnothing(target)) && continue
        mixture = sum(w .* p for (w,p) in zip(weights,distributions))
        role_mass(mask) = begin
            p = get(predictions,Tuple(stripped(row.conditions,mask)),nothing)
            isnothing(p) ? nothing : sum(w * model[target] for (w,model) in zip(weights,p))
        end
        marginal_p = isnothing(role_index) ? nothing : role_mass([role_index;axes])
        role_p = isnothing(role_index) ? nothing : role_mass(axes)
        probability = mixture[target]
        probability > 0 || continue
        push!(evaluations,(;row.event,key=(row.previous,first(row.action),row.role),model_loss=-log(probability),
            baseline_loss=-log(baseline[target]),role_loss=isnothing(role_p) || role_p<=0 ? nothing : -log(role_p),
            marginal_loss=isnothing(marginal_p) || marginal_p<=0 ? nothing : -log(marginal_p),
            brier=sum((mixture[j]-(j==target))^2 for j in eachindex(mixture)),confidence=maximum(mixture),correct=argmax(mixture)==target))
        losses .-= log.([p[target] for p in distributions])
        updated = response_log_weights(prior,losses)
        isnothing(updated) && return nothing
        weights = updated
    end
    isempty(evaluations) && return nothing
    bins = map(0:9) do i
        subset = filter(e->min(9,floor(Int,10e.confidence))==i,evaluations)
        (;lower=i/10,upper=(i+1)/10,count=length(subset),confidence=isempty(subset) ? nothing : sum(e.confidence for e in subset)/length(subset),
            frequency=isempty(subset) ? nothing : count(e->e.correct,subset)/length(subset))
    end
    role_tests = filter(e->!isnothing(last(e.key)),evaluations)
    role_improves = isnothing(role_index) || (length(unique(last(e.key) for e in role_tests))>=2 &&
        all(e->!isnothing(e.marginal_loss)&&!isnothing(e.role_loss),role_tests) && sum(e.role_loss for e in role_tests)<sum(e.marginal_loss for e in role_tests))
    accepted = length(evaluations)==length(validation) &&
        sum(e.model_loss for e in evaluations)<sum(e.baseline_loss for e in evaluations)
    calibration = (;accepted,role_improves,events=getproperty.(validation,:event),evaluations,bins,
        scope="prequential-heldout-prediction",intervention_control="unqualified",
        identification="conditional on recorded public state and intervention protocol",
        role_comparison="both conditionals marginalize absolute coordinates",brier=sum(e.brier for e in evaluations)/length(evaluations))
    # Only score a publicly grounded design and context; transfer to unseen
    # coordinates or objects needs an independently qualified selector.
    seen = Set{Tuple}()
    summaries = Any[]
    qualified = Set(e.event for e in evaluations)
    for row in validation
        row.event in qualified || continue
        !role_improves && first(row.action)==6 && !isnothing(row.role) && continue
        for c in (Tuple(row.conditions),Tuple(stripped(row.conditions,optional)))
            id = (row.context,row.action,row.role,c)
            id in seen && continue
            push!(seen,id)
            haskey(predictions,c) || continue
            p = predictions[c]
            push!(summaries,(;row.context,row.action,row.role,conditions=collect(c),probabilities=p,
                information=model_information(weights,p)))
        end
    end
    return (;weights,prior,summaries,calibration)
end

function response_training_policy(config)
    source = isnothing(config) ? (;) : config
    getparam(k,d) = response_field(source,k,d)
    steps,work,threads,seed,rate = getparam(:steps,128),getparam(:structure_work,32),getparam(:threads,1),
        getparam(:seed,0),getparam(:rate,0.05)
    all(p->p isa Integer && !(p isa Bool) && p>0,(steps,work,threads)) && seed isa Integer &&
        !(seed isa Bool) && rate isa Real && isfinite(rate) && rate>0 || throw(ArgumentError("Invalid circuit training policy"))
    return (;steps,work,seed,backend=(;optimizer="adam",rate,threads,device="cpu"))
end

function request_response_model!(memory,worker,agenda,snapshot,batch;policy=nothing,resume=false)
    isnothing(memory.job) && !isempty(agenda.samples) || return
    n = length(agenda.samples)
    (n-memory.submitted >= batch || (resume && n==memory.submitted)) && !last(agenda.samples).advanced || return
    fitting = response_training_policy(policy)
    schema,level,revision = deepcopy(memory.schema),memory.level,memory.revision
    dimensions = length.(getproperty.(schema,:domain))
    rows = [response_encoding(memory,agenda,row) for row in agenda.samples if row.level==level]
    length(rows)>=max(batch,4) || return
    held = max(2,length(rows)÷5)
    training,validation = rows[1:end-held],rows[end-held+1:end]
    length(unique(last(row.values) for row in training))>=2 || any(v->v.kind=="effect",schema) || return
    targets = [length(schema)]
    # Evaluate one finite joint query per slice. Other effect queries remain
    # eligible in following slices without materializing an exponential tensor.
    effects = findall(v->v.kind=="effect",schema)
    candidates = filter(i->length(schema[i].domain)>1 && all(r->!isnothing(r.values[i]),validation),effects)
    if !isempty(candidates)
        pushfirst!(targets,candidates[1+Int(mod(memory.frontier÷fitting.work,length(candidates)))])
    end
    proposed,next = response_structures(schema,memory.frontier,fitting.work;training,target=first(targets))
    identities = Set(response_digest(s.tree) for s in memory.catalogue)
    for s in proposed
        identity = response_digest(s.tree)
        identity in identities && continue
        push!(identities,identity)
        push!(memory.catalogue,(;s...,identity,generated_at=snapshot,source_events=getproperty.(training,:event)))
    end
    structures = copy(memory.catalogue)
    events_digest = response_digest(rows)
    cursor = string(memory.frontier)
    memory.submitted = n
    role_domain = copy(memory.roles)
    history_feature = memory.history_feature
    memory.worker = worker
    memory.pending = (;snapshot,batch,submitted=n,schema=response_digest(schema),events_digest,worker.pin,worker.config_digest,
        policy=(steps=fitting.steps,structure_work=fitting.work,seed=fitting.seed,threads=fitting.backend.threads,rate=fitting.backend.rate))
    samples = [(;r.event,r.values) for r in training]
    fit_digest = response_digest((;schema,samples,worker.pin,worker.config_digest,fitting.seed,policy=fitting.backend))
    prior_fit = memory.training_checkpoint
    reusable = !isnothing(prior_fit) && prior_fit["fit_digest"]==fit_digest ?
        Dict(response_digest(s["tree"])=>m for (s,m) in zip(prior_fit["structures"],prior_fit["models"])) : Dict()
    memory.job = @async begin
        steps = fitting.steps
        policy = fitting.backend
        models = Dict{String,Any}[]
        qualified = NamedTuple[]
        excluded = NamedTuple[]
        remaining = NamedTuple[]
        schema_sha256 = response_digest(schema)
        for s in structures
            payload = (;dimensions,units=1,steps,samples,fitting.seed,schema_sha256,structure=s.tree,policy)
            old = get(reusable,response_digest(s.tree),nothing)
            isnothing(old) || (payload = merge(payload,(resume=old,)))
            answer = compute_request!(worker,snapshot,"train_circuit",payload)
            if !compute_has_value(answer) || answer.value["status"]!="fitted"
                if answer.execution_status=="completed" && answer.semantic_status=="conflict" && answer.value isa AbstractDict
                    push!(excluded,(;s.identity,reason=answer.value["reason"],reads=answer.value["read_events"]))
                else
                    push!(remaining,(;s.identity,answer.execution_status,answer.semantic_status,answer.detail))
                end
                continue
            end
            push!(qualified,s)
            model = answer.value
            model["events"]==getproperty.(training,:event) && model["sample_count"]==length(training) ||
                error("Circuit worker changed the frozen interventions")
            push!(models,model)
        end
        isempty(models) && return nothing
        scored = score_response_models(worker,snapshot,models,qualified,training,validation,schema,targets)
        isnothing(scored) && return nothing
        return (;format="response-ensemble/v2",snapshot,schema,dimensions,level,revision,targets,structures=qualified,catalogue=structures,excluded,remaining,models,fit_digest,fitting,
            model=first(models),role_domain,history_feature,optimization_steps=steps,
            uncertainty=(target="declared-structure-ensemble",parameter="point-fit",unmeasured_input="marginalized",
                outcome_noise="within-model-entropy-excluded"),events=getproperty.(rows,:event),
            events_digest,cursor,next=string(next),worker_pin=worker.pin,config_digest=worker.config_digest,scored...)
    end
    return nothing
end

function store_response_record(store,folder,result)
    bytes = Vector{UInt8}(codeunits(JSON.json(result)))
    ref = write_blob(store,bytes)
    atomic_json(store_path(store,"learning",folder,response_field(result,:snapshot)*".json"),result)
    return ref
end

function collect_response_model!(memory,store,agenda)
    (isnothing(memory.job) || !istaskdone(memory.job)) && return
    result = fetch(memory.job)
    memory.job = nothing
    memory.pending = nothing
    isnothing(result) && return
    rows = [response_encoding(memory,agenda,r) for r in agenda.samples if r.level==memory.level]
    prefix = length(rows)>=length(result.events) && response_digest(rows[1:length(result.events)])==result.events_digest
    compatible = result.revision==memory.revision && result.level==memory.level && prefix && !last(agenda.samples).advanced
    scored = nothing
    if compatible && length(rows)>length(result.events)
        cut = length(result.model["events"])
        scored = score_response_models(memory.worker,result.snapshot,result.models,result.structures,rows[1:cut],
            rows[cut+1:end],result.schema,result.targets)
    end
    applicable = compatible && (length(rows)==length(result.events) || !isnothing(scored))
    record = (;result...,applicable,activation_events=compatible ? getproperty.(rows,:event) : String[],
        activation_digest=compatible ? response_digest(rows) : nothing)
    isnothing(scored) || (record = merge(record,scored))
    ref = store_response_record(store,"circuits",record)
    if compatible
        memory.frontier = parse(BigInt,result.next)
        memory.training_checkpoint = parse_json(JSON.json((;record.fit_digest,record.structures,record.models)))
        memory.checkpoint_ref = ref
        if applicable && record.calibration.accepted
            memory.summaries = record.summaries
            memory.targets = collect(Int,record.targets)
            memory.scope = result.snapshot
            memory.circuit_ref = ref
        else
            empty!(memory.summaries)
            memory.scope = nothing
            memory.circuit_ref = nothing
        end
        applicable || (memory.submitted = length(agenda.samples)-length(rows)+length(result.events)-1)
    end
    return nothing
end

"""Mutual information for a normalized prior and comparable conditional predictions."""
function model_information(prior,predictions)
    length(prior)==length(predictions) && !isempty(prior) || throw(ArgumentError("Missing model distribution"))
    isnothing(normalized_probability_total(prior)) && throw(ArgumentError("Unnormalized model prior"))
    width = length(first(predictions))
    all(p->length(p)==width && !isnothing(normalized_probability_total(p)),predictions) ||
        throw(ArgumentError("Incomparable response distributions"))
    mixture = [sum(w*p[j] for (w,p) in zip(prior,predictions)) for j in 1:width]
    return max(0.0,sum(w*p[j]*log(p[j]/mixture[j]) for (w,p) in zip(prior,predictions)
        for j in eachindex(p) if w>0 && p[j]>0;init=0.0))
end

function circuit_experiment_scores(memory,agenda;context=nothing,decision=nothing,declarations=())
    scores = Dict{PublicActionKey,Float64}()
    isnothing(memory.scope) && return scores
    input = filter(v->v.phase=="before",memory.schema)
    common = frozen_response_features("",declarations,()).pre
    current = isnothing(decision) ? () : get(decision,:ranked,())
    inputs = Dict(action_key(item.action)=>frozen_response_features("",get(item,:forecasts,()),()).pre for item in current)
    groups = isnothing(decision) ? nothing : decision.groups
    for row in memory.summaries
        ctx = isnothing(context) ? row.context : context
        row.context == ctx || continue
        action = concrete_action(Tuple(row.action))
        id,x,y = action_key(action)
        role = if id != 6 || isnothing(groups)
            row.role
        else
            component = point_component(groups,(x,y))
            isnothing(component) ? nothing : click_profile(component,(x,y))
        end
        role == row.role || continue
        predicates = get(inputs,action_key(action),common)
        conditions = response_conditions(input,agenda,ctx,agenda.previous,action,role,predicates)
        conditions == row.conditions || continue
        scores[action_key(action)] = row.information
    end
    return scores
end

function circuit_information_proposal(decision,scores,scope)
    isnothing(scope) && return nothing
    ready = filter(r->get(scores,action_key(r.action),0.0)>0,decision.ranked)
    isempty(ready) && return nothing
    winner = argmax(r->scores[action_key(r.action)],ready)
    baseline = first(sort!(collect(ready);by=r->r.rank,alg=Base.Sort.MergeSort)).action
    info = scores[action_key(winner.action)]
    return (;action=winner.action,intent=:test_circuit_structure,tests=NamedTuple[],reads=[scope],information=info,
        obligation=(circuit=scope,baseline,unit="nats",target="declared-structure-ensemble"))
end

function history_walk(model,steps)
    state = model["initial"]
    for step in steps
        edge = get(model["edges"][string(state)],step.input,nothing)
        isnothing(edge) && return (;status=:unknown,state,event=step.event)
        edge["output"] == step.output || return (;status=:contradicted,state,event=step.event)
        state = edge["state"]
    end
    return (;status=:supported,state,event=nothing)
end

function current_history_state(model,agenda,context)
    prior = Int[]
    index = agenda.previous
    while index != 0
        row = agenda.samples[index]
        row.advanced && break
        push!(prior,index)
        index = row.preceding
    end
    reverse!(prior)
    origin = isempty(prior) ? context : agenda.samples[first(prior)].context
    origin == model["origin"] || return (;status=:out_of_scope,state=nothing,event=nothing)
    return history_walk(model,(history_step(agenda,index) for index in prior))
end

function request_history_model!(memory,worker,agenda,snapshot,batch;priority=false)
    fit = memory.history
    fit.needed && isnothing(fit.job) || return
    n = length(agenda.samples)
    n > fit.submitted && (priority || n-fit.submitted >= batch) || return
    fit.submitted = n
    level = memory.level
    corpus = response_history_task(agenda,level)
    isnothing(corpus) && return
    fit.pending = (;snapshot,batch,submitted=n,corpus_digest=response_digest(corpus),worker.pin,worker.config_digest)
    fit.job = Threads.@spawn begin
        response = compute_request!(worker,snapshot,"learn_history",corpus)
        return (;snapshot,level,corpus,response,worker_pin=worker.pin,config_digest=worker.config_digest)
    end
    return nothing
end

function collect_history_model!(memory,store,agenda)
    fit = memory.history
    (isnothing(fit.job) || !istaskdone(fit.job)) && return
    result = fetch(fit.job)
    fit.job = nothing
    fit.pending = nothing
    reply = result.response
    learned = compute_has_value(reply) && reply.value["status"] == "learned"
    model = learned ? reply.value : nothing
    corpus = result.level == memory.level ? response_history_task(agenda,result.level) : nothing
    frozen_corpus = isnothing(corpus) ? nothing : Dict(s.event=>(ep.origin,s.input,s.output) for ep in corpus.episodes for s in ep.steps)
    same_sources = !isnothing(frozen_corpus) && all(get(frozen_corpus,s.event,nothing)==(ep.origin,s.input,s.output)
        for ep in result.corpus.episodes for s in ep.steps)
    applicable = if learned && same_sources
        reads = sort!([step.event for ep in result.corpus.episodes for step in ep.steps])
        model["read_events"] == reads || error("History learner changed the source evidence")
        all(ep->ep.origin == model["origin"] && history_walk(model,ep.steps).status != :contradicted,corpus.episodes)
    else
        false
    end
    spectral = reply.value isa AbstractDict ? get(reply.value,"spectral_research",nothing) : nothing
    record = (;format="response-history/v2",result.snapshot,result.level,result.worker_pin,result.config_digest,
        corpus_digest=response_digest(result.corpus),episodes=result.corpus.episodes,model,applicable,spectral,
        reply.execution_status,reply.semantic_status,reply.detail)
    ref = store_response_record(store,"histories",record)
    if applicable
        fit.model = model
        fit.scope = result.snapshot
        memory.history_ref = ref
    end
    if same_sources && !isnothing(spectral)
        memory.spectral = spectral
        isnothing(fit.model) && (memory.history_ref = ref)
    end
    return nothing
end

function history_experiment(memory,agenda,context,level)
    fit = memory.history
    (isnothing(fit.model) || level != memory.level) && return nothing
    binding = current_history_state(fit.model,agenda,context)
    binding.status == :supported || return nothing
    edges = fit.model["edges"][string(binding.state)]
    return (;scope=fit.scope,state=binding.state,edges)
end

function response_artifact_refs(memory)
    return (;format="response-refs/v2",circuit=memory.circuit_ref,history=memory.history_ref,
        schema=response_digest(memory.schema),frontier=string(memory.frontier),level=memory.level,checkpoint=memory.checkpoint_ref,
        submitted=memory.submitted,history_submitted=memory.history.submitted,pending=memory.pending,history_pending=memory.history.pending)
end

function recover_response_observations!(memory,store,agenda)
    for (index,row) in enumerate(agenda.samples)
        event = relation_ref(row)
        haskey(memory.observations,event) && continue
        path = store_path(store,"events",event*".json")
        declarations,checks = (),()
        if isfile(path)
            saved = read_json(path)
            saved["event_id"] == event || error("Mismatched response event identity")
            command = saved["command_ref"]
            before = store_path(store,"decisions",command*".json")
            after = store_path(store,"checks",command*".json")
            if isfile(before)
                declarations = [(claims=get(read_json(before),"effect_declarations",[]),)]
            end
            if isfile(after)
                record = read_json(after)
                get(record,"event_ref",event)==event || error("Mismatched response check source")
                checks = get(record,"effect_query_checks",[])
            end
        end
        prefix = (;samples=@view(agenda.samples[1:index]),previous=index,agenda.history_scopes)
        observe_response!(memory,prefix;declarations,checks)
    end
end

function restore_response_artifacts!(memory,store,agenda,worker;refs=nothing)
    recover_response_observations!(memory,store,agenda)
    isnothing(refs) && return (;circuit=:absent,history=:absent)
    valid = response_field(refs,:format)=="response-refs/v2" && response_field(refs,:level)==memory.level &&
        response_field(refs,:schema)==response_digest(memory.schema)
    valid || return (;circuit=:rebuild,history=:rebuild)
    memory.frontier = parse(BigInt,response_field(refs,:frontier,"0"))
    memory.submitted = min(length(agenda.samples),response_field(refs,:submitted,0))
    memory.history.submitted = min(length(agenda.samples),response_field(refs,:history_submitted,0))
    validate(record,format) = get(record,"format",nothing)==format && !isnothing(worker) &&
        record["level"]==memory.level && record["worker_pin"]==worker.pin && record["config_digest"]==worker.config_digest
    checkpoint = response_field(refs,:checkpoint)
    if !isnothing(checkpoint)
        r = parse_json(String(read_blob(store,checkpoint)))
        if validate(r,"response-ensemble/v2") && response_digest(r["schema"])==response_digest(memory.schema)
            memory.training_checkpoint = Dict(k=>r[k] for k in ("fit_digest","structures","models"))
            memory.checkpoint_ref = checkpoint
            memory.catalogue = NamedTuple[(tree=s["tree"],source=s["source"],prior=s["prior"],identity=s["identity"],
                generated_at=s["generated_at"],source_events=s["source_events"]) for s in r["catalogue"]]
        end
    end
    circuit,history = :absent,:absent
    circuit_ref = response_field(refs,:circuit)
    if !isnothing(circuit_ref)
        circuit = :rebuild
        r = parse_json(String(read_blob(store,circuit_ref)))
        rows = [response_encoding(memory,agenda,row) for row in agenda.samples if row.level==memory.level]
        if validate(r,"response-ensemble/v2") && r["applicable"] && r["calibration"]["accepted"] &&
                response_digest(r["schema"])==response_digest(memory.schema) && length(rows)>=length(r["activation_events"])
            cut = length(r["model"]["events"])
            frozen = length(r["events"])
            activated = length(r["activation_events"])
            sources_match = getproperty.(rows[1:frozen],:event)==r["events"] &&
                response_digest(rows[1:frozen])==r["events_digest"] &&
                response_digest(rows[1:activated])==r["activation_digest"] && cut<frozen &&
                all(m->m["events"]==getproperty.(rows[1:cut],:event),r["models"])
            if sources_match
                structures = [(prior=s["prior"],) for s in r["structures"]]
                targets = Int.(r["targets"])
                scored = score_response_models(worker,r["snapshot"],r["models"],structures,rows[1:cut],
                    rows[cut+1:activated],memory.schema,targets)
                if !isnothing(scored) && scored.calibration.accepted &&
                        all(row->valid_response_support(scored.summaries,row,targets,memory.dimensions),rows[activated+1:end])
                    memory.summaries = scored.summaries
                    memory.targets = targets
                    memory.scope = r["snapshot"]
                    memory.circuit_ref = circuit_ref
                    memory.worker = worker
                    circuit = :restored
                end
            end
        end
        circuit == :restored || (memory.submitted = 0)
    end
    history_ref = response_field(refs,:history)
    if !isnothing(history_ref)
        history = :rebuild
        r = parse_json(String(read_blob(store,history_ref)))
        corpus = response_history_task(agenda,memory.level)
        if validate(r,"response-history/v2") && !isnothing(corpus)
            current = Dict(s.event=>(ep.origin,s.input,s.output) for ep in corpus.episodes for s in ep.steps)
            deps = all(get(current,s["event"],nothing)==(ep["origin"],s["input"],s["output"])
                for ep in r["episodes"] for s in ep["steps"]) &&
                r["corpus_digest"]==response_digest((episodes=r["episodes"],))
            if deps
                memory.spectral = r["spectral"]
                model = r["model"]
                if r["applicable"] && !isnothing(model) &&
                        all(ep->ep.origin==model["origin"] && history_walk(model,ep.steps).status!=:contradicted,corpus.episodes)
                    memory.history.model = model
                    memory.history.scope = r["snapshot"]
                    history = :restored
                elseif !isnothing(memory.spectral)
                    history = :research_restored
                end
                history == :rebuild || (memory.history_ref = history_ref)
            end
        end
        history == :rebuild && (memory.history.submitted = 0; memory.history.needed = true)
    end
    # A checkpoint can be written after submission but before collection. The
    # frozen ticket survives worker replacement. Offline recovery may finish it
    # without executing a public action or incrementing the number of samples.
    pending = response_field(refs,:pending)
    history_pending = response_field(refs,:history_pending)
    resumed = String[]
    if !isnothing(pending)
        memory.pending = pending
        if !isnothing(worker) && !isempty(agenda.samples)
            encoded = [response_encoding(memory,agenda,r) for r in agenda.samples if r.level==memory.level]
            exact = response_field(pending,:schema)==response_digest(memory.schema) &&
                response_field(pending,:events_digest)==response_digest(encoded) &&
                response_field(pending,:pin)==worker.pin && response_field(pending,:config_digest)==worker.config_digest
            cut = exact ? response_field(pending,:snapshot) : relation_ref(last(agenda.samples))
            memory.submitted = length(agenda.samples)
            request_response_model!(memory,worker,agenda,cut,response_field(pending,:batch);resume=true,
                policy=response_field(pending,:policy))
            if !isnothing(memory.job)
                wait(memory.job)
                collect_response_model!(memory,store,agenda)
                push!(resumed,exact ? "circuit_same_input" : "circuit_rebuilt")
                circuit = isnothing(memory.circuit_ref) ? :unqualified : :restored
            end
        end
    end
    if !isnothing(history_pending)
        memory.history.pending = history_pending
        if !isnothing(worker) && !isempty(agenda.samples)
            corpus = response_history_task(agenda,memory.level)
            exact = !isnothing(corpus) && response_digest(corpus)==response_field(history_pending,:corpus_digest) &&
                response_field(history_pending,:pin)==worker.pin && response_field(history_pending,:config_digest)==worker.config_digest
            cut = exact ? response_field(history_pending,:snapshot) : relation_ref(last(agenda.samples))
            memory.history.needed = true
            memory.history.submitted = 0
            request_history_model!(memory,worker,agenda,cut,response_field(history_pending,:batch);priority=true)
            if !isnothing(memory.history.job)
                wait(memory.history.job)
                collect_history_model!(memory,store,agenda)
                push!(resumed,exact ? "history_same_input" : "history_rebuilt")
                history = isnothing(memory.history.model) ? :unqualified : :restored
            end
        end
    end
    return (;circuit,history,resumed)
end
