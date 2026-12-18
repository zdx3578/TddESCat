struct VisualSite
    field::VisualField
    value::VisualValue
    event::String
end

const CONTACT_DOMAIN = "observed-site-obligations-v3"

struct ContactFacts
    # These candidates were bound in the current instance. Visibility does not
    # certify that the set contains every site in the environment.
    remaining::Vector{Tuple{Pixel,VisualSite}}
    previous_action::Int
    domain_version::String
    domain_reads::Vector{String}
end

ContactFacts(remaining,previous_action,reads=String[]) = ContactFacts(remaining,previous_action,CONTACT_DOMAIN,reads)

struct ContactSample
    level::Int
    point::Pixel
    context::VisualValue
    site::VisualSite
    field::VisualField
    origin::Pixel
    action::Int
    outcome::Symbol
    before::String
    event::String
    role::MotionShape
    motion_event::String
    facts::ContactFacts
    public_state::String
    session::Union{Nothing,Tuple{String,String}}
end

ContactSample(args::Vararg{Any,14})=ContactSample(args...,nothing)

# Visual laws can transfer. Paid trials remain tied to their actual binding.
contact_session(obs)=(obs.game_id,obs.guid)
contact_field_key(f)=(f.box.x,f.box.y,f.box.width,f.box.height,f.background,f.scale)
function contact_identity(session,level,role,point,site,field,action)
    isnothing(session) && return nothing
    v=site.value
    return semantic_hash((session,level,role,point,contact_field_key(site.field),
        (v.width,v.height,v.mask,v.pigment),contact_field_key(field),action))
end
contact_identity(s::ContactSample)=contact_identity(s.session,s.level,s.role,s.point,s.site,s.field,s.action)

const CONTACT_COMPARISONS = (:extent, :support, :pigment, :cardinality)

function contact_signature(a::VisualValue, b::VisualValue)
    tests = ((a.width,a.height) == (b.width,b.height),
        (a.width,a.height,a.mask) == (b.width,b.height,b.mask),
        a.pigment == b.pigment, count_ones(a.mask) == count_ones(b.mask))
    return sum(Int(value) << (i-1) for (i,value) in enumerate(tests))
end

struct ContactGuard
    same::Int
    different::Int
end

contact_accepts(guard::ContactGuard, signature) =
    signature & guard.same == guard.same && iszero(signature & guard.different)

const CONTACT_GUARDS = [ContactGuard(same,different)
    for same in 0:(1<<length(CONTACT_COMPARISONS))-1
    for different in 0:(1<<length(CONTACT_COMPARISONS))-1 if iszero(same & different)]

admission_witnesses(sample) = unique([sample.before,sample.event,sample.site.event,sample.motion_event])

function scoped_admission_value(variable, signature, facts, action)
    return (signature, variable == :signature ? 0 : progress_value(variable,facts,action))
end

function fit_scoped_admission(samples)
    outcomes = Bool[sample.outcome != :blocked for sample in samples]
    witnesses = [unique([admission_witnesses(sample);progress_witnesses(sample)]) for sample in samples]
    signatures = [contact_signature(sample.context,sample.site.value) for sample in samples]
    models = Pair{Symbol,FiniteRelation{Tuple{Int,Int},Bool}}[]
    for variable in (:signature,PROGRESS_VARIABLES...)
        values = [scoped_admission_value(variable,signature,sample.facts,sample.action)
            for (signature,sample) in zip(signatures,samples)]
        relation = empirical_relation(values,outcomes,witnesses)
        isnothing(relation) && continue
        push!(models,variable=>relation)
        variable == :signature && break
    end
    return models,sort!(unique!(reduce(vcat,witnesses;init=String[])))
end

