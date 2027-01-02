mutable struct HistoryLearning
    job::Union{Nothing,Task}
    submitted::Int
    needed::Bool
    scope::Union{Nothing,String}
    model::Union{Nothing,Dict{String,Any}}
    pending::Any
    counterexamples::Set{String}
    future_tests::Dict{String,Any}
    protocols::Dict{String,Any}
    test_sources::Dict{String,NamedTuple}
    controlled_refutations::Dict{String,String}
end

HistoryLearning() = HistoryLearning(nothing,0,false,nothing,nothing,nothing,Set(),Dict(),Dict(),Dict(),Dict())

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
    ensemble::Any
    evaluations::Dict{String,Any}
    evaluation_refs::Dict{String,String}
    effect_evidence::Dict{String,Vector{String}}
    effect_carriers::Dict{String,NamedTuple}
    design_cache::Dict{Any,Any}
    unfinished::Vector{String}
    spectral_ref::Union{Nothing,String}
    revision_jobs::Dict{String,String}
end

ResponseLearning() = ResponseLearning(nothing,0,Any[],nothing,HistoryLearning(),-1,(7,4),Dict(),false,
    String[],Dict(),0,Dict(),false,NamedTuple[],big(0),nothing,nothing,nothing,nothing,nothing,nothing,
    NamedTuple[],Int[],nothing,nothing,Dict(),Dict(),Dict(),Dict(),Dict(),String[],nothing,Dict())

function response_class(row)
    row.state == "GAME_OVER" && return 3
    row.advanced && return 2
    return row.unchanged ? 0 : 1
end

response_action(row) = row.effects.action["id"]
# Zero is the absence of a causal predecessor, never a command category.
# Use the same eligibility for feature discovery, frozen fitting and dispatch.
function response_previous(agenda,preceding,id)
    guard_command(id) && preceding!=0 || return nothing
    prior=agenda.samples[preceding]
    previous=response_action(prior)
    guard_command(previous) && !prior.advanced && prior.state=="NOT_FINISHED" || return nothing
    return previous
end

function response_history_cell(agenda,context,preceding,id)
    isnothing(response_previous(agenda,preceding,id)) && return nothing
    return public_history_cell(agenda,context,preceding)
end

history_action(action) = join(action_key(action),":")
history_response(row) = string(response_class(row),':',row.next_context)
function history_step(agenda,index;scope=history_scope(agenda,agenda.samples[index].next_context))
    row = agenda.samples[index]
    output = if refined_history(scope)
        cell = public_history_cell(agenda,row.next_context,index;scope)
        response_digest((response=history_response(row),cell.definition,cell.value))
    else
        history_response(row)
    end
    return (input=history_action(row.effects.action),output,event=relation_ref(row))
end

function history_probe_windows(agenda,level,context)
    known=Dict{String,NamedTuple}()
    hasproperty(agenda,:visits) || return known
    rows=agenda.samples
    for ((scene,_),indices) in agenda.visits
        scene==context || continue
        for i in indices
            i<length(rows) || continue
            a,b=rows[i],rows[i+1]
            b.preceding==i && a.level==b.level==level &&
                a.state==b.state=="NOT_FINISHED" && !a.advanced && !b.advanced || continue
            known[relation_ref(a)]=(before=a.effects.before_id,second=relation_ref(b))
        end
    end
    return known
end

function response_history_task(agenda,level;counterexamples=(),protocols=Dict(),allow_single=false)
    starts = Dict{Tuple{Int,Int},Vector{NamedTuple}}()
    origins = Dict{Tuple{Int,Int},String}()
    # A level within one attempt may contain several independent chains.
    # Grouping by (attempt,level) alone concatenates both sides of ACTION7.
    active=nothing
    prior=0
    for (index,row) in enumerate(agenda.samples)
        row.level == level && guard_command(response_action(row)) || continue
        if isnothing(active) || active[1]!=row.attempt || row.preceding!=prior || index!=prior+1
            active=(row.attempt,index)
            origins[active]=row.context
            starts[active]=NamedTuple[]
        end
        push!(starts[active],history_step(agenda,index))
        prior=index
    end
    (isnothing(active) || first(active)!=last(agenda.samples).attempt) && return nothing
    scope = origins[active]
    episodes = [(;origin=scope,steps=starts[key]) for key in sort!(collect(keys(starts)))
        if origins[key] == scope]
    refs = Set(s.event for ep in episodes for s in ep.steps)
    prospective_tests = sort!([x.record for x in values(protocols) if x.record["level"]==level &&
        x.record["origin"]==scope && first(x.record["receipts"])["event"] in refs];by=x->x["ticket"])
    witnessed=sort!([e for e in counterexamples if e in refs])
    allow_single || length(episodes)>=2 || !isempty(prospective_tests) || !isempty(witnessed) || return nothing
    corpus=(;episodes,counterexamples=witnessed)
    return isempty(prospective_tests) ? corpus : (;corpus...,prospective_tests)
end

function invalidate_response_scores!(memory)
    memory.revision += 1
    empty!(memory.summaries)
    memory.scope = nothing
    memory.circuit_ref = nothing
    memory.ensemble = nothing
    empty!(memory.design_cache)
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

# Only the predicate and guard can affect a frozen input. Repeating the
# same value is idempotent even after a conflict, since a conflict stays
# unknown. A branch overriding the guard always needs its own observation.
function response_alias_observation(branch,body,definition,previous,slot)
    id=haskey(branch,:predicate) ? branch.predicate : get(body,:predicate,definition)
    if !haskey(branch,:guard) && id isa String
        previous[slot]===id && return nothing
        previous[slot]=id
    end
    return string(id),haskey(branch,:guard) ? branch.guard : get(body,:guard,nothing)
end

function frozen_response_features(event,declarations,checks;predicates=nothing)
    pre = Dict{String,Union{Nothing,Int}}()
    post = Dict{String,Union{Nothing,String}}()
    reads = Set{String}()
    channels = Set{Tuple{String,String}}()
    function record(predicate,value)
        pre[predicate] = get(pre,predicate,value) == value ? value : nothing
    end
    needed(id)=isnothing(predicates) || id in predicates
    function observe(id,guard)
        needed(id) || return
        value=string(guard)
        record(id,value=="proven" ? 1 : value=="disproven" ? 0 : nothing)
    end
    for group in declarations
        claims=response_field(group,:claims,())
        # Only predicate values are restricted by the input schema. Evidence
        # still includes every expression, even on a port outside the schema.
        if checks===() && claims isa ProjectedClaims
            for (;predicate,truth) in pending_count_predicates(claims)
                needed(predicate) && record(predicate,truth===proven ? 1 : truth===disproven ? 0 : nothing)
            end
            for recipe in pending_count_recipes(claims)
                union!(reads,recipe.reads)
            end
            # A single frozen source vector can serve many different
            # predicates. Keep sharing local to this projection and call.
            seen=IdDict{Vector{String},Nothing}()
            previous=Vector{Union{String,Nothing}}(nothing,length(claims.bodies))
            for i in eachindex(claims.slots)
                slot=claims.slots[i]
                body=claims.bodies[slot]
                alias=claims.aliases[i]
                if isnothing(alias)
                    union!(reads,get(body,:reads,()))
                    observe(string(get(body,:predicate,get(body,:definition,nothing))),get(body,:guard,nothing))
                else
                    refs=alias.reads
                    if !(refs isa Vector{String} && haskey(seen,refs))
                        union!(reads,refs)
                        refs isa Vector{String} && (seen[refs]=nothing)
                    end
                    # Always collect evidence before folding observations.
                    # Neither operation needs to finish either identity hash.
                    branch=something(alias.branch,NamedTuple())
                    observation=response_alias_observation(branch,body,alias.definition,previous,slot)
                    isnothing(observation) || observe(observation[1],observation[2])
                end
            end
            continue
        end
        for claim in claims
            def = string(response_field(claim,:definition))
            observe(string(response_field(claim,:predicate,def)),response_field(claim,:guard))
            union!(reads,response_field(claim,:reads,String[]))
            checks===() || push!(channels,(def,string(response_field(claim,:channel))))
        end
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
    memory.history_feature && push!(schema,response_variable("last_action","previous-public-action",collect(1:6)))
    isempty(memory.roles) || push!(schema,response_variable("role","selected-component-profile",copy(memory.roles)))
    if memory.coordinates
        for axis in ("x","y")
            push!(schema,response_variable(axis,"public-click-"*axis,collect(0:63)))
        end
    end
    for context in sort!(collect(keys(agenda.history_scopes)))
        refined_history(history_scope(agenda,context)) || continue
        cells = [cell for row in active if row.context == context
            for cell in (response_history_cell(agenda,context,row.preceding,response_action(row)),) if !isnothing(cell)]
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
        empty!(memory.history.test_sources)
        memory.history_ref = nothing
        memory.spectral = nothing
        memory.spectral_ref = nothing
    end
    id = response_action(row)
    previous = response_previous(agenda,row.preceding,id)
    outcome = response_class(row)
    had_history,had_coordinates = memory.history_feature,memory.coordinates
    if !isnothing(previous)
        histories = get!(Dict{Int,Set{Int}},memory.contrasts,(row.context,id))
        push!(get!(Set{Int},histories,previous),outcome)
        memory.history_feature |= length(unique(only(s) for s in values(histories) if length(s) == 1)) > 1
    end
    # Frontier coverage may refine the offered ACTION7 context, but the
    # corresponding receipt cannot be a counterexample for history fitting.
    guard_command(id) || (refinement=nothing)
    roles_changed = update_response_role_domain!(memory,agenda,row,outcome)
    # The command fixes every public parameter before a reply. Non-click rows
    # leave both coordinates unbound rather than using a background pixel.
    memory.coordinates |= id == 6
    old = memory.schema
    novel_feature = any(!any(v->v.kind=="predicate" && v.id==id,old) for id in keys(observed.pre)) ||
        any(!isnothing(value) && !any(v->v.kind=="effect" && v.id==id && value in v.domain,old) for (id,value) in observed.post)
    scope = history_scope(agenda,row.context)
    novel_history = if refined_history(scope) && !isnothing(previous)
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
            memory.submitted = 0
            memory.checkpoint_ref = nothing
            memory.training_checkpoint = nothing
            empty!(memory.catalogue)
        end
    end
    memory.history.needed |= memory.history_feature || !isnothing(refinement) ||
        any(r->r.level==row.level && r.attempt!=row.attempt && r.context==row.context,agenda.samples) ||
        !row.advanced && !isempty(history_probe_windows(agenda,row.level,row.next_context))

    if !isnothing(refinement)
        evidence=response_field(refinement,:evidence,())
        if !isempty(evidence)
            length(evidence)==2 && last(evidence)==event && first(evidence)!=event ||
                error("History conflict changed its original confirmed events")
            reference=findfirst(s->relation_ref(s)==first(evidence),agenda.samples)
            isnothing(reference) && error("History conflict lost its earlier source")
            earlier=agenda.samples[reference]
            earlier.context==row.context==response_field(refinement,:context) && earlier.level==row.level &&
                earlier.effects.action==row.effects.action && frontier_outcome(earlier)!=frontier_outcome(row) ||
                error("History conflict lacks different results for the same observable action")
            union!(memory.history.counterexamples,evidence)
        end
    end

    if !isnothing(memory.history.model)
        model=memory.history.model
        binding = current_history_state(model,agenda,row.next_context)
        changed_scope=false
        if !isnothing(refinement)
            context=response_field(refinement,:context)
            sources=Set(model["read_events"])
            changed_scope=isnothing(context) || any(r->r.next_context==context && relation_ref(r) in sources,agenda.samples)
        end
        if changed_scope || binding.status == :contradicted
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
            response_previous(agenda,preceding,id)
        elseif v.kind == "role"
            role
        elseif v.kind == "x" || v.kind == "y"
            id == 6 ? (v.kind == "x" ? x : y) : nothing
        elseif v.kind == "public_history"
            cell = response_history_cell(agenda,context,preceding,id)
            !isnothing(cell) && cell.definition == v.id ? response_digest(cell.value) : nothing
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
        previous=response_previous(agenda,row.preceding,response_action(row)),action=action_key(row.effects.action),role,reads=observed.reads)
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

function observed_cell_split(dims,variables,training,target,cursor)
    counts=Dict{Tuple,Int}()
    for row in training
        cell=Tuple(row.values[i] for i in variables)
        (isnothing(row.values[target]) || any(isnothing,cell)) && continue
        counts[cell]=get(counts,cell,0)+1
    end
    length(counts)>1 || return nothing
    ranked=sort!(collect(keys(counts));by=key->(counts[key],key))
    selected=ranked[1+Int(mod(cursor,length(ranked)))]
    factors=[circuit_leaf(i) for i in eachindex(dims)]
    active=NamedTuple[factors...]
    for (i,value) in zip(variables,selected)
        active[i]=(;kind="indicator",variable=i-1,value)
    end
    # The unconstrained branch retains support outside the measured cell.
    return circuit_mixture([circuit_product(factors),circuit_product(active)])
end

function response_structures(schema,cursor,budget;training=(),target=length(schema))
    dims = length.(getproperty.(schema,:domain))
    full = circuit_product(circuit_leaf.(eachindex(schema)))
    structures = NamedTuple[]
    function admit(tree,source,prior;log_prior=nothing)
        any(s->s.tree==tree,structures) && return
        row=(;tree,source,prior)
        push!(structures,prior==0 && !isnothing(log_prior) ? merge(row,(;log_prior)) : row)
    end
    # Each named family has explicit prior mass; additional frontier candidates
    # draw from a separate prefix-code prior, independent of how many are ready.
    admit(full,"independent",1/2)
    admit(circuit_mixture([full,full]),"latent-split",1/4)
    # The work page bounds search effort. Shared latent arity increases without
    # prescribing a maximum number of mechanisms or an application-specific class.
    arity = 2+ndigits(cursor÷budget+1;base=2)-1
    arity>2 && admit(circuit_mixture(fill(full,arity)),"latent-split-"*string(arity),exp2(-arity-3);
        log_prior=(-arity-3)*log(2.0))
    pre = findall(v->v.kind in ("predicate","role","public_history"),schema)
    if !isempty(pre)
        active = pre[1+Int(mod(cursor÷budget,length(pre)))]
        admit(context_split(dims,[active]),"pre-action-context-split",1/8)
    end
    if !isempty(training)
        observed_outputs = sort!(unique([row.values[target] for row in training if !isnothing(row.values[target])]))
        if 0<length(observed_outputs)<dims[target]
            atoms = [(kind="indicator",variable=target-1,value=v) for v in observed_outputs]
            range = length(atoms)==1 ? only(atoms) : circuit_mixture(atoms)
            factors = [i==target ? range : circuit_leaf(i) for i in eachindex(schema)]
            # A model that asserts this observed range competes with the open-support
            # model. A later outside response refutes only its stated prediction.
            admit(circuit_product(factors),"candidate-observed-response-range",1/64)
        end
        variables = findall(v->v.phase=="before" && length(v.domain)>1,schema)
        pairs = [(i,j) for i in variables for j in variables if i<j]
        if !isempty(pairs)
            page=cursor÷budget
            rotating=pairs[1+Int(mod(page,length(pairs)))]
            focus=observed_cell_split(dims,rotating,training,target,page÷length(pairs))
            isnothing(focus) || admit(focus,"observed-cell-specialization",1/64)
            pair=argmax(ij->response_joint_residual(training,ij...,target),pairs)
            if response_joint_residual(training,pair...,target)>sqrt(eps()) && prod(big(dims[k]) for k in pair)<=budget
                subset = collect(pair)
                admit(context_split(dims,subset),"joint-conditional-residual",1/16)
                sharing = repeated_subdistributions(training,subset,target,dims[target])
                isempty(sharing) || admit(context_split(dims,subset;sharing,target),"shared-response-factors",1/32)
            elseif pair!=rotating && response_joint_residual(training,pair...,target)>sqrt(eps())
                joint=observed_cell_split(dims,pair,training,target,page)
                isnothing(joint) || admit(joint,"joint-conditional-residual",1/16)
            end
        end
    end
    scope = Set(0:length(schema)-1)
    for rank in cursor:cursor+budget-1
        tree = decode_circuit(rank,dims)
        if !isnothing(tree) && circuit_scope(tree)==scope
            log_prior=-2*Float64(log(big(rank+2)))-4*log(2.0)
            admit(tree,"grammar-"*string(rank),exp2(-2log2(Float64(rank+2))-4);log_prior)
        end
    end
    return structures,cursor+budget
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

function measured_output_dependence(rows,columns,dimensions)
    counts=Dict{Tuple,Int}()
    margins=[Dict{Int,Int}() for _ in columns]
    events=String[]
    for row in rows
        values=Tuple(row.values[i] for i in columns)
        any(isnothing,values) && continue
        push!(events,row.event)
        counts[values]=get(counts,values,0)+1
        for (margin,value) in zip(margins,values)
            margin[value]=get(margin,value,0)+1
        end
    end
    all(m->length(m)>1,margins) || return nothing
    outcomes=[(;values=collect(values),count=counts[values]) for values in sort!(collect(keys(counts)))]
    n=length(events)
    log_gain=sum(o.count*(log(o.count)+(length(columns)-1)*log(n)-
        sum(log(m[v]) for (m,v) in zip(margins,o.values))) for o in outcomes)
    cells=prod(big(dimensions[i]) for i in columns)
    extra_parameters=cells-1-sum(dimensions[i]-1 for i in columns)
    penalty=Float64(extra_parameters)*log(n)/2
    return (;columns=collect(columns),events,outcomes,log_gain=max(0.0,log_gain),penalty)
end

function select_output_dependence(schema,rows)
    effects=findall(v->v.kind=="effect" && length(v.domain)>1,schema)
    length(effects)>=2 || return nothing
    dimensions=length.(getproperty.(schema,:domain))
    strata=Dict{Tuple,Vector{NamedTuple}}()
    for row in rows
        key=(row.context,row.action,Tuple(row.conditions))
        push!(get!(Vector{NamedTuple},strata,key),row)
    end
    best,best_key=nothing,nothing
    for ((context,action,conditions),population) in strata
        varied=filter(i->length(Set(r.values[i] for r in population if !isnothing(r.values[i])))>1,effects)
        length(varied)>=2 || continue
        masks=Set(Tuple(i for i in varied if !isnothing(r.values[i])) for r in population)
        measured=Dict{Tuple,Union{Nothing,NamedTuple}}()
        reduced=Set{Tuple}()
        score(columns)=get!(() -> measured_output_dependence(population,columns,dimensions),measured,columns)
        rank(columns,fit)=(
            isnothing(fit) ? Inf : -round(fit.log_gain-fit.penalty;digits=9),
            prod(big(dimensions[i]) for i in columns),columns)
        # Each smaller candidate uses every row that reads its ports in this stratum.
        for mask in masks
            columns=mask
            while length(columns)>=2 && columns ∉ reduced
                push!(reduced,columns)
                score(columns)
                length(columns)==2 && break
                smaller=[Tuple(i for i in columns if i!=removed) for removed in columns]
                columns=argmin(c->rank(c,score(c)),smaller)
            end
        end
        for (columns,fit) in measured
            isnothing(fit) && continue
            fit.log_gain-fit.penalty>sqrt(eps()) || continue
            key=(rank(columns,fit)...,response_digest((context,action,conditions)))
            if isnothing(best_key) || key<best_key
                best=(;context,action,conditions,fit...)
                best_key=key
            end
        end
    end
    return best
end

function observed_output_dependence_structure(schema,fit)
    indicator(i,v)=(;kind="indicator",variable=i-1,value=v)
    full=circuit_product(circuit_leaf.(eachindex(schema)))
    inputs=Dict(i=>v for (i,v) in enumerate(fit.conditions) if !isnothing(v))
    shared=[haskey(inputs,i) ? indicator(i,inputs[i]) : circuit_leaf(i) for i in eachindex(schema) if i ∉ fit.columns]
    grouped=circuit_mixture([circuit_product([indicator(i,v) for (i,v) in zip(fit.columns,o.values)])
        for o in fit.outcomes])
    return circuit_mixture([full,circuit_product([shared;grouped])])
end

function response_posterior_contract(schema)
    phases = [response_field(v,:phase) for v in schema]
    before,receipt = findall(==("before"),phases),findall(==("receipt"),phases)
    !isempty(receipt) && [before;receipt]==collect(eachindex(schema)) ||
        error("The response schema must partition the public before and receipt columns")
    return Dict("version"=>"public-before-joint-receipt/v1","missing"=>"marginalize-unobserved",
        "before"=>before.-1,"receipt"=>receipt.-1)
end

function circuit_posterior_contract_matches(job)
    return get(job,"format",nothing)=="frozen-response-fit/v4" &&
        get(job,"posterior_contract",nothing)==response_posterior_contract(job["schema"]) &&
        all(i->i-1 in job["posterior_contract"]["receipt"],job["targets"])
end

function response_training_policy(config)
    source = isnothing(config) ? (;) : config
    getparam(k,d) = response_field(source,k,d)
    steps,work,threads,seed,rate = getparam(:steps,128),getparam(:structure_work,32),getparam(:threads,1),
        getparam(:seed,0),getparam(:rate,0.05)
    checkpoint_steps=getparam(:checkpoint_steps,64)
    all(p->p isa Integer && !(p isa Bool) && p>0,(steps,work,threads,checkpoint_steps)) && seed isa Integer &&
        !(seed isa Bool) && rate isa Real && isfinite(rate) && rate>0 || throw(ArgumentError("Invalid circuit training policy"))
    posterior = TOML.parsefile(normpath(joinpath(@__DIR__,"../../../config/circuit-posterior.toml")))
    return (;steps,work,seed,posterior,checkpoint_steps,backend=(;optimizer="adam",rate,threads,device="cpu"))
end

circuit_blob(store,ref) = parse_json(String(read_blob(store,ref)))
save_circuit_blob(store,value) = write_blob(store,Vector{UInt8}(codeunits(JSON.json(value))))
circuit_job_path(store,id) = store_path(store,"learning","circuit-jobs",id*".json")

function checkpoint_circuit_job!(store,job,members;state,worker=nothing,predictive_comparison=nothing)
    id = response_digest(job)
    report = Dict("format"=>"circuit-job/v3","id"=>id,"job"=>job,"members"=>members,"state"=>state)
    isnothing(predictive_comparison) || (report["predictive_comparison"]=predictive_comparison)
    ref = save_circuit_blob(store,report)
    path=circuit_job_path(store,id)
    previous=isfile(path) ? read_json(path) : nothing
    pid=isnothing(worker) || !process_running(worker.process) ? nothing : getpid(worker.process)
    if isnothing(previous) || get(previous,"ref",nothing)!=ref || get(previous,"worker_pid",nothing)!=pid
        journal=save_circuit_blob(store,(;format="circuit-job-history/v1",id,ref,worker_pid=pid,
            prior=isnothing(previous) ? nothing : get(previous,"journal",nothing),
            previous_report=isnothing(previous) ? nothing : previous["ref"]))
        atomic_json(path,(;id,ref,journal,worker_pid=pid))
    end
    return ref
end

function read_circuit_job(store,id)
    pointer = read_json(circuit_job_path(store,id))
    report = circuit_blob(store,pointer["ref"])
    pointer["id"]==id==report["id"]==response_digest(report["job"]) || error("Invalid circuit job identity")
    return report
end

function defer_circuit_job!(memory,store,report,reason;expected_schema=nothing)
    id=report["id"]
    filter!(!=(id),memory.unfinished)
    if !isnothing(memory.pending) && response_field(memory.pending,:id)==id
        memory.pending=nothing
    end
    job=report["job"]
    revision=get(job,"output_revision",nothing)
    if !isnothing(revision) && get(memory.revision_jobs,revision["request"],nothing)==id
        delete!(memory.revision_jobs,revision["request"])
    end
    current=response_digest(memory.schema)
    ref=read_json(circuit_job_path(store,id))["ref"]
    obligation=(;job=id,reason,frozen_schema=job["schema_digest"],expected_schema,current_schema=current,
                frozen_worker=job["worker_pin"],frozen_config=job["config_digest"],checkpoint=ref)
    atomic_json(store_path(store,"learning","circuit-obligations",id*"-"*response_digest(obligation)*".json"),obligation)
end

function resume_point_fit!(store,worker,job,members,key,payload)
    member=get!(()->Dict{String,Any}("status"=>"unfinished"),members,key)
    prior=haskey(member,"artifact") ? circuit_blob(store,member["artifact"]) : nothing
    completed=isnothing(prior) ? 0 : prior["completed_steps"]
    steps=payload.steps
    0<=completed<=steps || error("Frozen optimizer checkpoint exceeds its requested work")
    while completed<steps
        n=min(steps-completed,get(job["fitting"],"checkpoint_steps",steps))
        part=merge(payload,(;steps=n))
        isnothing(prior) || (part=merge(part,(;resume=prior)))
        answer=compute_request!(worker,job["snapshot"],"train_circuit",part)
        value=answer.value
        if !compute_has_value(answer) || get(value,"status",nothing)!="fitted"
            conflict=answer.execution_status=="completed" && answer.semantic_status=="conflict" && value isa AbstractDict
            merge!(member,Dict("status"=>conflict ? "conflict" : "unfinished","execution"=>answer.execution_status,
                "semantic"=>answer.semantic_status,"detail"=>answer.detail,"result"=>value))
            break
        end
        value["events"]==[row["event"] for row in job["samples"]] && value["sample_count"]==length(job["samples"]) &&
            value["completed_steps"]==completed+n || error("Fitting changed the frozen interventions or work frontier")
        prior=value
        completed+=n
        merge!(member,Dict("status"=>completed==steps ? "fitted" : "unfinished","artifact"=>save_circuit_blob(store,value),
            "parameters"=>value["parameter_sha256"],"completed_steps"=>completed,"read_dependencies"=>answer.read_dependencies))
        checkpoint_circuit_job!(store,job,members;state="working",worker)
    end
    return member
end

function circuit_member_pending(member)
    status=get(member,"status","unfinished")
    if status=="unfinished"
        return get(member,"execution",nothing) ∉ ("invalid_input","unsupported")
    end
    return status=="fitted" &&
        get(member,"parameter_status","unfinished") in ("unfinished","continuation_required","readaptation_required")
end

function run_circuit_job!(memory,store,worker,id;launch=true)
    report = read_circuit_job(store,id)
    job = report["job"]
    if job["worker_pin"]!=worker.pin || job["config_digest"]!=worker.config_digest
        defer_circuit_job!(memory,store,report,"changed_compute_backend")
        return
    end
    if !circuit_posterior_contract_matches(job)
        defer_circuit_job!(memory,store,report,"changed_posterior_contract")
        return
    end
    if job["schema_digest"]!=response_digest(memory.schema) || job["level"]!=memory.level
        defer_circuit_job!(memory,store,report,"changed_response_dependencies")
        return
    end
    memory.pending = (;id,snapshot=job["snapshot"])
    launch || return nothing
    memory.job = @async begin
        members = report["members"]
        for s in job["structures"]
            key = s["identity"]
            prior = get(members,key,nothing)
            !isnothing(prior) && !circuit_member_pending(prior) && continue
            config = job["fitting"]
            payload = (;dimensions=job["dimensions"],units=1,steps=config["steps"],samples=job["samples"],
                seed=config["seed"],schema_sha256=job["schema_digest"],structure=s["tree"],policy=config["backend"])
            try
                if isnothing(prior) || prior["status"]!="fitted"
                    resume_point_fit!(store,worker,job,members,key,payload)
                end
                m = members[key]
                if m["status"]=="fitted"
                    model = circuit_blob(store,m["artifact"])
                    sampling = (;artifact=model["artifact"],samples=job["samples"],contract=job["posterior_contract"],
                        schema_sha256=job["schema_digest"],threads=config["backend"]["threads"],policy=config["posterior"])
                    prior_chain = get(m,"posterior",nothing)
                    isnothing(prior_chain) || (sampling=merge(sampling,(resume=circuit_blob(store,prior_chain),)))
                    answer = compute_request!(worker,job["snapshot"],"sample_circuit",sampling)
                    if answer.execution_status=="completed" && answer.value isa AbstractDict &&
                            get(answer.value,"status",nothing) in ("qualified","continuation_required","readaptation_required",
                                "diagnostic_unresolved","unknown","conflict")
                        answer.value["contract"]==job["posterior_contract"] &&
                            answer.value["schema_sha256"]==job["schema_digest"] &&
                            answer.value["artifact_sha256"]==m["parameters"] &&
                            answer.value["sample_events"]==[row["event"] for row in job["samples"]] ||
                            error("Posterior changed its frozen circuit, phase or interventions")
                        m["posterior"] = save_circuit_blob(store,answer.value)
                        m["parameter_status"] = answer.value["status"]
                        m["parameter_reason"] = answer.value["reason"]
                        delete!(m,"parameter_failure")
                    else
                        m["parameter_status"]=answer.execution_status in ("invalid_input","unsupported") ? "invalid_input" : "unfinished"
                        m["parameter_reason"]=answer.execution_status
                        m["parameter_failure"]=(;answer.execution_status,answer.semantic_status,answer.detail,answer.value)
                    end
                end
            catch err
                err isa InterruptException && rethrow()
                if haskey(members,key) && members[key]["status"]=="fitted"
                    members[key]["parameter_status"]="invalid_input"
                    members[key]["parameter_reason"]="invalid_posterior_contract_or_artifact"
                    members[key]["parameter_failure"]=sprint(showerror,err)
                else
                    merge!(get!(()->Dict{String,Any}(),members,key),Dict("status"=>"unfinished","reason"=>sprint(showerror,err)))
                end
            end
            checkpoint_circuit_job!(store,job,members;state="working",worker)
        end
        unresolved = [k for (k,m) in members if m["status"]!="conflict" && get(m,"parameter_status",nothing)!="qualified"]
        state = any(circuit_member_pending,values(members)) ? "continuation_required" : isempty(unresolved) ? "settled" : "unresolved"
        comparison = haskey(job,"comparison_source") ?
            circuit_fit_predictive_comparison(store,worker,job,members,id) : nothing
        ref = checkpoint_circuit_job!(store,job,members;state,worker,predictive_comparison=comparison)
        for key in unresolved
            member=members[key]
            circuit_member_pending(member) && continue
            obligation=(;job=id,member=key,checkpoint=ref,posterior=get(member,"posterior",nothing),
                status=get(member,"parameter_status",member["status"]),
                reason=get(member,"parameter_reason",get(member,"execution",nothing)))
            atomic_json(store_path(store,"learning","circuit-obligations",id*"-"*key*"-"*response_digest(obligation)*".json"),obligation)
        end
        return ref
    end
    return
end

function observed_coordinate_conflict(targets,mass)
    isnothing(mass) && return (;positions=collect(eachindex(targets)),rejected=nothing)
    field(k) = response_field(mass,k)
    refinement=response_field(mass,:refinement)
    zero(layer)=response_field(layer,:status)=="structural_zero"
    if !isnothing(refinement)
        view(k)=response_field(refinement,k)
        public_position=response_field(view(:fiber),:position)
        effects=view(:other_positions)
        rejected = if zero(view(:public_event))
            (;positions=[public_position],layer="public_outcome")
        elseif zero(view(:effects_event))
            (;positions=effects,layer="effect_outputs")
        elseif zero(view(:joint_given_public))
            (;positions=sort!([public_position;effects]),layer="common_refinement")
        end
        isnothing(rejected) || return (;rejected.positions,rejected)
    end
    layers=something(field(:layers),())
    first_conflict=findfirst(zero,layers)
    positions=isnothing(first_conflict) ? collect(eachindex(targets)) :
        response_field(layers[first_conflict],:positions)
    return (;positions,rejected=nothing)
end

function mapped_output_restriction(targets,sizes,strides,assignments,projections;allow_relation)
    isempty(assignments) && return nothing
    value_at(cell,i)=mod(div(cell-1,strides[i]),sizes[i])+1
    values=[sort!(unique(value_at(cell,i) for cell in assignments)) for i in eachindex(sizes)]
    if length(assignments)==prod(length,values)
        positions=findall(i->length(values[i])<sizes[i],eachindex(sizes))
        allowed_values=[targets[i]["domain"][values[i]] for i in positions]
        return (;layer="mapped_output",positions,projections,allowed_values)
    end
    allow_relation || return nothing
    # A coordinate is relevant exactly when some fibre along that axis is only partly admitted.
    positions=filter(eachindex(sizes)) do i
        stride=strides[i]
        fibres=Set(div(cell-1,stride*sizes[i])*stride+mod(cell-1,stride) for cell in assignments)
        length(assignments)<sizes[i]*length(fibres)
    end
    indices=sort!(unique(Tuple(value_at(cell,i) for i in positions) for cell in assignments))
    allowed_tuples=[[targets[i]["domain"][j] for (i,j) in zip(positions,row)] for row in indices]
    return (;layer="mapped_output_relation",positions,projections,allowed_tuples)
end

function mapped_output_conflict(targets,mass,original;contract)
    mapped=response_field(mass,:mapped)
    (isnothing(mapped) || length(original.positions)<=1) && return original
    sizes=[length(t["domain"]) for t in targets]
    strides=[prod(sizes[i+1:end];init=1) for i in eachindex(sizes)]
    views=response_field(mapped,:views)
    candidates=Vector{Int}[]
    for (from,witness) in enumerate(views)
        response_field(witness,:status)=="read" || continue
        response_field(response_field(witness,:event),:status)=="structural_zero" && push!(candidates,[from])
        append!(candidates,[[from,response_field(link,:right)] for link in response_field(mapped,:links)
            if response_field(link,:left)==from && response_field(link,:relation)=="crossing" &&
                response_field(response_field(link,:joint_given_left),:status)=="structural_zero"])
    end
    joint=contract>=3 ? response_field(mapped,:joint_conflict) : nothing
    if !isnothing(joint)
        ids=response_field(joint,:views)
        length(ids)>=3 && response_field(response_field(joint,:event),:status)=="structural_zero" ||
            error("Directed fit received an unqualified joint output conflict")
        push!(candidates,Int[ids...])
    end
    fibres=Dict{Int,Vector{Int}}()
    function assignments_for(i)
        return get!(fibres,i) do
            classes=output_partition_classes(sizes,response_field(views[i],:mapping))
            findall(==(response_field(views[i],:value)),classes)
        end
    end
    selected=original
    selected_cardinality=0
    for indices in candidates
        mappings=[(;mapping=response_field(views[i],:mapping),value=response_field(views[i],:value)) for i in indices]
        assignments=intersect(assignments_for.(indices)...)
        rejected=mapped_output_restriction(targets,sizes,strides,assignments,mappings;allow_relation=contract>=2)
        isnothing(rejected) && continue
        positions=rejected.positions
        isempty(positions) && continue
        if contract>=2
            length(positions)<=length(original.positions) || continue
        else
            length(positions)<length(original.positions) && issubset(positions,original.positions) || continue
        end
        (length(positions),-length(assignments)) < (length(selected.positions),-selected_cardinality) || continue
        selected=(;positions,rejected)
        selected_cardinality=length(assignments)
    end
    return selected
