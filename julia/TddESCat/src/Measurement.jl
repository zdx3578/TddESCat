"""An integer expression over one public input, with a bounded measurement codomain."""
struct ScalarEffect
    coefficient::Int
    offset::Int
end

scalar_value(e::ScalarEffect,x) = big(e.coefficient)*x + e.offset

"""Natural-number coding of typed integer expressions, enumerated by finite bit length.
Tags encode the input, signed constants, unary absolute value/negation and binary
+, -, *, min and max. Both children have a smaller code than their parent.
"""
struct ScalarProgram
    code::BigInt
    # The ith occurrence of the input reads this named, same-unit operand.
    # Empty names refer to the primary input. Missing bindings stay unknown.
    ports::Tuple{Vararg{String}}
end
ScalarProgram(code::Integer) = ScalarProgram(big(code),())
Base.:(==)(a::ScalarProgram,b::ScalarProgram) = a.code == b.code && a.ports == b.ports
Base.isequal(a::ScalarProgram,b::ScalarProgram) = a == b
# Fold the same two tuple fields without constructing an abstract tuple
# for each claim lookup. Keep the original key hash and dictionary order.
Base.hash(p::ScalarProgram,h::UInt) = hash(p.code,hash(p.ports,hash((),h)))

function scalar_children(payload)
    diagonal = (isqrt(8payload+1)-1)÷2
    second = payload - diagonal*(diagonal+1)÷2
    return diagonal-second,second
end

# For a nonnegative code fitting Int, the largest decode payload is
# (typemax(Int)-1)÷8. Both 8payload+1 and the triangle product in
# scalar_children fit Int. This bound concerns only the node descriptors;
# constants, inputs and all arithmetic results keep arbitrary precision.
function scalar_node(program,x,slots,code,port)
    if iszero(code)
        port+=1
        name=port<=length(program.ports) ? program.ports[port] : ""
        value=isempty(name) ? x : slots===() ? nothing : get(slots,name,nothing)
        return (isnothing(value) ? nothing : big(value),port)
    end
    payload,tag=divrem(code-1,8)
    tag==0 && return (big(iseven(payload) ? payload÷2 : -(payload÷2+1)),port)
    if tag<=2
        v,port=scalar_node(program,x,slots,payload,port)
        return (isnothing(v) ? nothing : tag==1 ? -v : abs(v),port)
    end
    left,right=scalar_children(payload)
    a,port=scalar_node(program,x,slots,left,port)
    b,port=scalar_node(program,x,slots,right,port)
    (isnothing(a) || isnothing(b)) && return (nothing,port)
    value=tag==3 ? a+b : tag==4 ? a-b : tag==5 ? a*b : tag==6 ? min(a,b) : max(a,b)
    return (value,port)
end

function scalar_value(program::ScalarProgram,x,slots=())
    code=program.code
    if 0<=code<=typemax(Int)
        return first(scalar_node(program,x,slots,Int(code),0))
    end
    first(scalar_node(program,x,slots,code,0))
end

scalar_constant(n) = 1+8*(n >= 0 ? 2big(n) : -2big(n)-1)
scalar_binary(tag,a,b) = 1+tag+8*((a+b)*(a+b+1)÷2+b)
function inverted_programs(x,y,capacity)
    delta = big(y)-x
    xcode = big(0)
    codes = BigInt[delta==0 ? xcode : scalar_binary(3,xcode,scalar_constant(delta)),
        scalar_constant(y),scalar_binary(4,scalar_constant(big(y)+x),xcode)]
    # Saturation is itself a program in the same grammar. Only a bound
    # carried by the reading definition licenses a clipped expression.
    if !isnothing(capacity) && (y==0 || y==capacity)
        for code in copy(codes)
            push!(codes,scalar_binary(6,scalar_constant(capacity),
                scalar_binary(7,scalar_constant(0),code)))
        end
    end
    return ScalarProgram.(unique(codes))
end

const NumericAtom = Tuple{String,Int}
const ScalarClaimKey = Tuple{ScalarProgram,Tuple{Vararg{NumericAtom}}}
const NUMERIC_GUARD_COVER = Base.ScopedValues.ScopedValue(false)
const COUNT_EXPRESSION_READS = Base.ScopedValues.ScopedValue(false)
numeric_state(x) = (;slots=Dict{String,Int}(),features=isnothing(x) ? Dict{String,Int}() : Dict("value"=>x))

const COMPONENT_COUNT_FEATURES = ["component-count/color/$color" for color in 0:15]
const RECTANGLE_COUNT_FEATURES = ["rectangles/color/$color" for color in 0:15]

color_count_feature(name) = name in COMPONENT_COUNT_FEATURES || name in RECTANGLE_COUNT_FEATURES

# Source identity and the output are never available in this dictionary.
function scalar_guard(guard,state)
    uncertain = false
    for (name,expected) in guard
        value = get(state.features,name,nothing)
        isnothing(value) ? (uncertain=true) : value != expected && return disproven
    end
    return uncertain ? unknown_truth : proven
end

# Keep one mutable answer per hypothesis. Only an exact copy (or two
# references to the same private checkpoint image) may share storage.
# Entries contain immutable event strings and verdict symbols. Readers
# iterate in the original dictionary order, including after a split.
mutable struct NumericHistory <: AbstractDict{String,Symbol}
    entries::Dict{String,Symbol}
    shared::Bool
end
NumericHistory()=NumericHistory(Dict{String,Symbol}(),false)
const ScalarAnswerMap=Union{Dict{String,Symbol},NumericHistory}
Base.length(h::NumericHistory)=length(h.entries)
Base.iterate(h::NumericHistory)=iterate(h.entries)
Base.iterate(h::NumericHistory,i)=iterate(h.entries,i)
Base.getindex(h::NumericHistory,k)=h.entries[k]
Base.haskey(h::NumericHistory,k)=haskey(h.entries,k)
Base.get(h::NumericHistory,k,v)=get(h.entries,k,v)
Base.get(f::Union{Function,Type},h::NumericHistory,k)=get(f,h.entries,k)
function Base.copy(h::NumericHistory)
    h.shared=true
    NumericHistory(h.entries,true)
end
function writable_history!(h)
    if h.shared
        h.entries=copy(h.entries)
        h.shared=false
    end
    h.entries
end
function Base.setindex!(h::NumericHistory,v,k)
    writable_history!(h)[k]=v
    h
end
function Base.delete!(h::NumericHistory,k)
    haskey(h,k) && delete!(writable_history!(h),k)
    h
end
function Base.empty!(h::NumericHistory)
    empty!(writable_history!(h))
    h
end

# A single observation extends an entire family of identical histories.
# The guard and verdict are always decided separately. Share only the
# new column for an identical old image and verdict, within this event.
# Independent seeds can produce the exact same sequence of verdicts through
# different paths. Group only read-only sources during one event. Keep the
# ordered dictionary image as well as every event and verdict. Dictionaries
# with a different insertion layout could diverge on a later append.
struct NumericSourceImage
    entries::Dict{String,Symbol}
end

function Base.hash(image::NumericSourceImage,h::UInt)
    # Verdict sequence only narrows the candidates. Check all events in isequal.
    for v in values(image.entries)
        h=hash(v,h)
    end
    h
end

function Base.isequal(x::NumericSourceImage,y::NumericSourceImage)
    a,b=x.entries,y.entries
    a===b && return true
    length(a)==length(b) || return false
    # Dict.copy preserves these fields in the pinned Julia runtime. If a
    # future runtime changes the representation, retain identity reuse only.
    @static if all(k->hasfield(Dict{String,Symbol},k),(:slots,:maxprobe,:ndel))
        a.maxprobe==b.maxprobe && a.ndel==b.ndel && a.slots==b.slots || return false
        return all(left==right for (left,right) in zip(a,b))
    else
        return false
    end
end

# Extension outcomes form a very short list, usually just one outcome.
# Storing an entire second hash table per source would dominate small rows.
mutable struct NumericExtensionBranch
    verdict::Symbol
    entries::Dict{String,Symbol}
    other::Union{Nothing,NumericExtensionBranch}
end

function numeric_extension(original,event,answer)
    updated=copy(original)
    updated[event]=answer
    NumericExtensionBranch(answer,updated,nothing)
end

struct NumericExtensions
    event::String
    branches::IdDict{Dict{String,Symbol},NumericExtensionBranch}
    images::Dict{NumericSourceImage,NumericExtensionBranch}
end
NumericExtensions(event)=NumericExtensions(event,IdDict(),Dict())

function record_numeric_verdict!(extensions,h,event,answer)
    if h isa NumericHistory && h.shared && !isnothing(extensions)
        event==extensions.event || error("Unrelated numeric observation")
        get(h,event,nothing)===answer && return
        original=h.entries
        branch=get!(extensions.branches,original) do
            get!(extensions.images,NumericSourceImage(original)) do
                numeric_extension(original,event,answer)
            end
        end
        while branch.verdict!==answer
            isnothing(branch.other) && (branch.other=numeric_extension(original,event,answer))
            branch=branch.other
        end
        h.entries=branch.entries
    else
        h[event]=answer
    end
    nothing
end

mutable struct ScalarFrontier
    next_code::BigInt
    observations::Dict{String,Tuple{Int,Int}}
    compatible::Set{BigInt}
    excluded::Dict{BigInt,String}
    rows::Dict{String,NamedTuple}
    order::Vector{String}
    terms::Vector{ScalarProgram}
    literals::Vector{NumericAtom}
    slots::Vector{String}
    claims::Dict{Tuple,NamedTuple}
    work::Vector{Tuple}
    cursor::BigInt
    grammar_cursor::BigInt
    grammar_revision::Int
    role_language::Dict{String,NamedTuple}
end
ScalarFrontier(next,observations,compatible,excluded) = ScalarFrontier(next,observations,compatible,excluded,
    Dict(),String[],ScalarProgram[],NumericAtom[],String[],Dict(),Tuple[],0,0,1,Dict())
ScalarFrontier() = ScalarFrontier(0,Dict(),Set(),Dict())

function numeric_verdict(term,guard,row)
    g = scalar_guard(guard,row.state)
    g == disproven && return :outside
    (g == unknown_truth || isnothing(row.before) || isnothing(row.after)) && return :unresolved
    v = scalar_value(term,row.before,row.state.slots)
    return isnothing(v) ? :unresolved : v==row.after ? :positive : :counterexample
end

function assess_numeric_row!(claim,term,guard,event,row)
    answer = numeric_verdict(term,guard,row)
    claim.answers[event] = answer
end

function writable_claim!(frontier,key,source)
    claim = frontier.claims[key]
    if !isnothing(source) && haskey(source.claims,key) && source.claims[key].answers===claim.answers
        claim = merge(claim,(answers=copy(claim.answers),))
        frontier.claims[key] = claim
    end
    return claim
end

# A freshly scheduled guard restricts the unconditional verdict column.
# Only the ordered event/value image is common. Each program and guard
# owns a separately writable handle; an old or partial claim keeps its
# own assessment order. This table lives for one discovery batch.
struct GuardImages
    order::Vector{String}
    scratch::Vector{Symbol}
    columns::Dict{Vector{Symbol},Dict{String,Symbol}}
