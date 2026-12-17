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
# Derived and deliberately absent from checkpoints. The frontier is the
# single writer. A same-event correction invalidates even absent entries.
# Only uniform columns need a witness. Rebuild once on copy or restore.
mutable struct ContrastIndex
    through::Int
    uniform::Dict{String,Int}
    seen::Set{NumericAtom}
end
const CONTRAST_INDEX=WeakKeyDict{ScalarFrontier,ContrastIndex}()

function extend_contrasting_literals!(f,features;corrected=false)
    index=get(CONTRAST_INDEX,f,nothing)
    if corrected || isnothing(index) || index.through!=length(f.order)-1 || length(index.seen)!=length(f.literals)
        uniform=Dict{String,Int}()
        for event in f.order
            for (name,value) in f.rows[event].state.features
                get!(uniform,name,value)
            end
        end
        index=ContrastIndex(0,uniform,Set(f.literals))
        CONTRAST_INDEX[f]=index
        count_work!("contrast_rows_indexed",length(f.order))
    else
        count_work!("contrast_rows_indexed")
    end
    index.through=length(f.order)
    for (name,value) in sort!(collect(features);by=first)
        atom=(name,value)
        atom in index.seen && continue
        witness=get!(index.uniform,name,value)
        witness==value && !corrected && continue
        # A corrected row can introduce a value ahead of an older witness.
        if corrected && witness==value
            for e in f.order
                v=get(f.rows[e].state.features,name,nothing)
                isnothing(v) || v==value || (witness=v;break)
            end
            witness==value && continue
        end
        prior=(name,witness)
        for a in (prior,atom)
            a in index.seen && continue
            push!(f.literals,a)
            push!(index.seen,a)
        end
    end
end

# Only integer equalities on a single state use this gate. A false or unknown
# guard cannot produce a positive witness. No negative observation is removed.
function positive_numeric_guard(literals,mask)
    selected=NumericAtom[]
    for i in 1:ndigits(mask,base=2)
        isodd(mask>>(i-1)) || continue
        atom=literals[i]
        pos=findfirst(a->first(a)==first(atom),selected)
        if isnothing(pos)
            push!(selected,atom)
        elseif selected[pos]!=atom
            return nothing
        end
    end
    return Tuple(selected)
end

# When a training domain has a single input, a newly reached pure unbound
# expression with the same image shares the identity program's old verdicts.
# Recheck all guards and retain a separate answer map. The first *different*
# input will be predicted before it is observed and can refute the new term.
function seed_uniform_history!(f,term,source,batch,seeds)
    isempty(term.ports) && !iszero(term.code) && length(f.order)>1 || return
    identity=get(f.claims,(ScalarProgram(0),()),nothing)
    isnothing(identity) && return
    length(identity.answers)==length(f.order) && :counterexample in values(identity.answers) &&
        :positive in values(identity.answers) || return
    first_input=f.rows[first(f.order)].before
    isnothing(first_input) && return
    all(e->isequal(f.rows[e].before,first_input),f.order) || return
    isequal(scalar_value(term,first_input),first_input) || return
    claim=writable_claim!(f,(term,()),source)
    isempty(claim.answers) || return
    merge!(claim.answers,identity.answers)
    # The accelerated witness only has a new question outside this
    # singleton domain. A paid contrast reopens the term normally.
    f.claims[(term,())]=merge(claim,(;contrast_only=first_input))
    seed_numeric_guards!(f,term;source,batch,seeds)
    count_work!("reopened_uniform_history_terms")
end
