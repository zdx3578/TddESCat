# The selection is local to one numerical grammar. Knowledge, typed effect
# ports and transition experiments retain every original definition.
const NUMERIC_RELEVANCE = Base.ScopedValues.ScopedValue(false)
const NUMERIC_ROLE_DEMAND = Base.ScopedValues.ScopedValue(false)

# A count operand is exactly the number of bound members. A calibrated
# measurement, by contrast, can have one member at any reading. Do not infer
# this identity from two historically equal columns alone. The count reader
# supplies the complete component palette as *operands*, not just features.
function count_member_identity(f,batch=nothing)
    !isnothing(batch) && !isnothing(batch.same_cardinality) && return batch.same_cardinality
    result=!isempty(f.order) && all(f.order) do e
        r=f.rows[e]
        n=r.before
        isnothing(r.capacity) && !isnothing(n) && n>=0 &&
            get(r.state.features,"role-members",nothing)==n &&
            get(r.state.features,"value",nothing)==n &&
            all(k->haskey(r.state.slots,k),COMPONENT_COUNT_FEATURES)
    end
    isnothing(batch) || (batch.same_cardinality=result)
    return result
end

# Only a single literal can be replaced here. The complete vocabulary
# remains available to joint covers, including unreadable contrasts.
function member_alias(f,name,value,batch=nothing)
    NUMERIC_ROLE_DEMAND[] && name=="role-members" && ("value",value) in f.literals &&
        count_member_identity(f,batch)
end

# Normalize the next unbound arithmetic expression before allocating a
# program or answers. Keep the dependence on x even for x-x and x*0:
# a missing input must not turn into a readable constant. Never rewrite
# previously scheduled terms, named operands or a different numeric sort.
function count_program_code(f,code,batch=nothing)
    NUMERIC_ROLE_DEMAND[] && code>1 && count_member_identity(f,batch) || return code
    payload,tag=divrem(code-1,8)
    tag==0 && return code
    z=scalar_constant(0)
    if tag<=2
        payload==z && return z
        tag==2 && iszero(payload) && return big(0)
        if payload>0
            child,op=divrem(payload-1,8)
            op==1 && tag==1 && return child           # -(-t)
            op==1 && tag==2 && iszero(child) && return child
            op==2 && tag==2 && return payload
        end
        return code
    end
    a,b=scalar_children(payload)
    if tag==3
        a==z && return b
        b==z && return a
    elseif tag==4
        b==z && return a
        a==z && return 2+8b
    elseif tag==5
        (a==z && iszero(b) || b==z && iszero(a)) && return scalar_binary(4,big(0),big(0))
    else
        a==b && return a
        if a==z && iszero(b) || b==z && iszero(a)
            return tag==6 ? scalar_binary(4,big(0),big(0)) : big(0)
        end
    end
    return code
end

# An observed nonzero activates the *column*, not three unconditional
# seed programs. Use the target before/after pair to identify exactly which
# candidates can have a positive witness. A zero on a different row can be
# that witness: keep the rival for its first later nonzero counterexample.
# Missing observations are never substituted by zeros.
function role_seed_mask(r,name)
    x,y=r.before,r.after
    n=get(r.state.slots,name,nothing)
    (isnothing(x) || isnothing(y) || isnothing(n)) && return 0
    # Readings are machine integers. Compare differences in the wider sort.
    delta=widen(y)-widen(x)
    return Int(n==y) | (Int(n==delta)<<1) | (Int(n == -delta)<<2)
end

function wake_role_seeds!(f,row,new_slots)
    emitted=strong=zero=first_held=0
    for name in f.slots
        haskey(f.role_language,name) || continue
        mask=role_seed_mask(row,name)
        first=name in new_slots
        if first
            for e in f.order
                mask==7 && break
                mask |= role_seed_mask(f.rows[e],name)
            end
            first_held+=3-count_ones(mask)
        end
        iszero(mask) && continue
        for (bit,code) in ((1,0),(2,4),(4,5))
            iszero(mask & bit) && continue
            term=ScalarProgram(big(code),bit==1 ? (name,) : ("",name))
            prior=get(f.claims,(term,()),nothing)
            !isnothing(prior) && length(prior.answers)==length(f.order) && continue
            remember_term!(f,term;immediate=true)
            emitted+=1
            if any(e->begin
                    old=f.rows[e]
                    !iszero(role_seed_mask(old,name) & bit) && old.state.slots[name]!=0
                end,f.order)
                strong+=1
            else
                zero+=1
            end
        end
    end
    count_work!("numeric_role_seeds_considered",3length(new_slots))
    count_work!("numeric_role_seeds_deferred",first_held)
    count_work!("numeric_role_seeds_nonzero",strong)
    count_work!("numeric_role_seeds_zero_contrast",zero)
    return emitted
end

# The shared vocabulary also holds partitions. Their output is a set of
# member offsets in a parent support. Counting complete components with
# the same outline would silently replace that question with another one.
# A scalar may consume only the published pre-action support definition.
function numeric_role_definition(name,role)
    (hasproperty(role,:members) || startswith(name,"partition-role/")) && return false
    parent=get(role,:parent,nothing)
    port=get(role,:port,nothing)
    return parent isa AbstractString && !isempty(parent) && strict_integer(port) && port>0 &&
        hasproperty(role,:template) && !isempty(role.template)
end