end

function response_conflict_projection(targets,mass)
    original=observed_coordinate_conflict(targets,mass)
    isnothing(mass) && return original
    contract=response_field(mass,:mapped_conflict_contract)
    return contract in (1,2,3) ? mapped_output_conflict(targets,mass,original;contract) : original
end

function confirmed_circuit_ticket(store,source)
    event=source["event"]
    receipt=read_json(store_path(store,"events",event*".json"))
    decision=read_json(store_path(store,"decisions",source["command"]*".json"))
    ticket=copy(decision["circuit_prediction"])
    forecast=pop!(ticket,"digest")
    response_digest(ticket)==forecast==source["prediction"] && ticket["provenance"]=="live_decision" &&
        source["qualification"]=="frozen_forecast_on_confirmed_intervention" &&
        receipt["event_id"]==event && receipt["command_ref"]==ticket["command"]==source["command"] &&
        receipt["before_ref"]==ticket["before_ref"]==source["before"] && receipt["action"]==ticket["action"] &&
        ticket["model_ref"]==source["model_ref"] && ticket["scope"]==source["scope"] &&
        ticket["stratum"]==source["stratum"] || error("Circuit feedback lost its pre-action model")
    return ticket,forecast
end

function response_conflict_source(store,feedback,ref)
    event=feedback["event"]
    source=circuit_blob(store,ref)
    source==feedback && source["mass_status"]=="structural_zero" &&
        source["structure_growth"] || error("Directed circuit construction lost its confirmed conflict")
    ticket,forecast=confirmed_circuit_ticket(store,source)
    mass=source["layered_mass"]
    contract=isnothing(mass) ? nothing : response_field(mass,:mapped_conflict_contract)
    response_field(ticket,:mapped_conflict_contract)==contract ||
        error("Directed circuit construction changed its frozen conflict contract")
    path=store_path(store,"learning","circuit-obligations",event*".json")
    obligation=read_json(path)
    targets=ticket["targets"]
    projection=response_conflict_projection(targets,mass)
    selected=targets[projection.positions]
    obligation["reason"]=="all_declared_members_refuted_in_this_design" &&
        obligation["event"]==event && obligation["source"]==ref && obligation["targets"]==targets &&
        obligation["action"]==ticket["action"] && obligation["scope"]==ticket["scope"] &&
        obligation["stratum"]==ticket["stratum"] && obligation["conflict_projection"]==selected &&
        obligation["rejected"]==parse_json(JSON.json(projection.rejected)) ||
        error("Directed circuit construction changed its frozen output conflict")
    effect_withdrawal=get(source,"effect_withdrawal",nothing)
    get(obligation,"effect_withdrawal",nothing)==effect_withdrawal ||
        error("Directed circuit construction changed its original effect withdrawal")
    result=(;event,source=ref,model_ref=ticket["model_ref"],forecast,scope=ticket["scope"],
        stratum=ticket["stratum"],action=ticket["action"],projection.positions,projection.rejected,
        targets=selected,obligation=response_digest(obligation))
    return isnothing(effect_withdrawal) ? result : merge(result,(;effect_withdrawal))
end

function response_conflict_revision(memory,store,agenda,schema)
    schema_digest=response_digest(schema)
    for row in agenda.samples
        row.level==memory.level || continue
        event=relation_ref(row)
        feedback=get(memory.evaluations,event,nothing)
        isnothing(feedback) && continue
        feedback["structure_growth"] && get(feedback,"mass_status",nothing)=="structural_zero" &&
            feedback["qualification"]=="frozen_forecast_on_confirmed_intervention" || continue
        source=memory.evaluation_refs[event]
        request=response_digest((;source,schema=schema_digest))
        haskey(memory.revision_jobs,request) && continue
        repair=response_conflict_source(store,feedback,source)
        repair.action==row.effects.action || error("The directed circuit changed its confirmed action")
        tuples=isnothing(repair.rejected) ? nothing : response_field(repair.rejected,:allowed_tuples)
        cells=NamedTuple[]
        encoded=response_encoding(memory,agenda,row)
        for (index,(position,variable)) in enumerate(zip(repair.positions,repair.targets))
            i=findfirst(v->v.kind==variable["kind"] && v.id==variable["id"] &&
                v.phase==variable["phase"],schema)
            isnothing(i) && break
            actual=feedback["actual"][position]
            isnothing(actual) && isnothing(tuples) && break
            domain=schema[i].domain
            code=findfirst(isequal(actual),domain)
            !isnothing(actual) && isnothing(code) && break
            encoded.values[i]==(isnothing(code) ? nothing : code-1) ||
                error("The circuit repair read a different observed output")
            values = if !isnothing(tuples)
                column=Set(t[index] for t in tuples)
                filter(in(column),variable["domain"])
            elseif !isnothing(repair.rejected) && repair.rejected.layer=="mapped_output"
                repair.rejected.allowed_values[index]
            elseif !isnothing(repair.rejected) &&
                    repair.rejected.layer in ("public_outcome","common_refinement") && variable["kind"]=="response"
                feedback["layered_mass"]["refinement"]["fiber"]["values"]
            else
                [actual]
            end
            if !all(in(domain),values)
                break
            end
            push!(cells,(;index=i,values=Int[findfirst(isequal(v),domain)-1 for v in values]))
        end
        length(cells)==length(repair.targets) && !isempty(cells) || continue
        result=(;repair...,request,cells)
        isnothing(tuples) && return result
        codes=[Dict(v=>j-1 for (j,v) in enumerate(schema[c.index].domain)) for c in cells]
        allowed_tuples=[[index[v] for (index,v) in zip(codes,t)] for t in tuples]
        observed=[encoded.values[c.index] for c in cells]
        any(all(isnothing(x) || x==v for (x,v) in zip(observed,row)) for row in allowed_tuples) ||
            error("The original response does not satisfy its mapped conflict")
        return merge(result,(;allowed_tuples))
    end
    return nothing
end

function response_conflict_structure(schema,revision)
    full=NamedTuple[circuit_leaf(i) for i in eachindex(schema)]
    indicator(i,value)=(;kind="indicator",variable=i-1,value)
    if hasproperty(revision,:allowed_tuples)
        indices=getproperty.(revision.cells,:index)
        alternatives=[circuit_product([indicator(i,v) for (i,v) in zip(indices,row)]) for row in revision.allowed_tuples]
        shared=full[setdiff(eachindex(schema),indices)]
        focused=circuit_product([shared;circuit_mixture(alternatives)])
        return circuit_mixture([circuit_product(full),focused])
    end
    focused=copy(full)
    for cell in revision.cells
        indicators=[indicator(cell.index,value) for value in cell.values]
        focused[cell.index]=length(indicators)==1 ? only(indicators) : circuit_mixture(indicators)
    end
    # Keep open support while introducing a branch for the entire rejected joint event.
    return circuit_mixture([circuit_product(full),circuit_product(focused)])
end

# A qualified comparison can request the next ordinary fit on its own source.
# The result of that fit still needs independent evidence before it can control.
function same_design_refit(feedback,model=get(feedback,"model_ref",nothing))
    !isnothing(model) && get(feedback,"model_ref",nothing)==model &&
        get(feedback,"qualification",nothing)=="frozen_forecast_on_confirmed_intervention" || return nothing
    metrics=get(feedback,"surprise",nothing)
    isnothing(metrics) && return nothing
    metrics["prediction"]==feedback["prediction"] && metrics["command"]==feedback["command"] ||
        error("Surprise comparison moved to a different frozen prediction")
    score=metrics["entries"]["bayes_factor"]
    value=score["value"]
    score["status"]=="qualified" && score["unit"]=="log_ratio" &&
        value isa Real && !(value isa Bool) && isfinite(value) && value>0 || return nothing
    return (;event=feedback["event"],prediction=feedback["prediction"],model,targets=metrics["targets"],log_ratio=score["value"])
end

function unfitted_circuit_evidence(memory,agenda)
    change = nothing
    growth = false
    # A running fit freezes a prefix. Read the confirmed suffix in order even
    # if collecting that fit has since replaced the model which issued a ticket.
    for index in memory.submitted+1:length(agenda.samples)
        row = agenda.samples[index]
        row.level==memory.level || continue
        feedback=get(memory.evaluations,relation_ref(row),nothing)
        isnothing(feedback) && continue
        growth |= get(feedback,"structure_growth",false)
        isnothing(change) && (change=same_design_refit(feedback))
    end
    return (;change,growth)
end

function request_response_model!(memory,worker,agenda,snapshot,batch;policy=nothing,store,resume=false,launch=true)
    isnothing(memory.job) && !isempty(agenda.samples) || return
    n = length(agenda.samples)
    if !isnothing(memory.pending)
        launch && run_circuit_job!(memory,store,worker,response_field(memory.pending,:id))
        return
    end
    last(agenda.samples).advanced && return
    repair=response_conflict_revision(memory,store,agenda,memory.schema)
    latest=relation_ref(last(agenda.samples))
    (;change,growth)=unfitted_circuit_evidence(memory,agenda)
    urgent=growth || !isnothing(change)
    if n-memory.submitted<batch && !resume && !urgent && isnothing(repair)
        if !isempty(memory.unfinished) && worker.available
            id=first(memory.unfinished)
            report=read_circuit_job(store,id)
            any(circuit_member_pending,values(report["members"])) && run_circuit_job!(memory,store,worker,id;launch)
        end
        return
    end
    fitting = response_training_policy(policy)
    schema,level = deepcopy(memory.schema),memory.level
    dimensions = length.(getproperty.(schema,:domain))
    rows = [response_encoding(memory,agenda,row) for row in agenda.samples if row.level==level]
    length(rows)>=max(batch,4) || return
    allunique(r.event for r in rows) || error("Circuit fitting requires distinct interventions")
    targets = [length(schema)]
    primary=last(targets)
    joint=isnothing(repair) ? select_output_dependence(schema,rows) : nothing
    if isnothing(repair)
        if isnothing(joint)
            effects = filter(i->schema[i].kind=="effect" && length(schema[i].domain)>1,eachindex(schema))
            isempty(effects) || pushfirst!(targets,effects[1+Int(mod(memory.frontier÷fitting.work,length(effects)))])
        else
            targets=[joint.columns;targets]
        end
        primary=first(targets)
    else
        targets=sort!(unique!([getproperty.(repair.cells,:index);targets]))
        primary=first(repair.cells).index
    end
    proposed,next = response_structures(schema,memory.frontier,fitting.work;training=rows,target=primary)
    directed = if !isnothing(repair)
        tree=response_conflict_structure(schema,repair)
        pushfirst!(proposed,(;tree,source="directed-output-conflict",prior=1/64))
        merge(repair,(;member=response_digest(tree)))
    end
    if !isnothing(joint)
        tree=observed_output_dependence_structure(schema,joint)
        pushfirst!(proposed,(;tree,source="observed-output-dependence",prior=1/64))
        joint=merge(joint,(;member=response_digest(tree)))
    end
    identities = Set(s.identity for s in memory.catalogue)
    for s in proposed
        identity = response_digest(s.tree)
        identity in identities && continue
        push!(identities,identity)
        push!(memory.catalogue,(;s...,identity,generated_at=snapshot,source_events=getproperty.(rows,:event)))
    end
    baseline = ones(prod(dimensions[targets]))
    for row in rows
        target = outcome_category(row,targets,dimensions)
        isnothing(target) || (baseline[target]+=1)
    end
    baseline ./= sum(baseline)
    # Role and history selection may read more than the parameter fit. Freeze
    # that full construction prefix before a candidate can predict any action.
    construction_events = relation_ref.(agenda.samples)
    schema_digest = response_digest(schema)
    posterior_contract = response_posterior_contract(schema)
    job = (;format="frozen-response-fit/v4",snapshot,batch,submitted=n,schema,schema_digest,dimensions,targets,baseline,posterior_contract,
        output_selection_contract=1,temporal_input_version=TEMPORAL_INPUT_VERSION,
        structures=copy(memory.catalogue),samples=[(;r.event,r.values) for r in rows],events_digest=response_digest(rows),
        construction_events,role_domain=copy(memory.roles),history_feature=memory.history_feature,
        history_definitions=[(;context,scope.width,scope.receipts) for (context,scope) in sort!(collect(agenda.history_scopes);by=first)],
        level,cursor=string(memory.frontier),next=string(next),fitting,worker_pin=worker.pin,worker.config_digest)
    isnothing(directed) || (job=merge(job,(;output_revision=directed)))
    isnothing(joint) || (job=merge(job,(;output_dependence=joint)))
    change_source=isnothing(repair) ? change : nothing
    compared_event=!isnothing(repair) ? repair.event : isnothing(change_source) ? latest : change_source.event
    if any(r->r.event==compared_event,rows)
        before=get(memory.evaluations,compared_event,nothing)
        if !isnothing(before) && before["qualification"]=="frozen_forecast_on_confirmed_intervention"
            source=(;event=compared_event,feedback=memory.evaluation_refs[compared_event])
            isnothing(change_source) || (source=merge(source,(change_log_ratio=change_source.log_ratio,)))
            job=merge(job,(comparison_source=source,))
        end
    end
    id = response_digest(job)
    if !isfile(circuit_job_path(store,id))
        checkpoint_circuit_job!(store,job,Dict();state="queued",worker=launch ? worker : nothing)
    end
    isnothing(directed) || (memory.revision_jobs[directed.request]=id)
    memory.worker = worker
    memory.submitted = n
    run_circuit_job!(memory,store,worker,id;launch)
    return
end

function store_response_record(store,folder,result)
    ref = save_circuit_blob(store,result)
    atomic_json(store_path(store,"learning",folder,response_field(result,:snapshot)*".json"),result)
    return ref
end

function circuit_inputs_match(memory,agenda,job)
    job["level"]==memory.level && job["schema_digest"]==response_digest(memory.schema) &&
        circuit_posterior_contract_matches(job) || return false
    sources = job["construction_events"]
    !isempty(sources) && length(agenda.samples)>=length(sources) &&
        relation_ref.(agenda.samples[1:length(sources)])==sources || return false
    rows = [response_encoding(memory,agenda,r) for r in agenda.samples[1:length(sources)] if r.level==memory.level]
    return response_digest(rows)==job["events_digest"] && !last(agenda.samples).advanced
end

function fitted_circuit_members(store,job,results)
    models=NamedTuple[]
    conflicts=String[]
    for s in job["structures"]
        id=s["identity"]
        member=get(results,id,Dict())
        status=get(member,"status","unfinished")
        if status=="conflict"
            push!(conflicts,id)
            continue
        end
        model=status=="fitted" ? circuit_blob(store,member["artifact"]) : nothing
        parameter_status=get(member,"parameter_status",isnothing(model) ? "unfinished_point_fit" : "unfinished")
        parameter_checkpoint=get(member,"posterior",nothing)
        posterior_ref=parameter_status=="qualified" ? parameter_checkpoint : nothing
        posterior=isnothing(posterior_ref) ? nothing : circuit_blob(store,posterior_ref)
        isnothing(posterior) || (posterior["format"]=="conditional-pc-hmc/v2" && posterior["status"]=="qualified" &&
            posterior["contract"]==job["posterior_contract"] && posterior["schema_sha256"]==job["schema_digest"] &&
            posterior["artifact_sha256"]==member["parameters"]) || error("Qualified posterior changed its source")
        push!(models,(;id,prior=s["prior"],log_prior=get(s,"log_prior",log(s["prior"])),
            parameters=get(member,"parameters",nothing),model,posterior_ref,posterior,parameter_status,
            parameter_checkpoint,parameter_reason=get(member,"parameter_reason",nothing)))
    end
    all(m->m.model["parameter_sha256"]==m.parameters &&
        m.model["events"]==[s["event"] for s in job["samples"]],filter(m->!isnothing(m.model),models)) ||
        error("Circuit member identity changed")
    return (;models,conflicts)
end

function activate_circuit!(memory,store,report,ref,agenda,worker)
    job = report["job"]
    isnothing(worker) && return false
    job["worker_pin"]==worker.pin && job["config_digest"]==worker.config_digest &&
        circuit_inputs_match(memory,agenda,job) || return false
    active = memory.ensemble
    if !isnothing(active) && active.job["schema_digest"]==job["schema_digest"] &&
            (length(active.job["construction_events"]),parse(BigInt,active.job["cursor"])) >
            (length(job["construction_events"]),parse(BigInt,job["cursor"]))
        return false
    end
    (;models,conflicts)=fitted_circuit_members(store,job,report["members"])
    any(m->!isnothing(m.model),models) || return false
    read_scope = response_digest((;job=report["id"],members=[(m.id,m.parameters,m.posterior_ref) for m in models]))
    memory.scope==read_scope || empty!(memory.design_cache)
    memory.ensemble = (;job,models,conflicts,read_scope)
    memory.scope = read_scope
    memory.circuit_ref = ref
    memory.targets = Int.(job["targets"])
    return true
end

function service_response_fitting!(memory,store,agenda,worker,batch;policy)
    collect_response_model!(memory,store,agenda)
    isempty(agenda.samples) && return
    request_response_model!(memory,worker,agenda,relation_ref(last(agenda.samples)),batch;store,policy)
end

function collect_response_model!(memory,store,agenda)
    (isnothing(memory.job) || !istaskdone(memory.job)) && return
    ref = try
        fetch(memory.job)
    finally
        memory.job = nothing
    end
    report = circuit_blob(store,ref)
    job = report["job"]
    response_digest(job)==report["id"] || error("Circuit settlement lost its frozen owner")
    if !activate_circuit!(memory,store,report,ref,agenda,memory.worker) && !circuit_inputs_match(memory,agenda,job)
        defer_circuit_job!(memory,store,report,"changed_response_dependencies")
        return
    end
    prior = isnothing(memory.checkpoint_ref) ? nothing : circuit_blob(store,memory.checkpoint_ref)["job"]
    if isnothing(prior) || (job["submitted"],parse(BigInt,job["cursor"])) >= (prior["submitted"],parse(BigInt,prior["cursor"]))
        memory.checkpoint_ref=ref
    end
    memory.frontier=max(memory.frontier,parse(BigInt,job["next"]))
    # All outcomes, including an empty ensemble, have a durable identified owner.
    # Partial numerical/worker failures keep their actual input and surviving siblings.
    memory.pending = nothing
    filter!(!=(report["id"]),memory.unfinished)
    report["state"]=="continuation_required" && push!(memory.unfinished,report["id"])
    if report["state"]=="settled" && all(m->m["status"]=="conflict",values(report["members"]))
        atomic_json(store_path(store,"learning","circuit-obligations",report["id"]*".json"),
            (;job=report["id"],reason="extend_unsupported_structure_space",next=job["next"],source=ref))
    end
    return
end

function public_response_quotient(targets)
    at = findfirst(t->get(t,"id",nothing)=="public-action-response" && t["kind"]=="response" &&
        t["domain"]==[0,1,2,3],targets)
    isnothing(at) && return nothing
    return (;position=at-1,classes=[0,0,1,1])
end

"""Use the concrete receipt ports and the published views of their shared domain."""
function declared_output_partitions(targets, output, effect;query_views=(),control_views=())
    sizes = [length(t["domain"]) for t in targets]
    quotient = public_response_quotient(targets)
    responses = findall(t -> t["kind"] == "response", targets)
    effects = findall(t -> t["kind"] == "effect", targets)
    views = Union{NamedTuple,AbstractDict}[]
    classes = Vector{Int}[]
    function add(mapping)
        partition = output_partition_classes(sizes, mapping)
        partition in classes && return
        push!(classes, partition)
        push!(views, mapping)
    end
    isnothing(quotient) || add(quotient)
    0 < length(responses) < length(targets) && add((;positions=responses))
    if !isempty(effects) && length(effects) < length(targets)
        add((;positions=effects))
        isnothing(quotient) || add((;parts=[quotient, (;positions=effects)]))
    end
    public_view = if !isnothing(output)
        for stage in response_field(output,:lineage,())
            add(response_field(stage,:quotient))
        end
        q = response_field(output, :quotient)
        learned = (;position=response_field(q, :position), classes=response_field(q, :classes))
        add(learned)
        isempty(effects) || add((;parts=[learned, (;positions=effects)]))
        learned
    end
    if !isnothing(effect)
        for stage in response_field(effect,:lineage,())
            add(response_field(stage,:mapping))
        end
        learned = response_field(effect,:mapping)
        isnothing(learned) && (learned=(;positions=response_field(effect,:positions)))
        add(learned)
        isnothing(public_view) || add((;parts=[learned, public_view]))
    end
    for view in Iterators.flatten((query_views,control_views))
        add(response_field(view,:mapping))
    end
    return views
end

function frozen_final_effect_claims(declarations,before,action)
    function in_scope(claim)
        q(k)=response_field(claim,k)
        return q(:guard)=="proven" && q(:holds)===true && q(:before_ref)==before && q(:action)==action &&
            string(q(:window))=="final" && q(:phase)==-1
    end
    return (claim for group in declarations for claim in response_field(group,:claims,()) if in_scope(claim))
end

function effect_query_output_views(targets,declarations,before,action)
    groups=Dict{String,Vector{NamedTuple}}()
    for claim in frozen_final_effect_claims(declarations,before,action)
        q(k)=response_field(claim,k)
        version,ref=q(:definition_version),q(:query_ref)
        version isa AbstractString && ref isa AbstractString || continue
        position=findfirst(t->t["kind"]=="effect" && length(t["domain"])>1 && t["id"]==q(:channel),targets)
        value=q(:value)
        (isnothing(value) || isnothing(position)) && continue
        encoded=sprint(compute_wire,parse_json(JSON.json(value)))
        cell=findfirst(isequal(encoded),targets[position]["domain"])
        isnothing(cell) && continue
        push!(get!(Vector{NamedTuple},groups,version),(;position,value=cell-1,ref))
    end
    views=NamedTuple[]
    for version in sort!(collect(keys(groups)))
        bindings=groups[version]
        matches=sort!(unique([(;r.position,r.value) for r in bindings]);by=r->(r.position,r.value))
        for value in matches
            queries=sort!(unique([b.ref for b in bindings if (b.position,b.value)==(value.position,value.value)]))
            push!(views,(;version,queries,mapping=(;matches=[value])))
        end
        if length(matches)>1 && allunique(getproperty.(matches,:position))
            queries=sort!(unique(getproperty.(bindings,:ref)))
            push!(views,(;version,queries,mapping=(;matches,)))
        end
    end
    return views
end

function control_output_view(targets,owner,requirements)
    isempty(requirements) && return nothing
    ports=NamedTuple[]
    for (;query,expected,port) in requirements
        channel=response_field(query,:channel)
        position=findfirst(t->t["kind"]=="effect" && t["id"]==channel,targets)
        isnothing(position) && return nothing
        encoded=sprint(compute_wire,parse_json(JSON.json(expected)))
        value=findfirst(==(encoded),targets[position]["domain"])
        isnothing(value) && return nothing
        push!(ports,(;query=response_field(query,:query_ref),port,position,expected=encoded,value=value-1))
    end
    positions=getproperty.(ports,:position)
    allunique(positions) && any(i->length(targets[i]["domain"])>1,positions) || return nothing
    matches=sort!([(;r.position,r.value) for r in ports];by=r->r.position)
    return (;owner,ports,mapping=(;matches))
end

function program_output_view(targets,claims,choice,proofs,call)
    response_field(choice,:control)===true && !isnothing(call) &&
        response_field(call,:purpose)=="execute_program" || return nothing
    application=response_field(call,:parameter_binding)
    isnothing(application) && return nothing
    interface=response_field(application,:interface)
    revision=response_field(call,:interface_read)
    !isnothing(interface) || return nothing
    if !isnothing(revision)
        response_field(revision,:interface)==interface && response_field(revision,:qualified)===true ||
            return nothing
    end
    domains=response_field(application,:domains,())
    stage=response_field(application,:stage)
    !isempty(domains) && !isnothing(stage) && stage==response_field(call,:index) || return nothing
    length(domains)==length(proofs) || return nothing
    question=response_field(choice,:question)
    requirements=NamedTuple[]
    for domain in domains
        matching=filter(proofs) do p
            string(response_field(p,:kind))=="effect" && string(response_field(p,:consumer))=="program" &&
                response_field(p,:question)==question && response_field(p,:channel)==response_field(domain,:effect) &&
                response_field(p,:operand)==response_field(domain,:role)
        end
        length(matching)==1 || return nothing
        p=only(matching)
        q=get(claims,response_field(p,:query_ref),nothing)
        !isnothing(q) && all(k->response_field(q,k)==response_field(p,k),
            (:port,:channel,:before_ref,:action,:window,:phase,:definition,:definition_version,:qualification,:semantic_digest)) ||
            return nothing
        push!(requirements,(;query=q,expected=response_field(q,:value),port=response_field(domain,:port)))
    end
    allunique([response_field(r.query,:query_ref) for r in requirements]) || return nothing
    owner=(;kind="program_outputs",question,definition=response_field(call,:definition),
        publication=response_field(call,:publication),interface,
        version=isnothing(revision) ? interface : response_field(revision,:version),stage)
    return control_output_view(targets,owner,requirements)
end

function goal_output_views(targets,claims,choice,preparation,action)
    views=NamedTuple[]
    isnothing(preparation) && return views
    goal=response_field(preparation,:goal)
    isnothing(goal) && return views
    target=response_field(goal,:preparation)
    isnothing(target) && return views
    string(response_field(target,:kind))=="joint_effect_values" &&
        string(response_field(target,:phase))=="final" || return views
    witness=response_field(preparation,:preimage)
    isnothing(witness) && return views
    preimage=response_field(witness,:preimage)
    operation=response_field(preparation,:operation)
    operation in ("regress_public_goal","observe_goal_preimage") && !isnothing(preimage) || return views
    refs=sort!(collect(keys(claims)))
    for world in response_field(preimage,:contracts,())
        producer,version=response_field(world,:rule),response_field(world,:version)
        response_field(world,:action)==action && string(response_field(world,:gate))=="proven" || continue
        requirements=NamedTuple[]
        wanted=response_field(target,:rows,())
        for row in wanted
            interface,operand=response_field(row,:interface),response_field(row,:operand)
            source=filter(response_field(world,:rows,())) do r
                response_field(r,:interface)==interface && response_field(r,:operand)==operand
            end
            length(source)==1 || break
            port=response_field(only(source),:port)
            predicted=response_field(only(source),:value)
            index=findfirst(refs) do ref
                q=claims[ref]
                response_field(q,:open_owner)==producer && response_field(q,:definition_version)==version &&
                    response_field(q,:port)==port && response_field(q,:operand)==operand &&
                    effect_query_interface(q)==interface && response_field(q,:value)==predicted
            end
            isnothing(index) && break
            query=claims[refs[index]]
            push!(requirements,(;query,expected=response_field(row,:value),port))
        end
        length(requirements)==length(wanted) || continue
        owner=(;kind="goal_preparation",question=response_field(choice,:question),
            definition=response_field(goal,:definition),operation,producer,version)
        view=control_output_view(targets,owner,requirements)
        isnothing(view) || push!(views,view)
    end
    return unique(views)
end

function control_output_views(targets,declarations,before,action,control)
    isnothing(control) && return NamedTuple[]
    choice=response_field(control,:choice)
    source=string(response_field(choice,:source))
    source in ("program","public_goal") && response_field(choice,:action)==action || return NamedTuple[]
    claims=Dict(response_field(q,:query_ref)=>q for q in frozen_final_effect_claims(declarations,before,action)
        if response_field(q,:query_ref) isa String)
    if source=="program"
        view=program_output_view(targets,claims,choice,response_field(control,:proofs,()),response_field(control,:program))
        return isnothing(view) ? NamedTuple[] : [view]
    end
    return goal_output_views(targets,claims,choice,response_field(control,:preparation),action)
end

# Preserve the qualified proposal that supplies the question. The experiment
# may win the command without adopting that proposal as control.
function control_experiment_source(p,ticket,before)
    choice=(;p.source,p.action,p.question,p.control)
    note=ticket.note
    if p.source==:program
        p.control && get(note,"purpose",nothing)=="execute_program" || return nothing
        application=get(note,"parameter_binding",nothing)
        isnothing(application) && return nothing
        proofs=adopted_control_proofs(p,ticket.item,before,nothing,nothing)
        isempty(proofs) && return nothing
        domains=[(;d.effect,d.role,d.port) for d in application.domains]
        revision=get(note,"interface_read",nothing)
        interface_read=isnothing(revision) ? nothing : (;revision.interface,revision.version,revision.qualified)
        program=(;purpose=note["purpose"],definition=note["definition"],publication=note["publication"],index=note["index"],
            parameter_binding=(;application.stage,application.interface,domains),interface_read)
        reads=unique([note["training_events"];isnothing(revision) ? String[] : revision.reads])
        return (;choice,proofs,program,preparation=nothing,reads)
    end
    probe=get(p,:preparation_probe,nothing)
    isnothing(probe) && return nothing
    condition=probe.goal["preparation"]
    condition.kind==:joint_effect_values || return nothing
    goal=(;definition=probe.goal["definition"],preparation=condition)
    worlds=probe.preimage.preimage.contracts
    contracts=[(;r.rule,r.version,r.action,r.gate,r.rows) for r in worlds]
    preparation=(;goal,probe.operation,preimage=(;preimage=(;contracts,)))
    return (;choice,proofs=(),program=nothing,preparation,reads=note["event_reads"])
end

function experiment_control_views(targets,declarations,before,action,sources)
    return unique(reduce(vcat,(control_output_views(targets,declarations,before,action,s) for s in sources);
        init=NamedTuple[]))
end

function measured_effect_query(check)
    string(response_field(check,:status)) in ("supported","refuted") &&
        string(response_field(check,:applicability))=="applicable" &&
        response_field(check,:observable)===true || return nothing
    return response_field(check,:raw_value)
end

function control_output_checks(views,checks,actual;readable=true,event=nothing)
    by_query=Dict(response_field(q,:query_ref)=>q for q in checks
        if isnothing(event) || response_field(q,:event)==event)
    return map(views) do v
        reads=NamedTuple[]
        for p in (readable ? v.ports : ())
            check=get(by_query,p.query,nothing)
            isnothing(check) && continue
            raw=measured_effect_query(check)
            isnothing(raw) && continue
            if v.owner.kind=="goal_preparation"
                typed=response_field(check,:typed_observation)
                !isnothing(typed) && response_field(typed,:model)==v.owner.producer &&
                    response_field(typed,:query)==p.query && response_field(typed,:port)==p.port &&
                    response_field(typed,:value)==raw &&
                    response_field(check,:definition_version)==v.owner.version || continue
            end
            encoded=sprint(compute_wire,parse_json(JSON.json(raw)))
            encoded==actual[p.position] || continue
            push!(reads,(;p.query,value=encoded,matched=encoded==p.expected))
        end
        value=any(r->!r.matched,reads) ? 0 : length(reads)==length(v.ports) ? 1 : nothing
        return (;v.owner,value,reads)
    end
end

function unread_control_partitions(targets,partitions,ordinary,views,checks)
    length(ordinary)==length(partitions) && return Int[]
    readable=[ordinary;[v.mapping for (v,c) in zip(views,checks) if !isnothing(c.value)]]
    sizes=length.(getindex.(targets,"domain"))
    fibres=Set(output_partition_classes(sizes,m) for m in readable)
    return findall(m->output_partition_classes(sizes,m) ∉ fibres,partitions)
end

function frozen_numeric_effect_ports(targets,declarations,before,action)
    claims=frozen_final_effect_claims(declarations,before,action)
    queries=Dict{String,Vector{String}}()
    for claim in claims
        channel,ref=response_field(claim,:channel),response_field(claim,:query_ref)
        channel isa AbstractString && ref isa AbstractString || continue
        push!(get!(Vector{String},queries,channel),ref)
    end
    ports=NamedTuple[]
    for (position,target) in enumerate(targets)
        channel=target["id"]
        target["kind"]=="effect" && haskey(queries,channel) || continue
        quantity=numeric_effect_quantity(channel)
        isnothing(quantity) && continue
        values=[numeric_effect_value(cell,quantity.kind) for cell in target["domain"]]
        (isempty(values) || any(isnothing,values)) && continue
        push!(ports,(;position,channel,quantity.kind,quantity.unit,values,queries=sort!(unique(queries[channel]))))
    end
    return ports
end

function effect_query_information(prediction,views)
    isempty(views) && return NamedTuple[]
    isnothing(response_field(prediction,:declared_model_information)) && return NamedTuple[]
    active=[m for m in response_field(prediction,:members) if response_field(m,:weight_status)=="supported"]
    weights=Float64[response_field(m,:weight) for m in active]
    weights./=sum(weights)
    forecasts=[response_field(m,:forecast) for m in active]
    targets=response_field(prediction,:targets)
    structure=response_field(prediction,:structure_information)
    parameter=response_field(prediction,:parameter_information)
    return [(;view,loss=output_information_loss(weights,forecasts,targets,response_field(view,:mapping);
            structure,parameter)) for view in views]
end