function fit_contact_guards(samples)
    examples = Dict{Tuple{Int,Bool},ContactSample}()
    # Distinct sites can be observed during one intervention. Each occurrence
    # retains its alternative complete sets of witnesses under one event.
    occurrence_proofs = Dict{Tuple{Int,Bool,String,Pixel,Int},Set{Tuple{Vararg{String}}}}()
    identities=Dict{keytype(occurrence_proofs),Union{Nothing,String}}()
    for sample in samples
        key = (contact_signature(sample.context,sample.site.value),sample.outcome != :blocked)
        get!(examples,key,sample)
        occurrence = (key...,sample.event,sample.point,sample.action)
        identity=contact_identity(sample)
        get!(identities,occurrence,identity)==identity || (identities[occurrence]=nothing)
        proofs = get!(Set{Tuple{Vararg{String}}},occurrence_proofs,occurrence)
        push!(proofs,Tuple(sort!(admission_witnesses(sample))))
    end
    rules = filter(CONTACT_GUARDS) do guard
        all(contact_accepts(guard,signature) == allowed for (signature,allowed) in keys(examples))
    end
    reads = sort!(unique!(String[ref for alternatives in values(occurrence_proofs)
        for proof in alternatives for ref in proof]))
    judgments = map(0:(1<<length(CONTACT_COMPARISONS))-1) do signature
        (isempty(examples) || isempty(rules)) && return :unknown
        votes = count(rule->contact_accepts(rule,signature),rules)
        return votes == 0 ? :blocked : votes == length(rules) ? :admitted : :unknown
    end
    scope_samples = isempty(rules) ? samples : ContactSample[]
    scoped, scope_reads = isempty(scope_samples) ?
        (Pair{Symbol,FiniteRelation{Tuple{Int,Int},Bool}}[],String[]) : fit_scoped_admission(scope_samples)
    return (;rules,reads=sort!(unique!([reads;scope_reads])),examples,judgments,
        scoped,scope_samples,scope_reads,occurrence_proofs,identities)
end

function contact_judgment(fitted, signature, facts=nothing, action=0)
    if isempty(fitted.scoped) || isnothing(facts)
        return fitted.judgments[signature+1]
    end
    votes = [empirical_successor(relation,scoped_admission_value(variable,signature,facts,action))
        for (variable,relation) in fitted.scoped]
    (any(isnothing,votes) || !allequal(votes)) && return :unknown
    return first(votes) ? :admitted : :blocked
end

function contact_conditions(fitted, signature, facts, action)
    judgment = contact_judgment(fitted,signature,facts,action)
    return (;judgment,signature,
        rules=[(;same=[key for (i,key) in enumerate(CONTACT_COMPARISONS) if !iszero(rule.same & (1<<(i-1)))],
            different=[key for (i,key) in enumerate(CONTACT_COMPARISONS) if !iszero(rule.different & (1<<(i-1)))])
            for rule in fitted.rules],
        sample_events=sort!(unique!([k[3] for k in keys(fitted.occurrence_proofs)])),
        occurrences=[(signature=k[1],admitted=k[2],event=k[3],point=k[4],action=k[5],binding=fitted.identities[k],
            proofs=sort!(collect(fitted.occurrence_proofs[k]))) for k in sort!(collect(keys(fitted.occurrence_proofs)))],
        scope_events=[sample.event for sample in fitted.scope_samples],
        scope_rules=[(variable=variable,rows=sort!(collect(keys(relation.evidence))))
            for (variable,relation) in fitted.scoped],reads=fitted.reads)
end

function contact_observed(samples, level, point, context, value; facts=nothing, action=0,session=nothing,role=nothing,site=nothing,field=nothing)
    return any(samples) do sample
        !isnothing(session) && sample.session==session && sample.level==level && sample.point==point &&
            sample.action==action && sample.context==context && sample.site.value==value &&
            sample.role==role && !isnothing(site) && sample.site.field==site.field && sample.field==field &&
            !isnothing(facts) && sample.facts.previous_action==facts.previous_action &&
            sample.facts.remaining==facts.remaining
    end
end

const PROGRESS_VARIABLES = (:remaining_sites, :action, :previous_action)
const PROGRESS_INDUCTION_VERSION = "progress-anti-unification-v1"

function progress_value(variable, facts, action)
    variable == :remaining_sites && return length(facts.remaining)
    return variable == :action ? action : facts.previous_action
end

progress_value(variables::Tuple, facts, action) =
    Tuple(progress_value(variable,facts,action) for variable in variables)
uses_progress_history(variable::Symbol) = variable == :previous_action
uses_progress_history(variables::Tuple) = :previous_action in variables