# bound_numeric_state reads an integer by exact shape_template equality.
# Equal templates therefore denote one observable on *every* frame. Equal
# counts in past frames alone never authorize this reduction. Keep the first
# owner already used by the frontier and never inherit another owner's proof.
function additional_numeric_roles(existing,language;deduplicate=true)
    additions=Dict{String,NamedTuple}()
    isnothing(language) && return additions
    templates=Set{MotionShape}()
    if deduplicate
        for (name,role) in existing
            numeric_role_definition(name,role) && push!(templates,role.template)
        end
    end
    names=deduplicate ? sort!(collect(keys(language))) : keys(language)
    worker=NativeActionCategory.CHANNEL[]
    isnothing(worker) && !isnothing(LIVE_AUTHORITY[]) && error("Missing numeric role solver")
    candidates=String[]
    labels=Int[]
    shapes=Dict{MotionShape,Int}()
    for name in names
        role=language[name]
        numeric_role_definition(name,role) || continue
        if haskey(existing,name)
            role_signature(existing[name])==role_signature(role) ||
                error("A numeric role changed its definition without a revision")
            continue
        end
        if deduplicate && !isnothing(worker)
            id=get!(shapes,role.template,length(shapes)+1)
            push!(labels,role.template in templates ? -id : id)
            push!(candidates,name)
            continue
        elseif deduplicate
            role.template in templates && continue
            push!(templates,role.template)
        end
        additions[name]=role
    end
    if !isempty(labels) && any(>(0),labels)
        buf=IOBuffer()
        println(buf,length(labels))
        println(buf,join(labels,' '))
        ids=NativeActionCategory.exchange(worker,buf,"numeric_roles")
        issorted(ids) && allunique(ids) && all(i->1<=i<=length(labels) && labels[i]>0,ids) ||
            error("Invalid numeric readout owners")
        for i in ids
            name=candidates[i]
            additions[name]=language[name]
        end
    end
    return additions
end

function needs_numeric_roles(f,language)
    isempty(language) && return false
    NUMERIC_RELEVANCE[] && return !isempty(additional_numeric_roles(f.role_language,language))
    return any(numeric_role_definition(name,role) && !haskey(f.role_language,name) for (name,role) in language)
end

# A predicate must have a readable contrast. Missing values are not zero.
# On its first contrast, register *both* sides in deterministic order, so
# an earlier zero can become the necessary condition of a new explanation.
# A column keeps its first readable value and the first subsequent value
# distinct from it. The pair (v,v) is uniform. A correction at any position
# needs at most these two witnesses to reproduce an ordered history scan.
# This index belongs to one detached frontier and never enters a checkpoint.
mutable struct ContrastIndex
    through::Int
    witnesses::Dict{String,Tuple{Int,Int}}
    seen::Set{NumericAtom}
end
const CONTRAST_INDEX=WeakKeyDict{ScalarFrontier,ContrastIndex}()

function index_contrast_row!(columns,features)
    for (name,value) in features
        a,b=get!(columns,name,(value,value))
        a==b && a!=value && (columns[name]=(a,value))
    end
    length(features)
end

function reindex_contrast_column!(columns,f,name)
    first_value=nothing
    probes=0
    for event in f.order
        probes+=1
        value=get(f.rows[event].state.features,name,nothing)
        isnothing(value) && continue
        if isnothing(first_value)
            first_value=value
        elseif value!=first_value
            columns[name]=(first_value,value)
            return probes
        end
    end
    if isnothing(first_value)
        delete!(columns,name)
    else
        columns[name]=(first_value,first_value)
    end
    probes
end

# A missing feature and an observed zero are different. A newly readable
# uniform column cannot lose a previous witness. Replacement or deletion can
# move either witness, so revisit that column in the original event order.
function revise_contrasts!(columns,f,previous,features)
    changed=probes=0
    for name in keys(previous)
        haskey(features,name) && continue
        changed+=1
        probes+=reindex_contrast_column!(columns,f,name)
    end
    for (name,value) in features
        old=get(previous,name,nothing)
        old==value && continue
        changed+=1
        if isnothing(old) && get!(columns,name,(value,value))==(value,value)
            continue
        end
        probes+=reindex_contrast_column!(columns,f,name)
    end
    count_work!("contrast_revision_columns",changed)
    count_work!("contrast_revision_probes",probes)
    count_work!("contrast_revision_fields",length(previous)+length(features))
end

function extend_contrasting_literals!(f,features;corrected=false,previous=nothing)
    index=get(CONTRAST_INDEX,f,nothing)
    if isnothing(index) || index.through!=length(f.order)-Int(!corrected) ||
            length(index.seen)!=length(f.literals) || (corrected && isnothing(previous))
        columns=Dict{String,Tuple{Int,Int}}()
        fields=0
        for event in f.order
            fields+=index_contrast_row!(columns,f.rows[event].state.features)
        end
        index=ContrastIndex(0,columns,Set(f.literals))
        CONTRAST_INDEX[f]=index
        count_work!("contrast_rows_indexed",length(f.order))
        count_work!("contrast_fields_indexed",fields)
    elseif corrected
        revise_contrasts!(index.witnesses,f,previous,features)
        count_work!("contrast_rows_indexed")
    else
        fields=index_contrast_row!(index.witnesses,features)
        count_work!("contrast_rows_indexed")
        count_work!("contrast_fields_indexed",fields)
    end
    index.through=length(f.order)
    # Only new contrasts need ordering. Witness then current value is the
    # grammar order, even if the correction is earlier than its witness.
    fresh=NumericAtom[]
    for (name,value) in features
        (name,value) in index.seen && continue
        a,b=index.witnesses[name]
        (a!=value || (corrected && b!=value)) && push!(fresh,(name,value))
    end
    sort!(fresh;by=first)
    for atom in fresh
        name,value=atom
        a,b=index.witnesses[name]
        prior=(name,a==value ? b : a)
        for literal in (prior,atom)
            in!(literal,index.seen) || push!(f.literals,literal)
        end
    end
    nothing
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