end
GuardImages(f)=GuardImages(copy(f.order),Vector{Symbol}(undef,length(f.order)),Dict())

function initial_guard_history!(f,term,guard,batch)
    # Only a fresh, immediate guard with no previously assessed source is
    # an opportunity. Keep counters outside the learned state.
    count_work!("numeric_guard_image_opportunities")
    base=get(f.claims,(term,()),nothing)
    if isnothing(base) || length(base.answers)!=length(f.order)
        count_work!("numeric_guard_image_incomplete")
        return NumericHistory()
    end
    images=batch.images
    if isnothing(images)
        images=batch.images=GuardImages(f)
    end
    images.order==f.order || error("Changed observation order in numeric seed batch")
    values=images.scratch
    avoided=0
    for (i,event) in pairs(f.order)
        verdict=get(base.answers,event,nothing)
        if verdict ∉ (:positive,:counterexample,:unresolved)
            count_work!("numeric_guard_image_invalid_base")
            return NumericHistory()
        end
        row=f.rows[event]
        g=scalar_guard(guard,row.state)
        values[i]=g==disproven ? :outside : g==unknown_truth ? :unresolved : verdict
        # numeric_verdict would skip scalar_value itself for missing data.
        avoided+=g==proven && !isnothing(row.before) && !isnothing(row.after)
    end
    count_work!("numeric_guard_image_rows",length(values))
    count_work!("numeric_guard_image_evaluations_saved",avoided)
    entries=get(images.columns,values,nothing)
    if isnothing(entries)
        count_work!("numeric_guard_image_builds")
        # Insert exactly as assess_numeric_row! would. Pre-sizing a
        # dictionary can change the iteration order of old checkpoints.
        entries=Dict{String,Symbol}()
        for (i,event) in pairs(f.order)
            entries[event]=values[i]
        end
        images.columns[copy(values)]=entries
    else
        count_work!("numeric_guard_image_reuses")
    end
    NumericHistory(entries,true)
end

function schedule_numeric!(frontier,term,guard;immediate=false,source=nothing,cover_only=false,
                           initial_answers=nothing,projection=nothing)
    key=(term,guard)
    # A fresh claim and its independent history only need one insertion.
    claim=get!(frontier.claims,key) do
        answers=if !isnothing(initial_answers)
            copy(initial_answers)
        elseif !isnothing(projection) && immediate && !isempty(guard)
            initial_guard_history!(frontier,term,guard,projection)
        else
            NumericHistory()
        end
        if cover_only
            immediate || error("A numerical cover must check its original rows")
            return (;answers,cover_only)
        end
        push!(frontier.work,key)
        (;answers)
    end
    if !cover_only && get(claim,:cover_only,false)
        # Ordinary syntax eventually reaches the same expression independently.
        claim=frontier.claims[key]=merge(claim,(;cover_only=false))
    end
    if immediate && length(claim.answers)<length(frontier.order)
        isnothing(source) || (claim=writable_claim!(frontier,key,source))
        for event in frontier.order
            haskey(claim.answers,event) || assess_numeric_row!(claim,term,guard,event,frontier.rows[event])
        end
    end
    key
end

"""Construct one sufficient conjunction when no single readable atom
excludes all known conflicts. Preserve every existing singleton alternative."""
function numeric_guard_distinctions(anchor,negative_features,negatives;origin=nothing)
    isempty(negatives) && return NamedTuple[]
    length(negative_features)==length(negatives) || throw(DimensionMismatch("Numerical conflict witnesses"))
    literals=sort!(NumericAtom[(k,v) for (k,v) in anchor if
        all(r->haskey(r,k),negative_features) && any(r->r[k]!=v,negative_features)])
    singleton=filter(literals) do (k,v)
        all(r->r[k]!=v,negative_features)
    end
    proofs=NamedTuple[]
    # All individually sufficient literals have exactly the same one-column
    # incidence matrix over the same ordered negative events. Its proof is
    # read-only. The literal and the expression are still retained separately.
    shared=nothing
    for atoms in (isempty(singleton) ? (literals,) : ([atom] for atom in singleton))
        if isnothing(shared)
            clauses=[BitSet(i for (i,(k,v)) in pairs(atoms) if row[k]!=v) for row in negative_features]
            shared=minimal_distinction_cover(clauses;sources=negatives)
        end
        cover=shared
        cover.status==:covered || continue
        capture_cover_trace!(:numeric_guard,cover;reads=isnothing(origin) ? negatives : [origin;negatives]) do
            length(atoms)>64 ? nothing : [[(v,row[k]) for (k,v) in atoms] for row in negative_features]
        end
        path=length(cover.selected)==1 ? "singleton" : "joint_cover"
        push!(proofs,(;path,literals=atoms,cover=merge(cover,(;status="covered"))))
    end
    return proofs
end

# A batch belongs to one stable set of rows on one frontier. Never carry
# partitions across observation, backfill, or continuation boundaries.
# With every row known, the negative event set determines the positive
# anchors as its complement. Keep each source proof but look up an identical
# guard just once for one expression. The loop only ever creates that same
# key. An earlier rejection (alias or existing mask) remains true throughout.
struct NumericGuardSchedule
    anchors::Vector{Tuple{String,NamedTuple}}
    visits::Vector{Tuple{Int,Int}}
    opportunities::Int
end

# The rows of one batch have a fixed language and a fixed observation order.
# Keep field presence separate from value equality. Missing is not a contrast.
struct NumericGuardIndex
    atoms::Vector{NumericAtom}
    fields::Vector{Int}
    present::Dict{String,BitSet}
    matches::Dict{String,BitSet}
    vocabulary::Set{NumericAtom}
end

function numeric_guard_index(f)
    atoms=NumericAtom[]
    fields=Int[]
    codes=Dict{NumericAtom,Int}()
    ids=Dict{String,Int}()
    present=Dict{String,BitSet}()
    matches=Dict{String,BitSet}()
    for e in f.order
        features=f.rows[e].state.features
        features isa Dict{String,Int} || return nothing
        domain=present[e]=BitSet()
        observed=matches[e]=BitSet()
        for (key,value) in features
            field=get!(ids,key,length(ids)+1)
            push!(domain,field)
            atom=(key,value)
            code=get!(codes,atom) do
                push!(atoms,atom)
                push!(fields,field)
                length(atoms)
            end
            push!(observed,code)
        end
    end
    NumericGuardIndex(atoms,fields,present,matches,Set(f.literals))
end

function numeric_conflicts(index,negatives)
    domain=copy(index.present[first(negatives)])
    matches=BitSet()
    for event in negatives
        intersect!(domain,index.present[event])
        union!(matches,index.matches[event])
    end
    (;index,domain,matches)
end

# An eligible singleton is present in the positive row, defined on every
# negative row and equal on none. Compute this *before* filtering by language.
# Even a singleton outside the language suppresses the joint cover branch.
function numeric_singletons(conflicts,anchor)
    (;index,domain,matches)=conflicts
    remaining=setdiff!(copy(index.matches[anchor]),matches)
    sort!(NumericAtom[index.atoms[i] for i in remaining if index.fields[i] in domain])
end

# All such singletons prove the very same one-column incidence matrix.
# The solver still receives each original negative row in order. Only its
# immutable proof is common. Selection has size one, so it cannot contribute
# a multi-column discovery trace.
function singleton_guard_cover(negatives)
    proof=minimal_distinction_cover(fill(BitSet([1]),length(negatives));sources=negatives)
    proof.status===:covered && proof.selected==[1] || error("Invalid singleton proof")
    freeze_numeric_cover(merge(proof,(status="covered",)))
end

mutable struct NumericPartitionBatch
    eligible::Union{Nothing,Bool}
    schedules::Dict{Vector{String},NumericGuardSchedule}
    same_cardinality::Union{Nothing,Bool}
    images::Union{Nothing,GuardImages}
    index::Union{Nothing,NumericGuardIndex}
    retiring::Bool
end
numeric_partition_batch() = NumericPartitionBatch(nothing,Dict(),nothing,nothing,nothing,false)
Base.length(batch::NumericPartitionBatch) = sum(s->length(s.anchors),values(batch.schedules);init=0)

function numeric_cover_domain(f,batch)
    !isnothing(batch) && !isnothing(batch.eligible) && return batch.eligible
    function eligible()
        isempty(f.order) && return false
        initial=get(f.rows[first(f.order)],:guard_input,nothing)
        isnothing(initial) && return false
        for e in f.order
            row=f.rows[e]
            input=get(row,:guard_input,nothing)
            row.phase==:final && !isnothing(input) && input.instance==initial.instance &&
                all(k->haskey(row.state.features,k),keys(f.role_language)) || return false
        end
        return true
    end
    ok=eligible()
    isnothing(batch) || (batch.eligible=ok)
    return ok
end

# Keep the captured guard local to this comparison. Reusing the loop
# variable while applying the frozen partition would box each alternative.
numeric_mask_order(literals,guard)=length(guard)==1 ? guard : Tuple(x for x in literals if x in guard)

function numeric_guard_schedule(f,negatives,batch=nothing)
    anchors=Tuple{String,NamedTuple}[]
    visits=Tuple{Int,Int}[]
    seen=Set{Tuple}()
    opportunities=0
    features=[f.rows[e].state.features for e in negatives]
    conflicts=if !isnothing(batch) && !isempty(negatives)
        isnothing(batch.index) && (batch.index=numeric_guard_index(f))
        isnothing(batch.index) ? nothing : numeric_conflicts(batch.index,negatives)
    end
    singleton=nothing
    for anchor in f.order
        anchor in negatives && continue
        alternatives=NamedTuple[]
        atoms=isnothing(conflicts) ? nothing : numeric_singletons(conflicts,anchor)
        if isnothing(atoms) || isempty(atoms)
            proofs=numeric_guard_distinctions(f.rows[anchor].state.features,features,negatives;origin=anchor)
            for proof in proofs
                guard=Tuple(proof.literals[proof.cover.selected])
                all(in(f.literals),guard) || continue
                mask_order=numeric_mask_order(f.literals,guard)
                push!(alternatives,(;proof,guard,mask_order))
            end
            partition=freeze_numeric_partition(negatives,alternatives)
        else
            isnothing(singleton) && (singleton=singleton_guard_cover(negatives))
            for atom in atoms
                atom in conflicts.index.vocabulary || continue
                guard=(atom,)
                proof=(path="singleton",literals=FrozenProofColumn{NumericAtom}(guard),cover=singleton)
                push!(alternatives,(;proof,guard,mask_order=guard))
            end
            partition=(;negatives=FrozenProofColumn{String}(negatives),alternatives)
        end
        for (i,alternative) in pairs(alternatives)
            opportunities+=1
            in!(alternative.guard,seen) || push!(visits,(length(anchors)+1,i))
        end
        push!(anchors,(anchor,partition))
    end
    NumericGuardSchedule(anchors,visits,opportunities)
end