function read_effect_partitions(design,mappings,ensemble,worker;cache=Dict())
    (isempty(mappings) || isnothing(design.declared_model_information)) && return design
    sizes=[length(t["domain"]) for t in design.targets]
    projections=unique([(;classes=output_partition_classes(sizes,mapping)) for mapping in mappings])
    job=ensemble.job
    evidence=[Any[design.conditions...;fill(nothing,length(job["schema"])-length(design.conditions))]]
    members=map(design.members) do member
        member.weight_status=="supported" || return member
        recorded=get(member.forecast,"projections",[])
        known=Set(Tuple(r["partition"]["classes"]) for r in recorded if haskey(r,"partition"))
        missing=filter(p->Tuple(p.classes) ∉ known,projections)
        isempty(missing) && return member
        model=only(m for m in ensemble.models if m.id==member.id)
        payload=(;artifact=model.model["artifact"],evidence,target=Int.(job["targets"]).-1,
            random_evidence=[design.random],projections=missing,model.posterior,contract=job["posterior_contract"],
            schema_sha256=job["schema_digest"])
        key=(design.scope,member.id,Tuple(design.conditions),Tuple(design.random),
            Tuple(Tuple(p.classes) for p in missing))
        read=get(cache,key,nothing)
        if isnothing(read)
            reply=compute_request!(worker,design.scope,"query_circuit",payload;evidence_cutoff=design.before_ref)
            compute_has_value(reply) || return member
            read=only(reply.value["rows"])
            read["status"]=="supported" || return member
            cache[key]=read
        end
        fields=("posterior","structural_support","log_evidence","log_probabilities","probabilities","parameter_information")
        all(k->isequal(read[k],member.forecast[k]),fields) ||
            error("Effect queries changed the frozen posterior or action predictions")
        rows=read["projections"]
        length(rows)==length(missing) &&
            all(row["partition"]["classes"]==p.classes for (row,p) in zip(rows,missing)) ||
            error("Inference changed the declared effect-query output classes")
        return merge(member,(;forecast=merge(member.forecast,
            Dict("projections"=>[recorded;rows]))))
    end
    return merge(design,(;members))
end

function public_response_splits(quotient)
    isnothing(quotient) && return ()
    splits=NamedTuple[]
    for (values,separation) in (([0,1],[0,1,2,2]),([2,3],[0,0,1,2]))
        allequal(quotient.classes[values.+1]) || continue
        parts=[(;classes=quotient.classes),(;classes=separation)]
        classes=output_partition_classes([4],(;parts))
        push!(splits,(;values,quotient=(;quotient.position,classes)))
    end
    return splits
end

function qualified_output_splits(weights,forecasts,targets,coarse,splits;structure,parameter)
    isnothing(coarse) && return NamedTuple[]
    fine=sum(w.*project_output(f["probabilities"],coarse.domain,[coarse.quotient.position+1])
        for (w,f) in zip(weights,forecasts))
    tests=NamedTuple[]
    for test in splits
        mass=fine[test.values.+1]
        all(>(0),mass) || continue
        refined=output_information_loss(weights,forecasts,targets,test.quotient;structure,parameter)
        structure_gain=coarse.structure_lost-refined.structure_lost
        parameter_gain=isnothing(coarse.parameter_lost) || isnothing(refined.parameter_lost) ? nothing :
            coarse.parameter_lost-refined.parameter_lost
        min(structure_gain,something(parameter_gain,0.0))>=-1e-8 || error("Output refinement changed the frozen measure")
        parameter_gain=isnothing(parameter_gain) ? nothing : max(0.0,parameter_gain)
        information_target=isnothing(parameter_gain) ? "structure" : "structure_and_finite_posterior_draws"
        gain=max(0.0,structure_gain)+something(parameter_gain,0.0)
        gain>1e-8 || continue
        push!(tests,(;test.values,mass,coarse=coarse.quotient,refined,structure_gain=max(0.0,structure_gain),
            parameter_gain,information_target,gain))
    end
    return tests
end

function effect_projection_positions(targets,parent;contract=1,available=eachindex(targets))
    effects=[i for i in eachindex(targets)
        if i in available && i ∉ parent && targets[i]["kind"]=="effect" && length(targets[i]["domain"])>1]
    additions=[[i] for i in effects]
    if contract>=2
        # Keep joint candidates even if every lower marginal has zero gain.
        for i in effects
            append!(additions,[[group;i] for group in additions if last(group)<i])
        end
    end
    return [(;added,position=length(added)==1 ? only(added) : nothing,positions=sort!([parent;added]))
        for added in additions]
end

function effect_projection_tests(weights,forecasts,targets,parent;structure,parameter,contract=1)
    tests=NamedTuple[]
    mixture=sum(w.*f["probabilities"] for (w,f) in zip(weights,forecasts))
    for child in effect_projection_positions(targets,parent.positions;contract)
        refined=output_information_loss(weights,forecasts,targets,child.positions;structure,parameter)
        structure_gain=parent.structure_lost-refined.structure_lost
        parameter_gain=isnothing(parent.parameter_lost) || isnothing(refined.parameter_lost) ? nothing :
            parent.parameter_lost-refined.parameter_lost
        min(structure_gain,something(parameter_gain,0.0)) >= -1e-8 || error("Effect projection changed its measure")
        gain=max(0.0,structure_gain)+max(0.0,something(parameter_gain,0.0))
        gain>1e-8 || continue
        groups=zeros(Float64,prod(parent.domain[child.added]),prod(parent.domain[parent.positions];init=1))
        for (i,probability) in enumerate(mixture)
            value=output_projection_index(parent.domain,child.added,i-1)
            row=output_projection_index(parent.domain,parent.positions,i-1)
            groups[value+1,row+1]+=probability
        end
        witnesses=NamedTuple[]
        for row in axes(groups,2)
            observed=findall(>(0),@view(groups[:,row]))
            length(observed)>1 || continue
            push!(witnesses,(;parent_value=row-1,values=observed.-1,mass=groups[observed,row]))
        end
        isempty(witnesses) && continue
        push!(tests,(;child.position,refined,parent=parent.positions,witnesses,structure_gain=max(0.0,structure_gain),
            parameter_gain=isnothing(parameter_gain) ? nothing : max(0.0,parameter_gain),gain))
    end
    return sort!(tests;by=t->(-t.gain,length(t.refined.positions),Tuple(t.refined.positions)))
end

function published_effect_projection(memory,events,targets,weights,forecasts,parent;contract=1)
    scope=parent
    source_event=nothing
    for event in events
        feedback=memory.evaluations[event]
        source=get(feedback,"effect_refinement",nothing)
        isnothing(source) && continue
        positions=source["refined"]["positions"]
        source["parent"]==scope && any(c->c.position==source["position"] && c.positions==positions,
            effect_projection_positions(targets,scope;contract)) || continue
        scope,source_event=positions,event
        contract<3 && break
    end
    isnothing(source_event) && return nothing
    sizes=length.(getindex.(targets,"domain"))
    log_fine=circuit_predictive_logs(log.(weights),forecasts,prod(sizes))
    positions=scope
    classes=output_partition_classes(sizes,(;positions))
    return (;event=source_event,forecast=memory.evaluations[source_event]["prediction"],positions,
        log_probabilities=projected_output_logs(log_fine,classes))
end

function observed_output_projection(targets,actual,positions)
    value=0
    for position in positions
        domain=targets[position]["domain"]
        cell=findfirst(isequal(actual[position]),domain)
        isnothing(cell) && return nothing
        value=value*length(domain)+cell-1
    end
    return value
end

function joint_effect_query_binding(parts;record_sources=false)
    mapping=(;parts=[response_field(b,:mapping) for b in parts])
    sources=effect_view_identity.(parts)
    version=response_digest((;parts=sources))
    queries=sort!(union((response_field(b,:queries) for b in parts)...))
    definitions=sort!(union((response_field(b,:definitions) for b in parts)...);by=x->(first(x),something(last(x),"")))
    joint=(;mapping,version,queries,definitions)
    return record_sources ? merge(joint,(;sources)) : joint
end

function joint_effect_query_bindings(bindings)
    atoms=filter(b->length(response_field(b.mapping,:matches,()))==1,bindings)
    joint=NamedTuple[]
    for (i,left) in enumerate(atoms), j in i+1:length(atoms)
        right=atoms[j]
        left.version==right.version && continue
        only(left.mapping.matches).position==only(right.mapping.matches).position && continue
        push!(joint,joint_effect_query_binding([left,right]))
    end
    return joint
end

function higher_order_effect_bindings(bindings,targets)
    ports=Dict{Int,Dict{Int,NamedTuple}}()
    for binding in bindings
        matches=response_field(binding.mapping,:matches,())
        length(matches)==1 || continue
        atom=only(matches)
        get!(get!(Dict{Int,NamedTuple},ports,atom.position),atom.value,binding)
    end
    length(ports)>=3 || return NamedTuple[]
    function parts(positions)
        result=NamedTuple[]
        for i in positions
            values=sort!(collect(keys(ports[i])))
            # If every value has a predicate, the final one is determined by the rest.
            length(values)==length(targets[i]["domain"]) && pop!(values)
            append!(result,(ports[i][value] for value in values))
        end
        return result
    end
    groups=effect_projection_positions(targets,Int[];contract=3,available=keys(ports))
    sort!(groups;by=c->(length(c.added),Tuple(c.added)))
    return [joint_effect_query_binding(parts(c.added);record_sources=true) for c in groups if length(c.added)>=3]
end

function effect_refinement_bindings(views,declarations,before,action;experiment_views=(),contract=5,targets=())
    definitions=Dict{String,Tuple{String,Union{Nothing,String}}}()
    for claim in frozen_final_effect_claims(declarations,before,action)
        ref,definition=response_field(claim,:query_ref),response_field(claim,:definition)
        digest=response_field(claim,:semantic_digest)
        ref isa String && definition isa String && (isnothing(digest) || digest isa String) || continue
        key=(definition,digest)
        get!(definitions,ref,key)==key || error("One output query named different definitions")
    end
    result=[(;v.mapping,v.version,v.queries,definitions=sort!(unique(definitions[r] for r in v.queries);
            by=x->(first(x),something(last(x),"")))) for v in views if all(haskey(definitions,r) for r in v.queries)]
    scoped=NamedTuple[]
    for v in experiment_views
        queries=sort!(unique(getproperty.(v.ports,:query)))
        all(haskey(definitions,r) for r in queries) || continue
        meanings=sort!(unique(definitions[r] for r in queries);by=x->(first(x),something(last(x),"")))
        push!(scoped,(;v.mapping,v.owner.version,queries,definitions=meanings,control=v.owner))
    end
    joint=contract>=6 ? joint_effect_query_bindings(result) : NamedTuple[]
    higher=contract>=7 ? higher_order_effect_bindings(result,targets) : NamedTuple[]
    return [unique(scoped);result;joint;higher]
end

function refined_effect_mapping(parent,added)
    a,b=response_field(parent,:positions),response_field(added,:positions)
    if !isnothing(a) && !isnothing(b)
        return (;positions=sort!(union(a,b)))
    end
    return (;parts=[parent,added])
end

function effect_view_identity(view)
    identity=(;mapping=response_field(view,:mapping),version=response_field(view,:version),
        definitions=response_field(view,:definitions))
    control=response_field(view,:control)
    isnothing(control) && return response_digest(identity)
    owner=parse_json(JSON.json(control))
    delete!(owner,"question")
    return response_digest(merge(identity,(;control=owner)))
end

function rebind_effect_view(available,view)
    identity=effect_view_identity(view)
    current=get(available,identity,nothing)
    isnothing(current) || return current
    sources=response_field(view,:sources)
    isnothing(sources) && return nothing
    parts=[get(available,id,nothing) for id in sources]
    any(isnothing,parts) && return nothing
    current=joint_effect_query_binding(parts;record_sources=true)
    return effect_view_identity(current)==identity ? current : nothing
end

function confirmed_control_bindings(bindings,views,checks)
    return Set{String}(effect_view_identity(b) for b in bindings if !isnothing(response_field(b,:control)) && any(
        !isnothing(c.value) && response_digest(response_field(b,:control))==response_digest(v.owner) &&
        response_digest(response_field(b,:mapping))==response_digest(v.mapping) &&
        response_field(b,:queries)==sort!(unique(getproperty.(v.ports,:query))) for (v,c) in zip(views,checks)))
end

function confirm_joint_effect_bindings!(confirmed,bindings,published,checks,actual;event,readable)
    readable || return confirmed
    readouts=Dict(response_field(q,:query_ref)=>q for q in checks if response_field(q,:event)==event)
    available=Dict(effect_view_identity(b)=>b for b in bindings)
    function observed(id)
        atom=available[id]
        position=response_field(only(response_field(response_field(atom,:mapping),:matches)),:position)
        for ref in response_field(atom,:queries)
            q=get(readouts,ref,nothing)
            isnothing(q) && continue
            definition=(response_field(q,:definition),response_field(q,:semantic_digest))
            response_field(q,:definition_version)==response_field(atom,:version) &&
                response_field(q,:phase)==-1 && string(response_field(q,:window))=="final" &&
                any(d->Tuple(d)==definition,response_field(atom,:definitions)) || continue
            raw=measured_effect_query(q)
            !isnothing(raw) && sprint(compute_wire,parse_json(JSON.json(raw)))==actual[position] && return true
        end
        return false
    end
    witnessed=Dict{String,Bool}()
    for binding in Iterators.flatten((bindings,published))
        sources=response_field(binding,:sources)
        isnothing(sources) && continue
        all(s->get!(() -> observed(s),witnessed,s),sources) && push!(confirmed,effect_view_identity(binding))
    end
    return confirmed
end

effect_binding_readable(binding,confirmed) = isnothing(binding) ||
    (isnothing(response_field(binding,:control)) && isnothing(response_field(binding,:sources))) ||
    effect_view_identity(binding) in confirmed

function effect_evidence_scope(design)
    fields=(:schema_digest,:context,:action,:role,:conditions,:random,:targets)
    return response_digest(NamedTuple{fields}(Tuple(response_field(design,k) for k in fields)))
end

effect_variable(v)=(v["phase"],v["kind"],v["id"])

function effect_input_scope(design,job)
    phase=get(job,"posterior_contract",nothing)
    isnothing(phase) && return nothing
    conditions=response_field(design,:conditions)
    random=response_field(design,:random)
    before=phase["before"]
    length(before)==length(conditions) || error("Effect evidence moved to another input schema")
    variables=map(enumerate(before)) do (i,j)
        v=job["schema"][j+1]
        cell=conditions[i]
        value=isnothing(cell) ? nothing : v["domain"][cell+1]
        (;variable=effect_variable(v),domain=sort!(copy(v["domain"]);by=x->sprint(compute_wire,x)),
            value,random=j in random)
    end
    sort!(variables;by=v->v.variable)
    return response_digest((;format="effect-input/v1",context=response_field(design,:context),
        action=response_field(design,:action),role=response_field(design,:role),variables))
end

function effect_evidence_events(memory,scope,weight_events;input=nothing)
    legacy=[event for event in weight_events if !haskey(memory.evaluations[event],"effect_scope") &&
        haskey(memory.evaluations[event],"effect_refinement")]
    events=unique([legacy;get(memory.effect_evidence,scope,String[])])
    isnothing(input) && return sort!(events)
    union!(events,get(memory.effect_evidence,input,String[]))
    carriers=memory.effect_carriers
    return sort!(events;by=e->(haskey(carriers,e) ? carriers[e].sequence : -1,e))
end

function remember_effect_evidence!(index,feedback)
    scope=get(feedback,"effect_scope",nothing)
    isnothing(scope) && return
    event=feedback["event"]
    sources=get!(Vector{String},index,scope)
    event in sources || push!(sources,event)
end

function register_effect_evidence!(memory,feedback,ticket,job,sequence)
    remember_effect_evidence!(memory.effect_evidence,feedback)
    haskey(feedback,"effect_scope") || return
    input=effect_input_scope(ticket,job)
    isnothing(input) && return
    event=feedback["event"]
    sources=get!(Vector{String},memory.effect_evidence,input)
    event in sources || push!(sources,event)
    view=get(get(feedback,"effect_refinement",Dict()),"view",Dict())
    atoms=get(ticket,"effect_query_bindings",())
    bindings=if haskey(view,"sources")
        ids=Set(view["sources"])
        [b for b in atoms if effect_view_identity(b) in ids]
    elseif haskey(view,"version") && !haskey(view,"control") && haskey(view["mapping"],"parts")
        [b for b in atoms if b["mapping"] in view["mapping"]["parts"] && issubset(b["queries"],view["queries"])]
    else
        ()
    end
    memory.effect_carriers[event]=(;input,targets=ticket["targets"],bindings,
        sequence=something(sequence,length(memory.effect_carriers)+1))
end

function align_effect_targets(original,targets)
    indices=Dict(effect_variable(v)=>i for (i,v) in enumerate(targets))
    columns=map(original) do old
        j=get(indices,effect_variable(old),0)
        j>0 && length(old["domain"])==length(targets[j]["domain"]) || return nothing
        order=[findfirst(isequal(v),targets[j]["domain"]) for v in old["domain"]]
        all(!isnothing,order) || return nothing
        return (;position=j,order=Int.(order))
    end
    return (;columns,old_sizes=length.(getindex.(original,"domain")),sizes=length.(getindex.(targets,"domain")))
end

function lift_effect_mapping(mapping,alignment)
    columns=alignment.columns
    positions=response_field(mapping,:positions)
    if !isnothing(positions)
        selected=columns[positions]
        any(isnothing,selected) && return nothing
        return (;positions=sort!(getproperty.(selected,:position)))
    end
    matches=response_field(mapping,:matches)
    if !isnothing(matches)
        lifted=NamedTuple[]
        for match in matches
            col=columns[response_field(match,:position)]
            isnothing(col) && return nothing
            push!(lifted,(;col.position,value=col.order[response_field(match,:value)+1]-1))
        end
        return (;matches=sort!(lifted;by=m->m.position))
    end
    parts=response_field(mapping,:parts)
    if !isnothing(parts)
        lifted=[lift_effect_mapping(p,alignment) for p in parts]
        return any(isnothing,lifted) ? nothing : (;parts=lifted)
    end
    classes=response_field(mapping,:classes)
    isnothing(classes) && return nothing
    position=response_field(mapping,:position)
    if !isnothing(position)
        col=columns[position+1]
        isnothing(col) && return nothing
        return (;position=col.position-1,classes=classes[invperm(col.order)])
    end
    any(isnothing,columns) && return nothing
    old_strides=[prod(alignment.old_sizes[i+1:end];init=1) for i in eachindex(columns)]
    new_strides=[prod(alignment.sizes[i+1:end];init=1) for i in eachindex(alignment.sizes)]
    codes=[invperm(c.order) for c in columns]
    original_cell(cell)=1+sum((values[mod(div(cell,new_strides[c.position]),alignment.sizes[c.position])+1]-1)*stride
        for (c,values,stride) in zip(columns,codes,old_strides);init=0)
    return (;classes=[classes[original_cell(cell)] for cell in 0:prod(alignment.sizes)-1])
end

function same_effect_partition(sizes,left,right)
    return !isnothing(left) && (response_digest(left)==response_digest(right) ||
        output_partition_classes(sizes,(;parts=[left]))==output_partition_classes(sizes,(;parts=[right])))
end

function lift_effect_view(available,view,source,alignment)
    mapping=lift_effect_mapping(view["mapping"],alignment)
    isnothing(mapping) && return nothing
    control=get(view,"control",nothing)
    rebound=rebind_effect_view(available,(;mapping,version=view["version"],definitions=view["definitions"],control))
    isnothing(rebound) || return rebound
    isnothing(control) || return nothing

    old=Dict(effect_view_identity(b)=>b for b in source.bindings)
    ids=get(view,"sources",nothing)
    if isnothing(ids)
        parts=get(view["mapping"],"parts",())
        length(parts)==2 || return nothing
        atoms=[b for b in source.bindings if !haskey(b,"control") && length(get(b["mapping"],"matches",()))==1 &&
            issubset(b["queries"],view["queries"])]
        for left in atoms, right in atoms
            left["mapping"]==parts[1] && right["mapping"]==parts[2] || continue
            paired=joint_effect_query_binding([left,right])
            effect_view_identity(paired)==effect_view_identity(view) || continue
            ids=effect_view_identity.([left,right])
            break
        end
    end
    isnothing(ids) && return nothing
    rebound_parts=[lift_effect_view(available,old[id],source,alignment) for id in ids]
    any(isnothing,rebound_parts) && return nothing
    return joint_effect_query_binding(rebound_parts;record_sources=true)
end

function effect_refinement_parent(memory,events,targets,bindings;scope,stratum,evidence_scope=nothing,input=nothing)
    base=findall(t->t["kind"]=="response",targets)
    original=(;positions=base)
    mapping=original
    stages=NamedTuple[]
    sizes=length.(getindex.(targets,"domain"))
    effects=[i for i in eachindex(targets) if targets[i]["kind"]=="effect" && length(targets[i]["domain"])>1]
    available=Dict(effect_view_identity(b)=>b for b in bindings)
    for event in events
        prior=memory.evaluations[event]
        source,alignment=nothing,nothing
        if !isnothing(evidence_scope) && haskey(prior,"effect_scope")
            if prior["effect_scope"]!=evidence_scope
                isnothing(input) && error("Effect evidence moved to another semantic input")
                source=memory.effect_carriers[event]
                source.input==input || error("Effect evidence moved to another semantic input")
                alignment=align_effect_targets(source.targets,targets)
            end
            withdrawal=get(prior,"effect_withdrawal",nothing)
            if !isnothing(withdrawal)
                at=findfirst(s->s.event==withdrawal["source"]["event"] &&
                    s.forecast==withdrawal["source"]["forecast"],stages)
                if !isnothing(at) && (isnothing(alignment) || same_effect_partition(alignment.sizes,
                        lift_effect_mapping(withdrawal["observed"]["mapping"],alignment),stages[at].mapping))
                    resize!(stages,at-1)
                    mapping=isempty(stages) ? original : last(stages).mapping
                end
                continue
            end
        else
            prior["scope"]==scope && prior["stratum"]==stratum || error("Effect projection history moved to another input")
        end
        proof=get(prior,"effect_refinement",nothing)
        isnothing(proof) && continue
        binding=nothing
        if !haskey(proof,"view")
            # Archived coordinate proofs can still be read on the same carrier.
            positions=response_field(mapping,:positions)
            isnothing(positions) && continue
            child=proof["refined"]["positions"]
            added=setdiff(child,positions)
            proof["parent"]==positions && !isempty(added) && issubset(added,effects) &&
                child==sort!(union(positions,added)) || continue
            mapping=(;positions=child)
        else
            if isnothing(alignment) && isnothing(input)
                compute_digest(proof["parent"])==response_digest(mapping) || continue
            else
                observed_parent=isnothing(alignment) ? proof["parent"] : lift_effect_mapping(proof["parent"],alignment)
                same_effect_partition(sizes,observed_parent,mapping) || continue
            end
            view=proof["view"]
            if haskey(view,"version")
                current=isnothing(alignment) ? rebind_effect_view(available,view) :
                    lift_effect_view(available,view,source,alignment)
                isnothing(current) && continue
                binding=current
            else
                view_mapping=isnothing(alignment) ? view["mapping"] : lift_effect_mapping(view["mapping"],alignment)
                isnothing(view_mapping) && continue
                positions=response_field(view_mapping,:positions)
                !isnothing(positions) && !isempty(positions) && issubset(positions,effects) || continue
            end
            added=isnothing(binding) ? view_mapping : response_field(binding,:mapping)
            child=refined_effect_mapping(mapping,added)
            if isnothing(alignment)
                response_digest(child)==compute_digest(proof["refined"]["partition"]) ||
                    error("Published effect refinement changed its common output partition")
            else
                same_effect_partition(alignment.sizes,lift_effect_mapping(proof["refined"]["partition"],alignment),child) ||
                    continue
            end
            mapping=child
        end
        push!(stages,(;event,forecast=prior["prediction"],mapping,binding))
    end
    lineage=[(;s.event,s.forecast,s.mapping) for s in stages]
    source=isempty(stages) ? nothing : (;last(stages).event,last(stages).forecast)
    reads=[s.binding for s in stages if !isnothing(s.binding)]
    return (;mapping,source,reads,lineage,requirements=getproperty.(stages,:binding))
end

function effect_refinement_plan(memory,design,bindings;coordinates=true,preference=nothing,
        contract=response_field(design,:effect_projection_contract,4))
    isnothing(response_field(design,:declared_model_information)) && return nothing
    targets=response_field(design,:targets)
    effects=coordinates ? effect_projection_positions(targets,Int[];contract=3) : NamedTuple[]
    isempty(bindings) && isempty(effects) && return nothing
    sort!(effects;by=c->(length(c.added),Tuple(c.added)))
    forecasts=[response_field(m,:forecast) for m in response_field(design,:members)
        if response_field(m,:weight_status)=="supported"]
    all(f->!any(s && isnothing(p) for (s,p) in zip(f["structural_support"],f["log_probabilities"])),forecasts) ||
        return nothing
    weight_events=response_field(design,:weight_events)
    evidence_scope=contract>=5 ? effect_evidence_scope(design) : nothing
    input=if contract==8
        saved=response_field(design,:effect_input,missing)
        ismissing(saved) ? effect_input_scope(design,memory.ensemble.job) : saved
    end
    history=isnothing(evidence_scope) ? weight_events : effect_evidence_events(memory,evidence_scope,weight_events;input)
    parent=effect_refinement_parent(memory,history,targets,bindings;scope=response_field(design,:scope),
        stratum=response_field(design,:stratum),evidence_scope,input)
    domain=length.(getindex.(targets,"domain"))
    parent_classes=output_partition_classes(domain,parent.mapping)
    candidates=NamedTuple[]
    seen=Set{Vector{Int}}()
    views=[bindings;[(;mapping=(;positions=c.added)) for c in effects]]
    if !isnothing(preference)
        at=findfirst(v->effect_view_identity(v)==effect_view_identity(response_field(preference,:view)),views)
        isnothing(at) && error("The dispatched distinction lost its output query")
        pushfirst!(views,popat!(views,at))
    end
    for view in views
        mapping=refined_effect_mapping(parent.mapping,response_field(view,:mapping))
        classes=output_partition_classes(domain,mapping)
        # The common partition can only split parent classes. Ignore relabelings.
        maximum(classes)>maximum(parent_classes) || continue
        canonical=output_partition_classes(domain,(;parts=[mapping]))
        canonical in seen && continue
        push!(seen,canonical)
        push!(candidates,(;view,mapping,classes))
    end
    return (;parent,parent_classes,candidates,contract,evidence_scope,input,history)
end

function compare_effect_refinements(design,plan)
    active=[m for m in response_field(design,:members) if response_field(m,:weight_status)=="supported"]
    weights=Float64[response_field(m,:weight) for m in active]
    weights./=sum(weights)
    forecasts=[response_field(m,:forecast) for m in active]
    targets=response_field(design,:targets)
    structure=response_field(design,:structure_information)
    parameter=response_field(design,:parameter_information)
    parent=plan.parent.mapping
    loss(mapping)=output_information_loss(weights,forecasts,targets,mapping;structure,parameter)
    effect_parent_loss=loss(parent)
    log_fine=circuit_predictive_logs(log.(weights),forecasts,length(plan.parent_classes))
    candidates=NamedTuple[]
    for (;view,mapping,classes) in plan.candidates
        logs=projected_output_logs(log_fine,classes)
        parents=unique(zip(plan.parent_classes,classes))
        witnesses=NamedTuple[]
        for parent_value in 0:maximum(plan.parent_classes)
            values=sort!([c for (p,c) in parents if p==parent_value && !isnothing(logs[c+1])])
            length(values)>1 && push!(witnesses,(;parent_value,values,log_mass=logs[values.+1]))
        end
        isempty(witnesses) && continue
        refined=loss(mapping)
        sg=effect_parent_loss.structure_lost-refined.structure_lost
        pg=isnothing(effect_parent_loss.parameter_lost) || isnothing(refined.parameter_lost) ? nothing :
            effect_parent_loss.parameter_lost-refined.parameter_lost
        min(sg,something(pg,0.0))>=-1e-8 || error("Effect refinement increased loss on the same output carrier")
        push!(candidates,(;parent,view,refined,witnesses,structure_gain=max(0.0,sg),
            parameter_gain=isnothing(pg) ? nothing : max(0.0,pg),classes=length(logs)))
    end
    return (;effect_parent_loss,log_fine,candidates)
end

function effect_refinement_score(candidate,joint)
    return merge(candidate,(;gain=candidate.structure_gain+(joint ? candidate.parameter_gain : 0.0),
        information_target=joint ? "structure_and_finite_posterior_draws" : "structure"))
end

function check_effect_distinction(candidate,distinction)
    response_digest(candidate.parent)==response_digest(response_field(distinction,:parent)) &&
        response_digest(candidate.view)==response_digest(response_field(distinction,:view)) &&
        response_digest(candidate.refined.partition)==response_digest(response_field(distinction,:mapping)) ||
        error("The dispatched distinction changed its original output mapping")
    for key in (:gain,:structure_gain,:parameter_gain)
        a,b=getproperty(candidate,key),response_field(distinction,key)
        (a===b || !isnothing(a) && !isnothing(b) && isapprox(a,b;atol=1e-9,rtol=1e-8)) ||
            error("The dispatched distinction changed its frozen information")
    end
    candidate.gain>1e-8 && candidate.information_target==response_field(distinction,:information_target) ||
        error("A distinction has no qualified expected information on its declared target")
end

function effect_refinement_record(design,plan,bindings;preference=nothing)
    (;effect_parent_loss,log_fine,candidates)=compare_effect_refinements(design,plan)
    joint=all(c->!isnothing(c.parameter_gain),candidates)
    scored=[effect_refinement_score(c,joint) for c in candidates]
    effect_refinement_tests=filter(c->c.gain>1e-8,scored)
    sort!(effect_refinement_tests;by=c->(-round(c.gain;digits=10),c.classes,isnothing(response_field(c.view,:version))))
    if !isnothing(preference)
        i=findfirst(c->effect_view_identity(c.view)==effect_view_identity(response_field(preference,:view)),candidates)
        isnothing(i) && error("The preferred output distinction has no frozen witness")
        joint=response_field(preference,:information_target)=="structure_and_finite_posterior_draws"
        c=effect_refinement_score(candidates[i],joint)
        check_effect_distinction(c,preference)
        filter!(r->r.view!=c.view,effect_refinement_tests)
        pushfirst!(effect_refinement_tests,c)
    end
    state=plan.parent
    effect_abstraction=isnothing(state.source) ? nothing :
        (;state.source...,mapping=state.mapping,bindings=state.reads,
            log_probabilities=projected_output_logs(log_fine,plan.parent_classes))
    if plan.contract>=5 && !isnothing(effect_abstraction)
        effect_abstraction=merge(effect_abstraction,(;state.lineage))
    end
    record=(;effect_projection_contract=plan.contract,effect_query_bindings=bindings,effect_parent_loss,
        effect_refinement_tests,effect_abstraction)
    if plan.contract>=5
        record=merge(record,(;effect_scope=plan.evidence_scope,effect_history=plan.history))
    end
    return plan.contract==8 ? merge(record,(;effect_input=plan.input)) : record
end

function observed_effect_partition(targets,actual,mapping)
    sizes=length.(getindex.(targets,"domain"))
    values=[isnothing(value) ? nothing : findfirst(isequal(value),t["domain"]) for (value,t) in zip(actual,targets)]
    any(isnothing(x) && !isnothing(y) for (x,y) in zip(values,actual)) && return nothing
    classes=output_partition_classes(sizes,mapping)
    strides=[prod(sizes[i+1:end];init=1) for i in eachindex(sizes)]
    result=unique(classes[cell+1] for cell in 0:length(classes)-1 if
        all(isnothing(v) || mod(div(cell,strides[i]),sizes[i])+1==v for (i,v) in enumerate(values)))
    return length(result)==1 ? only(result) : nothing
end

function effect_projection_withdrawal(p,actual,plan;confirmed=())
    lineage=plan.parent.lineage
    isempty(lineage) && return nothing
    targets=p["targets"]
    sizes=length.(getindex.(targets,"domain"))
    active=[m for m in p["members"] if m["weight_status"]=="supported"]
    logs=circuit_predictive_logs([m["log_weight"] for m in active],[m["forecast"] for m in active],prod(sizes))
    read(mapping)=begin
        result=observed_effect_partition(targets,actual,mapping)
        isnothing(result) && return nothing
        probability=projected_output_logs(logs,output_partition_classes(sizes,mapping))[result+1]
        return (;mapping,result,log_probability=probability)
    end
    coarser=read((;positions=findall(t->t["kind"]=="response",targets)))
    requirements=get(plan.parent,:requirements,nothing)
    for (i,stage) in enumerate(lineage)
        isnothing(coarser) && return nothing
        isnothing(coarser.log_probability) && return nothing
        isnothing(requirements) || effect_binding_readable(requirements[i],confirmed) || return nothing
        observed=read(stage.mapping)
        isnothing(observed) && return nothing
        if isnothing(observed.log_probability)
            removed=[(;s.event,s.forecast) for s in lineage[i:end]]
            return (;source=first(removed),parent=coarser,observed,removed)
        end
        coarser=observed
    end
    return nothing
end

function confirm_refined_effect_partition(memory,p,actual,mass_status;confirmed=())
    bindings=p["effect_query_bindings"]
    preference=get(p,"selected_output_distinction",nothing)
    plan=effect_refinement_plan(memory,p,bindings;preference)
    isnothing(plan) && error("An unresolved model froze an effect refinement")
    expected=effect_refinement_record(p,plan,bindings;preference)
    all(p[string(k)]==parse_json(JSON.json(v)) for (k,v) in pairs(expected)) ||
        error("The effect refinement differs from the original comparison")
    p["provenance"]=="live_decision" || return (;refinement=nothing,observation=nothing)
    coarse=all(b->effect_binding_readable(b,confirmed),plan.parent.reads) ?
        observed_effect_partition(p["targets"],actual,plan.parent.mapping) : nothing
    refinement=nothing
    if !isnothing(coarse) && mass_status in ("supported","numeric_underflow")
        for candidate in p["effect_refinement_tests"]
            effect_binding_readable(candidate["view"],confirmed) || continue
            value=observed_effect_partition(p["targets"],actual,candidate["refined"]["partition"])
            any(w->w["parent_value"]==coarse && value in w["values"],candidate["witnesses"]) || continue
            refinement=candidate
            break
        end
    end
    published=expected.effect_abstraction
    withdrawal=plan.contract>=5 && mass_status=="structural_zero" ?
        effect_projection_withdrawal(p,actual,plan;confirmed) : nothing
    (isnothing(published) || isnothing(coarse)) && return (;refinement,observation=nothing,withdrawal)
    log_probability=published.log_probabilities[coarse+1]
    status=isnothing(log_probability) ? "structural_zero" :
        iszero(exp(log_probability)) ? "numeric_underflow" : "finite_posterior_estimate"
    observation=(;source=published.event,result=coarse,log_probability,status)
    return (;refinement,observation,withdrawal)
end