function progress_witnesses(sample)
    return unique([sample.before;sample.event;sample.facts.domain_reads;
        [site.event for (_,site) in sample.facts.remaining]])
end

function joint_progress_values(variables, entries, witnesses)
    refs = unique(reduce(vcat,witnesses;init=String[]))
    scope = RelationScope("completed-attempts",last(entries).before,"advancement","public","before")
    evaluation = RelationEvaluation(scope,Dict(ref=>i for (i,ref) in enumerate(refs)),length(refs)+1)
    # Multiple role hypotheses in one command share the public event but
    # may have different inputs. Join both the event and its local occurrence.
    header = [("EventRef","before"),("Integer","before"),("Integer","before")]
    function atom(variable)
        rows = [(s.event,i,progress_value(variable,s.facts,s.action)) for (i,s) in enumerate(entries)]
        return observe_relation!(evaluation,string(variable),header,rows;
            event_reads=refs,domain_complete=false)
    end
    joined = atom(first(variables))
    for variable in Base.tail(variables)
        n = length(joined.columns)
        joined = exact_relation_join(evaluation,joined,atom(variable),Dict(
            "shared"=>[(0,0),(1,1)],"output"=>[0:n-1;n+2],"distinct"=>Tuple{Int,Int}[]))
    end
    by_occurrence = Dict((r[1],r[2])=>r[3:end] for r in keys(joined.rows))
    return [by_occurrence[(s.event,i)] for (i,s) in enumerate(entries)]
end

progress_inputs(facts,action) = NamedTuple{PROGRESS_VARIABLES}(progress_value(PROGRESS_VARIABLES,facts,action))

# Keep the positive substitutions. Equal command roles may share a parameter,
# but a site count is never unified with an action merely because integers agree.
function progress_template(cases,fields)
    positives = findall(c->c.answer,cases)
    constants, parameters = NamedTuple[], Symbol[]
    slots = NamedTuple[]
    for name in fields
        isempty(positives) && break
        values = [cases[i].inputs[name] for i in positives]
        if allequal(values)
            push!(constants,(field=String(name),value=first(values)))
        else
            slot = findfirst(parameters) do key
                (key == :remaining_sites) == (name == :remaining_sites) &&
                    all(cases[i].inputs[key] == cases[i].inputs[name] for i in positives)
            end
            if isnothing(slot)
                push!(parameters,name)
                slot = length(parameters)
            end
            push!(slots,(field=String(name),slot=slot))
        end
    end
    instances = [(;occurrence=i,event=cases[i].event,
        arguments=[cases[i].inputs[key] for key in parameters]) for i in positives]
    return (;constants,slots,instances)
end

"""Fit every inclusion-minimal finite predictor over the public pre-command columns.

A projection collision is a positive and negative agreeing on all retained
columns. This gives an omission witness for every indispensable column without
materializing the quadratic product of observed contacts. Missing combinations
stay unknown. Contrasts across commands are predictive evidence only.
"""
function induce_progress_rules(cases;fields=PROGRESS_VARIABLES)
    !isempty(fields) && allunique(fields) && all(in(PROGRESS_VARIABLES),fields) ||
        throw(ArgumentError("Unknown or duplicate progress input"))
    all(c->c.answer isa Bool && c.event isa String &&
        all(f->haskey(c.inputs,f) && c.inputs[f] isa Int,fields),cases) ||
        throw(ArgumentError("Incomplete progress observation"))
    template = progress_template(cases,fields)
    samples = unique(String[c.event for c in cases])
    rules, explanations = NamedTuple[], NamedTuple[]
    collisions = Dict{Int,NamedTuple}()
    full = (1<<length(fields))-1
    status = !any(c->c.answer,cases) ? "no_progress" :
        all(c->c.answer,cases) ? "no_contrast" : "covered"
    if status == "covered"
        for mask in sort!(collect(0:full);by=count_ones)
            indices = [i for i in eachindex(fields) if !iszero(mask & (1<<(i-1)))]
            omissions = [mask ⊻ (1<<(i-1)) for i in indices]
            # A separating proper subset makes this projection redundant.
            all(haskey(collisions,m) for m in omissions) || continue
            selected = Tuple(fields[i] for i in indices)
            table, by_command = Dict{Tuple,Int}(), Dict{Tuple,Int}()
            for (i,row) in enumerate(cases)
                key = Tuple(row.inputs[f] for f in selected)
                j = get!(table,key,i)
                if :action in fields
                    same = get!(by_command,(key,row.inputs.action),i)
                    cases[same].answer != row.answer && (j=same)
                end
                cases[j].answer == row.answer && continue
                p,n = row.answer ? (i,j) : (j,i)
                same_action = :action in fields ? cases[p].inputs.action == cases[n].inputs.action : nothing
                haskey(collisions,mask) && same_action !== true && continue
                collisions[mask] = (positive=cases[p].event,negative=cases[n].event,
                    positive_occurrence=p,negative_occurrence=n,same_action=same_action)
                # Prefer an omission witness at the same command if one exists.
                same_action !== false && break
            end
            haskey(collisions,mask) && continue
            variable = length(selected)==1 ? only(selected) : selected
            rows = sort!([(length(k)==1 ? only(k) : k,cases[i].answer) for (k,i) in table])
            deletions = [merge((field=String(f),),collisions[m]) for (f,m) in zip(selected,omissions)]
            push!(rules,(;variable,rows))
            push!(explanations,(fields=String.(selected),deletions=deletions))
        end
        isempty(rules) && (status="unseparated")
    end
    induction = (;version=PROGRESS_INDUCTION_VERSION,fields=String.(fields),status,
        template,explanations,conflict=get(collisions,full,nothing))
    return (;rules,samples,induction)