function numeric_cover_plan(f,answers,batch)
    length(answers)==length(f.order) && numeric_cover_domain(f,batch) || return
    negatives=String[]
    for event in f.order
        verdict=answers[event]
        verdict===:positive && continue
        verdict===:counterexample || return
        push!(negatives,event)
    end
    (isempty(negatives) || length(negatives)==length(f.order)) && return
    plan=isnothing(batch) ? nothing : get(batch.schedules,negatives,nothing)
    if isnothing(plan)
        plan=numeric_guard_schedule(f,negatives,batch)
        isnothing(batch) || (batch.schedules[negatives]=plan)
        count_work!("numeric_cover_schedules")
    else
        count_work!("numeric_cover_schedule_reuses")
    end
    count_work!("numeric_cover_proof_opportunities",plan.opportunities)
    count_work!("numeric_cover_guard_visits",length(plan.visits))
    return plan
end

function seed_numeric_covers!(f,term,answers;source=nothing,batch=nothing)
    plan=numeric_cover_plan(f,answers,batch)
    isnothing(plan) || apply_numeric_plan!(f,term,plan,source,batch)
    return nothing
end

# A completed refit commonly leaves many one-literal claims with the
# same history layout. A plain or withdrawn claim has no cover to retire
# and no deferred contrast to discharge. All other layouts still pass
# through the original metadata checks, including legacy dictionaries.
const SingleNumericKey=Tuple{ScalarProgram,Tuple{NumericAtom}}
const SingleNumericAnswer=Union{@NamedTuple{answers::NumericHistory},
                                @NamedTuple{answers::NumericHistory,numeric_cover::Nothing}}

# Bind the concrete port tuple once per term. A complete plain history
# still goes through the same anchor, conflict and proof checks as every
# other claim. Do not re-read its abstract port layout for each guard.
function apply_numeric_plan!(f,term,plan,source,batch,ports=term.ports)
    code=nothing
    for (i,j) in plan.visits
        anchor,partition=plan.anchors[i]
        # Most guards have just one literal. Recover that concrete type
        # at the point where the heterogeneous proof list is indexed.
        if partition isa FrozenGuardPartition
            alternative=partition.alternatives[j]
            if alternative isa FrozenSingleGuard
                code=apply_numeric_cover!(f,term,anchor,partition.negatives,alternative,source,batch,code,ports)
                continue
            end
        end
        code=apply_numeric_cover!(f,term,anchor,partition.negatives,partition.alternatives[j],source,batch,code,ports)
    end
end

# Specialize on a single frozen alternative, retaining the selected
# anchor, the ordered conflicts and the original proof columns.
function apply_numeric_cover!(f,term,anchor,negatives,alternative,source,batch,code,ports=term.ports)
    (;proof,guard,mask_order)=alternative
    key=(term,guard)
    claim=get(f.claims,key,nothing)
    if claim isa SingleNumericAnswer && length(claim.answers)>=length(f.order)
        retiring=batch isa NumericPartitionBatch && batch.retiring
        return complete_numeric_cover!(f,term,ports,anchor,negatives,proof,guard,claim,code,retiring)
    end
    if isnothing(claim)
        length(guard)==1 && member_alias(f,only(guard)...,batch) && return code
        mask_order!=guard && haskey(f.claims,(term,mask_order)) && return code
    elseif !isnothing(get(claim,:numeric_cover,nothing))
        return code
    end
    if isnothing(claim) || length(claim.answers)<length(f.order)
        schedule_numeric!(f,term,guard;immediate=true,source,cover_only=true,projection=batch)
        claim=f.claims[key]
    end
    retiring=batch isa NumericPartitionBatch && batch.retiring
    return complete_numeric_cover!(f,term,ports,anchor,negatives,proof,guard,claim,code,retiring)
end

# A claim can come from a legacy dictionary or a shared private history,
# with or without prior proof fields. Dispatch once on the actual claim
# and port tuple after resolving omissions and completing missing rows.
function complete_numeric_cover!(f,term,ports,anchor,negatives,proof,guard,claim,code,retiring=false)
    answers=claim.answers
    answers[anchor]==:positive && all(e->answers[e]==:outside,negatives) ||
        error("Numerical cover did not separate its original conflict")
    if retiring
        # The next new row withdraws every cover before any publication.
        # Keep the key, answer history, guard status and eventual record
        # layout. Only the short-lived presentation of the proof is absent.
        f.claims[(term,guard)]=haskey(claim,:numeric_cover) ? claim : merge(claim,(;numeric_cover=nothing))
        return code
    end
    isnothing(code) && (code=string(term.code))
    expression=(;code,ports,guard)
    # Reuse the frozen proof fields in order. Keep the general
    # expansion for extended proofs so no future witness can be dropped.
    numeric_cover=if proof isa NamedTuple{(:path,:literals,:cover)}
        (;expression,anchor,negatives,proof.path,proof.literals,proof.cover)
    else
        (;expression,anchor,negatives,proof...)
    end
    f.claims[(term,guard)]=merge(claim,(;numeric_cover))
    code
end

"""Freeze each active expression once per port, even if several predicates or
semantics consume it. Do not attach proofs to expressions absent from the vote."""
function frozen_numeric_guard_covers(f,claims,port,instance)
    if isempty(f.order) || get(f.rows[first(f.order)],:guard_input,nothing)===nothing ||
            f.rows[first(f.order)].guard_input.instance!=instance
        return (;version=1,rows=NamedTuple[],proofs=NamedTuple[])
    end
    requested=Set(id.expression for (q,id) in claim_parts(claims) if q.port==port && !isnothing(q.numeric_scope))
    proofs=NamedTuple[]
    for claim in values(f.claims)
        proof=get(claim,:numeric_cover,nothing)
        !isnothing(proof) && proof.expression in requested && push!(proofs,proof)
    end
    sort!(proofs;by=p->(length(p.expression.code),p.expression.code,p.expression.ports,p.expression.guard))
    rows=NamedTuple[]
    if !isempty(proofs)
        for event in f.order
            row=f.rows[event]
            row.guard_input.instance==instance || error("Numerical cover changed its measurement instance")
            push!(rows,(;event,row.before,row.after,row.reads,row.state,row.guard_input.meters))
        end
    end
    return (;version=1,rows,proofs)
end

function remember_term!(f,term;immediate=false)
    term in f.terms || push!(f.terms,term)
    return schedule_numeric!(f,term,();immediate)
end

# On a fixed frontier the guard only reads the row. On a proven row
# numeric_verdict is exactly the unconditional answer, and otherwise it is
# outside or unresolved for every term. Share the discovery and assessment,
# never the mutable dictionaries or the terms' future counterexamples.
const NumericSeed = Tuple{NumericAtom,ScalarAnswerMap}
mutable struct NumericSeedBatch
    patterns::Dict{Vector{Pair{String,Symbol}},Vector{NumericSeed}}
    reuses::Int
    projected::Int
    completed::Int
    partitions::Int
    same_cardinality::Union{Nothing,Bool}
    vocabulary::Union{Nothing,Set{NumericAtom}}
    eligible::Dict{String,Vector{NumericAtom}}
    images::Union{Nothing,GuardImages}
end
NumericSeedBatch()=NumericSeedBatch(Dict(),0,0,0,0,nothing,nothing,Dict(),nothing)

function report_singleton_work!(seeds)
    seeds isa NumericSeedBatch || return
    seeds.completed>0 && count_work!("numeric_completed_singletons",seeds.completed)
    seeds.partitions>0 && count_work!("numeric_partition_singletons",seeds.partitions)
end

# The batch lives only while the observation prefix and language are
# fixed. Terms can disagree about positives and negatives, while sharing
# the same ordered projection of each paid feature row.
function eligible_numeric_atoms(f,event,seeds)
    if !isnothing(seeds)
        row=get(seeds.eligible,event,nothing)
        isnothing(row) || return row
        isnothing(seeds.vocabulary) && (seeds.vocabulary=Set(f.literals))
    end
    domain=isnothing(seeds) ? f.literals : seeds.vocabulary
    atoms=NumericAtom[]
    for (k,v) in f.rows[event].state.features
        atom=(k,v)
        atom in domain && !member_alias(f,k,v,seeds) && push!(atoms,atom)
    end
    sort!(atoms;by=first)
    isnothing(seeds) || (seeds.eligible[event]=atoms)
    return atoms
end

# A completed ordinary seed is already scheduled. A cover-only claim
# still needs its ordinary promotion, and an unfinished claim must read
# its missing rows even if another term has an identical partition.
function issued_singleton!(f,term,atom,source,seeds,initial=nothing)
    guard=(atom,)
    current=get(f.claims,(term,guard),nothing)
    if current isa SingleNumericAnswer && length(current.answers)>=length(f.order)
        seeds.completed+=1
        return current.answers
    elseif isnothing(current)
        isnothing(initial) || (seeds.projected+=1)
    elseif !get(current,:cover_only,false) && length(current.answers)>=length(f.order)
        seeds.completed+=1
        return current.answers
    end
    key=schedule_numeric!(f,term,guard;immediate=true,source,projection=seeds,initial_answers=initial)
    return f.claims[key].answers
end

function seed_singletons!(f,term,claim,source,seeds,plan=nothing)
    keyset=if !isnothing(seeds) && length(claim.answers)==length(f.order) && all(e->haskey(claim.answers,e),f.order)
        # The ordered observation prefix owns witness priority. Reopening a
        # checkpoint can move a colliding answer to a different bucket.
        [e=>claim.answers[e] for e in f.order]
    end
    if !isnothing(keyset)
        cached=get(seeds.patterns,keyset,nothing)
        if !isnothing(cached)
            seeds.reuses+=1
            for (atom,answers) in cached
                issued_singleton!(f,term,atom,source,seeds,answers)
            end
            return
        end
    end
    planned=isnothing(keyset) ? nothing : NumericSeed[]
    # A complete positive/negative partition already visited every
    # sufficient singleton in first-witness order. Keep joint proofs and
    # alias handling separate from the ordinary grammar.
    if !isnothing(plan) && !isnothing(planned)
        seeds.partitions+=1
        for (i,j) in plan.visits
            guard=plan.anchors[i][2].alternatives[j].guard
            guard isa Tuple{NumericAtom} || continue
            atom=only(guard)
            member_alias(f,atom...,seeds) && continue
            answers=issued_singleton!(f,term,atom,source,seeds)
            push!(planned,(atom,answers))
        end
        seeds.patterns[keyset]=planned
        return
    end
    negatives = [f.rows[e].state.features for e in f.order if get(claim.answers,e,nothing)==:counterexample]
    seen=Set{NumericAtom}()
    for event in f.order
        get(claim.answers,event,nothing)==:positive || continue
        for atom in eligible_numeric_atoms(f,event,seeds)
            # The first witness fixes scheduling order. Repeated literals
            # see exactly the same negatives within this expression.
            in!(atom,seen) && continue
            all(features->get(features,atom[1],nothing) !== nothing &&
                features[atom[1]] != atom[2],negatives) || continue
            key=schedule_numeric!(f,term,(atom,);immediate=true,source,projection=seeds)
            isnothing(planned) || push!(planned,(atom,f.claims[key].answers))
        end
    end
    isnothing(planned) || (seeds.patterns[keyset]=planned)
    return
end

# A refit owns one detached frontier. During this call the vocabulary
# only appends, and every observed row is written to every live claim.
# A bit records *only* an already issued, complete ordinary singleton.
# It is not an answer, a vote or a cover. The next observation recomputes
# both sides of each contrast, including changes to previously known rows.
mutable struct RefitSingletons
    owner::ScalarFrontier
    issued::Dict{ScalarProgram,BitSet}
    requested::Int
    scheduled::Int
    boundary::Union{Nothing,String}