function confirm_effect_projection(memory,p,actual;mass_status=nothing,confirmed=())
    contract=get(p,"effect_projection_contract",nothing)
    contract in (4,5,6,7,8) && return confirm_refined_effect_partition(memory,p,actual,mass_status;confirmed)
    contract in (1,2,3) && p["provenance"]=="live_decision" ||
        return (;refinement=nothing,observation=nothing)
    active=[m for m in p["members"] if m["weight_status"]!="excluded"]
    !isempty(active) && all(m->m["weight_status"]=="supported" && m["forecast"]["status"]=="supported",active) ||
        error("Unqualified member supplied an effect projection")
    weights=Float64[m["weight"] for m in active]
    weights./=sum(weights)
    forecasts=[m["forecast"] for m in active]
    targets=p["targets"]
    parent=findall(t->t["kind"]=="response",targets)
    published=published_effect_projection(memory,p["weight_events"],targets,weights,forecasts,parent;contract)
    get(p,"effect_abstraction",nothing)==parse_json(JSON.json(published)) ||
        error("Effect abstraction lost its original confirmed distinction")
    refinement = if isnothing(published) || contract>=3
        isnothing(published) || (parent=published.positions)
        structure,parameter=p["structure_information"],p["parameter_information"]
        coarse=output_information_loss(weights,forecasts,targets,parent;structure,parameter)
        if !isnothing(published)
            get(p,"effect_parent_loss",nothing)==parse_json(JSON.json(coarse)) ||
                error("Effect refinement changed its previously learned parent")
        end
        tests=effect_projection_tests(weights,forecasts,targets,coarse;structure,parameter,contract)
        candidates=p["effect_refinement_tests"]
        candidates==parse_json(JSON.json(tests)) || error("Effect projection changed its frozen distinction")
        result=observed_output_projection(targets,actual,parent)
        matched=findfirst(candidates) do test
            added=setdiff(test["refined"]["positions"],test["parent"])
            value=observed_output_projection(targets,actual,added)
            any(w->w["parent_value"]==result && value in w["values"],test["witnesses"])
        end
        isnothing(matched) ? nothing : candidates[matched]
    end
    isnothing(published) && return (;refinement,observation=nothing)
    result=observed_output_projection(targets,actual,published.positions)
    isnothing(result) && return (;refinement,observation=nothing)
    log_probability=published.log_probabilities[result+1]
    status=isnothing(log_probability) ? "structural_zero" :
        iszero(exp(log_probability)) ? "numeric_underflow" : "finite_posterior_estimate"
    return (;refinement,observation=(;source=published.event,result,log_probability,status))
end

function record_projection_learning!(changes,gain,mapping)
    record_learning_change!(changes,gain.event,gain.consumer,gain.forecast,(gain.scope,gain.stratum),
        gain.parent,mapping,gain)
    return gain
end

function circuit_effect_projection_learning(memory,ticket,feedback;changes=nothing)
    (isnothing(ticket) || isnothing(feedback)) && return nothing
    refinement=response_field(feedback,:effect_refinement)
    isnothing(refinement) && return nothing
    p=ticket isa AbstractDict ? ticket : parse_json(JSON.json(ticket))
    event=response_field(feedback,:event)
    forecast=response_field(feedback,:prediction)
    forecast==p["digest"] && p["provenance"]=="live_decision" || error("Effect learning lost its original forecast")
    active=[m for m in p["members"] if m["weight_status"]=="supported"]
    weights=Float64[m["weight"] for m in active]
    weights./=sum(weights)
    forecasts=[m["forecast"] for m in active]
    targets=p["targets"]
    actual=response_field(feedback,:actual)
    parent=refinement["parent"]
    contract=get(p,"effect_projection_contract",1)
    if contract in (4,5,6,7,8)
        evidence_scope=get(p,"effect_scope",nothing)
        input=contract==8 ? p["effect_input"] : nothing
        history=contract>=5 ? p["effect_history"] : p["weight_events"]
        state=effect_refinement_parent(memory,[history;event],targets,p["effect_query_bindings"];
            scope=p["scope"],stratum=p["stratum"],evidence_scope,input)
        !isnothing(state.source) && state.source.event==event && state.source.forecast==forecast ||
            error("The witnessed effect partition did not reach the ordinary reader")
        before=observed_effect_partition(targets,actual,parent)
        after=observed_effect_partition(targets,actual,state.mapping)
        sizes=length.(getindex.(targets,"domain"))
        logs=circuit_predictive_logs(log.(weights),forecasts,prod(sizes))
        log_probability=projected_output_logs(logs,output_partition_classes(sizes,state.mapping))
        !isnothing(before) && !isnothing(after) && !isnothing(log_probability[after+1]) ||
            error("The ordinary effect partition did not read the witnessed distinction")
        gain=(;event,scope=p["scope"],stratum=p["stratum"],forecast,
            parent,mapping=state.mapping,before,after,consumer="published_effect_projection")
        return record_projection_learning!(changes,gain,gain.mapping)
    end
    published=published_effect_projection(memory,[event],targets,weights,forecasts,parent;contract)
    isnothing(published) && error("Confirmed effect distinction did not reach the ordinary forecast")
    before=observed_output_projection(targets,actual,parent)
    after=observed_output_projection(targets,actual,published.positions)
    !isnothing(before) && !isnothing(after) && published.forecast==forecast &&
        isfinite(something(published.log_probabilities[after+1],-Inf)) ||
        error("Ordinary effect projection did not read the witnessed distinction")
    gain=(;event,scope=p["scope"],stratum=p["stratum"],forecast,position=refinement["position"],
        parent,positions=published.positions,before,after,consumer="published_effect_projection")
    return record_projection_learning!(changes,gain,gain.positions)
end

function public_output_lineage(memory,prior_events,base;contract,action=nothing)
    isnothing(base) && return NamedTuple[]
    command=isnothing(action) ? nothing : collect(action_key(action))
    contract!=2 || !isnothing(command) || error("Public output refinement requires its concrete action")
    lineage=NamedTuple[]
    pending=NamedTuple[]
    for event in prior_events
        feedback=memory.evaluations[event]
        source=get(feedback,"output_refinement",nothing)
        isnothing(source) && continue
        contract!=2 || get(source,"action",nothing)==command || continue
        q=source["refined"]["quotient"]
        quotient=(position=q["position"],classes=q["classes"])
        stage=(;event,forecast=feedback["prediction"],quotient)
        if contract==1
            any(s->s.quotient==quotient && s.values==source["values"],public_response_splits(base)) || continue
            return [stage]
        end
        feedback["event"]==event && feedback["qualification"]=="frozen_forecast_on_confirmed_intervention" ||
            error("Output partition source lost its confirmed intervention")
        push!(pending,(;stage,source))
    end
    parent=base
    parent_event=nothing
    while !isempty(pending)
        index=findfirst(row->get(row.source,"parent_event",nothing)==parent_event,pending)
        isnothing(index) && error("Output partition lost its original parent observation")
        row=popat!(pending,index)
        source=row.source
        original=source["coarse"]
        original["position"]==parent.position && original["classes"]==parent.classes &&
            any(s->s.quotient==row.stage.quotient && s.values==source["values"],public_response_splits(parent)) ||
            error("Output partition no longer refines its original observed class")
        push!(lineage,row.stage)
        parent=row.stage.quotient
        parent_event=row.stage.event
    end
    return lineage
end

function published_output_projection(memory,prior_events,targets,weights,forecasts;contract=1,action=nothing)
    isempty(forecasts) && return nothing
    lineage=public_output_lineage(memory,prior_events,public_response_quotient(targets);contract,action)
    isempty(lineage) && return nothing
    stage=last(lineage)
    sizes=length.(getindex.(targets,"domain"))
    width=prod(sizes)
    any(f->any(f["structural_support"][i] && isnothing(f["log_probabilities"][i]) for i in 1:width),forecasts) &&
        return nothing
    log_fine=circuit_predictive_logs(log.(weights),forecasts,width)
    log_probabilities=projected_output_logs(log_fine,output_partition_classes(sizes,stage.quotient))
    result=(;stage...,log_probabilities)
    return contract==2 ? merge(result,(;lineage)) : result
end

function public_output_tests(weights,forecasts,targets,coarse,published;structure,parameter,contract,action)
    isnothing(coarse) && return NamedTuple[]
    if !isnothing(published)
        contract==1 && return NamedTuple[]
        isempty(public_response_splits(published.quotient)) && return NamedTuple[]
        coarse=output_information_loss(weights,forecasts,targets,published.quotient;structure,parameter)
    end
    tests=qualified_output_splits(weights,forecasts,targets,coarse,public_response_splits(coarse.quotient);
        structure,parameter)
    contract==1 && return tests
    parent_event=isnothing(published) ? nothing : published.event
    command=collect(action_key(action))
    return [merge(test,(;parent_event,action=command)) for test in tests]
end

function confirm_output_projection(memory,prediction,actual)
    p=prediction
    p["provenance"]=="live_decision" || return (;refinement=nothing,observation=nothing)
    published=get(p,"output_abstraction",nothing)
    candidates=get(p,"output_refinement_tests",())
    isnothing(published) && isempty(candidates) && return (;refinement=nothing,observation=nothing)
    active=[m for m in p["members"] if m["weight_status"]!="excluded"]
    all(m->m["weight_status"]=="supported" && m["forecast"]["status"]=="supported",active) &&
        !isempty(active) || error("Unqualified member supplied a public output projection")
    weights=Float64[m["weight"] for m in active]
    relative=weights./sum(weights)
    forecasts=[m["forecast"] for m in active]
    contract=get(p,"public_output_contract",1)
    action=get(p,"action",nothing)
    expected=published_output_projection(memory,p["weight_events"],p["targets"],relative,forecasts;contract,action)
    published==parse_json(JSON.json(expected)) || error("Output projection lost its original confirmed distinction")
    refinement=nothing
    if isnothing(published) || contract==2
        structure,parameter=p["structure_information"],p["parameter_information"]
        quotient=public_response_quotient(p["targets"])
        coarse=output_information_loss(relative,forecasts,p["targets"],quotient;structure,parameter)
        tests=public_output_tests(relative,forecasts,p["targets"],coarse,expected;structure,parameter,contract,action)
        collect(candidates)==parse_json(JSON.json(tests)) || error("The frozen output refinement lost its distinguishing evidence")
        match=findfirst(test->actual[test["coarse"]["position"]+1] in test["values"],candidates)
        isnothing(match) || (refinement=candidates[match])
    end
    isnothing(published) && return (;refinement,observation=nothing)
    position=published["quotient"]["position"]+1
    value=findfirst(isequal(actual[position]),p["targets"][position]["domain"])
    isnothing(value) && return (;refinement=nothing,observation=nothing)
    result=published["quotient"]["classes"][value]
    log_probability=published["log_probabilities"][result+1]
    status=isnothing(log_probability) ? "structural_zero" :
        iszero(exp(log_probability)) ? "numeric_underflow" : "finite_posterior_estimate"
    return (;refinement,observation=(;source=published["event"],result,log_probability,
        status))
end

function circuit_output_projection_learning(memory,ticket,feedback,read;changes=nothing)
    (isnothing(ticket) || isnothing(feedback) || isnothing(read)) && return nothing
    refinement=get(feedback,"output_refinement",nothing)
    isnothing(refinement) && return nothing
    p=ticket isa AbstractDict ? ticket : parse_json(JSON.json(ticket))
    event,forecast=feedback["event"],feedback["prediction"]
    p["provenance"]=="live_decision" && feedback["qualification"]=="frozen_forecast_on_confirmed_intervention" &&
        forecast==p["digest"] &&
        feedback["scope"]==p["scope"] && feedback["stratum"]==p["stratum"] &&
        feedback["model_ref"]==p["model_ref"] && get(memory.evaluations,event,nothing)==feedback &&
        event ∉ p["weight_events"] && read.prior_events==sort!([p["weight_events"];event]) &&
        refinement in p["output_refinement_tests"] || error("Output learning lost its original confirmed forecast")

    active=[m for m in read.members if m.weight_status!="excluded"]
    !isempty(active) && all(m->m.weight_status=="supported" && m.forecast["status"]=="supported",active) || return nothing
    weights=Float64[m.weight for m in active]
    targets=p["targets"]
    contract=get(p,"public_output_contract",1)
    published=published_output_projection(memory,read.prior_events,targets,weights./sum(weights),
        [m.forecast for m in active];contract,action=get(p,"action",nothing))
    !isnothing(published) && published.event==event && published.forecast==forecast ||
        error("The witnessed public output partition did not reach the ordinary reader")
    original=refinement["coarse"]
    parent=(position=original["position"],classes=original["classes"])
    mapping=published.quotient
    observed=feedback["actual"][parent.position+1]
    observed in refinement["values"] || error("Output learning has no observed distinction")
    index=findfirst(isequal(observed),targets[parent.position+1]["domain"])
    before,after=parent.classes[index],mapping.classes[index]
    isfinite(something(published.log_probabilities[after+1],-Inf)) ||
        error("The ordinary output partition did not read the witnessed class")
    gain=(;event,forecast,scope=p["scope"],stratum=p["stratum"],parent,mapping,observed,before,after,
        weight_events=read.prior_events,consumer="published_output_projection")
    contract==2 && (gain=merge(gain,(parent_event=refinement["parent_event"],)))
    return record_projection_learning!(changes,gain,gain.mapping)
end

function public_response_fiber(targets,actual)
    quotient=public_response_quotient(targets)
    isnothing(quotient) && return nothing
    position=quotient.position+1
    value=actual[position]
    isnothing(value) && return nothing
    # Response class distinguishes unchanged/changed from advance/failure.
    # These two preimages use only the original response coordinate.
    outcome=quotient.classes[value+1]
    domain=targets[position]["domain"]
    return (;position,values=domain[findall(==(outcome),quotient.classes)],
        meaning=isone(outcome) ? "advancement_or_failure" : "local_response")
end

function history_response_class(output)
    output isa AbstractString || return nothing
    fields=split(output,':';limit=2)
    length(fields)==2 && !isempty(last(fields)) || return nothing
    value=tryparse(Int,first(fields))
    return !isnothing(value) && 0<=value<=3 ? value : nothing
end

function compare_frozen_response_models(circuit,history,circuit_feedback,history_feedback,event)
    (isnothing(circuit_feedback) || isnothing(history_feedback)) && return nothing
    c(k)=response_field(circuit,k)
    h(k)=response_field(history,k)
    c(:before_ref)==h(:before_ref)==event["before_ref"] &&
        c(:action)==h(:action)==event["action"] && c(:command)==h(:command)==event["command_ref"] ||
        error("Cross-model comparison moved to another public design")
    point=h(:point)
    isnothing(point) && return nothing
    expected=history_response_class(response_field(point,:output))
    targets=c(:targets)
    quotient=public_response_quotient(targets)
    (isnothing(expected) || isnothing(quotient)) && return nothing
    position=quotient.position+1
    actual=response_field(circuit_feedback,:actual)[position]
    measured=history_response_class(response_field(history_feedback,:actual))
    (isnothing(actual) || isnothing(measured)) && return nothing
    actual==measured || error("Independent models did not measure the same public response class")
    members=filter(m->response_field(m,:weight_status)!="excluded",c(:members))
    all(m->response_field(m,:weight_status)=="supported" &&
           response_field(m,:forecast)["status"]=="supported",members) || return nothing
    weights=[response_field(m,:weight) for m in members]
    isempty(weights) && return nothing
    isnothing(normalized_probability_total(weights)) && return nothing
    sizes=[length(t["domain"]) for t in targets]
    possible=Set{Int}()
    for m in members
        response_field(m,:weight)>0 || continue
        support=response_field(m,:forecast)["structural_support"]
        retained=project_output(support,sizes,[position])
        union!(possible,targets[position]["domain"][findall(>(0),retained)])
    end
    # The history model predicts one response class. A circuit can retain
    # other possibilities without contradicting that prediction.
    expected in possible && return nothing
    revisions=String[]
    actual!=expected && push!(revisions,"history_model")
    actual ∉ possible && push!(revisions,"circuit_structure")
    return (;event=event["event_id"],before=event["before_ref"],action=event["action"],
        circuit=c(:digest),history=h(:digest),circuit_model=c(:model_ref),history_model=h(:model_ref),
        target=targets[position],public_actual=actual,history_expected=expected,
        circuit_support=sort!(collect(possible)),revisions)
end


function circuit_design_input(memory,agenda,context,item,groups,declarations)
    action = item.action
    id,x,y = action_key(action)
    owner = id==6 && !isnothing(groups) ? point_component(groups,(x,y)) : nothing
    role = isnothing(owner) ? nothing : click_profile(owner,(x,y))
    input = filter(v->v.phase=="before",memory.schema)
    predicates=Set(v.id for v in input if v.kind=="predicate")
    features = frozen_response_features("",get(item,:forecasts,declarations),();predicates)
    conditions = response_conditions(input,agenda,context,agenda.previous,action,role,features.pre)
    cell = response_history_cell(agenda,context,agenda.previous,id)
    outside = String[]
    for (i,v) in enumerate(input)
        !isnothing(conditions[i]) && continue
        value = if v.kind=="role"
            role
        elseif v.kind=="public_history"
            !isnothing(cell) && cell.definition==v.id ? response_digest(cell.value) : nothing
        elseif v.kind=="predicate"
            get(features.pre,v.id,nothing)
        end
        isnothing(value) || push!(outside,v.id)
    end
    random_ids = unique(get(item,:random_evidence_ids,String[]))
    random = Int[]
    for id in random_ids
        i = findfirst(v->v.id==id,input)
        if isnothing(i) || isnothing(conditions[i])
            push!(outside,id)
        else
            push!(random,i-1)
        end
    end
    sort!(random)
    history_definition=isnothing(cell) ? nothing : cell.definition
    history_value=isnothing(cell) ? nothing : response_digest(cell.value)
    reads=isnothing(cell) ? features.reads : sort!(unique([cell.reads;features.reads]))
    return (;action,context,conditions,random,role,outside,history_definition,history_value,reads)
end

function response_stratum(scope,context,role,conditions,targets)
    return response_digest((;scope,context,role,conditions,targets))
end

include("ScoreCalibration.jl")
using .ScoreCalibration: pullback_scores!

function circuit_member_weights(evaluations,scope,stratum,models;exclude=(),invalid=())
    losses = Dict(m.id=>get(m,:log_prior,log(m.prior)) for m in models)
    excluded = Set{String}()
    prior_events = String[]
    # Scores belong to the parameter generation that froze the prediction. A
    # later fit can cite its ancestors but starts its own prospective evidence.
    for event in sort!(collect(keys(evaluations)))
        r = evaluations[event]
        r["scope"]==scope && r["stratum"]==stratum && event ∉ invalid || continue
        if event ∉ exclude || any(m->m["status"]=="structural_conflict",r["members"])
            push!(prior_events,event)
        end
        for outcome in r["members"]
            id = outcome["id"]
            outcome["status"] in ("structural_conflict","scored") || continue
            event in exclude && outcome["status"]=="scored" && continue
            score = updated_circuit_log_score(get(losses,id,nothing),outcome)
            if isnothing(score)
                push!(excluded,id)
            else
                losses[id] = score
            end
        end
    end
    logs=normalized_log_weights(Dict(m.id=>losses[m.id] for m in models if m.id ∉ excluded))
    weights = Dict(id=>circuit_weight(value).weight for (id,value) in logs)
    return (;weights,logs,prior_events,excluded)
end

# When a calibrator owns a receipt, the old score is a frozen feature.
# Structural exclusions always take precedence over a probability update.
function circuit_score_ticket(model,prefix,scope,stratum,command,menu,models,evaluations,labels;
                              features=Dict(),sources=Dict())
    exclude=model.owned
    score=circuit_member_weights(evaluations,scope,stratum,models;exclude,invalid=model.invalid)
    C=ScoreCalibration
    candidates=C.Input[]
    for id in sort!(collect(keys(score.logs)))
        haskey(labels,id) || continue
        logscore=score.logs[id]
        isfinite(logscore) || continue
        label=labels[id]
        origin=get(sources,id,id)
        params=C.Feature["bias/"*label=>1.0,"slope/"*label=>logscore]
        append!(params,get(features,id,C.Feature[]))
        push!(candidates,C.input(label,origin,logscore;terms=params,dependencies=score.prior_events))
    end
    C.prepare(model,prefix,semantic_hash((scope,stratum)),command,menu,candidates)
end

function updated_circuit_log_score(prior,outcome)
    status = response_field(outcome,:status)
    status=="structural_conflict" && return nothing
    return status=="scored" ? prior+response_field(outcome,:log_probability) : prior
end

function predictive_public_lineage(ticket)
    contract=get(ticket,"predictive_public_lineage_contract",0)
    contract===0 && return ()
    contract===1 && get(ticket,"public_output_contract",0)==2 && ticket["provenance"]=="live_decision" ||
        error("Invalid predictive public lineage contract")
    output=get(ticket,"output_abstraction",nothing)
    return isnothing(output) ? () : output["lineage"]
end

function public_refinement_divergences(before,after,sizes,base,lineage)
    response=output_partition_classes(sizes,(;base.position,classes=collect(0:length(base.classes)-1)))
    prior,updated=projected_output_logs(before,response),projected_output_logs(after,response)
    parent=base.classes
    parent_event=nothing
    return map(lineage) do stage
        child=stage["quotient"]["classes"]
        any(s->s.quotient.classes==child,public_response_splits((;base.position,classes=parent))) ||
            error("Predictive divergence changed its confirmed public refinement")
        by_child=fill(-1,maximum(child)+1)
        for (p,c) in zip(parent,child)
            by_child[c+1]=p
        end
        left,right=projected_output_logs(prior,child),projected_output_logs(updated,child)
        fine=compared_log_distributions(left,right)
        conditional=projected_predictive_change(left,right,by_child,fine).conditional
        event=stage["event"]
        step=(;event,parent_event,conditional)
        parent,parent_event=child,event
        step
    end
end

function circuit_predictive_change(before,after,targets,partitions;public_lineage=())
    sizes = [length(t["domain"]) for t in targets]
    length(before) == length(after) == prod(sizes) ||
        throw(ArgumentError("Predictive comparison needs the same frozen output carrier"))
    prediction = compared_log_distributions(before,after)
    summary(mapping) = projected_predictive_change(before,after,output_partition_classes(sizes,mapping),prediction)
    quotient = public_response_quotient(targets)
    projection = isnothing(quotient) ? nothing : (;quotient,summary(quotient)...)
    result = (;prediction, projection)
    if !isnothing(quotient) && !isempty(public_lineage)
        public_refinement_kl=public_refinement_divergences(before,after,sizes,quotient,public_lineage)
        result=merge(result,(;public_refinement_kl))
    end
    isnothing(partitions) && return result
    views = map(partitions) do mapping
        comparison = mapping == quotient ? (;projection.outcome,projection.conditional) : summary(mapping)
        (;mapping,comparison...)
    end
    return (;result...,projections=views)
end

"""Measure the weight update used by the next circuit design at the same inputs."""
function circuit_postdictive_update(active,targets,log_mass;partitions=nothing,public_lineage=())
    isnothing(log_mass) && return nothing
    prior = Float64[get(m,"log_weight",log(m["weight"])) for (m,_) in active]
    isnothing(normalized_probability_total(exp.(prior))) && return nothing
    next = [updated_circuit_log_score(a,o) for (a,(_,o)) in zip(prior,active)]
    after = [isnothing(v) ? nothing : v-log_mass for v in next]
    forecasts = [m["forecast"] for (m,_) in active]
    sizes = [length(t["domain"]) for t in targets]
    width = prod(sizes)
    all(f->all(i->!f["structural_support"][i] || f["log_probabilities"][i] isa Real &&
        isfinite(f["log_probabilities"][i]),1:width),forecasts) || return nothing
    frozen=circuit_predictive_logs(prior,forecasts,width)
    updated=circuit_predictive_logs(after,forecasts,width)
    change = circuit_predictive_change(frozen,updated,targets,partitions;public_lineage)
    return (;scope="structure_update_with_frozen_parameter_estimates",
        members=[(;id=m["id"],log_weight=w) for ((m,_),w) in zip(active,after)],
        structure=compared_log_distributions(prior,after),change...,unit="nats")
end

function receipt_conditioned_forecast(member, outcome)
    direct = response_field(outcome, :direct)
    isnothing(direct) && return nothing
    result = get(direct,"receipt_prediction",nothing)
    isnothing(result) && return nothing
    result["status"] == "supported" || return nothing
    original = member["forecast"]
    logs, support = result["log_probabilities"], original["structural_support"]
    length(logs) == length(support) &&
        all(ok ? value isa Real && isfinite(value) : isnothing(value) for (ok,value) in zip(support,logs)) ||
        error("Receipt conditioning changed the member's frozen output support")
    normalizer = circuit_logsumexp(Float64[v for v in logs if !isnothing(v)])
    !isnothing(normalizer) && abs(normalizer) <= 1e-8 ||
        error("Receipt-conditioned member probabilities do not normalize")
    return Dict("log_probabilities"=>logs, "structural_support"=>support)
end

function circuit_parameter_predictive_update(active,targets,weight_update,partitions;public_lineage=())
    isnothing(weight_update) && return nothing
    scope = "structure_and_parameters_on_original_input"
    before = Float64[get(m,"log_weight",log(m["weight"])) for (m,_) in active]
    after = [member.log_weight for member in weight_update.members]
    retained = findall(!isnothing,after)
    forecasts = [receipt_conditioned_forecast(active[i]...) for i in retained]
    unavailable = [weight_update.members[i].id for (i,f) in zip(retained,forecasts) if isnothing(f)]
    if !isempty(unavailable)
        return (;status="unresolved_parameter_prediction",scope,unavailable,unit="nats")
    end
    width = prod(length(t["domain"]) for t in targets)
    frozen = circuit_predictive_logs(before,[m["forecast"] for (m,_) in active],width)
    updated = circuit_predictive_logs(after[retained],forecasts,width)
    comparison = circuit_predictive_change(frozen,updated,targets,partitions;public_lineage)
    return (;status="supported",scope,parameter_measure="receipt_conditioned_frozen_posterior_draws",
        unit="nats",comparison...)
end

function observed_parameter_update(forecast,direct,matches,log_probability,posterior)
    isnothing(log_probability) && return nothing
    source,index = length(matches)==1 ? (forecast,only(matches)) : (direct,1)
    isnothing(source) && return nothing
    estimates = get(source,"conditional_parameter_updates",nothing)
    isnothing(estimates) && return nothing
    value = estimates[index]
    isnothing(value) && return nothing
    estimate = value["kl"]
    expected = value["expected_log_probability"]
    isapprox(estimate,max(0.0,log_probability-expected);atol=2e-5,rtol=1e-6) ||
        error("Parameter update changed the original conditioned likelihood")
    return (;posterior,expected_log_probability=expected,kl=estimate,draws=value["draws"],mcse_nats=value["mcse_nats"],
        diagnostic_status=value["diagnostic_status"])
end

function circuit_bayesian_update(active,predictive)
    isnothing(predictive) && return nothing
    structure = predictive.structure.kl
    scope = "structure_and_parameters_before_to_after_conditioning"
    isnothing(structure) && return (;scope,status="support_excluded",kl=nothing,structure,parameter=nothing,unit="nats")
    any(isnothing(o.parameter_update) for (_,o) in active) && return nothing
    parameter = sum(m["weight"]*o.parameter_update.kl for (m,o) in active)
    status = any(o.parameter_update.diagnostic_status=="unqualified" for (_,o) in active) ?
        "finite_draw_comparison" : "finite_posterior_estimate"
    return (;scope,status,kl=structure+parameter,structure,parameter,unit="nats")
end

function circuit_weight(log_weight)
    isnothing(log_weight) && return (;log_weight,weight=0.0,weight_status="excluded")
    probability=exp(log_weight)
    isfinite(log_weight) && probability>0 && return (;log_weight,weight=probability,weight_status="supported")
    return (;log_weight=isfinite(log_weight) ? log_weight : nothing,weight=nothing,weight_status="numeric_unknown")
end

function circuit_design_members(read, memory::ResponseLearning, scope, stratum, models, random)
    return circuit_design_members(read,memory.evaluations,scope,stratum,models,random)
end

function circuit_design_members(read, evaluations::AbstractDict, scope, stratum, models, random)
    basis=circuit_member_weights(evaluations,scope,stratum,models)
    members=map(models) do m
        forecast=m.id in basis.excluded ? Dict("status"=>"revoked_in_scope") : read(m)
        merge((;m.id,m.parameters,m.parameter_status,m.parameter_checkpoint,m.parameter_reason,m.posterior_ref,forecast),
            circuit_weight(get(basis.logs,m.id,nothing)))
    end
    if !isempty(random)
        resolved=all(m->m.weight_status=="excluded" || !isnothing(m.log_weight) &&
            m.forecast["status"] in ("supported","excluded_by_evidence"),members)
        if resolved
            terms=Dict(m.id=>m.log_weight+m.forecast["log_evidence"] for m in members if
                m.weight_status!="excluded" && m.forecast["status"]=="supported")
            weighted=normalized_log_weights(terms)
            members=[merge(m,circuit_weight(get(weighted,m.id,nothing))) for m in members]
        else
            members=[m.weight_status=="excluded" || m.forecast["status"]=="excluded_by_evidence" ?
                merge(m,circuit_weight(nothing)) : merge(m,(prior_log_weight=m.log_weight,log_weight=nothing,
                    weight=nothing,weight_status="conditioning_unknown")) for m in members]
        end
    end
    version=response_digest((;generation=scope,weights=[(m.id,m.log_weight,m.weight_status) for m in members],
        basis.prior_events))
    return (;members,version,basis.prior_events)
end

function align_circuit_fit_design(ticket,original_job,job)
    original_before = original_job["posterior_contract"]["before"].+1
    conditions, random = get(ticket,"conditions",nothing),get(ticket,"random",nothing)
    if isnothing(conditions) || isnothing(random) || length(conditions)!=length(original_before)
        return (;status="original_design_unavailable")
    end
    schema = job["schema"]
    variable(v) = (v["phase"],v["kind"],v["id"])
    index = Dict(variable(v)=>i for (i,v) in enumerate(schema))
    evidence = Any[nothing for _ in schema]
    random_columns=Int[]
    for (i,value) in enumerate(conditions)
        isnothing(value) && continue
        old = original_job["schema"][original_before[i]]
        j = get(index,variable(old),0)
        j>0 || return (;status="original_condition_unaligned",condition=old["id"])
        cell=findfirst(isequal(old["domain"][value+1]),schema[j]["domain"])
        isnothing(cell) && return (;status="original_condition_unaligned",condition=old["id"])
        evidence[j]=cell-1
        i-1 in random && push!(random_columns,j-1)
    end
    length(random_columns)==length(random) || return (;status="original_random_condition_unaligned")
    positions, columns = Int[], Int[]
    domain_order=Vector{Int}[]
    for (i,old) in enumerate(ticket["targets"])
        j=get(index,variable(old),0)
        j>0 && length(old["domain"])==length(schema[j]["domain"]) || continue
        order=[findfirst(isequal(value),schema[j]["domain"]) for value in old["domain"]]
        all(!isnothing,order) || continue
        push!(positions,i)
        push!(columns,j)
        push!(domain_order,order)
    end
    isempty(positions) && return (;status="no_common_output_carrier")
    return (;status="aligned",evidence,random=sort!(random_columns),positions,columns,domain_order)
end

function fit_comparison_partitions(ticket,positions,classes)
    original=get(ticket,"output_partitions",nothing)
    isnothing(original) && return nothing
    length(positions)==length(ticket["targets"]) && return original
    sizes=[length(t["domain"]) for t in ticket["targets"]]
    partitions=NamedTuple[]
    for map in original
        full=output_partition_classes(sizes,map)
        coarse=fill(-1,maximum(classes)+1)
        divides=true
        for (source,cell) in zip(full,classes)
            previous=coarse[cell+1]
            if previous!=-1 && previous!=source
                divides=false
                break
            end
            coarse[cell+1]=source
        end
        divides && !( (;classes=coarse) in partitions) && push!(partitions,(;classes=coarse))
    end
    return partitions
end

function circuit_fit_predictive_comparison(store,worker,job,results,id)
    source=job["comparison_source"]
    feedback=circuit_blob(store,source["feedback"])
    ticket,forecast=confirmed_circuit_ticket(store,feedback)
    original_job=circuit_blob(store,ticket["model_ref"])["job"]
    source["event"]==feedback["event"] &&
        any(r->r["event"]==source["event"],job["samples"]) &&
        source["event"] ∉ original_job["construction_events"] ||
        error("Predictive comparison lost its observed fit source")
    if haskey(source,"change_log_ratio")
        change=same_design_refit(feedback,ticket["model_ref"])
        isnothing(get(job,"output_revision",nothing)) && !isnothing(change) &&
            source["change_log_ratio"]==change.log_ratio ||
            error("Response refit changed its qualified change evidence")
    end
    proof=(;event=source["event"],feedback=source["feedback"],forecast,fit=id,fit_cutoff=job["snapshot"],
        old_model=ticket["model_ref"],before=ticket["before_ref"],command=ticket["command"],unit="nats")
    aligned=align_circuit_fit_design(ticket,original_job,job)
    aligned.status=="aligned" || return (;proof...,aligned...)
    original=[m for m in ticket["members"] if m["weight_status"]!="excluded"]
    finite(f)=get(f,"status",nothing)=="supported" && all(
        !supported || logp isa Real && isfinite(logp) for (supported,logp) in
        zip(f["structural_support"],f["log_probabilities"]))
    !isempty(original) && all(m->m["weight_status"]=="supported" && finite(m["forecast"]),original) ||
        return (;proof...,status="original_prediction_unresolved",aligned)
    (;models,conflicts)=fitted_circuit_members(store,job,results)
    isempty(models) && return (;proof...,status="all_refitted_members_refuted",aligned,conflicts)
    pending=[m.id for m in models if isnothing(m.posterior)]
    isempty(pending) || return (;proof...,status="refitted_members_unresolved",aligned,pending)
    scope = response_digest((;job=id,members=[(m.id,m.parameters,m.posterior_ref) for m in models]))
    # The fit may use the receipt as training data. The read still uses only
    # the original before-action covariates, with no later prospective scores.
    read=circuit_design_members(Dict{String,Any}(),scope,"",models,aligned.random) do m
        payload=(;artifact=m.model["artifact"],evidence=[aligned.evidence],target=aligned.columns.-1,
            random_evidence=[aligned.random],m.posterior,contract=job["posterior_contract"],schema_sha256=job["schema_digest"])
        reply=compute_request!(worker,scope,"query_circuit",payload;evidence_cutoff=job["snapshot"])
        compute_has_value(reply) ? only(reply.value["rows"]) : Dict("status"=>"unknown","reason"=>reply.execution_status)
    end
    fitted=[m for m in read.members if m.weight_status!="excluded"]
    failed=[(;m.id,status=m.weight_status,reason=get(m.forecast,"reason",nothing)) for m in fitted
        if m.weight_status!="supported" || !finite(m.forecast)]
    isempty(fitted) && return (;proof...,status="refitted_condition_excluded",aligned)
    isempty(failed) || return (;proof...,status="refitted_prediction_unresolved",aligned,failed)
    sizes=[length(t["domain"]) for t in ticket["targets"]]
    raw=circuit_predictive_logs([m["log_weight"] for m in original],[m["forecast"] for m in original],prod(sizes))
    classes=output_partition_classes(sizes,(;positions=aligned.positions))
    before=projected_output_logs(raw,classes)
    after=circuit_predictive_logs(getproperty.(fitted,:log_weight),getproperty.(fitted,:forecast),length(before))
    order=Tuple.(aligned.domain_order)
    if any(row->!issorted(row),order)
        # Product visits the first Julia iterator fastest. The output carrier
        # used by the worker visits its last coordinate fastest.
        indices=Int[]
        for values in Iterators.product(reverse(order)...)
            cell=0
            for (value,size) in zip(reverse(values),sizes[aligned.positions])
                cell=cell*size+value-1
            end
            push!(indices,cell+1)
        end
        after=after[indices]
    end
    targets=ticket["targets"][aligned.positions]
    partitions=fit_comparison_partitions(ticket,aligned.positions,classes)
    change=circuit_predictive_change(before,after,targets,partitions;public_lineage=predictive_public_lineage(ticket))
    members=[(;m.id,m.parameters,m.posterior_ref,m.log_weight,m.weight_status) for m in read.members]
    return (;proof...,status="compared",scope="refitted_prediction_on_original_input",aligned,conflicts,targets,
        members,weight_version=read.version,before_prediction=before,after_prediction=after,change...)
