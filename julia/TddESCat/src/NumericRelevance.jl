# The selection is local to one numerical grammar. Knowledge, typed effect
# ports and transition experiments retain every original definition.
const NUMERIC_RELEVANCE = Base.ScopedValues.ScopedValue(false)

# bound_numeric_state reads an integer by exact shape_template equality.
# Equal templates therefore denote one observable on *every* frame. Equal
# counts in past frames alone never authorize this reduction. Keep the first
# owner already used by the frontier and never inherit another owner's proof.
function additional_numeric_roles(existing,language)
    additions=Dict{String,NamedTuple}()
    isnothing(language) && return additions
    templates=Set{MotionShape}()
    for role in values(existing)
        hasproperty(role,:template) && !isempty(role.template) && push!(templates,role.template)
    end
    for name in sort!(collect(keys(language)))
        role=language[name]
        if haskey(existing,name)
            get(existing[name],:template,nothing)==get(role,:template,nothing) ||
                error("A numeric role changed its shape without a revision")
            continue
        end
        if hasproperty(role,:template) && !isempty(role.template)
            role.template in templates && continue
            push!(templates,role.template)
        end
        additions[name]=role
    end
    return additions
end

function needs_numeric_roles(f,language)
    isempty(language) && return false
    NUMERIC_RELEVANCE[] && return !isempty(additional_numeric_roles(f.role_language,language))
    return length(f.role_language)<length(language)
end

# A predicate must have a readable contrast. Missing values are not zero.
# On its first contrast, register *both* sides in deterministic order, so
# an earlier zero can become the necessary condition of a new explanation.
function extend_contrasting_literals!(f,features)
    present=Set(f.literals)
    for (name,value) in sort!(collect(features);by=first)
        (name,value) in present && continue
        previous=Int[]
        for event in f.order
            prior=get(f.rows[event].state.features,name,nothing)
            isnothing(prior) || prior==value || prior in previous || push!(previous,prior)
        end
        isempty(previous) && continue
        for v in previous
            (name,v) in present || push!(f.literals,(name,v))
        end
        push!(f.literals,(name,value))
    end
end