end
RefitSingletons(f::ScalarFrontier)=RefitSingletons(f,Dict(),0,0,nothing)

function pending_numeric_retraction(f,run)
    isnothing(run) && return false
    f===run.owner || error("Unowned numeric refit")
    !isnothing(run.boundary) && !haskey(f.rows,run.boundary)
end

function check_numeric_refit(f,run)
    pending_numeric_retraction(f,run) && error("Missing final numeric observation")
    nothing
end

struct RefitAtomRow
    witnesses::Vector{Int}
    excludes::BitSet
end

struct RefitSeedPlan
    producer::ScalarProgram
    order::Vector{Int}
    mask::BitSet
end

# Row projections are never carried across observations. A new term can
# share this slice's ordered plan, even if no other term needs a new claim.
mutable struct RefitSeedBatch
    run::RefitSingletons
    rows::Dict{String,RefitAtomRow}
    plans::Dict{Vector{Symbol},RefitSeedPlan}
    same_cardinality::Union{Nothing,Bool}
    images::Union{Nothing,GuardImages}
end
RefitSeedBatch(run::RefitSingletons)=RefitSeedBatch(run,Dict(),Dict(),nothing,nothing)

function refit_atom_row(f,event,batch)
    get!(batch.rows,event) do
        project_refit_atoms(f,batch,f.rows[event].state.features)
    end
end

function project_refit_atoms(f,batch::RefitSeedBatch,features)
    witnesses=Int[]
    excludes=BitSet()
    for (i,(k,v)) in pairs(f.literals)
        value=get(features,k,nothing)
        isnothing(value) && continue
        if value!=v
            push!(excludes,i)
        elseif !member_alias(f,k,v,batch)
            push!(witnesses,i)
        end
    end
    sort!(witnesses;by=i->first(f.literals[i]))
    RefitAtomRow(witnesses,excludes)
end

function refit_plan(f,term,answers,batch)
    allowed=nothing
    for e in f.order
        get(answers,e,nothing)===:counterexample || continue
        other=refit_atom_row(f,e,batch).excludes
        allowed=isnothing(allowed) ? copy(other) : intersect!(allowed,other)
        isempty(allowed) && return RefitSeedPlan(term,Int[],BitSet())
    end
    order=Int[]
    mask=BitSet()
    for e in f.order
        get(answers,e,nothing)===:positive || continue
        for i in refit_atom_row(f,e,batch).witnesses
            !isnothing(allowed) && i ∉ allowed && continue
            in!(i,mask) || push!(order,i)
        end
        !isnothing(allowed) && length(mask)==length(allowed) && break
    end
    RefitSeedPlan(term,order,mask)
end

# A partial expression can share the fixed row projections, never
# another term's answers. Only recorded positives and counterexamples
# participate. Keep the original first-witness order and the ordinary
# immediate evaluation of each guard, including any missing history.
function seed_partial_refit!(f,term,answers,batch)
    plan=refit_plan(f,term,answers,batch)
    for i in plan.order
        schedule_numeric!(f,term,(f.literals[i],);immediate=true)
    end
    nothing
end

function seed_singletons!(f,term,claim,source,batch::RefitSeedBatch)
    run=batch.run
    f===run.owner && isnothing(source) || error("Unowned numeric refit")
    answers=claim.answers
    length(answers)==length(f.order) || return seed_partial_refit!(f,term,answers,batch)
    key=Vector{Symbol}(undef,length(f.order))
    for (i,e) in pairs(f.order)
        answer=get(answers,e,nothing)
        isnothing(answer) && return seed_partial_refit!(f,term,answers,batch)
        key[i]=answer
    end
    plan=get!(() -> refit_plan(f,term,answers,batch),batch.plans,key)
    isempty(plan.order) && return
    issued=get!(BitSet,run.issued,term)
    run.requested+=length(plan.order)
    issubset(plan.mask,issued) && return
    for i in plan.order
        i in issued && continue
        guard=(f.literals[i],)
        initial_answers=term==plan.producer ? nothing : f.claims[(plan.producer,guard)].answers
        schedule_numeric!(f,term,guard;immediate=true,initial_answers,projection=batch)
        push!(issued,i)
        run.scheduled+=1
    end
    return
end

# An unconditional counterexample may define a narrower scope of the same
# expression. Each positive row can seed its own sufficient condition.
function seed_numeric_guards!(f,term;source=nothing,batch=nothing,seeds=nothing)
    claim = f.claims[(term,())]
    any(==(:counterexample),values(claim.answers)) || return
    if NUMERIC_GUARD_COVER[] && !isnothing(batch) && seeds isa NumericSeedBatch
        plan=numeric_cover_plan(f,claim.answers,batch)
        seed_singletons!(f,term,claim,source,seeds,isnothing(batch.index) ? nothing : plan)
        isnothing(plan) || apply_numeric_plan!(f,term,plan,source,batch)
        return
    end
    seed_singletons!(f,term,claim,source,seeds)
    NUMERIC_GUARD_COVER[] && seed_numeric_covers!(f,term,claim.answers;source,batch)
end

# Each claim can have a different key and proof layout. Specialize the
# row evaluation once on those layouts, using the original guard evaluator.
function observe_numeric_claim!(key,claim,event,row,results,extensions)
    term,guard=key
    g=scalar_guard(guard,row.state)
    answer=g==disproven ? :outside : g==unknown_truth ? :unresolved :
        get!(() -> numeric_verdict(term,(),row),results,term)
    record_numeric_verdict!(extensions,claim.answers,event,answer)
end

function recheck_numeric_claims!(f,corrected,x,event,row)
    results=Dict{ScalarProgram,Symbol}()
    extensions=length(f.claims)>=32 ? NumericExtensions(event) : nothing
    for (key,claim) in f.claims
        if key isa SingleNumericKey && claim isa SingleNumericAnswer
            observe_numeric_claim!(key,claim,event,row,results,extensions)
            continue
        end
        if hasproperty(claim,:contrast_only) && (corrected || (!isnothing(x) && x!=claim.contrast_only))
            f.claims[key]=Base.structdiff(claim,(contrast_only=nothing,))
        end
        observe_numeric_claim!(key,claim,event,row,results,extensions)
    end
end

"""Append one real, domain-aligned measurement. Missing readings remain explicit."""
function observe_numeric!(f,event,x,y,state;capacity=nothing,reads=String[event],phase=:final,
                          guard_input=nothing,refit=nothing)
    row = (;before=x,after=y,state,capacity,phase,reads=unique!(collect(String,reads)))
    isnothing(guard_input) || (row=merge(row,(;guard_input)))
    old = get(f.rows,event,nothing)
    isequal(old,row) && return false
    isnothing(old) && push!(f.order,event)
    f.rows[event] = row
    old_sizes = (length(f.slots),length(f.literals))
    new_role_slots=String[]
    for (name,value) in sort!(collect(state.slots);by=first)
        name in f.slots && continue
        # An unobserved shape cannot yet support an operand. Retain the
        # original rows. Its first nonzero observation activates all three
        # seed programs, assessed against the complete prior history.
        if iszero(value)
            color_count_feature(name) && continue
            NUMERIC_RELEVANCE[] && haskey(f.role_language,name) && continue
        end
        push!(f.slots,name)
        haskey(f.role_language,name) && push!(new_role_slots,name)
    end
    if NUMERIC_RELEVANCE[]
        previous=isnothing(old) || isnothing(refit) ? nothing : old.state.features
        extend_contrasting_literals!(f,state.features;corrected=!isnothing(old),previous)
    else
        for (k,v) in sort!(collect(state.features);by=first)
            if color_count_feature(k) && !any(literal->first(literal)==k,f.literals)
                iszero(v) && continue
                if any(r->get(r.state.features,k,nothing)==0,values(f.rows))
                    push!(f.literals,(k,0))
                end
            end
            (k,v) in f.literals || push!(f.literals,(k,v))
        end
    end
    if old_sizes != (length(f.slots),length(f.literals))
        f.grammar_revision += 1
    end
    # Invalidate the old partitions before changing their answers. An
    # unreadable replacement cannot inherit a cover from the previous row.
    map!(withdraw_numeric_cover,values(f.claims))
    recheck_numeric_claims!(f,!isnothing(old),x,event,row)
    if !isnothing(x) && !isnothing(y)
        for term in inverted_programs(x,y,capacity)
            normalized=count_program_code(f,term.code)
            remember_term!(f,normalized==term.code ? term : ScalarProgram(normalized);immediate=true)
        end
    end
    if NUMERIC_ROLE_DEMAND[]
        wake_role_seeds!(f,row,new_role_slots)
    else
        for name in new_role_slots
            remember_term!(f,ScalarProgram(0,(name,));immediate=true)
            for op in (3,4)
                remember_term!(f,ScalarProgram(scalar_binary(op,big(0),big(0)),("",name));immediate=true)
            end
        end
    end
    batch=NUMERIC_GUARD_COVER[] ? numeric_partition_batch() : nothing
    isnothing(batch) || (batch.retiring=pending_numeric_retraction(f,refit))
    seeds=length(f.terms)<=1 ? nothing : isnothing(refit) ? NumericSeedBatch() : RefitSeedBatch(refit)
    for term in f.terms
        seed_numeric_guards!(f,term;batch,seeds)
    end
    report_singleton_work!(seeds)
    return true
end

function input_occurrences(code)
    iszero(code) && return 1
    payload,tag = divrem(code-1,8)
    tag == 0 && return 0
    tag <= 2 && return input_occurrences(payload)
    a,b = scalar_children(payload)
    return input_occurrences(a)+input_occurrences(b)
end

# Use a prefix-free finite list of operands. The radix is independent of the
# current vocabulary, so appending a new reading can never rename an old term.
function numeric_ports(index,count,slots)
    ports = String[]
    for i in 1:count
        iszero(index) && break
        rest,position = scalar_children(index-1)
        position > length(slots) && return nothing
        push!(ports,iszero(position) ? "" : slots[Int(position)])
        index = rest
    end
    iszero(index) || return nothing
    while !isempty(ports) && isempty(last(ports))
        pop!(ports)
    end
    return Tuple(ports)
end

function compile_scalar_templates!(worker,units)
    isempty(units) && return
    input=IOBuffer()
    println(input,length(units))
    println(input,join(units,' '))
    raw=NativeActionCategory.exchange(worker,input,"integer_expressions",BigInt)
    offset=0
    entries=NativeActionCategory.ScalarTemplate[]
    for u in units
        syntax,mask,width=raw[offset+1:offset+3]
        offset+=3
        d=syntax+mask
        min(syntax,mask)>=0 && d*(d+1)÷2+mask==u && -1<=width<=length(raw)-offset ||
            error("Incorrect integer expression index")
        ports=if width<0
            nothing
        else
            positions=raw[offset+1:offset+Int(width)]
            offset+=Int(width)
            all(>=(0),positions) && (isempty(positions) || !iszero(last(positions))) ||
                error("Noncanonical integer operand")
            positions
        end
        push!(entries,(syntax,mask,ports))
    end
    offset==length(raw) || error("Trailing integer syntax")
    for (unit,entry) in zip(units,entries)
        worker.scalar_templates[unit]=entry
    end