end

function circuit_prediction_changed(previous,current)
    (isnothing(previous) || isnothing(current)) && return previous!==current
    length(previous)==length(current) || error("Circuit learning changed its output carrier")
    return any(zip(previous,current)) do (a,b)
        (isnothing(a) || isnothing(b)) ? a!==b : !isapprox(a,b;atol=1e-12,rtol=0)
    end
end

function confirmed_circuit_read(memory,ticket,feedback)
    (isnothing(ticket) || isnothing(feedback)) && return nothing
    feedback["qualification"]=="frozen_forecast_on_confirmed_intervention" &&
        feedback["mass_status"] in ("supported","numeric_underflow","structural_zero") || return nothing
    ensemble=memory.ensemble
    scope,stratum=response_field(ticket,:scope),response_field(ticket,:stratum)
    model_ref=response_field(ticket,:model_ref)
    !isnothing(ensemble) && ensemble.read_scope==scope && memory.circuit_ref==model_ref ||
        error("A confirmed structure update lost its published model")
    original=response_field(ticket,:members)
    forecasts=Dict(response_field(m,:id)=>response_field(m,:forecast) for m in original)
    event=feedback["event"]
    read=circuit_design_members(memory,scope,stratum,ensemble.models,response_field(ticket,:random)) do model
        forecasts[model.id]
    end
    read.prior_events==sort!([response_field(ticket,:weight_events);event]) ||
        error("The new circuit design did not use the original intervention exactly once")
    return read
end

function circuit_weight_learning(memory,ticket,feedback;changes=nothing,read=confirmed_circuit_read(memory,ticket,feedback))
    isnothing(read) && return nothing
    scope,stratum=response_field(ticket,:scope),response_field(ticket,:stratum)
    model_ref=response_field(ticket,:model_ref)
    original=response_field(ticket,:members)
    forecasts=Dict(response_field(m,:id)=>response_field(m,:forecast) for m in original)
    event=feedback["event"]
    function weights(rows)
        return [(;id=response_field(m,:id),log_weight=response_field(m,:log_weight),
            status=response_field(m,:weight_status)) for m in rows]
    end
    before,after=weights(original),weights(read.members)
    getproperty.(before,:id)==getproperty.(after,:id) || error("The circuit update changed its model domain")
    complete(rows)=all(m->m.status in ("supported","excluded"),rows)
    complete(before) && complete(after) || return nothing
    changed(a,b)=a.status!=b.status || a.status=="supported" &&
        !isapprox(a.log_weight,b.log_weight;atol=1e-12,rtol=0)
    any(changed(a,b) for (a,b) in zip(before,after)) || return nothing
    width=prod(length(response_field(t,:domain)) for t in response_field(ticket,:targets))
    function predictive(rows)
        active=filter(m->m.status=="supported",rows)
        isempty(active) && return nothing
        return circuit_predictive_logs(getproperty.(active,:log_weight),[forecasts[m.id] for m in active],width)
    end
    gain=(;event,scope,stratum,model_ref,source_prediction=feedback["prediction"],
        before_version=response_field(ticket,:weight_version),after_version=read.version,weight_events=read.prior_events,
        before,after,prior_prediction=predictive(before),current_prediction=predictive(after),
        consumer="circuit_design_members")
    if !isnothing(changes) && circuit_prediction_changed(gain.prior_prediction,gain.current_prediction)
        record_learning_change!(changes,event,gain.consumer,gain.source_prediction,(scope,stratum,model_ref),
            gain.prior_prediction,gain.current_prediction,gain)
    end
    return gain
end

function evaluate_circuit_designs(memory,agenda,context,decision,worker;before_ref,declarations=(),public_output_contract=1,information_routing=false)
    results = Dict{PublicActionKey,Any}()
    ensemble = memory.ensemble
    isnothing(ensemble) && return results
    job = ensemble.job
    worker.pin==job["worker_pin"] && worker.config_digest==job["config_digest"] || error("Inference worker identity changed")
    targets = Int.(job["targets"])
    target_definitions = job["schema"][targets]
    projection = findall(v->v["kind"]=="response",target_definitions)
    projections=Any[]
    length(projection)<length(targets) && push!(projections,projection.-1)
    outcome_quotient=public_response_quotient(target_definitions)
    isnothing(outcome_quotient) || push!(projections,outcome_quotient)
    output_splits=public_response_splits(outcome_quotient)
    append!(projections,[test.quotient for test in output_splits])
    if public_output_contract==2 && !isnothing(outcome_quotient)
        push!(projections,(;outcome_quotient.position,classes=[0,1,2,3]))
    end
    inputs = [circuit_design_input(memory,agenda,context,item,decision.groups,declarations) for item in decision.ranked]
    rows = unique([(Tuple(inpt.conditions),Tuple(inpt.random)) for inpt in inputs if isempty(inpt.outside)])
    # Cache only the mathematical conditional. Weights, provenance, and the live
    # binding are attached again for each distinct design and public predecessor.
    cache_key(m,row)=public_output_contract==1 ? (ensemble.read_scope,m.id,row) : (ensemble.read_scope,m.id,row,public_output_contract)
    for m in ensemble.models
        isnothing(m.posterior) && continue
        fresh = [r for r in rows if !haskey(memory.design_cache,cache_key(m,r))]
        isempty(fresh) && continue
        evidence = [Any[r...;fill(nothing,length(job["schema"])-length(r))] for (r,_) in fresh]
        payload = (;artifact=m.model["artifact"],evidence,target=targets.-1,random_evidence=[collect(last(r)) for r in fresh],projections,
            m.posterior,contract=job["posterior_contract"],schema_sha256=job["schema_digest"])
        answer = compute_request!(worker,ensemble.read_scope,"query_circuit",payload;evidence_cutoff=before_ref)
        values = compute_has_value(answer) ? answer.value["rows"] :
            [Dict("status"=>"unknown","reason"=>answer.execution_status,"detail"=>answer.detail) for _ in fresh]
        length(values)==length(fresh) || error("Inference omitted a frozen design")
        for (r,value) in zip(fresh,values)
            memory.design_cache[cache_key(m,r)] = value
        end
    end
    for inpt in inputs
        key = action_key(inpt.action)
        stratum = response_stratum(ensemble.read_scope,context,inpt.role,(inpt.conditions,inpt.random),targets)
        read=circuit_design_members(memory,ensemble.read_scope,stratum,ensemble.models,inpt.random) do m
            if isnothing(m.model)
                Dict("status"=>"unknown","reason"=>"unfinished_point_fit")
            elseif isnothing(m.posterior)
                Dict("status"=>"unknown","reason"=>"parameter_chains_unqualified")
            elseif !isempty(inpt.outside)
                Dict("status"=>"out_of_domain","reason"=>"observed_input_outside_schema")
            else
                memory.design_cache[cache_key(m,(Tuple(inpt.conditions),Tuple(inpt.random)))]
            end
        end
        (;members,prior_events)=read
        active = filter(m->m.weight_status!="excluded",members)
        available=filter(m->m.weight_status=="supported" && m.forecast["status"]=="supported",active)
        unresolved=[(;m.id,status=m.weight_status!="supported" ? m.weight_status : m.forecast["status"],
            reason=m.weight_status=="numeric_unknown" ? "unrepresentable_model_weight" : m.weight_status=="conditioning_unknown" ?
                "additional_random_evidence_mass_unresolved" : get(m.forecast,"reason",nothing),
            m.parameter_status,m.parameter_checkpoint,m.parameter_reason)
            for m in active if m.weight_status!="supported" || m.forecast["status"]!="supported"]
        known_weight = all(m->m.weight_status=="supported",active)
        covered_weight=known_weight ? sum((m.weight for m in available);init=0.0) : nothing
        uncovered_weight=isnothing(covered_weight) ? nothing : max(0.0,1.0-covered_weight)
        available_weights=Float64[m.weight for m in available]
        relative=available_weights./sum(available_weights)
        info=isempty(available) ? nothing : model_information(relative,[m.forecast["probabilities"] for m in available])
        parameter_information=isempty(available) ? nothing :
            sum(w*m.forecast["parameter_information"] for (w,m) in zip(relative,available))
        subtotal=isnothing(parameter_information) ? nothing : info+parameter_information
        total=isempty(unresolved) ? subtotal : nothing
        output_loss=isnothing(total) || length(projection)==length(targets) ? nothing :
            output_information_loss(relative,[m.forecast for m in available],target_definitions,projection;
                structure=info,parameter=parameter_information)
        forecasts=[m.forecast for m in available]
        public_outcome_loss=isnothing(total) || isnothing(outcome_quotient) ? nothing :
            output_information_loss(relative,forecasts,target_definitions,outcome_quotient;
                structure=info,parameter=parameter_information)
        statistics=isnothing(total) ? nothing :
            frozen_forecast_statistics(relative,[m.forecast for m in available],job["baseline"])
        metric="structure_and_parameter_information"
        qualification=isnothing(info) ? "unresolved" : isempty(unresolved) ? "model_domain_estimate" : "supported_subset_with_unresolved_members"
        weight_version=read.version
        covered_members=[(;m.id,m.posterior_ref,weight=m.weight) for m in available]
        comparison_domain=if !isnothing(total)
            axes=(;scope=ensemble.read_scope,metric,targets,covered_members)
            information_routing ? response_digest((;axes...,weight_version,model_ref=memory.circuit_ref)) : response_digest(axes)
        end
        prior_live=[memory.evaluations[event] for event in prior_events if
            memory.evaluations[event]["qualification"]=="frozen_forecast_on_confirmed_intervention"]
        same_weights=[r for r in prior_live if r["weight_version"]==weight_version]
        calibration=(;same_frozen_weights=[r["event"] for r in same_weights],
            earlier_weight_events=[r["event"] for r in prior_live if r["weight_version"]!=weight_version],
            selected_by="adaptive_public_policy",independent_sampling="unestablished",control="unqualified")
        question_scope=response_digest((;target_definitions=job["schema"][targets],structures=sort([m.id for m in ensemble.models]),
            input_definitions=[(v.kind,v.id) for v in memory.schema if v.phase=="before"]))
        results[key] = (;inpt...,question_scope,calibration,before_ref,scope=ensemble.read_scope,stratum,weight_version,comparison_domain,weight_events=prior_events,
            model_ref=memory.circuit_ref,construction_cutoff=job["snapshot"],schema_digest=job["schema_digest"],
            posterior_contract=job["posterior_contract"],targets=target_definitions,baseline=job["baseline"],
            members,construction_conflicts=ensemble.conflicts,structure_information=info,parameter_information,
            subset_model_information=subtotal,declared_model_information=total,covered_members,covered_weight,uncovered_weight,
            unresolved,value=total,metric,qualification,unit="nats",output_loss,public_outcome_loss,statistics,
            target="declared-structure-ensemble",parameter="qualified-joint-receipt-HMC",
            conditioning=isempty(inpt.random) ? "fixed_covariates_in_conditional_likelihood" : "additional_random_evidence_reweighted",
            intervention_control="unqualified")
        information_routing && (results[key]=merge(results[key],(information_route_version=INFORMATION_ROUTE_VERSION,)))
        if !isnothing(public_outcome_loss)
            abstraction=published_output_projection(memory,prior_events,target_definitions,relative,forecasts;
                contract=public_output_contract,action=inpt.action)
            isnothing(abstraction) || (results[key]=merge(results[key],(output_abstraction=abstraction,)))
            tests=public_output_tests(relative,forecasts,target_definitions,public_outcome_loss,abstraction;
                structure=info,parameter=parameter_information,contract=public_output_contract,action=inpt.action)
            isempty(tests) || (results[key]=merge(results[key],(output_refinement_tests=tests,)))
        end
        public_output_contract==2 && (results[key]=merge(results[key],(;public_output_contract)))
    end
    # A temporary backend error must remain a retryable debt, not a permanently cached answer.
    filter!(kv->last(kv)["status"]!="unknown",memory.design_cache)
    return results
end

circuit_design_scores(designs) = Dict(k=>v.value for (k,v) in designs if !isnothing(v.value))

function comparable_circuit_design_scores(designs,scores)
    isempty(scores) && return scores
    return length(designs)==length(scores) && length(unique(v.comparison_domain for v in values(designs)))==1 ? scores : empty(scores)
end

function circuit_structure_reference(job,members,random; uniform=false)
    priors = uniform ? nothing : Dict(s["identity"]=>get(s,"log_prior",log(s["prior"])) for s in job["structures"])
    terms = Dict{String,Float64}()
    for member in members
        id = response_field(member,:id)
        weight = response_field(member,:weight_status)
        forecast = response_field(member,:forecast)
        if !isempty(random) && weight=="excluded" && forecast["status"]=="excluded_by_evidence"
            continue
        end
        weight=="supported" && forecast["status"]=="supported" ||
            return (;status="reset_member_unresolved",member=id)
        evidence = isempty(random) ? 0.0 : forecast["log_evidence"]
        terms[id] = (uniform ? 0.0 : priors[id])+evidence
    end
    isempty(terms) && return (;status="reset_condition_unresolved")
    normalized = normalized_log_weights(terms)
    all(w->isfinite(w) && exp(w)>0,values(normalized)) ||
        return (;status="reset_weight_numeric_unknown")
    reweighted = [(;id=response_field(m,:id),posterior=response_field(m,:posterior_ref),
        log_weight=normalized[response_field(m,:id)]) for m in members if haskey(normalized,response_field(m,:id))]
    kind = uniform ? "uniform_structures_with_shared_parameters" : "reset_prospective_structure_scores"
    return (;status="declared",kind,members=reweighted)
end

"""Compare continued learning to resetting only the prospective structure scores."""
function circuit_change_hypothesis(job,members,weight_events,random; reference=nothing)
    isempty(weight_events) && return (;status="no_prospective_weight_evidence")
    return isnothing(reference) ? circuit_structure_reference(job,members,random) : reference
end

function circuit_confidence_references(job,members,random)
    return (;uniform=circuit_structure_reference(job,members,random;uniform=true),
             reset=circuit_structure_reference(job,members,random))
end

"""Bind a configured conditional prior to the same action, input and competing distributions."""
function frozen_circuit_change_rate(prediction,process)
    (isnothing(process) || response_field(prediction,:provenance)!="live_decision") && return nothing
    probability=process["probability"]
    process["kind"]=="reset_prospective_structure_scores" && valid_probability(probability) ||
        throw(ArgumentError("Invalid configured circuit change process"))
    p(k)=response_field(prediction,k)
    hypothesis=p(:change_hypothesis)
    status=response_field(hypothesis,:status)
    if status=="declared"
        response_field(hypothesis,:kind)==process["kind"] ||
            error("Frozen change hypothesis differs from the declared process")
        status=isnothing(circuit_change_weight_logs(p(:members),hypothesis)) ? "unresolved_member_weights" : "qualified"
    end
    input=response_digest([p(k) for k in (:schema_digest,:conditions,:random,:targets,:weight_events,:reads)])
    members=response_digest([[response_field(m,k) for k in (:id,:weight_status,:log_weight,:posterior_ref)]
        for m in p(:members)])
    return (source="configured_conditional_prior",kind=process["kind"],probability=Float64(probability),status,
        before_ref=p(:before_ref),command=p(:command),action=p(:action),model_ref=p(:model_ref),
        scope=p(:scope),stratum=p(:stratum),weight_version=p(:weight_version),input,members,
        hypothesis=response_digest(hypothesis))
end

function verify_frozen_change_rate(ticket,process)
    expected=frozen_circuit_change_rate(ticket,process)
    get(ticket,"change_rate",nothing)==parse_json(JSON.json(expected)) ||
        error("Frozen change rate differs from the declared run process or original prediction")
    return
end

function verify_frozen_variational_contract(ticket)
    version=get(ticket,"extended_surprise_contract",0)
    version isa Int && version in (0,1,2) || error("Unsupported extended surprise contract")
    if version==2
        expected=frozen_variational_contract(ticket)
        get(ticket,"variational_contract",nothing)==parse_json(JSON.json(expected)) ||
            error("Frozen variational family differs from the original prediction")
    end
    return version
end

include("CircuitCalibration.jl")

function freeze_circuit_prediction(memory,agenda,context,decision,item,worker,before_ref,command,designs;
        provenance="live_decision",preference=nothing,control=nothing,experiment_sources=(),change_process=nothing,
        public_output_contract=1,response_gate=nothing)
    isnothing(memory.ensemble) && return nothing
    key = action_key(item.action)
    design = get(designs,key,nothing)
    if isnothing(design) || design.before_ref!=before_ref || design.scope!=memory.scope ||
            get(design,:public_output_contract,1)!=public_output_contract ||
            let live=circuit_design_input(memory,agenda,context,item,decision.groups,())
                (live.conditions,live.random,live.role,live.reads)!=(design.conditions,design.random,design.role,design.reads)
            end
        rows = evaluate_circuit_designs(memory,agenda,context,(ranked=[item],groups=decision.groups),worker;before_ref,public_output_contract)
        design = rows[key]
    end
    provenance in ("live_decision","ordered_recorded_recomputation") || error("Unknown forecast provenance")
    job = memory.ensemble.job
    declarations=get(item,:forecasts,())
    query_views=effect_query_output_views(design.targets,declarations,before_ref,item.action)
    control_views=control_output_views(design.targets,declarations,before_ref,item.action,control)
    experiment_views=experiment_control_views(design.targets,declarations,before_ref,item.action,experiment_sources)
    semantic_views=unique([control_views;experiment_views])
    numeric_ports=frozen_numeric_effect_ports(design.targets,declarations,before_ref,item.action)
    contract=8
    bindings=effect_refinement_bindings(query_views,declarations,before_ref,item.action;
        experiment_views,contract,targets=design.targets)
    plan=effect_refinement_plan(memory,design,bindings;preference,contract)
    if !isnothing(preference)
        plan!==nothing && preference.condition==response_digest(output_distinction_condition(design)) ||
            error("The dispatched distinction changed its before-action conditions")
        design=merge(design,(;selected_output_distinction=preference))
    end
    all_views=[query_views;semantic_views]
    mappings=NamedTuple[v.mapping for v in all_views]
    isnothing(plan) || append!(mappings,[plan.parent.mapping;getproperty.(plan.candidates,:mapping)])
    design=read_effect_partitions(design,mappings,memory.ensemble,worker)
    isnothing(plan) || (design=merge(design,effect_refinement_record(design,plan,bindings;preference)))
    confidence_references = circuit_confidence_references(job,design.members,design.random)
    change_hypothesis = circuit_change_hypothesis(job,design.members,design.weight_events,design.random;
        reference=confidence_references.reset)
    query_information=effect_query_information(design,all_views)
    output_partitions = declared_output_partitions(design.targets,get(design,:output_abstraction,nothing),
        get(design,:effect_abstraction,nothing);query_views,control_views=semantic_views)
    extended_surprise_contract=provenance=="live_decision" ? 2 : 1
    prediction = (;format="circuit-prediction/v3",command,provenance,design...,change_hypothesis,confidence_references,
        output_partitions,receipt_parameter_conditioning=true,projection_mass_contract=1,mapped_conflict_contract=3,
        extended_surprise_contract,query_views,query_information,numeric_ports)
    if provenance=="live_decision" && public_output_contract==2
        prediction=merge(prediction,(;predictive_public_lineage_contract=1))
    end
    isnothing(control) || (prediction=merge(prediction,(;control_views)))
    isempty(experiment_views) || (prediction=merge(prediction,(;experiment_views)))
    change_rate=frozen_circuit_change_rate(prediction,change_process)
    isnothing(change_rate) || (prediction=merge(prediction,(;change_rate)))
    variational_contract=frozen_variational_contract(prediction)
    isnothing(variational_contract) || (prediction=merge(prediction,(;variational_contract)))
    if !isnothing(response_gate) && provenance=="live_decision"
        response_choice=freeze_response_choice(memory,agenda,prediction,job,response_gate)
        prediction=merge(prediction,(;response_choice))
    end
    return (;prediction...,digest=response_digest(prediction))
end

function frozen_outcome_mass(worker,store,job,p,member,encoded,event;predict_after_outcome=false)
    worker.pin==job["worker_pin"] && worker.config_digest==job["config_digest"] ||
        error("Event-mass worker differs from the frozen member")
    fit = circuit_blob(store,member["artifact"])
    posterior = circuit_blob(store,member["posterior"])
    evidence = [Any[p["conditions"]...;fill(nothing,length(job["schema"])-length(p["conditions"]))]]
    payload = (;artifact=fit["artifact"],target=Int.(job["targets"]).-1,evidence,
        outcome_evidence=[(;disjoint=[encoded])],random_evidence=[p["random"]],posterior,
        contract=job["posterior_contract"],schema_sha256=job["schema_digest"])
    predict_after_outcome && (payload=merge(payload,(;predict_after_outcome)))
    result = compute_request!(worker,p["scope"],"query_circuit",payload;evidence_cutoff=event)
    return compute_has_value(result) ? only(result.value["rows"]) :
        Dict("status"=>"unknown","reason"=>result.execution_status)
end

function circuit_change_comparison(p,actual,previous)
    hypothesis = get(p,"change_hypothesis",nothing)
    isnothing(hypothesis) && return nothing
    hypothesis["status"]=="declared" || return nothing
    isnothing(previous) && return (;status="receipt_unresolved")
    previous.status=="finite_posterior_estimate" || return (;status=previous.status)
    weights = Dict(m["id"]=>m["log_weight"] for m in hypothesis["members"])
    reset = [merge(m,Dict(string(k)=>v for (k,v) in pairs(circuit_weight(get(weights,m["id"],nothing)))))
        for m in p["members"]]
    partitions=hasproperty(previous,:mapped) ? get(p,"output_partitions",nothing) : nothing
    joint_conflicts=hasproperty(previous,:mapped) && hasproperty(previous.mapped,:joint_conflict)
    unread=isnothing(partitions) ? () : findall(v->v.status=="unread",previous.mapped.views)
    alternative = nested_circuit_mass(reset,p["targets"],actual;partitions,joint_conflicts,unread)
    alternative.status=="finite_posterior_estimate" || return (;status=alternative.status)
    function compare(a,b)
        old_log,reset_log = a.known_log_mass,b.known_log_mass
        isnothing(old_log)==isnothing(reset_log) || error("Resetting structure scores changed their common support")
        if isnothing(old_log)
            return (;status="both_structural_zero",old=nothing,changed=nothing,log_bayes_factor=nothing,increment=nothing)
        end
        bf=reset_log-old_log
        increment=bf-(b.parent_log_mass-a.parent_log_mass)
        return (;status="finite_estimate",old=old_log,changed=reset_log,log_bayes_factor=bf,increment)
    end
    layers = [merge((;old.positions),compare(old,changed)) for (old,changed) in zip(previous.layers,alternative.layers)]
    coarse = if !isnothing(previous.refinement)
        current_map,reset_map = previous.refinement,alternative.refinement
        (;fiber=current_map.fiber,event=compare(current_map.public_event,reset_map.public_event),
          exact_given_joint=compare(current_map.exact_given_joint,reset_map.exact_given_joint),
          joint_given_public=compare(current_map.joint_given_public,reset_map.joint_given_public))
    end
    posterior=circuit_change_probability(p,last(layers))
    result=(;status=last(layers).status,unit="nats",layers,coarse,posterior...)
    isnothing(partitions) && return result
    views=map(previous.mapped.views,alternative.mapped.views) do old,changed
        old.value==changed.value && old.status==changed.status || error("Change hypothesis used another output partition")
        (;old.mapping,old.value,old.status, comparison=old.status=="read" ?
            (;event=compare(old.event,changed.event),
                observed_given_view=compare(old.observed_given_view,changed.observed_given_view)) : nothing)
    end
    links=map(previous.mapped.links,alternative.mapped.links) do old,changed
        (old.left,old.right,old.relation)==(changed.left,changed.right,changed.relation) ||
            error("Change hypothesis used a different joint observation")
        (;old.left,old.right,old.relation,joint_given_left=compare(old.joint_given_left,changed.joint_given_left),
            joint_given_right=compare(old.joint_given_right,changed.joint_given_right),
            observed_given_joint=compare(old.observed_given_joint,changed.observed_given_joint))
    end
    graph=(;views,links)
    if joint_conflicts
        old=previous.mapped.joint_conflict
        changed=alternative.mapped.joint_conflict
        old.views==changed.views || error("Changing weights altered the joint output conflict")
        parents=map(old.parents,changed.parents) do a,b
            a.omitted==b.omitted || error("Changing weights altered a joint conflict parent")
            (;a.omitted,event=compare(a.event,b.event),joint_given_parent=compare(a.joint_given_parent,b.joint_given_parent))
        end
        joint_conflict=(;old.views,event=compare(old.event,changed.event),parents,
            observed_given_joint=compare(old.observed_given_joint,changed.observed_given_joint))
        graph=merge(graph,(;joint_conflict))
    end
    return merge(result,(;mapped=graph))
end

function circuit_confidence_comparison(references,active,bayesian;extended=true)
    (isnothing(references) || isempty(active) || !all(o.status in ("scored","structural_conflict") for (_,o) in active)) &&
        return nothing
    prior = [m["log_weight"] for (m,_) in active]
    function corrected(reference)
        reference["status"]=="declared" || return nothing
        basis = Dict(r["id"]=>r for r in reference["members"])
        ids = [m["id"] for (m,_) in active]
        length(basis)==length(reference["members"])==length(ids) && allunique(ids) && all(in(keys(basis)),ids) ||
            error("The confidence reference changed its frozen structure carrier")
        base = [basis[id]["log_weight"] for id in ids]
        for weights in (prior,base)
            all(w->w isa Real && isfinite(w),weights) && abs(circuit_logsumexp(weights))<=1e-6 ||
                error("Confidence comparison needs normalized frozen structure weights")
        end
        scores = [updated_circuit_log_score(w,o) for (w,(_,o)) in zip(base,active)]
        all(s->isnothing(s) || isfinite(s),scores) || error("Invalid likelihood in the frozen confidence comparison")
        observed = circuit_logsumexp(Float64[x for x in scores if !isnothing(x)])
        isnothing(observed) && return (;status="zero_observation_support")
        after = [isnothing(s) ? nothing : s-observed for s in scores]
        structure = compared_log_distributions(prior,after)
        if extended && structure.status=="support_excluded"
            structure=merge(structure,(kl="positive_infinity",))
            parameter=nothing
            # A shared, qualified parameter law makes the joint divergence infinite
            # from marginal support loss, even when the excluded fibre cannot be conditioned.
            joint_proven=all(active) do (m,_)
                posterior=get(m,"posterior_ref",nothing)
                get(m,"parameter_status",nothing)=="qualified" && posterior isa String && !isempty(posterior) &&
                    get(basis[m["id"]],"posterior",nothing)==posterior
            end
            joint=joint_proven ? "positive_infinity" : nothing
            qualification=joint_proven ? "marginal_support_excluded" : nothing
        else
            parameter = isnothing(bayesian) ? nothing : bayesian.parameter
            joint = isnothing(structure.kl) || isnothing(parameter) ? nothing : structure.kl+parameter
            qualification=isnothing(joint) ? nothing : bayesian.status
        end
        return (;status=structure.status,reference=reference["kind"],log_probability=observed,structure,
            conditional_parameter_kl=parameter,structural_and_parameter_kl=joint,
            joint_qualification=qualification,unit="nats")
    end
    return (;uniform=corrected(references["uniform"]),reset=corrected(references["reset"]))
end

# Linear indices of exactly the compatible cells in the frozen joint law.
# A missing outcome leaves a free coordinate. A measured value outside the
# domain has no compatible cell, even if other coordinates are still unknown.
function circuit_receipt_indices(targets,actual)
    length(targets)==length(actual) || throw(DimensionMismatch("Unaligned forecast receipt"))
    slots=Vector{Vector{Int}}()
    for (t,v) in zip(targets,actual)
        values=t["domain"]
        admissible=isnothing(v) ? collect(eachindex(values)) : findall(==(v),values)
        isempty(admissible) && return Int[]
        push!(slots,admissible)
    end
    matches=Int[1]
    for (t,positions) in zip(targets,slots)
        width=length(t["domain"])
        if isone(length(positions))
            pos=only(positions)
            for i in eachindex(matches)
                matches[i]=(matches[i]-1)*width+pos
            end
        else
            matches=Int[(i-1)*width+j for i in matches for j in positions]
        end
    end
    matches
end

# JSON arrays are decoded as Vector{Any}. sum on an empty slice has no
# additive identity there. Preserve the original summation for non-empty slices.
circuit_baseline_mass(probabilities,matches)=isempty(matches) ? 0.0 : sum(probabilities[matches])