end

function progress_forecast(rules,inputs)
    predictions = map(rules) do rule
        variable = rule.variable
        key = variable isa Tuple ? Tuple(inputs[f] for f in variable) : inputs[variable]
        i = findfirst(row->first(row)==key,rule.rows)
        return isnothing(i) ? :unknown : last(rule.rows[i]) ? :progress : :enter_only
    end
    judgment = !isempty(predictions) && allequal(predictions) ? first(predictions) : :unknown
    return (;judgment,predictions)
end

function fit_progress_relations(samples;domain=CONTACT_DOMAIN)
    # A blocked move answers the admission question. An actual entry can
    # distinguish advancement from completing only an intermediate step.
    entries = filter(samples) do sample
        sample.outcome in (:entered,:progress) && (sample.point,sample.site) in sample.facts.remaining &&
            sample.facts.domain_version == domain && sample.action in 1:5
    end
    outcomes = Bool[sample.outcome == :progress for sample in entries]
    models = Pair{Any,FiniteRelation}[]
    witnesses = progress_witnesses.(entries)
    reads = sort!(unique!(reduce(vcat,witnesses;init=String[])))
    induced = induce_progress_rules([(;event=s.event,inputs=progress_inputs(s.facts,s.action),
        answer=outcomes[i]) for (i,s) in enumerate(entries)])
    for rule in induced.rules
        variable = rule.variable
        values = variable isa Tuple ? joint_progress_values(variable,entries,witnesses) :
            [progress_value(variable,sample.facts,sample.action) for sample in entries]
        relation = empirical_relation(values,outcomes,witnesses)
        !isnothing(relation) && sort!(collect(keys(relation.evidence))) == rule.rows ||
            error("Progress projection lost the binding of a public observation")
        push!(models,variable=>relation)
    end
    rules = induced.rules
    model = isempty(models) ? nothing : "progress-" * semantic_hash(
        [domain,[[row.variable isa Tuple ? string.(row.variable) : string(row.variable),row.rows]
            for row in rules]])
    return (;models,rules,model,domain,reads,induced.samples,induced.induction)
end

function progress_conditions(fit, facts, action)
    results = [empirical_successor(relation,progress_value(variable,facts,action))
        for (variable,relation) in fit.models]
    verdict = if fit.domain != facts.domain_version || action ∉ 1:5 ||
            isempty(results) || any(isnothing,results) || !allequal(results)
        :unknown
    else
        first(results) ? :progress : :enter_only
    end
    return (judgment=verdict,facts,action,model=fit.model,rules=fit.rules,induction=fit.induction,
        sample_events=fit.samples,reads=unique([fit.reads;facts.domain_reads;
            [site.event for (_,site) in facts.remaining]]))
end