end

# A full diagonal contains 0:d exactly once. For a slice spanning several
# diagonals we need at most two partial ranges and the largest full one.
function prepare_scalar_slice!(worker,cursor,work)
    x,s=scalar_children(cursor)
    y,t=scalar_children(cursor+work-1)
    a=x+s
    b=y+t
    ranges=if a==b
        (s:t,)
    elseif b==a+1 && t<s
        (s:a,big(0):t)
    else
        (big(0):(t==b ? b : b-1),)
    end
    missing=BigInt[u for r in ranges for u in r if !haskey(worker.scalar_templates,u)]
    compile_scalar_templates!(worker,missing)
end

function scalar_template(worker,unit,slots)
    if isnothing(worker)
        syntax,mask=scalar_children(unit)
        return syntax,mask,numeric_ports(mask,input_occurrences(syntax),slots)
    end
    if !haskey(worker.scalar_templates,unit)
        compile_scalar_templates!(worker,BigInt[unit])
    end
    syntax,mask,positions=worker.scalar_templates[unit]
    ports=if isnothing(positions) || any(p->p>length(slots),positions)
        nothing
    else
        Tuple(iszero(p) ? "" : slots[Int(p)] for p in positions)
    end
    syntax,mask,ports
end

function advance_numeric!(f,work;source=nothing)
    batch=NUMERIC_GUARD_COVER[] && work>1 ? numeric_partition_batch() : nothing
    seeds=work>1 ? NumericSeedBatch() : nothing
    work >= 0 || throw(ArgumentError("Invalid numeric construction work"))
    worker=NativeActionCategory.CHANNEL[]
    isnothing(worker) && !isnothing(LIVE_AUTHORITY[]) && error("Missing native integer grammar")
    !isnothing(worker) && work>1 && prepare_scalar_slice!(worker,f.cursor,work)
    for _ in 1:work
        # Enumerate terms, guard conjunctions and original row checks in
        # parallel lanes. The diagonal revisits every finite tuple indefinitely,
        # including slots and literals first discovered after a previous visit.
        f.cursor += 1
        _,unit = scalar_children(f.cursor-1)
        syntax,mask,ports = scalar_template(worker,unit,f.slots)
        if !isnothing(ports)
            code=isempty(ports) ? count_program_code(f,syntax,seeds) : syntax
            remember_term!(f,ScalarProgram(code,ports))
        end
        # A separate monotonically increasing lane reaches every unbound term.
        next_code=count_program_code(f,f.grammar_cursor,seeds)
        next_code==f.grammar_cursor || count_work!("numeric_algebra_aliases")
        next_term=ScalarProgram(next_code)
        remember_term!(f,next_term)
        NUMERIC_RELEVANCE[] && seed_uniform_history!(f,next_term,source,batch,seeds)
        f.grammar_cursor += 1
        term_index=syntax
        if term_index < length(f.terms) && ndigits(mask,base=2) <= length(f.literals)
            guard = NUMERIC_RELEVANCE[] ? positive_numeric_guard(f.literals,mask) :
                Tuple(f.literals[i] for i in 1:ndigits(mask,base=2) if isodd(mask>>(i-1)))
            if isnothing(guard)
                count_work!("contradictory_guards_skipped")
                continue # This diagonal position is consumed, never reassigned.
            end
            term=f.terms[Int(term_index)+1]
            if NUMERIC_GUARD_COVER[] && length(guard)>1 && !issorted(guard)
                canonical=Tuple(sort!(collect(guard)))
                haskey(f.claims,(term,canonical)) && (guard=canonical)
            end
            if length(guard)!=1 || !member_alias(f,only(guard)...,seeds)
                schedule_numeric!(f,term,guard)
            end
        end
        isempty(f.work) && continue
        key = popfirst!(f.work)
        claim = f.claims[key]
        if length(claim.answers)==length(f.order)
            count_work!("settled_queue_scans_skipped")
            continue
        end
        position = findfirst(e->!haskey(claim.answers,e),f.order)
        isnothing(position) && continue
        event = f.order[position]
        claim = writable_claim!(f,key,source)
        assess_numeric_row!(claim,key...,event,f.rows[event])
        length(claim.answers) < length(f.order) && push!(f.work,key)
        length(claim.answers)==length(f.order) && isempty(key[2]) && seed_numeric_guards!(f,key[1];source,batch,seeds)
    end
    report_singleton_work!(seeds)
    return f
end

function advanced_numeric_frontier(source,work)
    # Confirmed rows and language entries are read-only while continuing search.
    # Only the answer maps written by this work slice need their own copy.
    f = ScalarFrontier(source.next_code,copy(source.observations),copy(source.compatible),copy(source.excluded),
        copy(source.rows),copy(source.order),copy(source.terms),copy(source.literals),copy(source.slots),
        copy(source.claims),copy(source.work),source.cursor,source.grammar_cursor,source.grammar_revision,
        copy(source.role_language))
    return advance_numeric!(f,work;source)
end

# The keys do not change. Mapping the values visits the same ordered
# claims without hashing the large program/guard keys again for assignment.
withdraw_numeric_cover(c)=isnothing(get(c,:numeric_cover,nothing)) ? c : merge(c,(;numeric_cover=nothing))
detach_numeric_answers(c)=merge(c,(answers=copy(c.answers),))
detach_withdrawn_answers(c)=detach_numeric_answers(withdraw_numeric_cover(c))

# Continue on a new owner just like advanced_numeric_frontier. A refit
# can write every old answer, so detach all answer maps up front. Old
# observations, syntax and published proofs are only read or replaced.
# A guaranteed first append invalidates every old partition on this
# private fork. Avoid copying the proof just to replace it with nothing.
# The observation still performs its own withdrawal before evaluation.
function refit_numeric_frontier(source;withdraw=false)
    f=advanced_numeric_frontier(source,0)
    map!(withdraw ? detach_withdrawn_answers : detach_numeric_answers,values(f.claims))
    return f
end

# NumericHistory shares only its read-only image. A writer first
# detaches it. Qualification and obligations remain local to the claim.
function supported_numeric_history(answers)
    positive=false
    for status in values(answers)
        status===:counterexample && return false
        positive |= status===:positive
    end
    positive
end
function valid_numeric_claim(f,c,images=nothing)
    answers=c.answers
    length(answers)==length(f.order) &&
        (!get(c,:cover_only,false) || !isnothing(get(c,:numeric_cover,nothing))) || return false
    if answers isa NumericHistory
        entries=answers.entries
        if answers.shared && !isnothing(images)
            return get!(images,entries) do
                supported_numeric_history(entries)
            end
        end
        return supported_numeric_history(entries)
    end
    supported_numeric_history(answers)
end
numeric_claims(f,images=nothing) = ((key,c) for (key,c) in f.claims if valid_numeric_claim(f,c,images))

numeric_order_key(x)=(length(x.code),x.code,x.ports,x.guard)

# A fit holds its refined frontier fixed while rating historical trials.
# Consensus depends on which programs have at least one true guard. An
# unknown guard still prevents consensus, even for an already reached term.
# Do not share this lossy view with planning, qualifications or feedback.
struct TrialProgramIndex
    programs::Vector{ScalarProgram}
    guards::Vector{Tuple{Tuple,Bool,BitSet}}
    contrast::Dict{Int,BitSet}
end

# Read a heterogeneous claim once at the dispatch boundary. Validate
# each claim in its own frontier before grouping. Keep the first eligible
# occurrence of every program and the original order within each group.
function trial_program_claim!(groups,ids,programs,histories,f,key,claim)
    valid_numeric_claim(f,claim,histories) || return nothing
    term,guard=key
    id=get!(ids,term) do
        push!(programs,term)
        length(programs)
    end
    push!(get!(BitSet,groups,(guard,get(claim,:cover_only,false))),id)
    nothing
end

function TrialProgramIndex(f::ScalarFrontier)
    programs=ScalarProgram[]
    ids=Dict{ScalarProgram,Int}()
    groups=Dict{Tuple{Tuple,Bool},BitSet}()
    histories=IdDict{Dict{String,Symbol},Bool}()
    for (key,claim) in f.claims
        trial_program_claim!(groups,ids,programs,histories,f,key,claim)
    end
    contrast=Dict{Int,BitSet}()
    for (id,term) in pairs(programs)
        blocked=get(get(f.claims,(term,()),(;)),:contrast_only,nothing)
        isnothing(blocked) || push!(get!(BitSet,contrast,blocked),id)
    end
    return TrialProgramIndex(programs,[(k[1],k[2],members) for (k,members) in groups],contrast)
end

const TrialProgramCache = IdDict{ScalarFrontier,TrialProgramIndex}

function trial_consensus!(cache::TrialProgramCache,f,state,input,upper,instance)
    index=get!(() -> TrialProgramIndex(f),cache,f)
    # 同一程序的多个已证守卫只决定一次启用。未知守卫单独保留否决权，
    # 即使相同程序在其他守卫下已生效，只有该组全因当前输入被排除才可跳过。
    active=BitSet()
    blocked=get(index.contrast,input,nothing)
    for (guard,restricted,ids) in index.guards
        restricted && f.rows[first(f.order)].guard_input.instance!=instance && continue
        truth=scalar_guard(guard,state)
        truth==disproven && continue
        if truth==proven
            union!(active,ids)
        elseif isnothing(blocked) || !issubset(ids,blocked)
            return nothing
        end
    end
    isnothing(blocked) || setdiff!(active,blocked)
    expected=nothing
    for i in active
        value=scalar_value(index.programs[i],input,state.slots)
        (isnothing(value) || value<0 || (!isnothing(upper) && value>upper)) && return nothing
        if isnothing(expected)
            expected=value<=typemax(Int) ? Int(value) : value
        elseif value!=expected
            return nothing
        end
    end
    return expected
end

function numeric_meaning(f)
    histories=IdDict{Dict{String,Symbol},Bool}()
    return sort!([(code=string(term.code),ports=term.ports,guard) for ((term,guard),_) in numeric_claims(f,histories)];
        by=numeric_order_key)
end

function numeric_expression_text(expr,spellings)
    isnothing(spellings) && return repr(expr)
    return get!(() -> repr(expr),spellings,(typeof(expr),expr))
end

function sort_numeric_images(images,work=nothing,spellings=nothing)
    length(images) <= 1 && return images
    if !isnothing(work) && work.version==2
        # At equal codes the old printed expression is ordered by the printed
        # port tuple and then the guard tuple. A complete tuple is prefix-free.
        order=Tuple{Int,Int,String,String,String}[]
        sizehint!(order,length(images))
        for image in images
            e=image.expression
            ports=get!(() -> repr(e.ports),work.spellings,e.ports)
            guard=get!(() -> repr(e.guard),work.spellings,e.guard)
            push!(order,(length(e.guard),length(e.code),e.code,ports,guard))
        end
        return images[sortperm(order)]
    end
    prior=isnothing(spellings) ? 0 : length(spellings)
    order = Tuple{Int,Int,String,String}[(length(e.guard),length(e.code),e.code,numeric_expression_text(e,spellings))
        for e in (image.expression for image in images)]
    if !isnothing(spellings)
        built=length(spellings)-prior
        count_work!("relation_numeric_spelling_builds",built)
        count_work!("relation_numeric_spelling_reuses",length(images)-built)
    end
    return images[sortperm(order)]