function settle_circuit_prediction!(memory,store,ticket,agenda;event,declarations=(),checks=(),worker=nothing,
                                    control=nothing,control_readable=true,experiment_sources=(),change_process=nothing,
                                    response_gate=nothing)
    isnothing(ticket) && return nothing
    p = parse_json(JSON.json(ticket))
    checksum = pop!(p,"digest")
    response_digest(p)==checksum && p["format"]=="circuit-prediction/v3" || error("Corrupt frozen circuit prediction")
    output_contract=get(p,"public_output_contract",1)
    output_contract isa Int && output_contract in (1,2) || error("Unsupported public output contract")
    extended_surprise=verify_frozen_variational_contract(p)>0
    id = event["event_id"]
    p["command"]==event["command_ref"] && p["before_ref"]==event["before_ref"] && p["action"]==event["action"] ||
        error("Circuit prediction does not belong to the confirmed public action")
    verify_frozen_change_rate(p,change_process)
    if haskey(memory.evaluations,id)
        r = memory.evaluations[id]
        r["prediction"]==checksum || error("Conflicting predictions for one intervention")
        return r
    end
    publication = circuit_blob(store,p["model_ref"])
    job = publication["job"]
    identities=Set(s["identity"] for s in job["structures"])
    response_digest(job)==publication["id"] && p["schema_digest"]==job["schema_digest"] &&
        circuit_posterior_contract_matches(job) && p["posterior_contract"]==job["posterior_contract"] &&
        job["schema"][Int.(job["targets"])]==p["targets"] && job["baseline"]==p["baseline"] &&
        all(m->m["id"] in identities &&
            get(get(publication["members"],m["id"],Dict()),"parameters",nothing)==m["parameters"],p["members"]) ||
        error("Frozen predictions changed their model contract")
    for m in p["members"]
        frozen = get(publication["members"],m["id"],Dict())
        get(frozen,"posterior",nothing)==m["parameter_checkpoint"] ||
            error("Frozen forecast changed its member parameter checkpoint")
        if m["forecast"]["status"]=="supported"
            get(frozen,"parameter_status",nothing)=="qualified" &&
                m["posterior_ref"]==frozen["posterior"] || error("Unqualified member supplied a frozen probability")
        end
    end
    if haskey(p,"construction_conflicts")
        conflicts=Set(id for (id,m) in publication["members"] if m["status"]=="conflict")
        Set(p["construction_conflicts"])==conflicts &&
            Set(m["id"] for m in p["members"])==setdiff(identities,conflicts) ||
            error("Frozen forecast silently dropped a competing circuit member")
    end
    references = if haskey(p,"confidence_references")
        expected = circuit_confidence_references(job,p["members"],p["random"])
        p["confidence_references"]==parse_json(JSON.json(expected)) ||
            error("Frozen confidence references changed their structure or conditioning")
        expected
    end
    if haskey(p,"change_hypothesis")
        expected = circuit_change_hypothesis(job,p["members"],p["weight_events"],p["random"];
            reference=isnothing(references) ? nothing : references.reset)
        p["change_hypothesis"]==parse_json(JSON.json(expected)) || error("Frozen change hypothesis changed its structure prior")
    end
    id ∉ job["construction_events"] && id ∉ p["weight_events"] || error("A construction event cannot validate its model")
    row = last(agenda.samples)
    relation_ref(row)==id && row.effects.before_id==p["before_ref"] || error("Missing observed response for frozen decision")
    measured = frozen_response_features(id,declarations,checks)
    actual = [t["kind"]=="response" ? response_class(row) : get(measured.post,t["id"],nothing) for t in p["targets"]]
    outside = any(!isnothing(value) && value ∉ t["domain"] for (value,t) in zip(actual,p["targets"]))
    partial = !outside && any(isnothing,actual) && any(!isnothing,actual)
    parameter_conditioning = get(p,"receipt_parameter_conditioning",false) === true
    encoded = !outside && (partial || parameter_conditioning) ? [isnothing(value) ? nothing : findfirst(==(value),t["domain"])-1
        for (value,t) in zip(actual,p["targets"])] : nothing
    matches = outside ? Int[] : circuit_receipt_indices(p["targets"],actual)
    outcomes = NamedTuple[]
    for m in p["members"]
        f=m["forecast"]
        direct = nothing
        status,logp = if f["status"]=="revoked_in_scope"
            ("already_revoked",nothing)
        elseif outside || f["status"]=="out_of_domain"
            ("out_of_domain",nothing)
        elseif all(isnothing,actual) || f["status"]!="supported"
            ("unknown",nothing)
        else
            admitted = filter(i->f["structural_support"][i],matches)
            if isempty(admitted)
                ("structural_conflict",nothing)
            elseif any(i->!(f["log_probabilities"][i] isa Real) || !isfinite(f["log_probabilities"][i]),admitted)
                ("numeric_unknown",nothing)
            else
                ("scored",circuit_logsumexp(Float64[f["log_probabilities"][i] for i in admitted]))
            end
        end
        condition_parameters = parameter_conditioning && status=="scored"
        if (partial || condition_parameters) && !isnothing(worker) && status in ("scored","structural_conflict") &&
                (isnothing(m["weight"]) || m["weight"]>0)
            member = publication["members"][m["id"]]
            direct = frozen_outcome_mass(worker,store,job,p,member,encoded,id;predict_after_outcome=condition_parameters)
            if direct["status"]=="supported"
                get(f,"posterior",nothing)==get(direct,"posterior",nothing) ||
                    error("Event-mass query changed its frozen parameter law")
                isapprox(direct["log_evidence"],f["log_evidence"];atol=1e-8,rtol=1e-8) ||
                    error("Frozen random evidence weighting changed during event scoring")
                (status=="scored") == direct["event_supported"] ||
                    error("Direct event mass and frozen forecast disagree on structural support")
                if status=="scored"
                    direct_logp = direct["event_log_probability"]
                    isfinite(direct_logp) && isapprox(direct_logp,logp;atol=2e-5,rtol=1e-6) ||
                        error("Direct event mass and frozen forecast disagree on conditional mass")
                    logp = direct_logp
                end
            end
        end
        parameter_update = observed_parameter_update(f,direct,matches,logp,get(m,"posterior_ref",nothing))
        push!(outcomes,(id=m["id"],status,log_probability=logp,reason=get(f,"reason",nothing),direct,parameter_update))
    end
    active=[(m,o) for (m,o) in zip(p["members"],outcomes) if isnothing(m["weight"]) || m["weight"]>0]
    closed=!isempty(active) && all(pair->!isnothing(first(pair)["weight"]) && last(pair).status in ("scored","structural_conflict"),active)
    scores=[get(m,"log_weight",log(m["weight"]))+o.log_probability for (m,o) in active if o.status=="scored" && !isnothing(m["weight"])]
    mixture=closed ? circuit_logsumexp(scores) : nothing
    mass_status = !closed ? "unresolved" : isempty(scores) ? "structural_zero" :
        iszero(exp(mixture)) ? "numeric_underflow" : "supported"
    baseline_probability=circuit_baseline_mass(p["baseline"],matches)
    accuracy=if closed && length(matches)==1
        full=[sum(m["weight"]*m["forecast"]["probabilities"][k] for (m,_) in active) for k in eachindex(p["baseline"])]
        correct=only(matches)
        (;brier=sum((v-(k==correct))^2 for (k,v) in enumerate(full)),
            baseline_brier=sum((v-(k==correct))^2 for (k,v) in enumerate(p["baseline"])),
            confidence=maximum(full),correct=argmax(full)==correct)
    end
    partitions = get(p,"output_partitions",nothing)
    control_views = if haskey(p,"control_views")
        views=control_output_views(p["targets"],declarations,p["before_ref"],p["action"],control)
        p["control_views"]==parse_json(JSON.json(views)) ||
            error("Frozen program or goal outputs changed their original control binding")
        views
    else
        NamedTuple[]
    end
    experiment_views=experiment_control_views(p["targets"],declarations,p["before_ref"],p["action"],experiment_sources)
    get(p,"experiment_views",[])==parse_json(JSON.json(experiment_views)) ||
        error("Frozen output experiments changed their original prepared control queries")
    semantic_views=unique([control_views;experiment_views])
    query_views = if haskey(p,"query_views")
        views=effect_query_output_views(p["targets"],declarations,p["before_ref"],p["action"])
        p["query_views"]==parse_json(JSON.json(views)) &&
            p["query_information"]==parse_json(JSON.json(effect_query_information(p,[views;semantic_views]))) ||
            error("Output query partition changed its original executable observations")
        views
    else
        ()
    end
    if haskey(p,"numeric_ports")
        ports=frozen_numeric_effect_ports(p["targets"],declarations,p["before_ref"],p["action"])
        p["numeric_ports"]==parse_json(JSON.json(ports)) ||
            error("Numeric outputs changed the declared effects of the original action")
    end
    bindings=()
    contract=get(p,"effect_projection_contract",nothing)
    if contract in (4,5,6,7,8)
        bindings=effect_refinement_bindings(query_views,declarations,p["before_ref"],p["action"];
            experiment_views,contract,targets=p["targets"])
        p["effect_query_bindings"]==parse_json(JSON.json(bindings)) ||
            error("Effect refinement changed its frozen query definitions")
    end
    control_checks=isempty(semantic_views) ? () :
        control_output_checks(semantic_views,checks,actual;readable=control_readable,event=id)
    confirmed=confirmed_control_bindings(bindings,semantic_views,control_checks)
    if contract==8
        p["effect_input"]==effect_input_scope(p,job) || error("Effect evidence changed its frozen input")
    end
    if contract in (7,8)
        published=response_field(something(get(p,"effect_abstraction",nothing),(;)),:bindings,())
        confirm_joint_effect_bindings!(confirmed,bindings,published,checks,actual;event=id,readable=control_readable)
    end
    unread=()
    if !isnothing(partitions)
        output_effect=get(p,"effect_abstraction",nothing)
        public_output=get(p,"output_abstraction",nothing)
        expected=declared_output_partitions(p["targets"],public_output,output_effect;query_views,control_views=semantic_views)
        partitions == parse_json(JSON.json(expected)) || error("Frozen output views changed their receipt semantics")
        partitions = expected
        readable_effect=all(b->effect_binding_readable(b,confirmed),response_field(something(output_effect,(;)),:bindings,())) ?
            output_effect : nothing
        ordinary=declared_output_partitions(p["targets"],public_output,readable_effect;query_views)
        unread=unread_control_partitions(p["targets"],partitions,ordinary,semantic_views,control_checks)
    end
    mapped = get(p,"projection_mass_contract",nothing)==1
    mapped && isnothing(partitions) && error("Mapped event mass has no frozen output partitions")
    conflict_contract=get(p,"mapped_conflict_contract",nothing)
    layered_mass = nested_circuit_mass(p["members"],p["targets"],actual;partitions=mapped ? partitions : nothing,
        joint_conflicts=conflict_contract==3,unread,extended=extended_surprise)
    if !isnothing(layered_mass) && conflict_contract in (1,2,3)
        layered_mass=merge(layered_mass,(mapped_conflict_contract=conflict_contract,))
    end
    if closed && !isnothing(layered_mass) && layered_mass.status=="finite_posterior_estimate"
        checked = last(layered_mass.layers).known_log_mass
        if !((isnothing(checked) && isnothing(mixture)) ||
                (!isnothing(checked) && !isnothing(mixture) && isapprox(checked,mixture;atol=2e-5,rtol=1e-6)))
            error("Finer event mass changed the original frozen event score")
        end
    end
    public_lineage=predictive_public_lineage(p)
    postdictive_update = closed ? circuit_postdictive_update(active,p["targets"],mixture;partitions,public_lineage) : nothing
    parameter_predictive_update = parameter_conditioning ?
        circuit_parameter_predictive_update(active,p["targets"],postdictive_update,partitions;public_lineage) : nothing
    bayesian_update = circuit_bayesian_update(active,postdictive_update)
    confidence_comparison = closed ? circuit_confidence_comparison(get(p,"confidence_references",nothing),active,bayesian_update;
        extended=extended_surprise) : nothing
    row=(;format="circuit-feedback/v6",snapshot=id,event=id,before=p["before_ref"],command=p["command"],
        prediction=checksum,model_ref=p["model_ref"],scope=p["scope"],stratum=p["stratum"],weight_version=p["weight_version"],
        actual,members=outcomes,log_probability=mixture,mass_status,accuracy,layered_mass,
        forecast_statistics=get(p,"statistics",nothing),
        postdictive_update,bayesian_update,confidence_comparison,
        change_comparison=circuit_change_comparison(p,actual,layered_mass),
        baseline_log_probability=baseline_probability>0 ? log(baseline_probability) : nothing,
        structure_growth=closed && isempty(scores),qualification=p["provenance"]=="live_decision" ?
            "frozen_forecast_on_confirmed_intervention" : "ordered_recorded_recomputation")
    if haskey(p,"response_choice")
        !isnothing(response_gate) && p["provenance"]=="live_decision" ||
            error("Response choice has no confirmed group reader")
        response_trial=settle_response_choice(memory,agenda,p,job,response_gate,id,checksum,actual,accuracy)
        row=merge(row,(;response_trial))
    end
    parameter_conditioning && (row=merge(row,(;parameter_predictive_update)))
    isempty(control_checks) || (row=merge(row,(;control_output_checks=control_checks)))
    metrics=surprise_catalog(p,row)
    rejected=metrics.entries["shannon.old"].reason=="structural_zero"
    row=merge(row,(;surprise=metrics,structure_growth=rejected))
    output=confirm_output_projection(memory,p,actual)
    isnothing(output.refinement) || (row=merge(row,(output_refinement=output.refinement,)))
    isnothing(output.observation) || (row=merge(row,(output_observation=output.observation,)))
    projected_effect=confirm_effect_projection(memory,p,actual;mass_status,confirmed)
    isnothing(projected_effect.refinement) || (row=merge(row,(effect_refinement=projected_effect.refinement,)))
    isnothing(projected_effect.observation) || (row=merge(row,(effect_observation=projected_effect.observation,)))
    withdrawal=get(projected_effect,:withdrawal,nothing)
    isnothing(withdrawal) || (row=merge(row,(;effect_withdrawal=withdrawal)))
    if haskey(p,"effect_scope") && (!isnothing(projected_effect.refinement) || !isnothing(withdrawal))
        row=merge(row,(;effect_scope=p["effect_scope"]))
    end
    ref = store_response_record(store,"circuit-feedback",row)
    if row.structure_growth
        projection=response_conflict_projection(p["targets"],layered_mass)
        obligation=(;event=id,source=ref,
            scope=p["scope"],stratum=p["stratum"],action=p["action"],targets=p["targets"],
            conflict_projection=p["targets"][projection.positions],projection.rejected,
            reason="all_declared_members_refuted_in_this_design",next="expand_structure_and_discriminate")
        isnothing(withdrawal) || (obligation=merge(obligation,(;effect_withdrawal=withdrawal)))
        atomic_json(store_path(store,"learning","circuit-obligations",id*".json"),obligation)
    end
    memory.evaluations[id] = parse_json(JSON.json(row))
    memory.evaluation_refs[id] = ref
    register_effect_evidence!(memory,memory.evaluations[id],p,job,get(event,"sequence",nothing))
    return memory.evaluations[id]
end

function circuit_information_proposals(decision,scores,scope;designs=Dict())
    isnothing(scope) && return NamedTuple[]
    ready=filter(r->haskey(scores,action_key(r.action)),decision.ranked)
    isempty(ready) && return NamedTuple[]
    baseline=first(rank_public!(collect(ready))).action
    offers=NamedTuple[]
    for row in ready
        key=action_key(row.action)
        info=scores[key]
        design=get(designs,key,nothing)
        certificate=isnothing(design) ? (;) : (;design.model_ref,design.weight_version,design.qualification,
            design.schema_digest,design.targets,design.parameter,design.metric,design.parameter_information,design.structure_information,
            design.declared_model_information,design.unresolved,design.covered_members,design.covered_weight,
            design.uncovered_weight,design.intervention_control,design.comparison_domain,
            output_loss=get(design,:output_loss,nothing),
            design.question_scope,comparison_scope=design.comparison_domain)
        reads=isnothing(design) ? String[] : unique([design.before_ref;design.reads;design.weight_events])
        push!(offers,(;row.action,intent=:test_circuit_structure,tests=NamedTuple[],reads,information=info,
            obligation=(;circuit=scope,baseline,unit="nats",target="declared-structure-ensemble",certificate...)))
    end
    return offers
end

function output_distinction_condition(design)
    return (;design.before_ref,design.action,design.scope,design.stratum,design.model_ref,
        design.weight_version,design.weight_events,design.conditions,design.random,design.comparison_domain,
        design.question_scope,design.covered_members)
end

# Only the pre-dispatch experiment consumes this view. A candidate on an
# unrelated channel cannot supply a query for a target. A control can still
# require a singleton target as part of a joint output, so retain it then.
function distinction_declarations(declarations,targets,with_controls)
    function relevant(group)
        claims=response_field(group,:claims,())
        claims isa ProjectedClaims && has_pending_count(claims) || return true
        return any(t->t["kind"]=="effect" && (with_controls || length(t["domain"])>1) &&
            any(q->q.channel==t["id"],comparison_bodies(claims)),targets)
    end
    all(relevant,declarations) && return declarations
    return [g for g in declarations if relevant(g)]
end

function output_distinction_proposals(memory,decision,designs,worker;controls=())
    compared=Dict{PublicActionKey,NamedTuple}()
    prepared=Dict{PublicActionKey,Any}()
    sources=Dict{PublicActionKey,Vector{NamedTuple}}()
    groups=Dict{Tuple{String,String},Vector{NamedTuple}}()
    proposals=Dict{PublicActionKey,Vector{NamedTuple}}()
    for c in controls
        push!(get!(Vector{NamedTuple},proposals,action_key(c.proposal.action)),c)
    end
    cache=Dict()
    for item in decision.ranked
        key=action_key(item.action)
        design=get(designs,key,nothing)
        isnothing(design) && continue
        declarations=distinction_declarations(get(item,:forecasts,()),design.targets,haskey(proposals,key))
        views=effect_query_output_views(design.targets,declarations,design.before_ref,item.action)
        sources_at_action=NamedTuple[]
        for (;proposal,ticket) in get(proposals,key,())
            source=control_experiment_source(proposal,ticket,design.before_ref)
            isempty(control_output_views(design.targets,declarations,design.before_ref,item.action,source)) ||
                push!(sources_at_action,source)
        end
        isempty(sources_at_action) || (sources[key]=unique(sources_at_action))
        experiment_views=experiment_control_views(design.targets,declarations,design.before_ref,item.action,sources_at_action)
        contract=8
        bindings=effect_refinement_bindings(views,declarations,design.before_ref,item.action;
            experiment_views,contract,targets=design.targets)
        plan=effect_refinement_plan(memory,design,bindings;coordinates=false,contract)
        (isnothing(plan) || isempty(plan.candidates)) && continue
        supported=compare_effect_refinements(design,plan).candidates
        tests=if isempty(supported)
            supported
        else
            mappings=[plan.parent.mapping;[c.refined.partition for c in supported]]
            measured=read_effect_partitions(design,mappings,memory.ensemble,worker;cache)
            prepared[key]=measured
            compare_effect_refinements(measured,plan).candidates
        end
        refs=Set(r for b in bindings for r in b.queries)
        claims=[q for q in frozen_final_effect_claims(declarations,design.before_ref,item.action)
            if response_field(q,:query_ref) in refs]
        conditions=output_distinction_condition(design)
        fields=(:query_ref,:definition,:definition_version,:semantic_digest,:before_ref,:action,
            :window,:phase,:guard,:holds,:channel,:value)
        compact=[NamedTuple{fields}(Tuple(response_field(q,k) for k in fields)) for q in claims]
        if !isempty(sources_at_action)
            compact=[merge(c,(;port=response_field(q,:port),operand=response_field(q,:operand),
                qualification=response_field(q,:qualification),open_owner=response_field(q,:open_owner),
                output_interface=effect_query_interface(q))) for (c,q) in zip(compact,claims)]
        end
        measured_parameters=Dict(effect_view_identity(c.view)=>!isnothing(c.parameter_gain) for c in tests)
        compared[key]=(;conditions,claims=compact,bindings,parent=plan.parent.mapping,measured_parameters,
            effect_projection_contract=contract,effect_input=plan.input,
            effect_scope=plan.evidence_scope,effect_history=plan.history,role=design.role)
        isempty(sources_at_action) || (compared[key]=merge(compared[key],(;experiment_sources=sources[key])))
        for c in tests
            question_scope=response_digest((;design.question_scope,parent=c.parent,view=effect_view_identity(c.view)))
            owner=response_field(c.view,:control)
            control_reads=isnothing(owner) ? String[] : reduce(vcat,
                (s.reads for s in sources_at_action if s.choice.question==owner.question);init=String[])
            push!(get!(Vector{NamedTuple},groups,(question_scope,design.comparison_domain)),(;c,conditions,
                reads=unique([design.before_ref;design.reads;design.weight_events;control_reads;
                    reduce(vcat,(q.reads for q in claims if q.query_ref in c.view.queries);init=String[])])))
        end
    end
    offers=NamedTuple[]
    for ((question_scope,domain),rows) in sort!(collect(groups);by=first)
        joint=all(r->!isnothing(r.c.parameter_gain),rows)
        for (;c,conditions,reads) in rows
            scored=effect_refinement_score(c,joint)
            scored.gain>1e-8 || continue
            (;view,parent,gain,structure_gain,parameter_gain,information_target)=scored
            comparison_scope=response_digest((;domain,question_scope,information_target))
            distinction=(;condition=response_digest(conditions),question_scope,parent,view,mapping=scored.refined.partition,
                gain,structure_gain,parameter_gain,information_target)
            push!(offers,(;conditions.action,intent=:test_output_distinction,tests=NamedTuple[],reads,information=gain,
                obligation=(;circuit=conditions.scope,question_scope,comparison_scope,output_distinction=distinction)))
        end
    end
    return (;offers,compared,prepared,sources)
end

function output_distinction_comparison(arbitration,compared)
    choice=arbitration.choice
    hasproperty(choice,:output_distinction) || return nothing
    test=choice.output_distinction
    design=compared[action_key(choice.action)].conditions
    alternatives=[a for (_,a) in sort!(collect(compared);by=first) if
        a.conditions.comparison_domain==design.comparison_domain &&
        a.conditions.question_scope==design.question_scope && a.parent==test.parent &&
        any(v->effect_view_identity(v)==effect_view_identity(test.view),a.bindings)]
    return (;choice.question,scope=choice.comparison_scope,alternatives)
end

function circuit_comparison_receipt(arbitration,designs)
    choice=arbitration.choice
    choice.source==:circuit && !hasproperty(choice,:output_distinction) || return nothing
    compatible=get(arbitration,:compatible_service_votes,false)
    questions=if compatible
        pending=isempty(arbitration.history_continuations) ? arbitration.history_starts : arbitration.history_continuations
        isempty(pending) ? arbitration.ranking_ready : pending
    else
        arbitration.ready
    end
    ready=[p for p in arbitration.candidates if p.ready && p.question in questions]
    compared=[p for p in ready if p.comparison_scope==choice.comparison_scope]
    rows = map(compared) do p
        design=designs[action_key(p.action)]
        p.source==:circuit && design.comparison_domain==choice.comparison_domain.target &&
            p.information==design.declared_model_information || error("A circuit comparison used incompatible information")
        ready_questions=compatible ? arbitration.service_vote_counts[action_key(p.action)] :
            length(Set(question_vote(q) for q in ready if q.action==p.action))
        return (;p.action,p.question,p.information,ready_questions,design)
    end
    return (;scope=choice.comparison_scope,domain=choice.comparison_domain,
        merit="information",tie_break=compatible ? "more_servable_questions_then_lexicographic_public_action" :
            "more_ready_questions_then_lexicographic_public_action",
        selection=(;choice.action,choice.question),rows)
end

function circuit_information_proposal(decision,scores,scope;designs=Dict())
    offers=circuit_information_proposals(decision,scores,scope;designs)
    positive=filter(p->p.information>0,offers)
    isempty(positive) && return nothing
    # The shared arbiter receives all designs for round service. This singular
    # projection is restricted to one comparable numerical information domain.
    domain=get(first(positive).obligation,:comparison_domain,nothing)
    return argmax(p->p.information,filter(p->get(p.obligation,:comparison_domain,nothing)==domain,positive))
end

function frozen_history_walk(model,steps)
    state = model["initial"]
    for step in steps
        edge = get(model["edges"][string(state)],step.input,nothing)
        isnothing(edge) && return (;status=:unknown,state,event=step.event)
        edge["output"] == step.output || return (;status=:contradicted,state,event=step.event)
        state = edge["state"]
    end
    return (;status=:supported,state,event=nothing)
end

# Only the symbols of the requested paths cross the native boundary. Share
# repeated prefixes by input and observed output, retaining the complete
# source path for each leaf so that equal tests keep distinct witnesses.
function native_history_paths(worker,model,paths)
    symbols=Dict{String,Int}()
    outputs=Dict{String,Int}()
    unique_nodes=Dict{NTuple{3,Int},Int}()
    nodes=NTuple{3,Int}[]
    leaves=Int[]
    for steps in paths
        parent=0
        for step in steps
            a=get!(symbols,step.input,length(symbols)+1)
            b=get!(outputs,step.output,length(outputs)+1)
            node=(parent,a,b)
            parent=get!(unique_nodes,node) do
                push!(nodes,node)
                length(nodes)
            end
        end
        push!(leaves,parent)
    end
    edges=NTuple{4,Int}[]
    if !isempty(nodes)
        for (key,transitions) in model["edges"]
            state=parse(Int,key)
            for (action,edge) in transitions
                symbol=get(symbols,action,0)
                (iszero(symbol) || isnothing(edge)) && continue
                push!(edges,(state,symbol,get(outputs,edge["output"],0),edge["state"]))
            end
        end
    end
    input=IOBuffer()
    println(input,length(paths))
    println(input,model["initial"],' ',length(edges),' ',length(nodes))
    for (s,a,b,next) in edges
        print(input,s,' ',a,' ',b,' ',next,' ')
    end
    println(input)
    for (p,a,b) in nodes
        print(input,p,' ',a,' ',b,' ')
    end
    println(input)
    println(input,join(leaves,' '))
    raw=NativeActionCategory.exchange(worker,input,"history_paths")
    length(raw)==1+3length(paths) && 0<=raw[1]<=length(nodes) || error("Invalid history reply")
    statuses=(:supported,:unknown,:contradicted)
    walks=map(eachindex(paths)) do i
        code,state,k=raw[3i-1],raw[3i],raw[3i+1]
        1<=code<=3 && state>=0 && (code==1 ? k==0 : 1<=k<=length(paths[i])) ||
            error("Unbound history result")
        (;status=statuses[code],state,event=k==0 ? nothing : paths[i][k].event)
    end
    return (;walks,nodes=length(nodes),steps=sum(length,paths),edges=length(edges),evaluated=raw[1])
end

function history_walk(model,steps)
    worker=NativeActionCategory.CHANNEL[]
    isnothing(worker) && return frozen_history_walk(model,steps)
    return only(native_history_paths(worker,model,(steps,)).walks)
end

function history_agrees(model,episodes)
    isempty(episodes) && return true
    all(ep->ep.origin==model["origin"],episodes) || return false
    worker=NativeActionCategory.CHANNEL[]
    isnothing(worker) && return all(ep->frozen_history_walk(model,ep.steps).status!=:contradicted,episodes)
    batch=native_history_paths(worker,model,[ep.steps for ep in episodes])
    return all(r->r.status!=:contradicted,batch.walks)
end

function recorded_history_prefix(agenda,context;scopes=nothing,previous=agenda.previous)
    prior = Int[]
    index = previous
    while index != 0
        row = agenda.samples[index]
        (row.advanced || !guard_command(response_action(row))) && break
        push!(prior,index)
        index = row.preceding
    end
    reverse!(prior)
    origin = isempty(prior) ? context : agenda.samples[first(prior)].context
    steps=map(prior) do i
        isnothing(scopes) && return history_step(agenda,i)
        row=agenda.samples[i]
        return (;input=history_action(row.effects.action),output=history_test_output(agenda,i,scopes),event=relation_ref(row))
    end
    return (;origin,steps)
end

function current_history_state(model,agenda,context)
    prefix=recorded_history_prefix(agenda,context)
    prefix.origin==model["origin"] || return (;status=:out_of_scope,state=nothing,event=nothing)
    return history_walk(model,prefix.steps)
end

function history_corpus_scopes(agenda,corpus)
    events=Set(s.event for episode in corpus.episodes for s in episode.steps)
    contexts=Set(row.next_context for row in agenda.samples if relation_ref(row) in events)
    return Dict(context=>begin
        scope=history_scope(agenda,context)
        (;scope.width,scope.receipts)
    end for context in contexts)
end

function compatible_history_scopes(model,scopes)
    recorded=get(model,"output_scopes",nothing)
    if isnothing(recorded)
        encoding=get(model,"output_scope_digest",nothing)
        return isnothing(encoding) || encoding==response_digest(scopes) ? scopes : nothing
    end
    for (context,scope) in recorded
        current=get(scopes,context,(width=1,receipts=false))
        response_field(scope,:width)==response_field(current,:width) &&
            response_field(scope,:receipts)==response_field(current,:receipts) || return nothing
    end
    return recorded
end

function controlled_history_domains(spectral,protocols)
    spec=get(spectral,"prospective_identification",nothing)
    isnothing(spec) && return NamedTuple[]
    spec["method"]=="prospective-empirical-hankel-svd" && spec["scope"]=="preregistered_action_prefixes" ||
        error("Unknown controlled history operator scope")
    records=Dict(ticket["ticket"]=>ticket for ticket in protocols)
    domains=NamedTuple[]
    for block in spec["blocks"], query in block["queries"]
        query["status"]=="qualified" || continue
        training=block["training_tickets"]
        later=query["later_tickets"]
        !isempty(training) && !isempty(later) && isempty(query["blocked_later_tickets"]) &&
            isempty(intersect(training,later)) && all(in(block["validation_tickets"]),later) &&
            all(t->t ∉ spec["overlapping_tickets"],later) || error("Controlled state has no independent later protocol")
        source=records[first(training)]
        scopes,origin=source["scopes"],source["origin"]
        all(t->records[t]["origin"]==origin && records[t]["scopes"]==scopes &&
            records[t]["projection"]=="all_declared_action_prefixes", [training;later]) &&
            block["origin"]==origin && block["scope"]==response_digest((;origin,scopes,
                projection="all_declared_action_prefixes")) || error("Controlled state changed its measured carrier")
        any(t->records[t]["prefix"]==query["prefix"] && records[t]["steps"]==query["steps"],training) &&
            all(t->records[t]["status"]=="completed" && records[t]["prefix"]==query["prefix"] &&
                records[t]["steps"]==query["steps"],later) || error("Controlled state lost its source prefix or test")
        reads=sort!(unique!([receipt["event"] for t in [training;later]
            for receipt in records[t]["receipts"] if receipt["applied"]]))
        scope=block["scope"]
        id=response_digest([scope,query["prefix"],query["steps"]])
        push!(domains,(;origin,scope,scopes,id,query,reads))
    end
    return domains
end

function controlled_history_step(operators,omega,current,action)
    states=Dict(symbol=>transpose(op)*current for ((a,symbol),op) in operators if a==action)
    masses=Dict(symbol=>sum(value.*omega) for (symbol,value) in states)
    isempty(masses) && return nothing
    all(v->isfinite(v) && -1e-8<=v<=1+1e-8,values(masses)) &&
        isapprox(sum(values(masses)),1;atol=1e-8,rtol=0) || return nothing
    weights=Dict(symbol=>max(0.0,v) for (symbol,v) in masses)
    total=sum(values(weights))
    return (;states,masses,distribution=Dict(k=>w/total for (k,w) in weights))
end

function controlled_history_state(model,model_ref,prefix,scopes,refutations=Dict();settling=nothing)
    (isnothing(model) || isnothing(model_ref)) && return Dict{String,NamedTuple}()
    domains=get(model,"controlled_models",())
    isempty(domains) && return Dict{String,NamedTuple}()
    chain=[response_digest(["controlled-history-prefix",prefix.origin])]
    for step in prefix.steps
        push!(chain,response_digest([last(chain),step.input,step.output]))
    end
    available=NamedTuple[]
    for domain in domains
        prefix.origin==domain.origin && !isnothing(compatible_history_scopes(
            Dict("output_scopes"=>domain.scopes),scopes)) || continue
        q=domain.query
        anchor=findfirst(==(q["prefix"]),chain)
        isnothing(anchor) && continue
        suffix=prefix.steps[anchor:end]
        protocol=q["steps"]
        length(suffix)<length(protocol) && all(suffix[i].input==protocol[i][1] for i in eachindex(suffix)) ||
            continue
        action=protocol[length(suffix)+1][1]
        key=response_digest([model_ref,domain.id,last(chain),action])
        get(refutations,key,settling)==settling || continue
        omega=Float64.(q["termination"])
        state=Float64.(q["state"])
        operators=Dict(Tuple(r["test"])=>reduce(vcat,permutedims(Float64.(v)) for v in r["matrix"])
            for r in q["operators"])
        valid=true
        for s in suffix
            measured=controlled_history_step(operators,omega,state,s.input)
            mass=isnothing(measured) ? 0.0 : get(measured.masses,s.output,0.0)
            if mass<=0
                valid=false
                break
            end
            state=measured.states[s.output]./mass
        end
        valid || continue
        result=controlled_history_step(operators,omega,state,action)
        isnothing(result) && continue
        evidence=(;key,model_ref,domain.scope,query=domain.id,anchor=q["prefix"],prefix=last(chain),
            suffix=[s.event for s in suffix],domain.reads)
        push!(available,(;action,depth=anchor,distribution=result.distribution,evidence))
    end
    outputs=Dict{String,NamedTuple}()
    for action in unique(getproperty.(available,:action))
        matched=filter(r->r.action==action,available)
        depth=maximum(getproperty.(matched,:depth))
        nearest=filter(r->r.depth==depth,matched)
        picked=first(nearest)
        all(r->keys(r.distribution)==keys(picked.distribution) &&
            all(isapprox(v,picked.distribution[k];rtol=0,atol=1e-8) for (k,v) in r.distribution),nearest) ||
            continue
        outputs[action]=picked
    end
    return outputs
end

function spectral_history_state(model,prefix;scopes=nothing)
    isnothing(model) && return nothing
    get(model,"origin",nothing)==prefix.origin || return nothing
    !isnothing(scopes) && isnothing(compatible_history_scopes(model,scopes)) && return nothing
    if model["status"]!="validated_observed_tests"
        node=foldl((parent,s)->response_digest([parent,s.input,s.output]),prefix.steps;init=model["prefix_root"])
        ix=findfirst(row->row["prefix_id"]==node,model["matrix"])
        isnothing(ix) && return nothing
        measured=model["matrix"][ix]["completely_observed_first_actions"]
        obligations=sort!(collect(setdiff(Set(t["steps"][1][1] for t in model["tests"]),measured)))
        isempty(obligations) && return nothing
        known=Dict(action=>nothing for action in measured)
        return (;kind="observed_history_test_obligations",value=node,edges=known,
            obligations,reads=[s.event for s in prefix.steps],qualification="incomplete_empirical_block")
    end
    current=Float64.(model["initial"])
    omega=Float64.(model["termination"])
    ops=Dict(Tuple(row["test"])=>reduce(vcat,permutedims(Float64.(v)) for v in row["matrix"]) for row in model["operators"])
    for s in prefix.steps
        haskey(ops,(s.input,s.output)) || return nothing
        masses=[sum((transpose(op)*current).*omega) for ((action,_),op) in ops if action==s.input]
        isnothing(normalized_probability_total(masses)) && return nothing
        projected=transpose(ops[(s.input,s.output)])*current
        mass=sum(projected.*omega)
        isfinite(mass) && mass>0 || return nothing
        current=projected./mass
    end
    edges=Dict{String,Dict{String,Float64}}()
    for ((action,outcome),op) in ops
        get!(Dict{String,Float64},edges,action)[outcome]=sum((transpose(op)*current).*omega)
    end
    filter!(pair->!isnothing(normalized_probability_total(collect(values(last(pair))))),edges)
    obligations=String[]
    if haskey(model,"basis_selection")
        deferred=model["basis_selection"]["deferred_columns"]
        if isempty(prefix.steps)
            for row in deferred
                append!(obligations,row["missing_root_shifts"])
            end
        else
            node=foldl((parent,s)->response_digest([parent,s.input,s.output]),prefix.steps;init=model["prefix_root"])
            index=findfirst(row->row["prefix_id"]==node,model["matrix"])
            if !isnothing(index)
                measured=Set(cell["column"] for cell in model["matrix"][index]["cells"] if !isnothing(cell["observed_probability"]))
                for row in deferred
                    column=row["column"]
                    column in measured || push!(obligations,first(first(model["tests"][column+1]["steps"])))
                end
            end
        end
        sort!(unique!(obligations))
    end
    return (;kind="observed_predictive_state",value=current,edges,obligations,
        reads=[s.event for s in prefix.steps],qualification="independent_recorded_episode_observational")
end

function history_test_source(spec)
    isnothing(spec) && return nothing
    cases,probes=NamedTuple[],NamedTuple[]
    for (i,test) in enumerate(get(spec,"tests",()))
        source=test["source"]
        haskey(source,"prefix") || continue
        if haskey(source,"counterexample")
            push!(cases,(;column=i-1,source=source["counterexample"],prefix=source["prefix"],steps=test["steps"]))
        elseif source["selection"]=="measured_shifted_test" && spec["construction_episode_count"]==1 &&
                isempty(spec["validation_events"])
            events=source["events"]
            push!(probes,(;column=i-1,source=first(events),events,prefix=source["prefix"],steps=test["steps"]))
        end
    end
    required=get(spec,"controlled_requirements",())
    isempty(cases) && isempty(required) && isempty(probes) && return nothing
    return (;origin=get(spec,"origin",nothing),root=get(spec,"prefix_root",nothing),cases,required,probes,
        occupied=Set([get(spec,"training_events",String[]);get(spec,"validation_events",String[])]),
        output=Dict(key=>get(spec,key,nothing) for key in ("output_scopes","output_scope_digest")))
end