end

# Only a bounded sample is serialized. V2 can reuse arithmetic after this
# sample is full. Both the cache and diagnostics die with this ranking.
const SCALAR_WORK_LIMIT=512
mutable struct ScalarWork
    before::String
    columns::Dict{ScalarProgram,Tuple}
    results::Dict{Tuple,Tuple{Int,Union{Nothing,BigInt}}}
    rows::Vector{NamedTuple}
    bypassed::Int
    version::Int
    projections::IdDict{Any,MeterRoleProjection}
    calls::Int
    reused::Int
    verified::Set{BigInt}
    owners::Dict{Tuple,Tuple}
    aliases::Int
    spellings::Dict{Tuple,String}
    competition::Vector{NamedTuple}
end
ScalarWork(before,version=1)=ScalarWork(before,Dict(),Dict(),NamedTuple[],0,version,IdDict(),0,0,Set(),Dict(),0,Dict(),NamedTuple[])

function scalar_read_columns(term)
    # The ith occurrence of x reads the ith port, including repeated names.
    # A constant reads no input. Unspecified occurrences read the primary x.
    return Tuple(i<=length(term.ports) ? term.ports[i] : "" for i in 1:input_occurrences(term.code))
end

function shared_scalar_value(binding,term,input,slots)
    work=binding.work
    sample=length(work.rows)<SCALAR_WORK_LIMIT
    start_ns=sample ? time_ns() : UInt64(0)
    bounded=ndigits(term.code;base=2)<=128 && length(term.ports)<=32 && sum(ncodeunits,term.ports;init=0)<=1024
    (!sample || !bounded) && (work.bypassed+=1)
    (!bounded || (!sample && work.version==1)) && return scalar_value(term,input,slots)
    columns=get!(() -> scalar_read_columns(term),work.columns,term)
    values=Tuple(isempty(name) ? input : get(slots,name,nothing) for name in columns)
    # The interpreter only uses the ordered sequence of read values. Keep
    # every port name on the logical row for independent replay and revocation.
    key=work.version==2 ? (term.code,values) : (term,values)
    old=get(work.results,key,nothing)
    work.calls+=1
    checked=false
    lookup_ns=sample ? time_ns() : UInt64(0)
    if isnothing(old)
        source=nothing
        raw=scalar_value(term,input,slots)
        value_ns=sample ? time_ns() : UInt64(0)
        work.results[key]=(work.calls,raw)
        work.version==2 && (work.owners[key]=term.ports)
    else
        source,raw=old
        work.reused+=1
        if work.version==2 && work.owners[key]!=term.ports
            work.aliases+=1
            if term.code ∉ work.verified
                # The first cross-port use of each operation must pass direct
                # execution with its own binding before this rank can reuse it.
                isequal(raw,scalar_value(term,input,slots)) || error("Scalar projection changed its physical answer")
                push!(work.verified,term.code)
                checked=true
            end
        end
        value_ns=sample && checked ? time_ns() : lookup_ns
    end
    if sample
        result=isnothing(raw) ? nothing : string(raw)
        row=(;binding.action,binding.version,binding.port,binding.channel,binding.capacity,
            code=string(term.code),term.ports,values,source,result)
        work.version==2 && (row=merge(row,(;checked)))
        push!(work.rows,(;row...,start_ns,lookup_ns,value_ns,stop_ns=time_ns()))
    end
    return raw
end

function scalar_work_snapshot(work)
    evaluations=count(row->isnothing(row.source),work.rows)
    requests=length(work.rows)
    base=(;work.version,work.before,work.rows,work.bypassed,requests,evaluations,hits=requests-evaluations)
    work.version==1 && return base
    extra=requests+work.bypassed-work.calls
    checks=length(work.verified)
    physical=(;calls=work.calls+extra,unshared=extra,work.reused,work.aliases,checks,
        evaluations=work.calls+extra-work.reused+checks,saved=work.reused-checks)
    projection=projection_snapshot(work.projections)
    route=projection.rejected>0 ? :recheck_components : projection.reused>0 ? :verified_projection : :no_repeated_projection
    return merge(base,(;physical,projection,route,work.competition))
end

function numeric_successors(f,state,input;kwargs...)
    return bound_numeric_successors(f,state,input,nothing;kwargs...)
end

function bound_numeric_successors(f,state,input,evaluations;lower=0,upper=nothing,scalar_binding=nothing,instance=nothing)
    # A guard changes applicability and its reads. The program itself gets
    # exactly the same input and slots for every guard in this binding.
    # Only a fully consumed image batch publishes counts. A lazy consensus
    # iterator can stop after any claim, so it retains its own private map.
    evaluated = isnothing(evaluations) ? Dict{ScalarProgram,Union{Nothing,BigInt}}() : evaluations
    function successor(term,guard,claim,applicable)
        run()=isnothing(scalar_binding) ? scalar_value(term,input,state.slots) :
            shared_scalar_value(scalar_binding,term,input,state.slots)
        value = isnothing(evaluations) ? get!(run,evaluated,term) : reuse_value!(run,evaluated,term)
        legal = !isnothing(value) && (isnothing(lower) || value>=lower) && (isnothing(upper) || value<=upper)
        result = legal ? (typemin(Int)<=value<=typemax(Int) ? Int(value) : value) : nothing
        return (;term,guard,claim,applicable,value=result)
    end
    # A layout-compatible display can belong to a different calibration.
    # Only the ordinary grammar may transfer without this proof.
    if NUMERIC_ROLE_DEMAND[]
        # Check the current projection before traversing old answers. Each
        # guard has one truth in this call. A missing reading still has to
        # compete, and this temporary map never survives a new binding.
        guards=Dict{Tuple,Truth}()
        # 只有在本次绑定内全部消费的投影才共用历史判定。惰性读取可能中途让出控制权。
        histories=isnothing(evaluations) ? nothing : IdDict{Dict{String,Symbol},Bool}()
        function required(key,claim)
            term,guard=key
            truth=get!(() -> scalar_guard(guard,state),guards,guard)
            truth==disproven && return false
            !isnothing(input) && isequal(get(get(f.claims,(term,()),(;)),:contrast_only,nothing),input) &&
                return false
            valid_numeric_claim(f,claim,histories) || return false
            return !get(claim,:cover_only,false) || f.rows[first(f.order)].guard_input.instance==instance
        end
        return (successor(key[1],key[2],claim,guards[key[2]])
            for (key,claim) in f.claims if required(key,claim))
    end
    bindings = ((term,guard,claim,scalar_guard(guard,state)) for ((term,guard),claim) in numeric_claims(f)
        if (isnothing(input) || !isequal(get(get(f.claims,(term,()),(;)),:contrast_only,nothing),input)) &&
           (!get(claim,:cover_only,false) || f.rows[first(f.order)].guard_input.instance==instance))
    return (successor(term,guard,claim,applicable)
        for (term,guard,claim,applicable) in bindings if applicable != disproven)
end

# One call fixes the frontier, insertion order, role language and calibration
# instance. Only these immutable snapshots are shared. Assertions, answer
# cells, and the vectors exposed to downstream readers stay private.
mutable struct NumericReadBlocks
    omissions::IdDict{Dict{String,Symbol},Tuple}
    prefixes::Dict{Tuple,Tuple{Vararg{String}}}
    calibration::Union{Nothing,Tuple{Vararg{String}}}
    roles::Dict{String,Tuple{Vararg{String}}}
end
NumericReadBlocks()=NumericReadBlocks(IdDict(),Dict(),nothing,Dict())

function numeric_read_omissions(order,answers)
    omitted=nothing
    for (i,event) in pairs(order)
        answers[event] in (:positive,:outside) && continue
        isnothing(omitted) && (omitted=Int[])
        push!(omitted,i)
    end
    return isnothing(omitted) ? () : Tuple(omitted)
end

function training_block!(blocks,f,omitted)
    return get!(blocks.prefixes,omitted) do
        refs=String[]
        skip=1
        for (i,event) in pairs(f.order)
            if skip<=length(omitted) && omitted[skip]==i
                skip+=1
            else
                append!(refs,f.rows[event].reads)
            end
        end
        Tuple(unique!(refs))
    end
end

function numeric_read_prefix!(blocks,f,answers,covered)
    omitted=if answers isa NumericHistory && answers.shared
        get!(blocks.omissions,answers.entries) do
            numeric_read_omissions(f.order,answers)
        end
    else
        numeric_read_omissions(f.order,answers)
    end
    prefix=training_block!(blocks,f,omitted)
    covered || return prefix
    # An unresolved row excluded by the initial mask can return as a
    # guard witness. Append it after the mask prefix and before calibration.
    key=(:covered,omitted)
    cached=get(blocks.prefixes,key,nothing)
    isnothing(cached) || return cached
    refs=collect(String,prefix)
    isempty(omitted) || union!(refs,training_block!(blocks,f,()))
    if isnothing(blocks.calibration)
        blocks.calibration=Tuple(unique!(String[r for e in f.order for m in f.rows[e].guard_input.meters
            for r in (m.face.source,m.calibrated_at)]))
    end
    union!(refs,blocks.calibration)
    return blocks.prefixes[key]=Tuple(refs)
end

function append_numeric_role!(refs,blocks,name,role)
    reads=get!(blocks.roles,name) do
        Tuple(role.reads)
    end
    for ref in reads
        ref in refs || push!(refs,ref)
    end
end

numeric_images(f,state,input;kwargs...)=last(numeric_image_batch(f,state,input;kwargs...))

# Each image keeps its own ordered evidence. A caller needing the union
# can also use the exact prefixes and role reads visited by this batch.
function numeric_image_batch(f,state,input;lower=0,upper=nothing,scalar_binding=nothing,instance=nothing,spellings=nothing)
    images = NamedTuple[]
    blocks=NumericReadBlocks()
    evaluations=ScopedReuse{ScalarProgram,Union{Nothing,BigInt}}(:numeric_term)
    for (;term,guard,claim,applicable,value) in bound_numeric_successors(f,state,input,evaluations;lower,upper,scalar_binding,instance)
        syntax = (;code=string(term.code),ports=term.ports,guard)
        proof=get(claim,:numeric_cover,nothing)
        covered=!isnothing(proof) && f.rows[first(f.order)].guard_input.instance==instance
        refs=collect(String,numeric_read_prefix!(blocks,f,claim.answers,covered))
        if covered
            for (name,_) in proof.literals
                role=get(f.role_language,name,nothing)
                isnothing(role) || append_numeric_role!(refs,blocks,name,role)
            end
        end
        definitions=String[]
        for name in (term.ports...,first.(guard)...)
            role=get(f.role_language,name,nothing)
            isnothing(role) && continue
            append_numeric_role!(refs,blocks,name,role)
            role.parent in definitions || push!(definitions,role.parent)
        end
        push!(images,(;expression=syntax,value,applicable,reads=refs,definitions))
    end
    close(evaluations)
    if !isnothing(ACTIVE_EXECUTION[]) && !isempty(images)
        evaluations.work.requests==length(images) || error("Lost a numeric image")
        count_work!("numeric_read_prefixes",length(blocks.prefixes))
        count_work!("numeric_read_calibrations",Int(!isnothing(blocks.calibration)))
        count_work!("numeric_read_roles",length(blocks.roles))
    end
    return blocks,sort_numeric_images(images,isnothing(scalar_binding) ? nothing : scalar_binding.work,spellings)
end

function numeric_image_reads(blocks::NumericReadBlocks)
    # Every listed prefix was emitted, or included in the proof extending
    # one of those prefixes. Calibration is already in that extension.
    # A role enters the table only while appending it to a live image.
    refs=Set{String}()
    for prefix in values(blocks.prefixes)
        union!(refs,prefix)
    end
    for role in values(blocks.roles)
        union!(refs,role)
    end
    # Match the original flattening of a heterogeneous empty image list.
    isempty(refs) ? Any[] : sort!(collect(refs))
end

function scalar_images(rows,input,capacity)
    f = ScalarFrontier()
    for r in rows
        observe_numeric!(f,r.event,r.before,r.after,numeric_state(r.before);capacity)
    end
    return numeric_images(f,numeric_state(input),input;upper=capacity)
end

# The scalar-only API exposes the unconditional slice of the shared frontier.
# A mismatch here leaves every conditioned interpretation independently live.
function check_scalar!(f,code)
    term=ScalarProgram(code)
    key=remember_term!(f,term;immediate=true)
    answers=f.claims[key].answers
    counter=findfirst(e->get(answers,e,:unresolved)==:counterexample,f.order)
    if isnothing(counter)
        push!(f.compatible,code)
        delete!(f.excluded,code)
        return true
    end
    f.excluded[code]=f.order[counter]
    delete!(f.compatible,code)
    return false
end

function observe_scalar!(f,event,x,y)
    f.observations[event]=(x,y)
    observe_numeric!(f,event,x,y,numeric_state(x)) || return
    for code in 0:f.next_code-1
        check_scalar!(f,code)
    end
    return nothing
end

function advance_scalar!(f,work)
    advance_numeric!(f,work)
    terms=ScalarProgram[]
    for _ in 1:work
        code=f.next_code
        f.next_code+=1
        check_scalar!(f,code) && push!(terms,ScalarProgram(code))
    end
    return terms
end

function scalar_checkpoint(f)
    scoped = isempty(f.rows) && iszero(f.cursor) ? nothing : pack_cognition((;schema=1,
        f.rows,f.order,f.terms,f.literals,f.slots,f.claims,f.work,f.cursor,f.grammar_cursor,f.grammar_revision,f.role_language);
        canonical_claim_index=f.claims)
    return (;scoped,scoped_digest=isnothing(scoped) ? nothing : semantic_hash(scoped),next_code=string(f.next_code),observations=copy(f.observations),
        compatible=string.(sort!(collect(f.compatible))),excluded=Dict(string(k)=>v for (k,v) in f.excluded))
end

function restore_scalar(checkpoint)
    f = ScalarFrontier()
    for (event,xy) in checkpoint["observations"]
        observe_scalar!(f,event,Int(xy[1]),Int(xy[2]))
    end
    f.next_code = parse(BigInt,checkpoint["next_code"])
    union!(f.compatible,parse.(BigInt,checkpoint["compatible"]))
    for (code,event) in checkpoint["excluded"]
        f.excluded[parse(BigInt,code)] = event
    end
    f.next_code == length(f.compatible)+length(f.excluded) && isdisjoint(f.compatible,keys(f.excluded)) &&
        all(k->0<=k<f.next_code,Iterators.flatten((f.compatible,keys(f.excluded)))) ||
        error("Incomplete scalar search checkpoint")
    for (code,witness) in f.excluded
        x,y = f.observations[witness]
        scalar_value(ScalarProgram(code),x) != y || error("Invalid exclusion witness")
    end
    all(code->all(xy->scalar_value(ScalarProgram(code),first(xy))==last(xy),values(f.observations)),
        f.compatible) || error("Invalid retained scalar program")
    saved=get(checkpoint,"scoped",nothing)
    if !isnothing(saved)
        semantic_hash(saved)==checkpoint["scoped_digest"] || error("Numeric frontier digest differs")
        restored=unpack_cognition(saved)
        restored.schema==1 && Set(restored.order)==Set(keys(restored.rows)) && allunique(restored.order) ||
            error("Invalid numeric evidence ordering")
        for name in (:rows,:order,:terms,:literals,:slots,:claims,:work,:cursor,:grammar_cursor,:grammar_revision)
            setproperty!(f,name,getproperty(restored,name))
        end
        hasproperty(restored,:role_language) && (f.role_language=restored.role_language)
        for ((term,guard),c) in f.claims
            term in f.terms && all(a->a in f.literals,guard) || error("Unknown numeric definition")
            all(numeric_verdict(term,guard,f.rows[e])==v for (e,v) in c.answers) ||
                error("Numeric witness differs from source")
        end
    end
    return f
end

const METER_METHOD = "rectangular-strip-v1"
const METER_UNIT = "complete-cross-section"

struct MeterFace
    box::Window
    fill::UInt8
    rim::UInt8
    source::String
end

struct MeterBinding
    face::MeterFace
    blank::UInt8
    from_end::Bool
    calibrated_at::String
end

mutable struct MeterContext
    faces::Dict{NTuple{4,Int},MeterFace}
    bindings::Dict{NTuple{4,Int},MeterBinding}
    scene::Union{Nothing,Tuple{String,Int}}
end

MeterContext() = MeterContext(Dict(),Dict(),nothing)
meter_window(b::Window) = (b.x,b.y,b.width,b.height)
meter_length(b::Window) = max(b.width,b.height)
meter_thickness(b::Window) = min(b.width,b.height)
meter_axis(b::Window) = b.width > b.height ? 1 : 2
meter_point(b,u,v) = meter_axis(b) == 1 ? (b.x+u,b.y+v) : (b.x+v,b.y+u)
meter_identity(binding) = semantic_hash([METER_METHOD,METER_UNIT,meter_window(binding.face.box),
    binding.face.source,binding.face.fill,binding.face.rim,binding.blank,binding.from_end])
meter_contract() = Dict("method"=>METER_METHOD,"unit"=>METER_UNIT)

function meter_context!(context,observation)
    scene = (observation.guid,observation.levels_completed)
    if context.scene != scene || observation.action["id"] == 0
        empty!(context.faces)
        empty!(context.bindings)
        context.scene = scene
    end
    return context
end

function meter_rim(frame,b)
    left,right = b.x,b.x+b.width+1
    top,bottom = b.y,b.y+b.height+1
    checkbounds(Bool,frame,top,left) && checkbounds(Bool,frame,bottom,right) || return nothing
    ink = frame[top,left]
    all(x->frame[top,x] == frame[bottom,x] == ink,left:right) &&
        all(y->frame[y,left] == frame[y,right] == ink,top:bottom) || return nothing
    return ink
end

function bind_meter_faces!(context,frame,groups,event)
    for shape in groups
        x,y = anchor(shape)
        b = Window(x,y,maximum(first,shape)-x+1,maximum(cell->cell[2],shape)-y+1)
        length(shape) == b.width*b.height && meter_length(b) >= 4meter_thickness(b) || continue
        rim = meter_rim(frame,b)
        fill = first(shape)[3]
        (isnothing(rim) || rim == fill) && continue
        get!(context.faces,meter_window(b),MeterFace(b,fill,rim,event))
    end
end

function meter_strips(frame,face)
    b = face.box
    meter_rim(frame,b) == face.rim || return nothing
    strips = UInt8[]
    for u in 0:meter_length(b)-1
        x,y = meter_point(b,u,0)
        ink = frame[y+1,x+1]
        all(0:meter_thickness(b)-1) do v
            s,t = meter_point(b,u,v)
            frame[t+1,s+1] == ink
        end || return nothing
        push!(strips,ink)
    end
    return strips
end

function meter_value(strips, binding)
    isnothing(strips) && return nothing
    ordered = binding.from_end ? Iterators.reverse(strips) : strips
    n = 0
    empty_started = false
    for ink in ordered
        if ink == binding.blank
            empty_started = true
        elseif ink == binding.face.fill && !empty_started
            n += 1
        else
            return nothing
        end
    end
    return n
end

read_meter(frame,binding) = meter_value(meter_strips(frame,binding.face),binding)

function meter_layout(binding)
    box = binding.face.box
    return (meter_axis(box),meter_thickness(box),meter_length(box),binding.from_end)
end

meter_pattern(binding) = (meter_window(binding.face.box),binding.face.fill,binding.face.rim,
    binding.blank,binding.from_end)

function match_meter(source,meters)
    id = meter_identity(source)
    exact = findfirst(binding->meter_identity(binding) == id,meters)
    isnothing(exact) || return meters[exact]
    exact = findfirst(binding->meter_pattern(binding) == meter_pattern(source),meters)
    isnothing(exact) || return meters[exact]
    candidates = [binding for binding in meters if meter_layout(binding) == meter_layout(source)]
    return length(candidates) == 1 ? only(candidates) : nothing
end

function calibrate_meter(face,strips,event)
    any(isnothing,strips) && return nothing
    blanks = unique(ink for row in strips for ink in row if ink != face.fill)
    length(blanks) == 1 && only(blanks) != face.rim || return nothing
    candidates = [MeterBinding(face,only(blanks),side,event) for side in (false,true)]
    filter!(binding->all(row->!isnothing(meter_value(row,binding)),strips),candidates)
    return length(candidates) == 1 ? only(candidates) : nothing
end

function meter_ink(binding,n,u)
    index = binding.from_end ? meter_length(binding.face.box)-1-u : u
    return index < n ? binding.face.fill : binding.blank
end

function meter_support(binding,n)
    b = binding.face.box
    return sort!(ColorCell[(meter_point(b,u,v)...,binding.face.fill)
        for u in 0:meter_length(b)-1 for v in 0:meter_thickness(b)-1
        if meter_ink(binding,n,u) == binding.face.fill])
end

function meter_pixels(binding,from,to)
    b = binding.face.box
    return sort!(Pixel[meter_point(b,u,v)
        for u in 0:meter_length(b)-1 for v in 0:meter_thickness(b)-1
        if meter_ink(binding,from,u) != meter_ink(binding,to,u)])
end

function render_meter!(frame,binding,n)
    b = binding.face.box
    0 <= n <= meter_length(b) && !isnothing(read_meter(frame,binding)) || return false
    for u in 0:meter_length(b)-1, v in 0:meter_thickness(b)-1
        x,y = meter_point(b,u,v)
        frame[y+1,x+1] = meter_ink(binding,n,u)
    end
    return true
end

function meter_readings!(context,before,frames,groups,before_ref,event)
    live = [binding for (_,binding) in sort!(collect(context.bindings);by=first)
        if !isnothing(read_meter(before,binding))]
    bind_meter_faces!(context,before,groups,before_ref)
    readings = NamedTuple[]
    unresolved = String[]
    for (key,face) in sort!(collect(context.faces);by=first)
        strips = [meter_strips(frame,face) for frame in (before,frames...)]
        binding = get(context.bindings,key,nothing)
        if isnothing(binding)
            binding = calibrate_meter(face,strips,event)
            isnothing(binding) && continue
            context.bindings[key] = binding
        end
        values = [meter_value(row,binding) for row in strips]
        if any(isnothing,values)
            push!(unresolved,meter_identity(binding))
            continue
        end
        push!(readings,(binding=binding,values=Int[values...]))
    end
    return (;readings,unresolved,live)