function checked_history_basis_refinement(refinement,training,records)
    steps=refinement["steps"]
    horizon=length(steps)
    horizon>0 && first(steps)==refinement["symbol"] && length(refinement["measured"])>=2 ||
        error("Controlled basis refinement has no measured distinction")
    for row in refinement["measured"]
        occurrences=row["observed"]
        isempty(row["missing"]) && !isempty(occurrences) && row["opportunities"]==length(occurrences) ||
            error("Controlled basis refinement omitted a measured window")
        matches=0
        for read in occurrences
            read["ticket"] in training || error("Controlled basis refinement used a nontraining window")
            record=records[read["ticket"]]
            applied=filter(r->r["applied"],record["receipts"])
            record["prefix"]==row["prefix"] && length(applied)>=horizon ||
                error("Controlled basis refinement changed its original prefix")
            applied=applied[1:horizon]
            getindex.(applied,"event")==read["events"] && getindex.(applied,"input")==first.(steps) ||
                error("Controlled basis refinement changed its original action sequence")
            matched=[[r["input"],r["output"]] for r in applied]==steps
            matched==read["matches"] || error("Controlled basis refinement changed a measured output")
            matches+=matched
        end
        row["matched"]==matches && row["probability"]==matches/length(occurrences) ||
            error("Controlled basis refinement changed a measured probability")
    end
end

function controlled_history_requirements(spectral,protocols)
    spec=get(spectral,"prospective_identification",nothing)
    isnothing(spec) && return NamedTuple[]
    records=Dict(ticket["ticket"]=>ticket for ticket in protocols)
    cases=NamedTuple[]
    seen=Set{String}()
    offset=length(get(spectral,"tests",()))
    for block in spec["blocks"], query in block["queries"]
        requests=NamedTuple[(;prefix=query["prefix"],steps) for steps in get(query,"required_protocols",())]
        append!(requests,[(;prefix=cell["prefix"],steps=cell["steps"]) for cell in get(query,"required_cells",())])
        isempty(requests) && continue
        query["status"]=="unknown" || error("A qualified controlled query cannot request a missing protocol")
        tickets=[block["training_tickets"];block["validation_tickets"]]
        candidates=[records[t] for t in tickets if records[t]["prefix"]==query["prefix"] &&
            records[t]["steps"]==query["steps"]]
        isempty(candidates) && error("Controlled history request lost its original protocol")
        basis=first(candidates)
        scopes,origin=basis["scopes"],basis["origin"]
        projection="all_declared_action_prefixes"
        block["origin"]==origin && basis["projection"]==projection && block["scope"]==response_digest((;origin,scopes,projection)) ||
            error("Controlled history request changed the measured corpus")
        occupied=Set(r["event"] for t in tickets for r in records[t]["receipts"] if r["applied"])
        refinement=get(query,"basis_refinement",nothing)
        if !isnothing(refinement)
            query["reason"]=="unclosed_controlled_operator" || error("Unexpected controlled basis refinement")
            checked_history_basis_refinement(refinement,block["training_tickets"],records)
        end
        for (;prefix,steps) in requests
            !isempty(steps) && all(s->length(s)==2 && all(x->x isa String,s),steps) ||
                error("Invalid controlled response protocol")
            expansion=get(query,"basis_extension",nothing)
            counterexample=get(query,"later_counterexample",nothing)
            discrepancy=get(query,"fit_discrepancy",nothing)
            source_record=if !isnothing(counterexample)
                ticket=counterexample["ticket"]
                ticket in block["validation_tickets"] && prefix==query["prefix"] &&
                    query["reason"]=="unpredicted_later_protocol_output" ||
                    error("Controlled response revision lost its independent later protocol")
                later=records[ticket]
                measured=filter(r->r["applied"],later["receipts"])
                later["prefix"]==prefix && later["steps"]==query["steps"] && later["status"]=="completed" &&
                    getindex.(measured,"event")==counterexample["events"] &&
                    [[r["input"],r["output"]] for r in measured]==steps ||
                    error("Controlled response revision changed its original counterexample")
                later
            elseif !isnothing(discrepancy)
                ticket=discrepancy["ticket"]
                ticket in block["training_tickets"] && prefix==discrepancy["prefix"] && steps==discrepancy["steps"] &&
                    query["reason"] in ("inconsistent_controlled_operator","inconsistent_controlled_response") ||
                    error("Controlled fit revision left its measured cell")
                training=records[ticket]
                measured=filter(r->r["applied"],training["receipts"])
                horizon=length(steps)
                training["prefix"]==prefix && length(measured)>=horizon &&
                    getindex.(measured[1:horizon],"event")==discrepancy["events"] &&
                    getindex.(measured[1:horizon],"input")==first.(steps) ||
                    error("Controlled fit revision changed the measured action sequence")
                training
            elseif !isnothing(expansion)
                ticket=expansion["ticket"]
                ticket in block["training_tickets"] && prefix==expansion["prefix"] ||
                    error("Successor basis request left its measured history")
                parent=records[ticket]
                first_receipt=first(parent["receipts"])
                first_receipt["applied"] && first_receipt["event"]==expansion["first_event"] &&
                    parent["prefix"]==expansion["parent"] &&
                    [first_receipt["input"],first_receipt["output"]]==expansion["head"] &&
                    response_digest([parent["prefix"],expansion["head"]...])==prefix ||
                    error("Successor basis request lost its confirmed transition")
                parent
            elseif prefix==query["prefix"]
                basis
            else
                targets=[records[t] for t in block["training_tickets"] if records[t]["prefix"]==prefix]
                isempty(targets) && error("Controlled experiment request lost its target history")
                first(targets)
            end
            applied=filter(r->r["applied"],source_record["receipts"])
            isempty(applied) && error("Controlled experiment request has no actual source receipt")
            source=if !isnothing(expansion)
                expansion["source"] in getindex.(applied,"event")[2:end] ||
                    error("Successor basis request has no original continuation")
                expansion["source"]
            elseif !isnothing(discrepancy)
                last(discrepancy["events"])
            else
                last(applied)["event"]
            end
            identity=response_digest([block["scope"],prefix,steps])
            identity in seen && continue
            push!(seen,identity)
            requirement=(;scope=block["scope"],reason=query["reason"],query=query["steps"],prefix)
            prefix==query["prefix"] || (requirement=merge(requirement,(query_prefix=query["prefix"],)))
            isnothing(expansion) || (requirement=merge(requirement,(basis_extension=expansion,)))
            isnothing(counterexample) || (requirement=merge(requirement,(later_counterexample=counterexample,)))
            isnothing(discrepancy) || (requirement=merge(requirement,(fit_discrepancy=discrepancy,)))
            isnothing(refinement) || (requirement=merge(requirement,(basis_refinement=refinement,)))
            push!(cases,(;column=offset+length(cases),origin,source,prefix,steps,scopes,occupied,
                root=response_digest(["controlled-history-prefix",origin]),controlled_requirement=requirement))
        end
    end
    return cases
end

function history_test_candidates(memory,prefix,scopes;agenda=nothing,context=nothing)
    fit=memory.history
    sources=fit.test_sources
    if !isnothing(memory.spectral_ref) && !haskey(sources,memory.spectral_ref)
        source=history_test_source(memory.spectral)
        isnothing(source) || (sources=merge(sources,Dict(memory.spectral_ref=>source)))
    end
    tests=NamedTuple[]
    windows=isnothing(agenda) ? Dict() : history_probe_windows(agenda,memory.level,context)
    live=foldl((h,s)->response_digest([h,s.input,s.output]),prefix.steps;
        init=response_digest(["controlled-history-prefix",prefix.origin]))
    seen=Set{Tuple{String,String,String,String}}()
    completed=Set{Tuple{String,Int}}()
    seen_probes=Set{Tuple{String,String}}()
    for stored in values(fit.protocols)
        r=stored.record
        r["status"]=="completed" || continue
        if haskey(r,"controlled_requirement")
            push!(completed,(r["model_ref"],r["column"]))
        elseif haskey(r,"probe") && r["origin"]==prefix.origin && r["context"]==context
            push!(seen_probes,(response_digest(r["scopes"]),response_digest(r["steps"])))
        end
    end
    for ref in sort!(collect(keys(sources)))
        fitting=sources[ref]
        if ref==memory.spectral_ref
            for test in get(fitting,:required,())
                (ref,test.column) in completed && continue
                prefix.origin==test.origin && all(s->s.event ∉ test.occupied && s.event ∉ fitting.occupied,prefix.steps) &&
                    !isnothing(compatible_history_scopes(Dict("output_scopes"=>test.scopes),scopes)) || continue
                push!(tests,(;model_ref=ref,test.column,test.prefix,test.scopes,test.steps,test.source,
                    test.controlled_requirement))
            end
        end
        fitting.origin==prefix.origin || continue
        recorded=compatible_history_scopes(fitting.output,scopes)
        isnothing(recorded) && continue
        if ref==memory.spectral_ref && !isempty(windows) &&
                recorded_history_prefix(agenda,context;scopes=recorded).steps==prefix.steps
            encoding=response_digest(recorded)
            for test in get(fitting,:probes,())
                window=get(windows,test.source,nothing)
                !isnothing(window) && window.second==last(test.events) && live!=test.prefix || continue
                identity=(encoding,response_digest(test.steps))
                identity in seen_probes && continue
                push!(seen_probes,identity)
                probe=(;source_prefix=test.prefix,source_before=window.before,target_prefix=live,
                    context,events=test.events)
                push!(tests,(;model_ref=ref,test.column,prefix=live,scopes=recorded,test.steps,test.source,probe))
            end
        end
        all(s->s.event ∉ fitting.occupied,prefix.steps) || continue
        for test in fitting.cases
            identity=(test.prefix,test.source,response_digest(test.steps),response_digest(recorded))
            identity in seen && continue
            push!(seen,identity)
            push!(tests,(;model_ref=ref,test.column,test.prefix,scopes=recorded,test.steps,test.source))
        end
    end
    return tests
end

function frozen_future_tests(memory,prefix,symbol,before_ref,scopes;tests=history_test_candidates(memory,prefix,scopes))
    tickets=collect(values(memory.history.future_tests))
    isempty(tests) && return sort!(tickets;by=t->response_field(t,:id))
    root=response_digest(["controlled-history-prefix",prefix.origin])
    live=foldl((r,s)->response_digest([r,s.input,s.output]),prefix.steps;init=root)
    for test in tests
        test.prefix==live && (isnothing(symbol) || first(first(test.steps))==symbol) || continue
        id=response_digest((;test.model_ref,test.column,before_ref))
        steps,source=test.steps,test.source
        ticket=(;id,test.model_ref,test.column,start=before_ref,prefix=live,next_before=before_ref,
            test.scopes,steps,events=String[],matches=true,source)
        hasproperty(test,:controlled_requirement) && (ticket=merge(ticket,(;test.controlled_requirement)))
        hasproperty(test,:probe) && (ticket=merge(ticket,(;test.probe)))
        push!(tickets,ticket)
    end
    return sort!(tickets;by=t->response_field(t,:id))
end

history_preparation_reads(route,before_ref) = unique([before_ref;route.current;route.route;route.source;route.origin_ref])

function history_preparation_offers(agenda,live,context,level,before_ref,tests)
    isempty(tests) && return NamedTuple[]
    root=response_digest(["controlled-history-prefix",live.origin])
    positions=Dict(relation_ref(row)=>i for (i,row) in enumerate(agenda.samples) if row.level==level)
    length_live=length(live.steps)
    prefix_ids=[s.event for s in live.steps]
    offers=NamedTuple[]
    for test in tests
        hasproperty(test,:probe) && continue
        test.prefix==root && continue
        index=get(positions,test.source,0)
        index==0 && continue
        path=frontier_prior(agenda,index,agenda.samples[index].history_depth)
        length(path)>length_live && agenda.samples[first(path)].context==live.origin || continue
        target=root
        next_step=0
        target_step=0
        for (i,pos) in enumerate(path)
            row=agenda.samples[pos]
            row.level==level && guard_command(response_action(row)) && !row.advanced && row.state=="NOT_FINISHED" || break
            action=history_action(row.effects.action)
            output=history_test_output(agenda,pos,test.scopes)
            if i<=length_live
                prior=live.steps[i]
                (prior.input,prior.output)==(action,output) || break
            elseif i==length_live+1
                row.context==context || break
                next_step=pos
            end
            target=response_digest([target,action,output])
            if target==test.prefix
                target_step=i
                break
            end
        end
        target_step>length_live && next_step!=0 || continue
        route=relation_ref.(agenda.samples[path[1:target_step]])
        row=agenda.samples[next_step]
        action=row.effects.action
        origin_ref=agenda.samples[first(path)].effects.before_id
        obligation=(;test.model_ref,test.column,test.source,test.prefix,test.scopes,route,origin_ref,
            current=prefix_ids,step=length_live+1,expected=history_test_output(agenda,next_step,test.scopes),
            level,origin=live.origin)
        hasproperty(test,:controlled_requirement) && (obligation=merge(obligation,(;test.controlled_requirement)))
        reads=history_preparation_reads(obligation,before_ref)
        push!(offers,(;action,intent=:prepare_history_response,tests=NamedTuple[],reads,obligation))
    end
    return offers
end

function checked_future_test(ticket,record,constructed)
    record["format"]=="response-history/v3" || error("Future test requires a frozen history model")
    spec=record["spectral"]
    required=get(ticket,"controlled_requirement",nothing)
    probe=get(ticket,"probe",nothing)
    steps,source,prefix,encoding = if !isnothing(probe)
        test=spec["tests"][ticket["column"]+1]
        measured=test["source"]
        isnothing(required) && measured["selection"]=="measured_shifted_test" &&
            measured["events"]==probe["events"] && measured["prefix"]==probe["source_prefix"] &&
            probe["target_prefix"]==ticket["prefix"] && probe["source_prefix"]!=ticket["prefix"] &&
            ticket["start"]!=probe["source_before"] &&
            all(in(constructed),probe["events"]) || error("History probe lost its measured source window")
        test["steps"],first(measured["events"]),ticket["prefix"],spec["output_scope_digest"]
    elseif isnothing(required)
        test=spec["tests"][ticket["column"]+1]
        test["steps"],test["source"]["counterexample"],test["source"]["prefix"],get(spec,"output_scope_digest",nothing)
    else
        tests=controlled_history_requirements(spec,record["prospective_tests"])
        selected=only(test for test in tests if test.column==ticket["column"])
        parse_json(JSON.json(selected.controlled_requirement))==required ||
            error("Controlled future test changed its missing response")
        selected.steps,selected.source,selected.prefix,response_digest(selected.scopes)
    end
    ticket["id"]==response_digest((;model_ref=ticket["model_ref"],column=ticket["column"],before_ref=ticket["start"])) &&
        ticket["steps"]==steps && ticket["source"]==source &&
        (isnothing(encoding) || encoding==response_digest(ticket["scopes"])) &&
        ticket["prefix"]==prefix && ticket["source"] in constructed &&
        0<=length(ticket["events"])<length(steps) && allunique(ticket["events"]) &&
        all(e->e ∉ constructed,ticket["events"]) &&
        ticket["next_before"]==(isempty(ticket["events"]) ? ticket["start"] : last(ticket["events"])) ||
        error("Future test lost its frozen source, scope or continuation")
end

function history_dispatch_ticket(arbitration)
    p=response_field(arbitration,:choice)
    question=response_field(p,:question)
    string(response_field(p,:source))=="relation" && response_field(p,:reason)=="test_history_response" &&
        question in response_field(arbitration,:served) || return nothing
    subject=response_field(p,:subject,())
    length(subject)>=5 || return nothing
    obligation=something(subject[5],(;))
    target=response_field(obligation,:history,nothing)
    t=prospective_history_ticket(target)
    return isnothing(t) ? nothing : (;ticket=t,question)
end

function continuing_history_protocol(fit,ticket,before)
    isempty(response_field(ticket,:events)) && return nothing
    saved=get(fit.protocols,response_field(ticket,:id),nothing)
    return !isnothing(saved) && saved.record["status"]=="continuation" &&
        response_field(ticket,:next_before)==before ? saved.record : nothing
end

function freeze_history_prediction(memory,agenda,context,action,before_ref,command;
        provenance="live_decision",selected_ticket=nothing)
    guard_command(action["id"]) || return nothing
    fit=memory.history
    isnothing(memory.history_ref) && isnothing(memory.spectral_ref) &&
        isempty(fit.future_tests) && isempty(fit.test_sources) && return nothing
    prefix=recorded_history_prefix(agenda,context)
    symbol=history_action(action)
    point=nothing
    if !isnothing(fit.model) && prefix.origin==fit.model["origin"]
        state=history_walk(fit.model,prefix.steps)
        if state.status==:supported
            edge=get(fit.model["edges"][string(state.state)],symbol,nothing)
            if !isnothing(edge)
                direct=any(row->row["inputs"]==[getproperty.(prefix.steps,:input);symbol],fit.model["observed_prefixes"])
                point=(;state=state.state,output=edge["output"],scope=direct ? "observed_prefix" : "merged_state_prediction")
            end
        end
    end
    scopes=Dict(k=>(;v.width,v.receipts) for (k,v) in agenda.history_scopes)
    controlled=get(controlled_history_state(memory.spectral,memory.spectral_ref,prefix,scopes,
        fit.controlled_refutations),symbol,nothing)
    spectral=spectral_history_state(memory.spectral,prefix;scopes)
    distribution=if !isnothing(controlled)
        controlled.distribution
    elseif !isnothing(spectral) && spectral.kind=="observed_predictive_state"
        get(spectral.edges,symbol,nothing)
    end
    candidates=history_test_candidates(memory,prefix,scopes;agenda,context)
    tests=frozen_future_tests(memory,prefix,symbol,before_ref,scopes;tests=candidates)
    provenance in ("live_decision","ordered_recorded_recomputation") || error("Unknown history forecast provenance")
    if !isnothing(selected_ticket)
        index=findfirst(t->response_field(t,:id)==selected_ticket.ticket &&
            response_field(t,:next_before)==before_ref &&
            response_field(t,:steps)[length(response_field(t,:events))+1][1]==symbol,tests)
        provenance=="live_decision" && !isnothing(index) ||
            error("Selected history question has no matching prospective dispatch")
        test=tests[index]
        if !isempty(response_field(test,:events))
            protocol=continuing_history_protocol(fit,test,before_ref)
            !isnothing(protocol) && protocol["question"]==selected_ticket.question ||
                error("Prospective dispatch has no confirmed history protocol to continue")
        end
    end
    isnothing(point) && isnothing(distribution) && isempty(tests) && return nothing
    body=(;format="history-prediction/v3",command,before_ref,action,origin=prefix.origin,model_ref=isnothing(point) ? nothing : memory.history_ref,
        spectral_ref=isnothing(distribution) ? nothing : memory.spectral_ref,point,distribution,scopes,reads=[s.event for s in prefix.steps],provenance)
    isnothing(controlled) || (body=merge(body,(controlled=controlled.evidence,)))
    isempty(tests) || (body=merge(body,(future_tests=tests,)))
    isnothing(selected_ticket) || (body=merge(body,(prospective_dispatch=(;selected_ticket...,
        context,level=memory.level,history=prefix.steps),)))
    return (;body...,digest=response_digest(body))
end

function history_test_output(agenda,index,scopes)
    frozen=get(scopes,agenda.samples[index].next_context,nothing)
    scope=isnothing(frozen) ? RelationHistoryScope(1,false) :
        RelationHistoryScope(response_field(frozen,:width),response_field(frozen,:receipts))
    return history_step(agenda,index;scope).output
end

function history_spectral_record(record;load_controlled=true)
    spectral=response_field(record,:spectral)
    isnothing(spectral) && return nothing
    scopes=response_field(record,:scopes)
    if haskey(spectral,"output_scopes")
        response_digest(spectral["output_scopes"])==response_digest(scopes)==spectral["output_scope_digest"] ||
            error("History record changed its output scope reads")
    elseif !haskey(spectral,"output_scope_digest") && !isnothing(scopes)
        spectral=merge(spectral,Dict("output_scope_digest"=>response_digest(scopes)))
    end
    load_controlled && haskey(spectral,"prospective_identification") || return spectral
    protocols=response_field(record,:prospective_tests,())
    domains=controlled_history_domains(spectral,protocols)
    required=controlled_history_requirements(spectral,protocols)
    if !isempty(required)
        fitted=Set(response_field(s,:event) for ep in response_field(record,:episodes,())
            for s in response_field(ep,:steps))
        required=[merge(test,(occupied=union(test.occupied,fitted),)) for test in required]
    end
    return merge(spectral,Dict("controlled_models"=>domains,"controlled_requirements"=>required))
end

function open_history_protocol(ticket,p,prediction,source)
    selected=p["prospective_dispatch"]
    history=selected["history"]
    p["provenance"]=="live_decision" && selected["ticket"]==ticket["id"] &&
        ticket["start"]==p["before_ref"] && isempty(ticket["events"]) &&
        p["reads"]==[s["event"] for s in history] || error("Unknown initial history protocol dispatch")
    required=get(ticket,"controlled_requirement",nothing)
    !isnothing(required) ||
        get(history_spectral_record(source;load_controlled=false),"output_scope_digest",nothing)==response_digest(ticket["scopes"]) ||
        error("Prospective history dispatch has no matching original output definition")
    prefix=foldl((h,s)->response_digest([h,s["input"],s["output"]]),history;
        init=response_digest(["controlled-history-prefix",p["origin"]]))
    prefix==ticket["prefix"] || error("Prospective dispatch changed its original public history")
    protocol=Dict{String,Any}("format"=>"frozen-history-protocol/v1","ticket"=>ticket["id"],
        "model_ref"=>ticket["model_ref"],"column"=>ticket["column"],"source"=>ticket["source"],
        "start"=>ticket["start"],"prefix"=>prefix,"origin"=>p["origin"],"context"=>selected["context"],
        "level"=>selected["level"],"history"=>history,"scopes"=>ticket["scopes"],"steps"=>ticket["steps"],
        "question"=>selected["question"],"projection"=>"all_declared_action_prefixes",
        "prediction"=>prediction,"receipts"=>[],"status"=>"continuation","reason"=>nothing)
    isnothing(required) || (protocol["controlled_requirement"]=required)
    if haskey(ticket,"probe")
        probe=ticket["probe"]
        probe["context"]==selected["context"] || error("History probe changed its confirmed binding")
        protocol["probe"]=probe
    end
    return protocol
end

function history_protocol_boundary(row)
    row.state=="WIN" && return "win"
    row.state=="GAME_OVER" && return "game_over"
    row.advanced && return "level_advance"
    return nothing
end

function history_feedback_codes(worker,mode,rows)
    input=IOBuffer()
    println(input,length(rows))
    println(input,mode)
    for row in rows, value in row
        print(input,Int(value),' ')
    end
    println(input)
    codes=NativeActionCategory.exchange(worker,input,"history_feedback")
    length(codes)==(mode==4 ? 1 : 2)*length(rows) || error("Incomplete history decision")
    return codes
end

function history_progress(selected,same,observed,final,boundary)
    forced=boundary in ("public_reset","isolated_action")
    worker=NativeActionCategory.CHANNEL[]
    if isnothing(worker)
        applied=selected && same && observed
        status,reason = if forced
            "terminated",boundary
        elseif !applied
            "deviated",same ? "not_selected" : "outside_action_protocol"
        elseif final
            "completed",nothing
        elseif !isnothing(boundary)
            "terminated",boundary
        else
            "continuation",nothing
        end
        return applied,status,reason
    end
    facts=(selected,same,observed,final,forced ? 2 : Int(!isnothing(boundary)))
    code,applied=history_feedback_codes(worker,1,(facts,))
    statuses=("terminated","deviated","deviated","completed","continuation")
    reasons=(boundary,"outside_action_protocol","not_selected",nothing,nothing)
    return Bool(applied),statuses[code],reasons[code]
end

function history_test_results(rows)
    isempty(rows) && return ()
    worker=NativeActionCategory.CHANNEL[]
    if isnothing(worker)
        return map(rows) do (before,action,prior,now,final)
            before && action || return (:outside_action_protocol,false)
            matched=prior && now
            return (final ? (matched ? :matched : :mismatched) : :continuation,matched)
        end
    end
    codes=history_feedback_codes(worker,2,rows)
    states=(:outside_action_protocol,:continuation,:matched,:mismatched)
    return [(states[codes[2i-1]],Bool(codes[2i])) for i in eachindex(rows)]
end

function history_feedback_verdict(point,measured,dist,weight)
    worker=NativeActionCategory.CHANNEL[]
    if isnothing(worker)
        verdict=isnothing(point) ? "unknown" : point["output"]==measured ? "supported" : "refuted"
        spectral_status=isnothing(dist) ? nothing : isnothing(weight) ? "outside_observed_outputs" :
            weight==0 ? "zero_observed_mass" : "scored"
        return verdict,spectral_status
    end
    facts=(!isnothing(point),!isnothing(point) && point["output"]==measured,!isnothing(dist),
        !isnothing(weight),weight==0)
    prediction,mass=history_feedback_codes(worker,3,(facts,))
    return ("unknown","supported","refuted")[prediction],
        (nothing,"outside_observed_outputs","zero_observed_mass","scored")[mass]
end

function advance_history_protocol(record,event,output,boundary,selected,prediction)
    receipts=record["receipts"]
    any(r->r["event"]==event["event_id"],receipts) && return record
    record["status"]=="continuation" || error("Prospective history protocol is already closed")
    idx=length(receipts)+1
    expected=record["steps"][idx][1]
    before=isempty(receipts) ? record["start"] : last(receipts)["event"]
    event["before_ref"]==before || error("Prospective history protocol skipped a public receipt")
    input=history_action(event["action"])
    selected_here=!isnothing(selected) && selected["ticket"]==record["ticket"]
    selected_here && selected["question"]!=record["question"] && error("Prospective question changed during service")
    applied,status,reason=history_progress(selected_here,input==expected,!isnothing(output),
        idx==length(record["steps"]),boundary)
    receipt=Dict("command"=>event["command_ref"],"event"=>event["event_id"],"before"=>before,
        "input"=>input,"output"=>output,"boundary"=>boundary,"selected"=>selected_here,
        "applied"=>applied,"prediction"=>prediction)
    return merge(record,Dict("receipts"=>[receipts;receipt],"status"=>status,"reason"=>reason))
end

function stage_history_protocol!(updates,store,record,previous)
    ticket=record["ticket"]
    ref=!isnothing(previous) && previous.record==record ? previous.ref : save_circuit_blob(store,record)
    updates[ticket]=(;ref,record)
    return (;ticket,ref,status=record["status"],reason=record["reason"])
end

function close_history_protocols_at_boundary!(memory,store,event)
    id=event["action"]["id"]
    id in (0,7) || error("Ordinary commands require their own history settlement")
    reason=id==0 ? "public_reset" : "isolated_action"
    fit=memory.history
    boundaries=NamedTuple[]
    updates=Dict{String,Any}()
    for (id,saved) in fit.protocols
        saved.record["status"]=="continuation" || continue
        record=advance_history_protocol(saved.record,event,nothing,reason,nothing,nothing)
        push!(boundaries,stage_history_protocol!(updates,store,record,saved))
    end
    # Passive tests also expire. They have no selected protocol to settle.
    empty!(fit.future_tests)
    isempty(boundaries) && return nothing
    atomic_json(store_path(store,"learning","history-protocol-boundaries",event["event_id"]*".json"),
        (;event=event["event_id"],protocols=boundaries))
    merge!(fit.protocols,updates)
    fit.needed=true
    return nothing
end

function settle_history_prediction!(memory,store,prediction,agenda;event)
    isnothing(prediction) && return nothing
    p=parse_json(JSON.json(prediction))
    id=event["event_id"]
    checksum=pop!(p,"digest")
    response_digest(p)==checksum && p["format"]=="history-prediction/v3" &&
        p["command"]==event["command_ref"] && p["before_ref"]==event["before_ref"] && p["action"]==event["action"] ||
        error("History forecast and confirmed action differ")
    for ref in unique([p["model_ref"],p["spectral_ref"]])
        isnothing(ref) && continue
        model=circuit_blob(store,ref)
        model["format"]=="response-history/v3" && all(id!=s["event"] for ep in model["episodes"] for s in ep["steps"]) ||
            error("History forecast includes its purported new receipt")
    end
    index=length(agenda.samples)
    row=agenda.samples[index]
    relation_ref(row)==id && row.effects.before_id==p["before_ref"] || error("Unknown history receipt")
    measured=history_test_output(agenda,index,p["scopes"])
    point=p["point"]
    dist=p["distribution"]
    weight=isnothing(dist) ? nothing : get(dist,measured,nothing)
    verdict,spectral_status=history_feedback_verdict(point,measured,dist,weight)
    controlled=get(p,"controlled",nothing)
    if !isnothing(controlled)
        record=circuit_blob(store,p["spectral_ref"])
        prior=(;agenda.samples,previous=row.preceding,agenda.history_scopes)
        prefix=recorded_history_prefix(prior,row.context;scopes=p["scopes"])
        prefix.origin==p["origin"] && [s.event for s in prefix.steps]==p["reads"] ||
            error("Controlled history forecast read a different public prefix")
        read=get(controlled_history_state(history_spectral_record(record),p["spectral_ref"],prefix,p["scopes"],
            memory.history.controlled_refutations;settling=id),history_action(p["action"]),nothing)
        !isnothing(read) && parse_json(JSON.json(read.evidence))==controlled &&
            !isnothing(dist) && keys(read.distribution)==keys(dist) &&
            all(isapprox(v,dist[k];atol=1e-10,rtol=0) for (k,v) in read.distribution) ||
            error("Controlled history forecast changed its anchored state")
    end
    tested=NamedTuple[]
    continuing=Dict{String,Any}()
    models=Dict{String,Any}()
    prospective=NamedTuple[]
    protocol_updates=Dict{String,Any}()
    selected=get(p,"prospective_dispatch",nothing)
    tests=get(p,"future_tests",())
    facts=NTuple{5,Bool}[]
    observations=NamedTuple[]
    for t in tests
        record,constructed=get!(models,t["model_ref"]) do
            record=circuit_blob(store,t["model_ref"])
            (record,Set(s["event"] for ep in record["episodes"] for s in ep["steps"]))
        end
        checked_future_test(t,record,constructed)
        id in constructed && error("Future test would reuse an event inspected by the frozen model")
        idx=length(t["events"])+1
        steps=t["steps"]
        output=history_test_output(agenda,index,t["scopes"])
        push!(facts,(t["next_before"]==p["before_ref"],steps[idx][1]==history_action(p["action"]),
            t["matches"],output==steps[idx][2],idx==length(steps)))
        push!(observations,(;record,output))
    end
    results=history_test_results(facts)
    for (t,obs,(status,matches)) in zip(tests,observations,results)
        (;record,output)=obs
        if status==:continuation
            continuing[t["id"]]=merge(t,Dict("events"=>[t["events"];id],"matches"=>matches,"next_before"=>id))
        end
        push!(tested,(;ticket=t["id"],model_ref=t["model_ref"],column=t["column"],source=t["source"],
            start=t["start"],prefix=t["prefix"],events=[t["events"];id],status=string(status)))
        saved=get(memory.history.protocols,t["id"],nothing)
        starts=isnothing(saved) && !isnothing(selected) && selected["ticket"]==t["id"] && isempty(t["events"])
        if starts || !isnothing(saved)
            if starts && haskey(t,"probe")
                probe=t["probe"]
                window=get(history_probe_windows(agenda,row.level,row.context),t["source"],nothing)
                !isnothing(window) && window.before==probe["source_before"] &&
                    window.second==last(probe["events"]) ||
                    error("History probe lost its equal public predecessor")
            end
            original=starts ? open_history_protocol(t,p,checksum,record) : saved.record
            protocol=advance_history_protocol(original,event,output,history_protocol_boundary(row),selected,checksum)
            push!(prospective,stage_history_protocol!(protocol_updates,store,protocol,saved))
            protocol["status"]=="continuation" || delete!(continuing,t["id"])
        end
    end
    feedback=(;format="history-feedback/v3",snapshot=id,model_ref=p["model_ref"],spectral_ref=p["spectral_ref"],prediction=checksum,verdict,
        actual=measured,log_probability=!isnothing(weight) && weight>0 ? log(weight) : nothing,provenance=p["provenance"])
    isempty(tested) || (feedback=merge(feedback,(future_tests=tested,)))
    isempty(prospective) || (feedback=merge(feedback,(protocols=prospective,)))
    isnothing(spectral_status) || (feedback=merge(feedback,(;spectral_status)))
    if !isnothing(controlled)
        feedback=merge(feedback,(controlled=(;evidence=controlled,status=spectral_status),))
    end
    path=store_path(store,"learning","history-feedback",id*".json")
    if isfile(path)
        read_json(path)==parse_json(JSON.json(feedback)) || error("Conflicting history feedback for a single event")
    else
        store_response_record(store,"history-feedback",feedback)
    end
    if !isnothing(controlled) && spectral_status in ("outside_observed_outputs","zero_observed_mass")
        get!(memory.history.controlled_refutations,controlled["key"],id)==id ||
            error("A withdrawn controlled history forecast was used again")
    end
    if !isempty(protocol_updates)
        merge!(memory.history.protocols,protocol_updates)
        memory.history.needed=true
    end
    if !isempty(tested)
        for r in tested
            delete!(memory.history.future_tests,r.ticket)
        end
        isnothing(history_protocol_boundary(row)) && merge!(memory.history.future_tests,continuing)
    end
    if verdict=="refuted" || spectral_status in ("outside_observed_outputs","zero_observed_mass")
        push!(memory.history.counterexamples,id)
        memory.history.needed=true
    end
    return feedback
end

function request_history_model!(memory,worker,agenda,snapshot,batch;priority=false,restore_measurement=false,launch=true)
    fit = memory.history
    !launch && !isnothing(fit.pending) && return
    fit.needed && isnothing(fit.job) || return
    n = length(agenda.samples)
    n > fit.submitted || return
    level = memory.level
    ready=restore_measurement || !isempty(history_probe_windows(agenda,level,last(agenda.samples).next_context))
    (priority || n-fit.submitted>=batch || ready && isnothing(memory.spectral_ref)) || return
    fit.submitted = n
    corpus = response_history_task(agenda,level;counterexamples=fit.counterexamples,protocols=fit.protocols,allow_single=ready)
    isnothing(corpus) && return
    scopes = history_corpus_scopes(agenda,corpus)
    fit.pending = (;snapshot,batch,submitted=n,corpus_digest=response_digest(corpus),
        scope_digest=response_digest(scopes),worker.pin,worker.config_digest)
    launch || return nothing
    fit.job = Threads.@spawn begin
        response = compute_request!(worker,snapshot,"learn_history",corpus)
        return (;snapshot,level,corpus,scopes,response,worker_pin=worker.pin,config_digest=worker.config_digest)
    end
    return nothing
end

function history_protocol_sources_match(frozen,corpus)
    wanted=response_field(frozen,:prospective_tests,())
    isempty(wanted) && return true
    actual=Dict(t["ticket"]=>t for t in response_field(corpus,:prospective_tests,()))
    return all(get(actual,t["ticket"],nothing)==t for t in wanted)
end

function history_corpus_digest(record)
    corpus=(episodes=record["episodes"],counterexamples=record["counterexamples"])
    haskey(record,"prospective_tests") && (corpus=(;corpus...,prospective_tests=record["prospective_tests"]))
    return response_digest(corpus)
end

function collect_history_model!(memory,store,agenda)
    fit = memory.history
    (isnothing(fit.job) || !istaskdone(fit.job)) && return
    result = fetch(fit.job)
    fit.job = nothing
    reply = result.response
    learned = compute_has_value(reply) && reply.value["status"] == "learned"
    model = learned ? reply.value : nothing
    corpus = result.level == memory.level ? response_history_task(agenda,result.level;
        counterexamples=fit.counterexamples,protocols=fit.protocols,allow_single=length(result.corpus.episodes)==1) : nothing
    frozen_corpus = isnothing(corpus) ? nothing : Dict(s.event=>(ep.origin,s.input,s.output) for ep in corpus.episodes for s in ep.steps)
    same_sources = !isnothing(frozen_corpus) && all(get(frozen_corpus,s.event,nothing)==(ep.origin,s.input,s.output)
        for ep in result.corpus.episodes for s in ep.steps) && history_protocol_sources_match(result.corpus,corpus)
    applicable = if learned && same_sources
        reads = sort!([step.event for ep in result.corpus.episodes for step in ep.steps])
        model["read_events"] == reads || error("History learner changed the source evidence")
        history_agrees(model,corpus.episodes)
    else
        false
    end
    spectral = reply.value isa AbstractDict ? get(reply.value,"spectral_research",nothing) : nothing
    if !isnothing(spectral)
        scopes=parse_json(JSON.json(result.scopes))
        spectral=merge(spectral,Dict("output_scopes"=>scopes,"output_scope_digest"=>response_digest(scopes)))
    end
    record = (;format="response-history/v3",result.snapshot,result.level,result.worker_pin,result.config_digest,
        temporal_input_version=TEMPORAL_INPUT_VERSION,
        corpus_digest=response_digest(result.corpus),episodes=result.corpus.episodes,counterexamples=result.corpus.counterexamples,
        scopes=result.scopes,model,applicable,spectral,
        reply.execution_status,reply.semantic_status,reply.detail)
    hasproperty(result.corpus,:prospective_tests) && (record=(;record...,result.corpus.prospective_tests))
    ref = store_response_record(store,"histories",record)
    reply.execution_status=="completed" && (fit.pending=nothing)
    if applicable
        fit.model = model
        fit.scope = result.snapshot
        memory.history_ref = ref
    end
    if same_sources && !isnothing(spectral)
        memory.spectral = history_spectral_record(record)
        memory.spectral_ref=ref
        source=history_test_source(spectral)
        isnothing(source) || (fit.test_sources[ref]=source)
    end
    return nothing
end

function history_edge_selection(ordinary,spectral,controlled)
    pending=isnothing(spectral) ? () : spectral.obligations
    isempty(pending) && isempty(controlled) && return Dict{String,Any}(ordinary)
    worker=NativeActionCategory.CHANNEL[]
    if isnothing(worker)
        edges=Dict{String,Any}(ordinary)
        for k in pending
            delete!(edges,k)
        end
        for (k,result) in controlled
            edges[k]=result.distribution
        end
        return edges
    end
    labels=union(collect(keys(ordinary)),collect(keys(controlled)))
    isempty(labels) && return Dict{String,Any}()
    pending_keys=Set(pending)
    rows=[(haskey(ordinary,k),k in pending_keys,haskey(controlled,k),0,0) for k in labels]
    chosen=history_feedback_codes(worker,4,rows)
    all(x->x in 0:2,chosen) || error("Invalid history edge source")
    return Dict{String,Any}(k=>(source==1 ? ordinary[k] : controlled[k].distribution)
        for (k,source) in zip(labels,chosen) if source!=0)
end

function history_experiment(memory,agenda,context,level;before_ref=nothing,repeats=nothing,passive=nothing)
    level==memory.level || return nothing
    fit=memory.history
    prefix=recorded_history_prefix(agenda,context)
    scopes=Dict(k=>(;v.width,v.receipts) for (k,v) in agenda.history_scopes)
    spectral=spectral_history_state(memory.spectral,prefix;scopes)
    controlled=controlled_history_state(memory.spectral,memory.spectral_ref,prefix,scopes,fit.controlled_refutations)
    reads=sort!(unique!([event for result in values(controlled) for event in result.evidence.reads]))
    tests=isnothing(before_ref) ? NamedTuple[] : history_test_candidates(memory,prefix,scopes;agenda,context)
    tickets=isnothing(before_ref) ? () : frozen_future_tests(memory,prefix,nothing,before_ref,scopes;tests)
    preparations=isnothing(before_ref) ? NamedTuple[] : history_preparation_offers(agenda,prefix,context,level,before_ref,tests)
    next_tests=NamedTuple[]
    for ticket in tickets
        response_field(ticket,:next_before)==before_ref || continue
        steps=response_field(ticket,:steps)
        events=response_field(ticket,:events)
        id=response_field(ticket,:id)
        continuation=!isnothing(continuing_history_protocol(fit,ticket,before_ref))
        isempty(events) || continuation || continue
        # The forecast is still frozen and settled if the command occurs.
        # Do not open another exclusive obligation for an already observed
        # sequence. Never interrupt an experiment that has already started.
        if !continuation && !isnothing(repeats) && !isnothing(passive)
            observed=witnessed_history(repeats,ticket)
            if !isnothing(observed)
                push!(passive,observed)
                continue
            end
        end
        requirement=response_field(ticket,:controlled_requirement)
        probe=response_field(ticket,:probe)
        candidate=(ticket=id,scope=response_field(ticket,:model_ref),before_ref,
            action=steps[length(events)+1][1],source=response_field(ticket,:source),column=response_field(ticket,:column),
            prefix=response_field(ticket,:prefix),events,window=length(steps),continuation,requirement)
        push!(next_tests,isnothing(probe) ? candidate : merge(candidate,(;probe)))
    end
    if !isnothing(fit.model) && fit.model["origin"]==prefix.origin
        binding=history_walk(fit.model,prefix.steps)
        if binding.status==:supported
            edges=history_edge_selection(fit.model["edges"][string(binding.state)],spectral,controlled)
            return (;scope=memory.history_ref,state=(mealy=binding.state,spectral,spectral_ref=memory.spectral_ref),
                edges,next_tests,reads,preparations)
        end
    end
    isnothing(spectral) && isempty(next_tests) && isempty(controlled) && isempty(preparations) && return nothing
    edges=history_edge_selection(isnothing(spectral) ? Dict{String,Any}() : spectral.edges,spectral,controlled)
    return (;scope=memory.spectral_ref,state=spectral,edges,next_tests,reads,preparations)
end

function history_test_proposals(model,decision,available_actions)
    offers=NamedTuple[]
    isnothing(model) && return offers
    for t in get(model,:next_tests,())
        isempty(t.events) || get(t,:continuation,false) || continue
        key=tryparse.(Int,split(t.action,':'))
        length(key)==3 && all(!isnothing,key) || continue
        id,x,y=key
        id in available_actions && guard_command(id) || continue
        (id==6 ? 0<=x<64 && 0<=y<64 : x==y==-1) || continue
        action=concrete_action((id,x,y))
        history_action(action)==t.action || continue
        history=(;t.scope,t.ticket,t.column,t.source,t.prefix,t.window,answer="unknown",
            continuation=get(t,:continuation,false),state=get(model,:state,nothing),
            changed_action=action!=first(decision.ranked).action)
        requirement=get(t,:requirement,nothing)
        isnothing(requirement) || (history=merge(history,(controlled_requirement=requirement,)))
        reads=unique!([t.source,t.before_ref,t.events...])
        probe=get(t,:probe,nothing)
        if !isnothing(probe)
            history=merge(history,(;probe))
            union!(reads,[response_field(probe,:source_before);response_field(probe,:events)])
        end
        push!(offers,(;action,intent=:test_history_response,tests=NamedTuple[],reads,
            obligation=(;history,prefix=t.before_ref,baseline=first(decision.ranked).action)))
    end
    for task in get(model,:preparations,())
        task.action["id"] in available_actions && guard_command(task.action["id"]) || continue
        push!(offers,task)
    end
    return offers
end

function response_artifact_refs(memory)
    return (;format="response-refs/v3",circuit=memory.circuit_ref,history=memory.history_ref,spectral=memory.spectral_ref,
        schema=response_digest(memory.schema),frontier=string(memory.frontier),level=memory.level,checkpoint=memory.checkpoint_ref,
        history_counterexamples=sort!(collect(memory.history.counterexamples)),history_future_tests=copy(memory.history.future_tests),
        history_protocols=Dict(ticket=>saved.ref for (ticket,saved) in memory.history.protocols),
        history_test_models=sort!(collect(keys(memory.history.test_sources))),
        controlled_history_refutations=copy(memory.history.controlled_refutations),
        evaluation_refs=copy(memory.evaluation_refs),revision_jobs=copy(memory.revision_jobs),unfinished=copy(memory.unfinished),
        submitted=memory.submitted,history_submitted=memory.history.submitted,pending=memory.pending,history_pending=memory.history.pending)
end

function saved_effect_declarations(decision)
    claims=[q for entry in get(decision,"effect_declarations",[]) for q in response_field(entry,:claims,(entry,))]
    return [(;claims)]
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
                declarations = saved_effect_declarations(read_public_decision(store,command*".json"))
            end
            if isfile(after)
                record = read_json(after)
                get(record,"event_ref",event)==event || error("Mismatched response check source")
                if get(record,"effect_query_checks",nothing) isa AbstractDict
                    expand_stored_verdicts!(store,command*".json",record,only(declarations).claims)
                end
                checks = get(record,"effect_query_checks",[])
            end
        end
        previous = guard_command(response_action(row)) && !row.advanced && row.state=="NOT_FINISHED" ? index : 0
        prefix = (;samples=@view(agenda.samples[1:index]),previous,agenda.history_scopes)
        observe_response!(memory,prefix;declarations,checks)
    end
end

function restore_circuit_evaluations!(memory,store,agenda,refs;change_process=nothing)
    saved=response_field(refs,:evaluation_refs,Dict())
    observed=Set(relation_ref.(agenda.samples))
    all(in(observed),keys(saved)) || error("Circuit evaluation lost its confirmed intervention")
    prior=(;evaluations=Dict{String,Any}(),effect_evidence=Dict{String,Vector{String}}(),effect_carriers=Dict{String,NamedTuple}())
    schemas=Dict{String,Any}()
    session=store_path(store,"learning","session.json")
    closure_version=isfile(session) ? get(read_json(session),"cognitive_closure_version",0) : 0
    groups=Dict{String,Union{Nothing,String}}()
    for (index,row) in pairs(agenda.samples)
        event=relation_ref(row)
        groups[event]=get(agenda.confirmation_groups,index,nothing)
        ref=get(saved,event,nothing)
        isnothing(ref) && continue
        recovered=circuit_blob(store,ref)
        recovered["format"] in ("circuit-feedback/v3","circuit-feedback/v4","circuit-feedback/v5","circuit-feedback/v6") &&
            recovered["event"]==event || error("Circuit evaluation lost its confirmed intervention")
        decision=read_json(store_path(store,"decisions",recovered["command"]*".json"))
        frozen=get(decision,"circuit_prediction",nothing)
        !isnothing(frozen) && frozen["digest"]==recovered["prediction"] &&
            frozen["model_ref"]==recovered["model_ref"] || error("Missing frozen source of circuit score")
        if closure_version>=32 && frozen["provenance"]=="live_decision"
            get(frozen,"public_output_contract",nothing)===2 || error("Restored circuit lost its public output contract")
        end
        verify_frozen_change_rate(frozen,change_process)
        haskey(frozen,"response_choice")==haskey(recovered,"response_trial") ||
            error("Restored feedback lost its response choice")
        if haskey(frozen,"response_choice")
            ticket,_=confirmed_circuit_ticket(store,recovered)
            job=circuit_blob(store,frozen["model_ref"])["job"]
            verify_restored_response(prior,groups,ticket,job,row,recovered)
        end
        if verify_frozen_variational_contract(frozen)==2
            ticket,_=confirmed_circuit_ticket(store,recovered)
            fit=variational_free_energy(ticket,recovered)
            catalog=recovered["surprise"]
            catalog["entries"]["minimized_free_energy"]==parse_json(JSON.json(fit.entry)) &&
                haskey(catalog,"variational_fit")==!isnothing(fit.proof) &&
                get(catalog,"variational_fit",nothing)==parse_json(JSON.json(fit.proof)) ||
                error("Restored variational fit differs from the frozen prediction and settled likelihoods")
        elseif !isnothing(get(frozen,"change_rate",nothing))
            confirmed_circuit_ticket(store,recovered)
        end
        if closure_version>=31 && (haskey(recovered,"output_refinement") || haskey(recovered,"output_observation") ||
                frozen["provenance"]=="live_decision" && (haskey(frozen,"output_refinement_tests") || haskey(frozen,"output_abstraction")))
            ticket,_=confirmed_circuit_ticket(store,recovered)
            actual=recovered["actual"]
            quotient=public_response_quotient(ticket["targets"])
            !isnothing(quotient) && actual[quotient.position+1]==response_class(row) ||
                error("Restored output learning changed the measured public response")
            output=confirm_output_projection(prior,ticket,actual)
            get(recovered,"output_refinement",nothing)==parse_json(JSON.json(output.refinement)) &&
                get(recovered,"output_observation",nothing)==parse_json(JSON.json(output.observation)) ||
                error("Restored public output partition differs from its original frozen observation")
        end
        contract=get(frozen,"effect_projection_contract",nothing)
        if contract in (5,6,7,8)
            job=if contract==8 || haskey(recovered,"effect_scope")
                get!(schemas,frozen["model_ref"]) do
                    source=circuit_blob(store,frozen["model_ref"])["job"]
                    Dict("schema"=>source["schema"],"posterior_contract"=>get(source,"posterior_contract",nothing))
                end
            end
            if contract==8
                frozen["effect_input"]==effect_input_scope(frozen,job) || error("Restored effect evidence changed its input")
            end
            restore_effect_evidence(prior,memory.observations[event],store,row,decision,recovered)
        end
        prior.evaluations[event]=recovered
        if haskey(recovered,"effect_scope")
            contract in (5,6,7,8) || error("Restored effect evidence lacks its projection contract")
            record=read_json(store_path(store,"events",event*".json"))
            register_effect_evidence!(prior,recovered,frozen,job,get(record,"sequence",nothing))
        end
    end
    memory.evaluations=prior.evaluations
    memory.evaluation_refs=Dict{String,String}(saved)
    memory.effect_evidence=prior.effect_evidence
    memory.effect_carriers=prior.effect_carriers
end

function restore_effect_evidence(prior,features,store,row,decision,recovered)
    if recovered["qualification"]!="frozen_forecast_on_confirmed_intervention"
        all(k->!haskey(recovered,k),("effect_scope","effect_refinement","effect_withdrawal")) ||
            error("Retrospective circuit feedback changed effect qualification")
        return
    end
    p,_=confirmed_circuit_ticket(store,recovered)
    actual=[t["kind"]=="response" ? response_class(row) : get(features.post,t["id"],nothing) for t in p["targets"]]
    actual==recovered["actual"] || error("Restored effect evidence differs from the original receipt")
    declarations=saved_effect_declarations(expand_effect_declarations!(store,decision))
    views=effect_query_output_views(p["targets"],declarations,p["before_ref"],p["action"])
    sources=get(decision,"control_experiment_sources",())
    experiment_views=experiment_control_views(p["targets"],declarations,p["before_ref"],p["action"],sources)
    get(p,"experiment_views",[])==parse_json(JSON.json(experiment_views)) ||
        error("Restored output experiments changed their original prepared control queries")
    bindings=effect_refinement_bindings(views,declarations,p["before_ref"],p["action"];
        experiment_views,contract=p["effect_projection_contract"],targets=p["targets"])
    parse_json(JSON.json(bindings))==p["effect_query_bindings"] ||
        error("Restored effect evidence changed its original query definitions")
    published=response_field(something(get(p,"effect_abstraction",nothing),(;)),:bindings,())
    requires_joint(b)=!isnothing(response_field(b,:sources))
    wants_joint=any(requires_joint,published) || get(recovered,"mass_status",nothing) in ("supported","numeric_underflow") &&
        any(t->requires_joint(t["view"]),p["effect_refinement_tests"])
    confirmed=if !isempty(experiment_views) || wants_joint
        event,before=recovered["event"],p["before_ref"]
        entry(ref)=frozen_step_entry(store,ref,read_json(store_path(store,"events",ref*".json"))["response_blob"])
        original,previous=entry(event),entry(before)
        !isnothing(original) && !isnothing(previous) || error("Missing original output experiment receipt")
        check=read_json(store_path(store,"checks",p["command"]*".json"))
        check["event_ref"]==event || error("Output experiment received another action's check")
        boundary=receipt_query_boundary(previous.observation,original.observation)
        readable=query_window(boundary,:final,-1;global_extent=true).readable
        expand_stored_verdicts!(store,p["command"]*".json",check,only(declarations).claims)
        raw=get(check,"effect_query_checks",())
        verified=Set{String}()
        if !isempty(experiment_views)
            choice=decision["task_arbitration"]["choice"]
            control=(;choice,proofs=get(decision,"adopted_proofs",()),program=get(decision,"program",nothing),
                preparation=get(choice,"preparation_probe",nothing))
            adopted=control_output_views(p["targets"],declarations,before,p["action"],control)
            get(p,"control_views",[])==parse_json(JSON.json(adopted)) ||
                error("Restored output experiments changed the selected control")
            semantic_views=unique([adopted;experiment_views])
            checks=control_output_checks(semantic_views,raw,actual;readable,event)
            get(recovered,"control_output_checks",[])==parse_json(JSON.json(checks)) ||
                error("Restored output experiment changed the original receipt reads")
            verified=confirmed_control_bindings(bindings,semantic_views,checks)
        end
        wants_joint && confirm_joint_effect_bindings!(verified,bindings,published,raw,actual;event,readable)
        verified
    else
        ()
    end
    mass=nested_circuit_mass(p["members"],p["targets"],actual)
    final=isnothing(mass) || isempty(mass.layers) ? nothing : last(mass.layers).status
    status=final=="estimate" ? "supported" : final
    expected=confirm_refined_effect_partition(prior,p,actual,status;confirmed)
    for (key,value) in (("effect_refinement",expected.refinement),("effect_observation",expected.observation),
            ("effect_withdrawal",get(expected,:withdrawal,nothing)))
        parse_json(JSON.json(value))==get(recovered,key,nothing) ||
            error("Restored effect evidence changed its confirmed result")
    end
    changed=haskey(recovered,"effect_refinement") || haskey(recovered,"effect_withdrawal")
    get(recovered,"effect_scope",nothing)==(changed ? p["effect_scope"] : nothing) ||
        error("Restored effect evidence changed its semantic scope")
end

function restore_history_protocols!(fit,store,agenda,refs)
    frozen=response_field(refs,:history_protocols,Dict())
    isempty(frozen) && return nothing
    indices=Dict(relation_ref(r)=>i for (i,r) in enumerate(agenda.samples))
    for (ticket,ref) in frozen
        record=circuit_blob(store,ref)
        record["format"]=="frozen-history-protocol/v1" && ticket==record["ticket"] &&
            !isempty(record["receipts"]) || error("Invalid saved history protocol")
        model=circuit_blob(store,record["model_ref"])
        inspected=Set(s["event"] for ep in model["episodes"] for s in ep["steps"])
        rebuilt=nothing
        for r in record["receipts"]
            event=read_json(store_path(store,"events",r["event"]*".json"))
            event["event_id"]==r["event"] && event["completion"]=="confirmed" && r["event"] ∉ inspected ||
                error("Prospective history protocol lost an independent receipt")
            if event["action"]["id"] in (0,7)
                isnothing(rebuilt) && error("An isolated receipt cannot originate a prospective history protocol")
                reason=event["action"]["id"]==0 ? "public_reset" : "isolated_action"
                rebuilt=advance_history_protocol(rebuilt,event,nothing,reason,nothing,nothing)
                continue
            end
            decision=read_json(store_path(store,"decisions",event["command_ref"]*".json"))
            p=copy(decision["history_prediction"])
            checksum=pop!(p,"digest")
            response_digest(p)==checksum && p["command"]==event["command_ref"] &&
                p["before_ref"]==event["before_ref"] && p["action"]==event["action"] ||
                error("Prospective history protocol lost its frozen command")
            selected=get(p,"prospective_dispatch",nothing)
            premise=history_dispatch_ticket(decision["task_arbitration"])
            if !isnothing(selected)
                !isnothing(premise) && premise.ticket==selected["ticket"] && premise.question==selected["question"] ||
                    error("Prospective history protocol was not selected at dispatch")
            end
            index=indices[r["event"]]
            row=agenda.samples[index]
            t=only(t for t in p["future_tests"] if t["id"]==ticket)
            checked_future_test(t,model,inspected)
            events=isnothing(rebuilt) ? [] : [x["event"] for x in rebuilt["receipts"] if x["applied"]]
            t["events"]==events || error("History protocol resume lost the confirmed sequence")
            if isnothing(rebuilt)
                rebuilt=open_history_protocol(t,p,checksum,model)
                prefix=rebuilt["history"]
                row.context==rebuilt["context"] && row.level==rebuilt["level"] &&
                    (isempty(prefix) ? row.context==rebuilt["origin"] : last(prefix)["event"]==record["start"]) ||
                    error("History protocol start changed its context or level")
                # Past observations condition the test. Independence applies to its new receipts.
                actual=recorded_history_prefix(agenda,row.context;previous=row.preceding,scopes=p["scopes"])
                actual.origin==rebuilt["origin"] && parse_json(JSON.json(actual.steps))==prefix ||
                    error("History protocol did not retain its original start history")
            end
            output=history_test_output(agenda,index,rebuilt["scopes"])
            rebuilt=advance_history_protocol(rebuilt,event,output,history_protocol_boundary(row),selected,checksum)
        end
        rebuilt==record || error("Saved history protocol differs from confirmed dispatches")
        fit.protocols[ticket]=(;ref,record)
    end
    return nothing
end

# A frozen action owns the busy slots seen at dispatch. An offline
# receipt replay must neither finish a search ahead of that action nor
# replace an occupied slot with a new fit. Validate the paid prefix here.
# The online consumer below still rechecks current schema, backend and
# numerical contract before any result can become active.
function retain_response_work!(memory,store,agenda,pending,history_pending)
    ids=copy(memory.unfinished)
    if !isnothing(pending)
        pushfirst!(ids,response_field(pending,:id))
    end
    for id in unique(ids)
        job=read_circuit_job(store,id)["job"]
        sources=job["construction_events"]
        n=job["submitted"]
        n isa Int && 0<n<=length(agenda.samples) && n==length(sources) &&
            all(i->relation_ref(agenda.samples[i])==sources[i],1:n) ||
            error("Uncollected circuit input is outside its paid prefix")
        if !isnothing(pending) && id==response_field(pending,:id)
            job["snapshot"]==response_field(pending,:snapshot) ||
                error("Changed pending circuit origin")
        end
    end
    if !isnothing(history_pending)
        n=response_field(history_pending,:submitted)
        n isa Int && 0<n<=length(agenda.samples) &&
            relation_ref(agenda.samples[n])==response_field(history_pending,:snapshot) ||
            error("Changed pending history origin")
    end
    memory.pending=pending
    memory.history.pending=history_pending
    return (;circuit=isnothing(pending) ? nothing : response_field(pending,:id),
        history=isnothing(history_pending) ? nothing : response_field(history_pending,:snapshot),
        unfinished=copy(memory.unfinished))
end

function restore_response_artifacts!(memory,store,agenda,worker;refs=nothing,change_process=nothing,resume_pending=true)
    recover_response_observations!(memory,store,agenda)
    isnothing(refs) && return (;circuit=:absent,history=:absent)
    response_field(refs,:format)=="response-refs/v3" || return (;circuit=:rebuild,history=:rebuild)
    same_schema = response_field(refs,:level)==memory.level && response_field(refs,:schema)==response_digest(memory.schema)
    memory.frontier = same_schema ? parse(BigInt,response_field(refs,:frontier,"0")) : big(0)
    memory.submitted = same_schema ? min(length(agenda.samples),response_field(refs,:submitted,0)) : 0
    memory.history.submitted = min(length(agenda.samples),response_field(refs,:history_submitted,0))
    validate(record,format) = get(record,"format",nothing)==format && !isnothing(worker) &&
        record["level"]==memory.level && record["worker_pin"]==worker.pin && record["config_digest"]==worker.config_digest
    memory.worker = worker
    union!(memory.history.counterexamples,response_field(refs,:history_counterexamples,[]))
    memory.unfinished = String.(response_field(refs,:unfinished,[]))
    observed = Set(relation_ref.(agenda.samples))
    restore_history_protocols!(memory.history,store,agenda,refs)
    for (scope,event) in pairs(response_field(refs,:controlled_history_refutations,Dict()))
        event in observed || error("A controlled history withdrawal lost its confirmed event")
        feedback=read_json(store_path(store,"learning","history-feedback",event*".json"))
        rejected=feedback["controlled"]
        record=read_json(store_path(store,"events",event*".json"))
        decision=read_json(store_path(store,"decisions",record["command_ref"]*".json"))["history_prediction"]
        feedback["snapshot"]==event && feedback["prediction"]==decision["digest"] &&
            decision["controlled"]==rejected["evidence"] && rejected["evidence"]["key"]==scope &&
            rejected["status"] in ("outside_observed_outputs","zero_observed_mass") ||
            error("Saved controlled history withdrawal lost its frozen forecast")
        memory.history.controlled_refutations[scope]=event
    end
    continuations=response_field(refs,:history_future_tests,Dict())
    indices=isempty(continuations) ? Dict() : Dict(relation_ref(r)=>i for (i,r) in enumerate(agenda.samples))
    for (id,test) in pairs(continuations)
        t=parse_json(JSON.json(test))
        record=circuit_blob(store,t["model_ref"])
        constructed=Set(s["event"] for ep in record["episodes"] for s in ep["steps"])
        checked_future_test(t,record,constructed)
        id==t["id"] && all(in(observed),t["events"]) || error("Missing real history test continuation")
        before=t["start"]
        matches=true
        for (i,event) in enumerate(t["events"])
            pos=indices[event]
            row=agenda.samples[pos]
            frozen=get(t["scopes"],row.next_context,nothing)
            scope=isnothing(frozen) ? RelationHistoryScope(1,false) : RelationHistoryScope(frozen["width"],frozen["receipts"])
            step=history_step(agenda,pos;scope)
            row.effects.before_id==before && step.input==t["steps"][i][1] || error("Future test crossed actual command protocols")
            matches &= step.output==t["steps"][i][2]
            before=event
        end
        matches==t["matches"] || error("Future test changed its partial response")
        if validate(record,"response-history/v3") || haskey(memory.history.protocols,id)
            memory.history.future_tests[id]=t
        end
    end
    all(saved.record["status"]!="continuation" || haskey(memory.history.future_tests,id)
        for (id,saved) in memory.history.protocols) || error("Saved history protocol lost its remaining actions")
    restore_circuit_evaluations!(memory,store,agenda,refs;change_process)
    for (request,id) in pairs(response_field(refs,:revision_jobs,Dict()))
        job=read_circuit_job(store,id)["job"]
        revision=job["output_revision"]
        event=revision["event"]
        get(memory.evaluation_refs,event,nothing)==revision["source"] && event in job["construction_events"] &&
            request==revision["request"]==response_digest((;source=revision["source"],schema=job["schema_digest"])) ||
            error("Saved directed circuit work lost its original conflict")
        source=response_conflict_source(store,memory.evaluations[event],revision["source"])
        all(revision[string(k)]==parse_json(JSON.json(v)) for (k,v) in pairs(source)) ||
            error("Saved directed circuit work changed its projected conflict")
        memory.revision_jobs[request]=id
    end
    checkpoint = response_field(refs,:checkpoint)
    if same_schema && !isnothing(checkpoint)
        r = circuit_blob(store,checkpoint)
        job = r["job"]
        if r["format"]=="circuit-job/v3" && response_digest(job)==r["id"] && circuit_inputs_match(memory,agenda,job) && !isnothing(worker) &&
                job["worker_pin"]==worker.pin && job["config_digest"]==worker.config_digest
            memory.checkpoint_ref = checkpoint
            memory.catalogue = NamedTuple[merge((tree=s["tree"],source=s["source"],prior=s["prior"],identity=s["identity"],
                generated_at=s["generated_at"],source_events=s["source_events"]),haskey(s,"log_prior") ? (log_prior=s["log_prior"],) : (;))
                for s in job["structures"]]
        else
            memory.frontier=big(0)
            memory.submitted=0
        end
    end
    circuit,history = :absent,:absent
    circuit_ref = response_field(refs,:circuit)
    if !isnothing(circuit_ref)
        r = circuit_blob(store,circuit_ref)
        circuit = same_schema && r["format"]=="circuit-job/v3" && response_digest(r["job"])==r["id"] &&
            activate_circuit!(memory,store,r,circuit_ref,agenda,worker) ? :restored : :rebuild
        circuit==:rebuild && (memory.submitted=0)
    end
    history_ref = response_field(refs,:history)
    spectral_ref=response_field(refs,:spectral)
    learned_tests=response_field(refs,:history_test_models,())
    corpus = if !isnothing(history_ref) || !isnothing(spectral_ref) || !isempty(learned_tests)
        response_history_task(agenda,memory.level;counterexamples=memory.history.counterexamples,
            protocols=memory.history.protocols,allow_single=true)
    end
    history_rows=isnothing(corpus) ? nothing :
        Dict(s.event=>(ep.origin,s.input,s.output) for ep in corpus.episodes for s in ep.steps)
    function validate_history(r)
        !isnothing(history_rows) && validate(r,"response-history/v3") &&
            r["corpus_digest"]==history_corpus_digest(r) && history_protocol_sources_match(r,corpus) &&
            all(get(history_rows,s["event"],nothing)==(ep["origin"],s["input"],s["output"])
                for ep in r["episodes"] for s in ep["steps"])
    end
    if !isnothing(history_ref)
        history = :rebuild
        r = parse_json(String(read_blob(store,history_ref)))
        if validate_history(r)
            memory.spectral = history_spectral_record(r)
            model = r["model"]
            if r["applicable"] && !isnothing(model) &&
                    history_agrees(model,corpus.episodes)
                memory.history.model = model
                memory.history.scope = r["snapshot"]
                history = :restored
            elseif !isnothing(memory.spectral)
                history = :research_restored
            end
            history == :rebuild || (memory.history_ref = history_ref)
        end
        history == :rebuild && (memory.history.submitted = 0; memory.history.needed = true)
    end
    if !isnothing(spectral_ref)
        r=circuit_blob(store,spectral_ref)
        if validate_history(r) && !isnothing(r["spectral"])
            memory.spectral=history_spectral_record(r)
            memory.spectral_ref=spectral_ref
            history==:absent && (history=:research_restored)
        end
    end
    for ref in learned_tests
        r=circuit_blob(store,ref)
        validate_history(r) || continue
        source=history_test_source(history_spectral_record(r))
        isnothing(source) || (memory.history.test_sources[ref]=source)
    end
    # A checkpoint can be written after submission but before collection. The
    # frozen ticket survives worker replacement. Offline recovery may finish it
    # without executing a public action or incrementing the number of samples.
    pending = response_field(refs,:pending)
    history_pending = response_field(refs,:history_pending)
    resumed = String[]
    if !resume_pending
        retained=retain_response_work!(memory,store,agenda,pending,history_pending)
        return (;circuit,history,resumed,retained)
    end
    requests = unique([isnothing(pending) ? String[] : [response_field(pending,:id)];memory.unfinished])
    for id in requests
        original = read_circuit_job(store,id)
        job = original["job"]
        if !same_schema || !circuit_inputs_match(memory,agenda,job)
            # Keep the frozen job and its last numerical checkpoint addressable.
            # Its outstanding work cannot enter the current model's active queue.
            defer_circuit_job!(memory,store,original,"changed_response_dependencies";expected_schema=response_field(refs,:schema))
            circuit==:absent && (circuit=:rebuild)
            continue
        end
        if isnothing(worker)
            id in memory.unfinished || push!(memory.unfinished,id)
            continue
        end
        if job["worker_pin"]!=worker.pin || job["config_digest"]!=worker.config_digest
            defer_circuit_job!(memory,store,original,"changed_compute_backend")
            circuit==:absent && (circuit=:rebuild)
            continue
        end
        run_circuit_job!(memory,store,worker,id)
        if !isnothing(memory.job)
            wait(memory.job)
            collect_response_model!(memory,store,agenda)
            push!(resumed,"circuit_same_input")
            circuit = isnothing(memory.circuit_ref) ? :unqualified : :restored
        else
            id in memory.unfinished || push!(memory.unfinished,id)
        end
    end
    if !isnothing(history_pending)
        memory.history.pending = history_pending
        if !isnothing(worker) && !isempty(agenda.samples)
            corpus = response_history_task(agenda,memory.level;counterexamples=memory.history.counterexamples,
                protocols=memory.history.protocols,allow_single=true)
            scope_digest=response_field(history_pending,:scope_digest)
            exact = !isnothing(corpus) && response_digest(corpus)==response_field(history_pending,:corpus_digest) &&
                (isnothing(scope_digest) || scope_digest==response_digest(history_corpus_scopes(agenda,corpus))) &&
                response_field(history_pending,:pin)==worker.pin && response_field(history_pending,:config_digest)==worker.config_digest
            cut = exact ? response_field(history_pending,:snapshot) : relation_ref(last(agenda.samples))
            memory.history.needed = true
            memory.history.submitted = 0
            request_history_model!(memory,worker,agenda,cut,response_field(history_pending,:batch);
                priority=true,restore_measurement=exact)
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