end

# The command is a current input. Its predecessor is available only when
# both are ordinary and the public receipt immediately preceding this row
# settled in the current domain. Never jump back over a missing observation.
const NUMERIC_HISTORY_VERSION = 1
numeric_previous_action(id,history)=
    guard_command(id) && settled_commands(history,1) ? last(history) : nothing

function numeric_receipt_predecessor(id,prior,events)
    guard_command(id) && guard_command(prior.observation.action["id"]) || return nothing
    pair=get(events,prior.event["event_id"],nothing)
    isnothing(pair) && return nothing
    parent,current=pair
    current.event["event_id"]==prior.event["event_id"] &&
        prior.event["before_ref"]==parent.event["event_id"] || return nothing
    receipt_query_boundary(parent.observation,prior.observation).history==:continuous || return nothing
    return prior.observation.action["id"]
end

# A relation view lives for one observation. Many producers and click
# candidates read the same physical counts. Keep the independent per-frontier
# image table and retain no condition, eligibility or action in the scene.
mutable struct RelationNumericInputs
    profiles::IdDict{ScalarFrontier,Dict{Any,NamedTuple}}
    scene::Union{Nothing,NamedTuple}
    spellings::Dict{Tuple,String}
end
RelationNumericInputs()=RelationNumericInputs(IdDict{ScalarFrontier,Dict{Any,NamedTuple}}(),nothing,Dict{Tuple,String}())

function relation_numeric_scene!(inputs,frame,groups,meters;trial=false)
    previous=inputs.scene
    bindings=Tuple(meters)
    if !isnothing(previous) && previous.source===frame && previous.pixels==frame &&
            previous.bindings==bindings && length(groups)==length(previous.members) &&
            all(previous.members[i]===groups[i] && previous.cells[i]==groups[i] for i in eachindex(groups))
        count_work!(trial ? "trial_numeric_scene_reuses" : "relation_numeric_scene_reuses")
        return previous.readings
    end
    readings=meter_role_projection(frame,groups,meters)
    inputs.scene=(;source=frame,pixels=copy(frame),bindings,members=copy(groups),cells=copy.(groups),readings)
    count_work!(trial ? "trial_numeric_scene_builds" : "relation_numeric_scene_builds")
    return readings
end

# A finite interpretation of currently readable operands. Geometry is relative
# to the named port. Discrete membership is kept as separate components.
function bound_numeric_state(n,family,frame,groups,members,action;meters=(),history=nothing,language=nothing,
                             work=nothing,training_projection=nothing,relation_scene=nothing)
    state = numeric_state(n)
    features,slots = state.features,state.slots
    features["command"] = action["id"]
    previous=numeric_previous_action(action["id"],history)
    isnothing(previous) || (features["previous-public-action"]=previous)
    has_roles=!isnothing(language) && !isempty(language)
    projection=if !isnothing(relation_scene)
        relation_scene
    elseif !isnothing(training_projection)
        training_projection
    elseif has_roles && !isnothing(work) && work.version==2
        plan=get!(work.projections,(frame,groups,meters)) do
            meter_role_projection(frame,groups,meters)
        end
        plan.inputs+=1
        plan
    end
    counts=isnothing(projection) ? numeric_component_counts(groups) : projection.counts
    for (k,count) in zip(COMPONENT_COUNT_FEATURES,counts)
        features[k] = count
        family==:count && (slots[k]=count)
    end
    if isnothing(projection)
        for m in meters
            v=read_meter(frame,m)
            isnothing(v) && continue
            name="display/$(meter_identity(m))"
            features[name]=v
            family==:measurement && (slots[name]=v)
        end
    else
        # Only the observations are shared. Each port still receives its
        # own family-specific slots, action, history, members and guards.
        for (name,v) in projection.readings
            features[name]=v
            family==:measurement && (slots[name]=v)
        end
    end
    if has_roles
        observed=isnothing(projection) ? group_by_shape(groups) :
            isnothing(relation_scene) ? nothing : relation_scene.observed
        for (name,role) in language
            count=!isnothing(observed) ? length(get(observed,role.template,())) :
                projected_role_count!(projection,name,role.template)
            features[name]=count
            family==:count && (slots[name]=count)
        end
    end
    features["role-members"] = length(members)
    if action["id"]==6 && haskey(action,"x") && haskey(action,"y")
        point = (action["x"],action["y"])
        features["selected-member"] = Int(any(s->any(c->(c[1],c[2])==point,s),members))
    end
    return state
end

# The ordinary observation contains two maps of exact integer readings.
# Equal complete states have the same incoming quantity. Only a quantity
# with different outgoing values can witness an indistinguishable pair.
const NumericObservationState=NamedTuple{(:slots,:features),Tuple{Dict{String,Int},Dict{String,Int}}}

function numeric_obligations(f)
    initial=Dict{Int,Int}()
    conflicts=Set{Int}()
    missing=String[]
    for event in f.order
        row=f.rows[event]
        x,y=row.before,row.after
        if isnothing(x) || isnothing(y)
            push!(missing,event)
        elseif x isa Int && y isa Int && row.state isa NumericObservationState
            get!(initial,x,y)==y || push!(conflicts,x)
        else
            # Historical or extended state representations can have the
            # same canonical bytes as an ordinary row. Compare all of them
            # together, preserving the original validation of their values.
            return canonical_numeric_obligations(f)
        end
    end
    indistinguishable=Vector{String}[]
    isempty(conflicts) && return (;indistinguishable,missing)
    # Both maps participate in exact key equality independent of insertion
    # order. The index is discarded before any observation can be corrected.
    groups=Dict{Tuple{Int,NumericObservationState},Vector{String}}()
    for event in f.order
        row=f.rows[event]
        (isnothing(row.before) || isnothing(row.after) || row.before ∉ conflicts) && continue
        push!(get!(Vector{String},groups,(row.before,row.state)),event)
    end
    for events in values(groups)
        allequal(f.rows[event].after for event in events) || push!(indistinguishable,sort!(events))
    end
    sort!(indistinguishable;by=first)
    return (;indistinguishable,missing)
end

function canonical_numeric_obligations(f)
    outcomes=Dict{String,Dict{Int,Vector{String}}}()
    missing=String[]
    for event in f.order
        row=f.rows[event]
        if isnothing(row.before) || isnothing(row.after)
            push!(missing,event)
            continue
        end
        key=semantic_hash([row.before,row.state])
        push!(get!(Vector{String},get!(Dict{Int,Vector{String}},outcomes,key),row.after),event)
    end
    indistinguishable=sort!([sort!(vcat(values(xs)...)) for xs in values(outcomes) if length(xs)>1];by=first)
    return (;indistinguishable,missing)
end

const COUNT_DIMENSION = DimensionDefinition(:count,:members,"discrete-component")
const METER_DIMENSION = DimensionDefinition(:measurement,:display,METER_UNIT)

"""Project one bound port over its admitted interpretations. An interval
describes all successors only if every guard and value is known. Any threshold
proof is scoped to this projection and never discharges an exact obligation.
"""
function evaluate_dimension(definition::DimensionDefinition,images;threshold=nothing,interval=nothing)
    definition in (COUNT_DIMENSION,METER_DIMENSION) || throw(ArgumentError("Not a quantity dimension"))
    isnothing(threshold) || strict_integer(threshold) || throw(ArgumentError("Expected integral threshold"))
    reader=if !isnothing(interval)
        interval isa Union{Tuple,AbstractVector} && length(interval)==2 ||
            throw(ArgumentError("Expected a closed interval"))
        effect_requirement(1,:interval;lower=first(interval),upper=last(interval),reason="quantity_interval")
    end
    return quantity_projection(images,threshold,reader)
end

function quantity_projection(images,threshold,reader=nothing)
    inside=outside=false
    lower=upper=nothing
    unknown_guard=missing_value=false
    seen=false
    for image in images
        image.applicable==disproven && continue
        seen=true
        unknown_guard |= image.applicable!=proven
        missing_value |= isnothing(image.value)
        (image.applicable==proven && !isnothing(image.value)) || continue
        strict_integer(image.value) || throw(ArgumentError("Expected integral successor"))
        if !isnothing(reader)
            holds=effect_predicate(reader,image.value)
            inside |= holds
            outside |= !holds
        end
        lower=isnothing(lower) ? image.value : min(lower,image.value)
        upper=isnothing(upper) ? image.value : max(upper,image.value)
    end
    conflict=lower!=upper
    complete=seen && !unknown_guard && !missing_value
    expected=complete && !conflict ? lower : nothing
    at_least=if complete && !isnothing(threshold)
        lower>=threshold ? true : upper<threshold ? false : nothing
    end
    result=(;expected,complete,at_least,threshold,known_bounds=isnothing(lower) ? nothing : (lower,upper),
        no_expression=!seen,unknown_guard,missing_value,conflict)
    isnothing(reader) && return result
    return merge(result,(interval=(reader.lower,reader.upper),inside=complete && inside!=outside ? inside : nothing))
end

numeric_consensus(images) = quantity_projection(images,nothing).expected

"""Freeze the alternative successor values of one named public measurement.
The experiment shares the same qualified reading and arithmetic expressions
as the joint-effect decoder and the resource program.
"""
function measurement_trials(rule,fragments;freeze_read=false)
    trials = NamedTuple[]
    for (slot,part) in pairs(fragments)
        !isnothing(part) && part.family in (:count,:measurement) && hasproperty(part,:images) || continue
        alternatives = [(definition=semantic_hash([part.instance,x.expression]),
            value=x.value,applicable=x.applicable) for x in part.images]
        obligations = get(part,:numeric_obligations,(indistinguishable=[],missing=[]))
        isempty(alternatives) && isempty(obligations.indistinguishable) && isempty(obligations.missing) && continue
        identity = Any[rule.id,part.instance,part.basis,[(a.definition,a.value,string(a.applicable)) for a in alternatives]]
        binding = freeze_read ? numeric_read_contract(rule.effects[slot],part;value_only=true) : nothing
        if !isnothing(binding) && part.family==:count
            push!(identity,(binding.source.visibility,sort!([meter_identity(m) for m in binding.meters])))
        end
        id = semantic_hash(identity)
        trial=(;id,instance=part.instance,input=part.basis,alternatives,obligations,
            reads=unique([rule.training_event;part.reads]))
        push!(trials,isnothing(binding) ? trial : merge(trial,(;binding)))
    end
    return trials
end

function measurement_separation(trials)
    scopes = Dict{Tuple{String,Int},Dict{String,BigInt}}()
    for trial in trials
        group = get!(Dict{String,BigInt},scopes,(trial.instance,trial.input))
        for option in trial.alternatives
            (isnothing(option.value) || get(option,:applicable,proven)!=proven) && continue
            group[option.definition] = option.value
        end
    end
    return maximum((length(g)-maximum(v->count(==(v),values(g)),unique(values(g)))
        for g in values(scopes) if !isempty(g));init=0)
end
