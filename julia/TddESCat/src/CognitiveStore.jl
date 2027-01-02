include("ProofSharing.jl")

"""Portable data-only cognitive snapshots. The reader accepts a closed set of data
constructors. Process objects, closures and worker handles have no wire encoding."""
const COGNITIVE_TYPES = let
    table = Dict{String,Any}()
    for type in (Any,Nothing,Bool,Int8,UInt8,Int16,UInt16,Int32,UInt32,Int64,UInt64,
            Int128,UInt128,BigInt,Float32,Float64,String,AbstractString,SubString{String},Symbol,Tuple,NamedTuple,Pair,Array,
            AbstractDict,Dict,IdDict,Set,BitSet,BitArray,UnitRange,CartesianIndex,Rational,Char)
        table[string(nameof(type))] = type
    end
    for name in split("""
        KnowledgeAccess RelationProductFrontier RelationExecution RelationConstructionFrontier RelationEditorSearch RelationConstructionBank PendingBaseImage PublicObservation Window PixelSource FrameRegions ReceiptRegions ReceiptPattern ReceiptWindow MotionExample MotionBinding
        MotionParameter MotionPredicate ComponentColor RelativeComponentColor DestinationColor TransientColor
        RecentAction HistorySuffix ContrastGuard GapGuard GuardSearch GuardFrontier CompetingGuards RoleBoundary EffectPortPredicate
        RelationPredicate PublicEffects LocalEffect CountDomain MeterContext MeterBinding MeterFace
        EffectModel FramePatch ClickBinding JointMechanism ActiveMechanism OnlineKnowledge PublicTrial
        JointTrialAssessment ProjectionTrial ProjectionScope ProjectionMemory EffectConfirmationGroup FrozenReceiptClaims SharedReceiptClaims
        EffectConfirmationState EffectSeries EffectComparisons ExperimentSchedule PublicFrontier BindingMethodState
        RelationHistoryScope FrontierRoute FrontierBranchRoute OperatorMonitor CommonActionJournal GeneratedRouteJournal InterventionMemory RelationSample RelationAgenda RelationProducer
        OutcomeRelationWitness RelationUseIndex TransitionMemory TransitionCandidate EndpointTransform
        EdgeTransform EdgeExpression SupportTransform JointSupportTransform SupportFrontier SupportRelationSearch SlotSearch EdgeDisplacement SlotTransfer TransitionCondition OutcomeIncidence
        ScalarEffect ScalarProgram ScalarFrontier FrozenProofColumn FrozenReadColumn ServiceRound InterventionClosure SpatialLearning ObservedMove MotionContext
        VisualControl VisualTransition VisualContact VisualStep VisualContinuation SceneMemory VisualField
        VisualValue VisualSite VisualMeterUse GoalSample ContactSample ContactGuard ContactFacts TileObservation
        LandmarkObservation BoundaryMotion MeterTransition MeterDynamics LearnedProgram ProgramCursor
        LearnedPolicy RelationPolicyCursor ObservedGoal ProjectedState ProjectedEdge GoalProjection GoalCursor
        DependencyIndex FiniteRelation SuccessorScope PlanningModel PolicyNode Truth PublicPreparation
        RelationScope RelationRead RelationEvaluation RelationTable RelationPostings AssociationIndex AssociationExample
        ConceptTerm Literal Slot Parameter Call Primitive ProgramInterfacePredicate ProgramTemplateMembership
        GuardQueryFrame EndpointView SupportCorrespondence MotionClaim CountRelationBinding
    """)
        table[name] = getfield(@__MODULE__,Symbol(name))
    end
    # The opt-in experiment checkpoint contains data only. Use the same
    # closed, identity-checked constructor table for its typed ledgers.
    for t in (ReverseExperiments.ReverseJournal, ReverseExperiments.Session,
            ReverseExperiments.Switches, ReverseExperiments.Problem,
            DirectionalConditions.Ledger, DirectionalConditions.Statement,
            StructuralObligations.Book, StructuralObligations.Node,
            ScoreCalibration.Input, ScoreCalibration.Model, ScoreCalibration.Update)
        name=string(nameof(t))
        haskey(table,name) && error("Ambiguous experimental constructor")
        table[name]=t
    end
    table
end

function state_type(t,variables=TypeVar[])
    if t isa TypeVar
        index = findfirst(v->v===t,variables)
        isnothing(index) && error("Unbound cognitive type variable")
        return ["variable",index]
    end
    t === Union{} && return ["bottom"]
    t isa Union && return ["union",[state_type(branch,variables) for branch in Base.uniontypes(t)]]
    if Base.isvarargtype(t)
        return isdefined(t,:N) ? ["vararg",state_type(t.T,variables),
            t.N isa Int ? ["integer",t.N] : state_type(t.N,variables)] : ["vararg",state_type(t.T,variables)]
    end
    if t isa UnionAll
        for (name,base) in COGNITIVE_TYPES
            t === base && return ["type",name]
        end
        t === Vector && return ["vector"]
        t === Matrix && return ["matrix"]
        v = t.var
        return ["forall",String(v.name),state_type(v.lb,variables),state_type(v.ub,variables),
            state_type(t.body,[variables;v])]
    end
    t isa DataType || error("Unsupported cognitive type parameter $t")
    name = string(nameof(t))
    base = get(COGNITIVE_TYPES,name,nothing)
    isnothing(base) && error("Unregistered cognitive data type $t")
    t === base && return ["type",name]
    Base.typename(t).wrapper === base || error("Unexpected owner of $name")
    args = [p isa Tuple && all(s->s isa Symbol,p) ? ["names",string.(collect(p))] :
        p isa Int ? ["integer",p] : state_type(p,variables) for p in t.parameters]
    return ["apply",name,args]
end

function restore_type(row,variables=TypeVar[])
    tag = row[1]
    tag == "variable" && return variables[row[2]]
    if tag == "forall"
        v = TypeVar(Symbol(row[2]),restore_type(row[3],variables),restore_type(row[4],variables))
        return UnionAll(v,restore_type(row[5],[variables;v]))
    end
    tag == "bottom" && return Union{}
    tag == "union" && return Union{(restore_type(k,variables) for k in row[2])...}
    tag == "vararg" && return length(row)==3 ? Vararg{restore_type(row[2],variables),restore_type(row[3],variables)} :
        Vararg{restore_type(row[2],variables)}
    tag == "names" && return Tuple(Symbol.(row[2]))
    tag == "integer" && return Int(row[2])
    tag == "vector" && return Vector
    tag == "matrix" && return Matrix
    base = COGNITIVE_TYPES[row[2]]
    tag == "type" && return base
    tag == "apply" || error("Invalid cognitive type")
    return Core.apply_type(base,(restore_type(k,variables) for k in row[3])...)
end

const COGNITIVE_PAGE_NODES = 1024
valid_cognitive_page_width(width) = strict_integer(width) && width in (128,COGNITIVE_PAGE_NODES)
const CognitiveScalarFields = Tuple{Vararg{Union{Nothing,Bool,Int,UInt8,Float64,Symbol,String}}}
const CognitiveScalarRecord = Union{CognitiveScalarFields,NamedTuple{Names,T} where {Names,T<:CognitiveScalarFields}}

include("DigestColumns.jl")

"""Writer-local identities. A disk root never relies on these process addresses."""
mutable struct CognitiveEpoch
    parent::Union{Nothing,String}
    page_nodes::Int
    objects::IdDict{Any,Int}
    nodes::Vector{Any}
    edges::Vector{Vector{Int}}
    free::Vector{Int}
    # Live ids and their reverse references avoid scanning all identities to
    # release a small retired set. Rebuild these transient indexes on recovery.
    live::BitSet
    by_slot::Vector{Any}
    private_tables::BitSet
    leaf_values::Dict{Tuple{DataType,Any},Int}
    types::Vector{Any}
    type_ids::IdDict{Any,Int}
    saved_types::Int
    types_ref::Union{Nothing,String}
    pages::Dict{Int,Any}
    dirty::BitSet
    # Cumulative row replacements since the last complete page. Never
    # follow an unbounded chain of deltas during recovery.
    replacements::Dict{Int,BitSet}
    digest_columns::Dict{Int,DigestColumnIndex}
    metrics::Dict{String,Int}
    lock::ReentrantLock
end

function CognitiveEpoch(;page_nodes=COGNITIVE_PAGE_NODES)
    valid_cognitive_page_width(page_nodes) || error("Unsupported cognitive page width")
    return CognitiveEpoch(nothing,page_nodes,IdDict(),Any[],Vector{Int}[],Int[],BitSet(),Any[],BitSet(),Dict(),Any[],IdDict(),
        -1,nothing,Dict(),BitSet(),Dict(),Dict(),Dict(),ReentrantLock())
end

# The keys point to independent serialized copies. Never index live mutable
# vectors. Delay the delta until all new slots have queried the same parent.
const CheckedLeafVector=Union{Vector{Int},Vector{String}}
function update_leaf_index!(epoch,changes)
    for (T,values,change) in changes
        key=(T,values)
        n=get(epoch.leaf_values,key,0)+change
        n>=0 || error("Inconsistent cognitive leaf reference count")
        if n==0
            delete!(epoch.leaf_values,key)
        else
            epoch.leaf_values[key]=n
        end
    end
end

function mark_cognitive_slot!(epoch,slot)
    page = cld(slot,epoch.page_nodes)
    push!(epoch.dirty,page)
    push!(get!(BitSet,epoch.replacements,page),mod1(slot,epoch.page_nodes))
end

# Preserve both digest columns in the same order as ordinary dictionary packing.
# Mutable descendants of the values must still be visited by the graph writer.
const DigestPairTable = Dict{Tuple{String,String},NamedTuple}
function digest_pair_columns(table::DigestPairTable,store,epoch,identity)
    n=length(table)
    n>=64 || return nothing
    palette=NamedTuple[]
    index=IdDict{Any,Int}()
    slots=Vector{Int}(undef,n)
    saved=get(epoch.digest_columns,identity,nothing)
    same=!isnothing(saved) && saved.root==store.public_dir && current_digest_order(saved,Base.keys(table))
    keys=Vector{UInt8}(undef,same ? 0 : 64n)
    for (i,((a,b),v)) in enumerate(table)
        same || (effect_question_digest(a) && effect_question_digest(b)) || return nothing
        slot=get(index,v,0)
        if slot==0
            push!(palette,v)
            slot=length(palette)
            2slot<=n || return nothing
            index[v]=slot
        end
        slots[i]=slot
        same && continue
        offset=64(i-1)
        hex2bytes!(view(keys,offset+1:offset+32),a)
        hex2bytes!(view(keys,offset+33:offset+64),b)
    end
    blob=same ? saved.owner : write_digest_columns!(epoch.digest_columns,identity,store,Base.keys(table),keys)
    return (;blob,slots,palette)
end

function restore_digest_pairs(entry,types,store,unpack)
    length(entry)==5 && types[entry[2]]===DigestPairTable && !isnothing(store) ||
        error("Invalid digest pair table")
    slots,refs=entry[4],entry[5]
    slots isa AbstractVector && refs isa AbstractVector && length(slots)>=64 &&
        1<=length(refs)<=length(slots)÷2 || error("Invalid digest pair layout")
    keys=read_digest_column(store,entry[3],length(slots))
    length(keys)==64length(slots) || error("Invalid digest pair count")
    values=NamedTuple[unpack(ref) for ref in refs]
    table=DigestPairTable()
    used=0
    for (i,slot) in enumerate(slots)
        strict_integer(slot) && 1<=slot<=min(used+1,length(values)) || error("Invalid digest pair index")
        used=max(used,slot)
        offset=64(i-1)
        a=bytes2hex(view(keys,offset+1:offset+32))
        b=bytes2hex(view(keys,offset+33:offset+64))
        table[(a,b)]=values[slot]
    end
    used==length(values) && length(table)==length(slots) || error("Incomplete digest pair table")
    return table
end

# One declaration per (program, guard) is logically required. Both the key
# tuple and the wrapper around each answer map are immutable. Factor those
# two products into columns, keeping every mutable descendant in the graph.
const ScalarClaimTable = Dict{Tuple,NamedTuple}

# A numeric work queue can contain millions of references to the same
# small palettes. A pair occupies two machine words; expose the original
# ["ref", slot] array only when the page is actually read or written.
struct ScalarWireRef <: AbstractVector{Any}
    slot::Int
end
Base.size(::ScalarWireRef)=(2,)
Base.IndexStyle(::Type{ScalarWireRef})=IndexLinear()
@inline function Base.getindex(ref::ScalarWireRef,i::Int)
    @boundscheck checkbounds(ref,i)
    i==1 ? "ref" : ref.slot
end
const ScalarWirePair=NTuple{2,ScalarWireRef}
@inline cognitive_slot(slot::Int,compact::Bool)=compact ? ScalarWireRef(slot) : Any["ref",slot]

# A program and its guard may already have been traversed through the
# claim table. Keep every ordered work edge, but do not redispatch the
# recursive object writer for an edge to a slot seen in this very walk.
@inline function scalar_work_reference(x,pack,epoch,seen,edges)
    slot=get(epoch.objects,x,0)
    if slot>0 && slot in seen
        push!(edges,slot)
        return ScalarWireRef(slot)
    end
    pack(x,0,true)::ScalarWireRef
end

function packed_scalar_work(work,pack,epoch,seen,parent)
    entries=Vector{ScalarWirePair}(undef,length(work))
    edges=epoch.edges[parent]
    sizehint!(edges,2length(work))
    for (i,item) in pairs(work)
        entries[i]=(scalar_work_reference(item[1],pack,epoch,seen,edges),
                    scalar_work_reference(item[2],pack,epoch,seen,edges))
    end
    Any["scalar_work",entries]
end

function restore_scalar_work(entry,unpack,retain,limit)
    length(entry)==2 || error("Invalid scalar work list")
    work=Vector{Tuple}(undef,length(entry[2]))
    compact=retain && !(entry[2] isa Vector{ScalarWirePair})
    pairs=compact ? Vector{ScalarWirePair}(undef,length(work)) : nothing
    for (i,row) in enumerate(entry[2])
        length(row)==2 && all(r->r isa AbstractVector && length(r)==2 && r[1]=="ref" &&
            strict_integer(r[2]) && 1<=r[2]<=limit,row) || error("Invalid scalar work item")
        key=(unpack(row[1]),unpack(row[2]))
        key isa ScalarClaimKey || error("Invalid scalar work operands")
        work[i]=key
        compact && (pairs[i]=(ScalarWireRef(row[1][2]),ScalarWireRef(row[2][2])))
    end
    compact && (entry[2]=pairs)
    work
end
valid_scalar_suffix(v) = v isa NamedTuple &&
    keys(v) in ((),(:numeric_cover,),(:cover_only,),(:cover_only,:numeric_cover),(:contrast_only,)) &&
    (!haskey(v,:contrast_only) || v.contrast_only isa Int) &&
    get(v,:cover_only,false) isa Bool && get(v,:numeric_cover,nothing) isa Union{Nothing,NamedTuple}

# Validate the original port tuple first. Its concrete type lets Julia
# compare the entire expression without constructing a boxed replacement.
function scalar_cover_suffix(proof,key,code)
    !isempty(proof) && first(keys(proof))===:expression || return nothing
    expr=proof.expression
    expr isa NamedTuple{(:code,:ports,:guard)} && expr.ports===key[1].ports &&
        expr===(;code,ports=expr.ports,guard=key[2]) || return nothing
    return Base.tail(proof)
end

function derived_scalar_suffix(suffix,key,code)
    haskey(suffix,:contrast_only) && !isempty(key[2]) && return nothing
    proof=get(suffix,:numeric_cover,nothing)
    isnothing(proof) && return suffix
    # Verify the entire expression first. An unfamiliar proof keeps the old
    # representation, including any mismatched expression, for investigation.
    rest=scalar_cover_suffix(proof,key,code)
    isnothing(rest) && return nothing
    return merge(suffix,(numeric_cover=rest,))
end

function scalar_claim_suffix(claim,key,code)
    !isempty(claim) && first(keys(claim))===:answers && claim.answers isa ScalarAnswerMap || return nothing
    suffix=Base.tail(claim)
    valid_scalar_suffix(suffix) || return nothing
    return derived_scalar_suffix(suffix,key,code)
end

# The enclosing table uses abstract key and value types. Enter each row
# once with the actual tuple layouts so that extracting the axes and
# comparing the remaining proof do not allocate a second boxed row.
function same_scalar_claim(key::ScalarClaimKey,claim,slots,row,programs,guards,extras,codes)
    i,j,k=slots[row]
    key[1]===programs[i] && key[2]===guards[j] || return false
    if claim isa NamedTuple{(:answers,:numeric_cover)} && claim.numeric_cover isa NamedTuple
        claim.answers isa ScalarAnswerMap || return false
        # This layout has no other fields to project. Compare the full
        # remaining proof, including field types and mutable identities.
        rest=scalar_cover_suffix(claim.numeric_cover,key,codes[i])
        isnothing(rest) && return false
        expected=extras[k]
        expected isa NamedTuple{(:numeric_cover,),Tuple{typeof(rest)}} && expected.numeric_cover===rest
    else
        scalar_claim_suffix(claim,key,codes[i])===extras[k]
    end
end
same_scalar_claim(key,claim,slots,row,programs,guards,extras,codes)=false

function scalar_palette_index!(items,@nospecialize(key))
    index=get(items,key,0)
    index==0 || return index
    return items[key]=length(items)+1
end

function index_scalar_claim!(key::ScalarClaimKey,claim,programs,guards,extras,codes,indices)
    program=scalar_palette_index!(programs,key[1])
    program>length(codes) && push!(codes,string(key[1].code))
    suffix=scalar_claim_suffix(claim,key,codes[program])
    isnothing(suffix) && return false
    push!(indices,(program,scalar_palette_index!(guards,key[2]),scalar_palette_index!(extras,suffix)))
    true
end
index_scalar_claim!(key,claim,programs,guards,extras,codes,indices)=false

# The indices are immutable once published. They can outlive one particular
# set of answer maps. Validate every row in the current dictionary order
# before touching pack, so a mismatch can rebuild without extra edges.
function repeated_claim_columns(table::ScalarClaimTable,old,owners,pack,edges=nothing)
    !isnothing(old) && old[1]=="scalar_claims" || return nothing
    slots=old[5]
    slots isa Vector{NTuple{3,Int}} && length(slots)==length(table) || return nothing
    function member(ref)
        ref isa AbstractVector && length(ref)==2 && ref[1]=="ref" ||
            error("Invalid scalar palette reference")
        i=ref[2]
        if i isa Int
            1<=i<=length(owners) || error("Invalid scalar palette index")
        else
            strict_integer(i) && 1<=i<=length(owners) || error("Invalid scalar palette index")
            i=Int(i)
        end
        owner=owners[i::Int]
        isnothing(owner) && error("Missing scalar palette owner")
        owner
    end
    palette(column)=Any[member(ref) for ref in column]
    programs,guards,extras=palette(old[2]),palette(old[3]),palette(old[4])
    codes=String[string(p.code) for p in programs]
    for (row,(key,claim)) in enumerate(table)
        same_scalar_claim(key,claim,slots,row,programs,guards,extras,codes) || return nothing
    end
    # A proof can still contain a mutable witness. Traverse all palettes
    # normally and defer the answer column until external aliases are known.
    function visit(xs,column)
        isnothing(edges) && return Any[pack(v) for v in xs]
        # All rows matched the live owners. A known slot bypasses the
        # identity lookup and suppresses automatic parent edges in pack.
        # Re-emit that edge once, then visit the value and mutable children.
        for (value,ref) in zip(xs,column)
            i=Int(ref[2])
            push!(edges,i)
            pack(value,i,true)
        end
        column
    end
    return Any["scalar_claims",visit(programs,old[2]),visit(guards,old[3]),visit(extras,old[4]),slots,Any[]]
end

function packed_scalar_claims(table::ScalarClaimTable,pack,epoch,slot,full_walk,edges=nothing)
    n=length(table)
    n>=32 || return nothing
    if !full_walk
        prior=repeated_claim_columns(table,epoch.nodes[slot],epoch.by_slot,pack,edges)
        isnothing(prior) || return prior
    end
    programs=IdDict{Any,Int}()
    guards=IdDict{Any,Int}()
    extras=IdDict{Any,Int}()
    indices=NTuple{3,Int}[]
    sizehint!(indices,n)
    codes=String[]
    for (key,claim) in table
        index_scalar_claim!(key,claim,programs,guards,extras,codes,indices) || return nothing
        # No benefit if the palettes would grow as fast as the two products.
        length(programs)+length(guards)+length(extras)<2n || return nothing
    end
    function palette(slots)
        entries=Vector{Any}(undef,length(slots))
        # Traverse definitions by row of first use, exactly like a revisited
        # column or a restored wire graph. Hash iteration order can differ
        # even when every serialized reference stays the same.
        for (value,i) in slots
            entries[i]=value
        end
        for i in eachindex(entries)
            entries[i]=pack(entries[i])
        end
        return entries
    end
    # Delay the last column until all non-table references have been seen.
    return Any["scalar_claims",palette(programs),palette(guards),palette(extras),indices,Any[]]
end

# Long private verdicts remain one logical ordered snapshot. Split only
# its immutable encoding, so Julia never specializes on a 600-field tuple
# for a 300-event prefix. A Symbol tag cannot be an event identifier.
const NUMERIC_ANSWER_PAGES=:ordered_numeric_answers_v1
function private_answer_snapshot(table::ScalarAnswerMap)
    length(table)<=32 && return scalar_answer_snapshot(table)
    pages=Any[NUMERIC_ANSWER_PAGES]
    cells=Union{String,Symbol}[]
    for (key,answer) in table
        push!(cells,key,answer)
        if length(cells)==64
            push!(pages,Tuple(cells))
            empty!(cells)
        end
    end
    isempty(cells) || push!(pages,Tuple(cells))
    Tuple(pages)
end

function restore_private_answers(snapshot,unpack)
    values=unpack(snapshot)
    values isa Tuple && !isempty(values) || error("Invalid private answer snapshot")
    if first(values)!==NUMERIC_ANSWER_PAGES
        4<=length(values)<=64 || error("Invalid private answer size")
        return restore_scalar_answers(("answer_map",values),identity)
    end
    length(values)>=3 || error("Missing private answer page")
    answers=Dict{String,Symbol}()
    for i in 2:length(values)
        cells=values[i]
        cells isa Tuple && iseven(length(cells)) && 2<=length(cells)<=64 &&
            (i==length(values) || length(cells)==64) || error("Invalid private answer page")
        append_scalar_answers!(answers,cells)
    end
    answers
end

# Assemble each proof in one call with concrete port, guard and suffix
# types. Keep the wire field order and the original answer object.
function restore_scalar_claim!(table,program,ports,guard,code,suffix,answers)
    haskey(suffix,:contrast_only) && !isempty(guard) && error("Contrast belongs to an unguarded term")
    proof=get(suffix,:numeric_cover,nothing)
    if !isnothing(proof)
        hasproperty(proof,:expression) && error("Duplicate scalar expression")
        expression=(;code,ports,guard)
        suffix=merge(suffix,(numeric_cover=merge((;expression),proof),))
    end
    table[(program,guard)]=merge((;answers),suffix)
    nothing
end

function restore_scalar_claims(entry,unpack,retain=false)
    length(entry) in (6,7) || error("Invalid scalar claim table")
    n=length(entry[5])
    n==length(entry[6]) && n>=32 || error("Invalid scalar claim count")
    columns=map(c->[unpack(v) for v in c],entry[2:4])
    all(v->v isa ScalarProgram,columns[1]) &&
        all(v->v isa Tuple{Vararg{NumericAtom}},columns[2]) &&
        all(valid_scalar_suffix,columns[3]) || error("Invalid scalar claim palette")
    codes=[string(v.code) for v in columns[1]]
    private=Dict{String,Symbol}[]
    if length(entry)==7
        isempty(entry[7]) && error("Empty private answer palette")
        for snapshot in entry[7]
            push!(private,restore_private_answers(snapshot,unpack))
        end
    end
    compact=retain && !(entry[5] isa Vector{NTuple{3,Int}})
    slots=compact ? NTuple{3,Int}[] : nothing
    compact && sizehint!(slots,n)
    table=restore_scalar_rows(entry[5],entry[6],columns,codes,private,slots,unpack)
    compact && (entry[5]=slots)
    return table
end

# Keep first-use validation in row order. Publish a compact slot vector
# only after the entire table, including private answer usage, validates.
function restore_scalar_rows(rows,refs,columns,codes,private,slots,unpack)
    n=length(rows)
    table=ScalarClaimTable()
    used=zeros(Int,3)
    last_private=0
    for (indices,ref) in zip(rows,refs)
        length(indices)==3 || error("Invalid scalar claim row")
        i=restore_scalar_slot(indices[1],used,1,length(columns[1]))
        j=restore_scalar_slot(indices[2],used,2,length(columns[2]))
        k=restore_scalar_slot(indices[3],used,3,length(columns[3]))
        isnothing(slots) || push!(slots,(i,j,k))
        answers=if strict_integer(ref)
            1<=ref<=min(last_private+1,length(private)) || error("Invalid private answer index")
            last_private=max(last_private,Int(ref))
            NumericHistory(private[Int(ref)],true)
        else
            ref isa AbstractVector && length(ref)==2 && ref[1]=="ref" || error("Invalid answer reference")
            unpack(ref)
        end
        answers isa ScalarAnswerMap || error("Invalid scalar answers")
        program=columns[1][i]::ScalarProgram
        guard=columns[2][j]
        suffix=columns[3][k]
        restore_scalar_claim!(table,program,program.ports,guard,codes[i],suffix,answers)
    end
    length(table)==n && used==length.(columns) && last_private==length(private) ||
        error("Incomplete scalar claim table")
    return table
end

function restore_scalar_slot(value,used,j,limit)
    strict_integer(value) && 1<=value<=min(used[j]+1,limit) || error("Invalid scalar claim slot")
    slot=Int(value)
    used[j]=max(used[j],slot)
    slot
end

# Compare the complete ordered contents before reusing a palette slot.
# Dictionary equality alone loses the order of positive witnesses.
function scalar_snapshot_slot!(buckets,table::ScalarAnswerMap,slot)
    h=UInt(0)
    for (key,value) in table
        h=hash(value,hash(key,h))
    end
    bucket=get!(()->Tuple{ScalarAnswerMap,Int}[],buckets,h)
    for (previous,index) in bucket
        length(table)==length(previous) && all(a==b for (a,b) in zip(table,previous)) && return index
    end
    push!(bucket,(table,slot))
    return slot
end

# An ordinal indexes each occurrence, not the content of an answer.
# 0 excluded, 1 a private map, 2 repeated within these columns.
# The first ordinal, not a hash, selects the object to compare. Keep the
# load at most 2/3 and never delete a bucket during a visit. This table is
# writer-local and cannot appear in a checkpoint or outlive this call.
struct AnswerOccurrences{T<:Integer}
    first::Vector{T}
    values::Vector{ScalarAnswerMap}
    state::Vector{UInt8}
end
private_answer(q::AnswerOccurrences,i)=q.state[i]==1

@inline function answer_index(q::AnswerOccurrences,m::ScalarAnswerMap)
    mask=length(q.first)-1
    i=Int(hash(objectid(m)) & UInt(mask))+1
    @inbounds while true
        n=Int(q.first[i])
        (iszero(n) || q.values[n]===m) && return i
        i=(i & mask)+1
    end
end

function Base.haskey(q::AnswerOccurrences,m::ScalarAnswerMap)
    i=Int(q.first[answer_index(q,m)])
    !iszero(i) && !iszero(q.state[i])
end
Base.isempty(q::AnswerOccurrences)=!any(!iszero,q.state)

function answer_occurrences(pending,epoch,::Type{T},n) where T<:Integer
    width=nextpow(2,max(4,n+cld(n,2)))
    q=AnswerOccurrences(zeros(T,width),Vector{ScalarAnswerMap}(undef,n),zeros(UInt8,n))
    offset=0
    for (_,table,_) in pending, claim in values(table)
        m=getfield(claim,1)::ScalarAnswerMap
        offset+=1
        q.values[offset]=m
        length(m)>=2 || continue
        i=answer_index(q,m)
        prior=Int(q.first[i])
        if iszero(prior)
            q.first[i]=offset
            q.state[offset]=1
        else
            q.state[prior]=2
        end
    end
    # Every external edge was visited before the answer columns. When
    # claims outnumber owner slots, query the shorter reverse index. It
    # also contains aliases retained by a stable parent, so keep checking
    # the normal sealed-branch fallback for any remaining occurrences.
    @assert offset==n
    if length(epoch.objects)<=length(epoch.by_slot)<n
        for entry in epoch.by_slot
            entry isa ScalarAnswerMap || continue
            index=Int(q.first[answer_index(q,entry)])
            iszero(index) || (q.state[index]=0)
        end
    else
        for i in eachindex(q.values)
            !iszero(q.state[i]) && haskey(epoch.objects,q.values[i]) && (q.state[i]=0)
        end
    end
    q
end

# An answer with any external reference keeps its ordinary graph identity.
# The remaining ordered snapshots are values only. Never share a mutable
# dictionary when reconstructing two different rows from the same slot.
function finish_scalar_columns!(pending,epoch,pack,enclosing,changed_slots;full_walk=false)
    n=sum(t->length(t[2]),pending;init=0)
    # Use compact ordinals when possible, with native integers for larger inputs.
    private=answer_occurrences(pending,epoch,n<=typemax(UInt32) ? UInt32 : Int,n)
    offset=0
    for (slot,table,kind) in pending
        push!(enclosing,slot)
        palette=Any[]
        indices=Dict{UInt,Vector{Tuple{ScalarAnswerMap,Int}}}()
        # Copy-on-write histories may have the very same ordered storage.
        # Cache its slot only during this table visit. The history identities
        # have already been checked individually for external aliases above.
        images=IdDict{Dict{String,Symbol},Int}()
        column=kind[6]::Vector{Any}
        sizehint!(column,length(table))
        for i in offset+1:offset+length(table)
            m=private.values[i]
            if private_answer(private,i)
                index=if !full_walk && m isa NumericHistory && m.shared
                    get!(images,m.entries) do
                        scalar_snapshot_slot!(indices,m,length(palette)+1)
                    end
                else
                    scalar_snapshot_slot!(indices,m,length(palette)+1)
                end
                index>length(palette) && push!(palette,pack(private_answer_snapshot(m)))
                push!(column,index)
            else
                push!(column,pack(m))
            end
        end
        offset+=length(table)
        isempty(palette) || push!(kind,palette)
        if isempty(palette)
            delete!(epoch.private_tables,slot)
        else
            push!(epoch.private_tables,slot)
        end
        pop!(enclosing)
        if !isequal(epoch.nodes[slot],kind)
            isnothing(epoch.nodes[slot]) || (changed_slots[]+=1)
            epoch.nodes[slot]=kind
            mark_cognitive_slot!(epoch,slot)
        end
    end
    return private
end

# A map remains its own mutable object. Only the ordered immutable contents
# are interned in the epoch, so the next observation can split any pair.
function scalar_answer_snapshot(table::ScalarAnswerMap)
    cells=Vector{Union{String,Symbol}}(undef,2length(table))
    for (i,(key,value)) in enumerate(table)
        cells[2i-1]=key
        cells[2i]=value
    end
    return Tuple(cells)
end

function restore_scalar_answers(entry,unpack)
    length(entry)==2 || error("Invalid answer snapshot")
    cells=unpack(entry[2])
    cells isa Tuple && iseven(length(cells)) || error("Invalid answer columns")
    append_scalar_answers!(Dict{String,Symbol}(),cells)
end

function append_scalar_answers!(answers,@nospecialize(cells))
    original=length(answers)
    for j in 1:2:length(cells)
        cells[j] isa String && cells[j+1] isa Symbol || error("Invalid answer entry")
        answers[cells[j]]=cells[j+1]
    end
    2(length(answers)-original)==length(cells) || error("Duplicate answer")
    return answers
end

# A scalar tuple has one slot and cannot point at a mutable owner. A vector
# of them can still change in place. Check every old edge in order before
# using it as the encoding of the current vector, including repeated edges.
function same_scalar_edges(rows::Vector{T},edges::Vector{Int},owners::Vector{Any}) where T<:CognitiveScalarFields
    isconcretetype(T) && length(rows)==length(edges) || return false
    @inbounds for i in eachindex(rows)
        rows[i]===owners[edges[i]] || return false
    end
    true
end

# An unchanged container still has mutable children. Match every scalar
# and reference in storage order, then visit the old edges individually.
const CheckedWireDictionary = Union{Dict{String,Any},Dict{String,NamedTuple},Dict{String,String}}
const CheckedWireContainer = Union{CheckedWireDictionary,Dict{String,Int},Vector{Any},Vector{Dict{String,Any}},
                                   Vector{NamedTuple},Vector{Tuple},Set{String},RelationConstructionFrontier}

# Only the immutable wire values are shared. Each mutable dictionary still
# has its own graph slot, owner and dirty bit. This index lasts one traversal,
# so it cannot keep old knowledge alive. Compare ordered cells on every hit.
const IntegerCells = Vector{Tuple{String,Int}}
const IntegerImages = Dict{UInt,IntegerCells}

function same_integer_cells(table::Dict{String,Int},cells::IntegerCells)
    length(table)==length(cells) || return false
    i=0
    for (name,value) in table
        i+=1
        cells[i]===(name,value) || return false
    end
    true
end

function integer_image!(images::IntegerImages,table::Dict{String,Int})
    key=UInt(length(table))
    for (name,value) in table
        key=hash(value,hash(name,key))
    end
    prior=get(images,key,nothing)
    !isnothing(prior) && same_integer_cells(table,prior) && return prior
    return images[key]=Tuple{String,Int}[(k,v) for (k,v) in table]
end

# A page may have a different iteration order from a locally rebuilt Dict.
# Preserve the page order verbatim and build a fresh mutable owner from it.
function restore_integer_table!(images::IntegerImages,entry)
    rows=entry[3]
    key=UInt(length(rows))
    for row in rows
        row isa Union{AbstractVector,Tuple} && length(row)==2 &&
            row[1] isa String && row[2] isa Int || error("Invalid integer feature cell")
        key=hash(row[2],hash(row[1],key))
    end
    cells=get(images,key,nothing)
    if isnothing(cells) || length(cells)!=length(rows) ||
            !all(i->cells[i]===(rows[i][1],rows[i][2]),eachindex(rows))
        cells=Tuple{String,Int}[(r[1],r[2]) for r in rows]
        images[key]=cells
    end
    # Match the original incremental construction. Size-hinting here
    # could change iteration order on a subsequent incremental write.
    table=Dict{String,Int}()
    for (name,value) in cells
        table[name]=value
    end
    length(table)==length(rows) || error("Duplicate integer feature cell")
    entry[3]=cells
    return table
end

function same_wire_container(x::Dict{String,Int},entry,edges,owners)
    entry[1]=="dict" && isempty(edges) && entry[3] isa IntegerCells && same_integer_cells(x,entry[3])
end

@inline function same_wire_child(@nospecialize(v),@nospecialize(row),owners,edges,k)
    if v isa Union{Nothing,Bool,Int,String}
        return v===row ? k : -1
    end
    # Both the writer and the page decoder use a two-cell Any vector for a
    # reference. A different representation takes the regular encoding path.
    k<length(edges) && row isa Vector{Any} && length(row)==2 && row[1]==="ref" || return -1
    i=edges[k+1]
    row[2]===i && owners[i]===v ? k+1 : -1
end

# Pass the stored row vector across the function boundary so the inner
# ordered scan can specialise on the concrete element type.
function same_wire_container(x::CheckedWireDictionary,entry,edges,owners)
    entry[1]=="dict" && same_wire_pairs(x,entry[3],edges,owners)
end
function same_wire_pairs(x,rows,edges,owners)
    length(x)==length(rows) || return false
    k=0
    i=0
    for (name,v) in x
        i+=1
        old=rows[i]
        old isa Union{Vector{Any},Vector{String}} && length(old)==2 && old[1]===name || return false
        k=same_wire_child(v,old[2],owners,edges,k)
        k>=0 || return false
    end
    k==length(edges)
end
# Work rows may repeat or contain equal programs with different owners.
# Retain the packed pairs only when each live operand still has the exact
# published slot, in both the wire and the traversal order.  The common
# revisit path must still inspect all reachable descendants.
function same_wire_container(x::Vector{Tuple},entry,edges,owners)
    length(entry)==2 && entry[1]=="scalar_work" && entry[2] isa Vector{ScalarWirePair} || return false
    same_work_rows(x,entry[2],edges,owners)
end

# Select the concrete input layout once per row. Extracting both fields
# through the abstract Tuple vector would box them on every comparison.
same_work_operands(row::T,program,guard) where {T<:ScalarClaimKey} = row[1]===program && row[2]===guard
same_work_operands(row,program,guard) = false

function same_work_rows(x::Vector{Tuple},rows::Vector{ScalarWirePair},edges,owners)
    length(rows)==length(x)>=32 && length(edges)==2length(x) || return false
    for i in eachindex(x)
        a,b=rows[i]
        p,q=a.slot,b.slot
        p==edges[2i-1] && q==edges[2i] && isassigned(owners,p) && isassigned(owners,q) &&
            same_work_operands(x[i],owners[p],owners[q]) || return false
    end
    true
end

function same_wire_container(x::Vector,entry,edges,owners)
    entry[1]=="array" && same_wire_items(x,entry[4],edges,owners)
end
function same_wire_items(x,rows,edges,owners)
    length(x)==length(rows) || return false
    k=0
    for i in eachindex(x)
        k=same_wire_child(x[i],rows[i],owners,edges,k)
        k>=0 || return false
    end
    k==length(edges)
end
function same_wire_container(x::Set{String},entry,edges,owners)
    entry[1]=="set" && isempty(edges) || return false
    rows=entry[3]
    length(x)==length(rows) && all(a===b for (a,b) in zip(x,rows))
end
function same_wire_container(x::RelationConstructionFrontier,entry,edges,owners)
    entry[1]=="struct" || return false
    rows=entry[3]
    length(rows)==fieldcount(typeof(x)) || return false
    k=0
    for i in eachindex(rows)
        k=same_wire_child(getfield(x,i),rows[i],owners,edges,k)
        k>=0 || return false
    end
    k==length(edges)
end

# An unchanged parent already supplies its children's exact slots. Revisit
# mutable JSON and leaf vectors directly, in the original DFS order. The
# parent proves only identity. A child still has to match every value and
# edge, even when it is also reachable through a sealed branch.
function revisit_cognitive_edges!(pack,epoch::CognitiveEpoch,slots,seen,unchanged_vectors,
                                  stable_owners,@nospecialize(dispatch_forecasts))
    for slot in slots
        slot in seen && continue
        x=epoch.by_slot[slot]
        entry=epoch.nodes[slot]
        if !isnothing(entry) && x!==dispatch_forecasts &&
                (isnothing(stable_owners) || x ∉ stable_owners)
            children=epoch.edges[slot]
            if x isa CheckedLeafVector && isempty(children) && isequal(x,entry[4])
                push!(seen,slot)
                unchanged_vectors[]+=1
                continue
            end
            if x isa CheckedWireContainer && same_wire_container(x,entry,children,epoch.by_slot)
                push!(seen,slot)
                revisit_cognitive_edges!(pack,epoch,children,seen,unchanged_vectors,
                    stable_owners,dispatch_forecasts)
                continue
            end
        end
        # Maintains special ownership, sealed-branch and changed-slot rules.
        pack(x,slot)
    end
end

# A ticket or a history tuple can change its concrete type at each write.
# Traverse the same fields in order without specializing a generator on every
# combination of evidence types. Wire cells carry their own type tags.
Base.@nospecializeinfer function cognitive_record_fields(pack,@nospecialize(x))
    fields=Vector{Any}(undef,fieldcount(typeof(x)))
    for i in eachindex(fields)
        fields[i]=pack(getfield(x,i))
    end
    fields
end

# IdDict is normally derived state. Direct joint observations are different:
# they survive a restart and refer to one precise rule version, never its id.
function public_trial_node(trial::PublicTrial,type_index,pack)
    fields=cognitive_record_fields(pack,trial)
    pairs=Any[]
    for (rule,answer) in trial.assessments
        haskey(trial.cache_inputs,rule) && continue
        isnothing(answer) && continue
        isempty(answer.ports) && rule.action_id==trial.action["id"] ||
            error("Unbound direct trial assessment")
        push!(pairs,Any[pack(rule),pack(answer)])
    end
    isempty(pairs) && return Any["struct",type_index,fields]
    # Preserve aliasing and the order of the actual graph slots on reopen.
    sort!(pairs;by=p->p[1][2])
    Any["trial_labels",type_index,fields,trial.sample.event_id,pairs]
end

function restore_public_trial(entry,types,unpack)
    length(entry)==5 && types[entry[2]]===PublicTrial && length(entry[3])==fieldcount(PublicTrial) &&
        entry[5] isa AbstractVector && !isempty(entry[5]) || error("Invalid trial observation record")
    trial=PublicTrial((unpack(v) for v in entry[3])...)
    trial.sample.event_id==entry[4] && isempty(trial.assessments) && isempty(trial.role_trials) &&
        isempty(trial.cache_inputs) || error("Trial observation source changed")
    previous=0
    for pair in entry[5]
        pair isa AbstractVector && length(pair)==2 || error("Invalid joint observation")
        rule,answer=unpack(pair[1]),unpack(pair[2])
        rule isa JointMechanism && answer isa JointTrialAssessment && isempty(answer.ports) &&
            rule.action_id==trial.action["id"] && !haskey(trial.assessments,rule) &&
            pair[1][2]>previous || error("Invalid direct trial assessment")
        previous=pair[1][2]
        record_trial_assessment!(trial,rule,answer)
    end
    trial
end

Base.@nospecializeinfer function pack_cognition(@nospecialize(value);store=nothing,epoch=nothing,stable_owners=nothing,
                                             dispatch_forecasts=nothing,
                                             full_walk=false,canonical_claim_index=nothing)
    isnothing(canonical_claim_index) || (isnothing(epoch) && canonical_claim_index isa ScalarClaimTable) ||
        error("Only a standalone scalar checkpoint may canonicalize its indexes")
    nodes,types = isnothing(epoch) ? (Any[],Any[]) : (epoch.nodes,epoch.types)
    objects = isnothing(epoch) ? IdDict{Any,Int}() : epoch.objects
    type_ids = isnothing(epoch) ? IdDict{Any,Int}() : epoch.type_ids
    field_labels = IdDict{Any,Vector{String}}()
    integer_images=IntegerImages()
    seen = BitSet()
    reused = BitSet()
    enclosing = Int[]
    sealed = Ref(0)
    unchanged_vectors = Ref(0)
    new_slots,changed_slots=Ref(0),Ref(0)
    new_leaves,prior_matches=Ref(0),Ref(0)
    leaf_changes=Tuple{DataType,Any,Int}[]
    proof_references,proof_reuses,frozen_forecasts=Ref(0),Ref(0),Ref(0)
    reader_actions=IdDict{Any,Nothing}()
    retained_readers=Ref(0)
    # The recursive pack closure must not capture the changing concrete
    # state type. A local reference preserves its identity for attribution.
    inspected_state = Ref{Any}(!isnothing(epoch) && value isa NamedTuple && haskey(value,:run) &&
        value.run isa NamedTuple ? get(value.run,:state,nothing) : nothing)
    first_visits = Dict{String,NamedTuple}()
    pending=Tuple{Int,ScalarClaimTable,Vector{Any}}[]
    function typeid(t)
        return get!(type_ids,t) do
            push!(types,state_type(t))
            length(types)
        end
    end
    function pack(@nospecialize(x),edge_slot::Int=0,compact::Bool=false)
        (isnothing(x) || x isa Bool || x isa String || x isa Int) && return x
        # Store only the visible text, never the backing string or Julia's
        # internal byte offsets. Typed vectors still retain their element type.
        x isa SubString{String} && return Any["substring",String(x)]
        x isa Char && return Any["char",Int(x)]
        x isa Rational && return Any["ratio",typeid(typeof(x)),string(numerator(x)),string(denominator(x))]
        x isa Symbol && return ["symbol",String(x)]
        x isa Enum && return Any["enum",typeid(typeof(x)),Int(x)]
        x isa Number && return Any["number",typeid(typeof(x)),string(x)]
        slot = edge_slot==0 ? get(objects,x,0) : edge_slot
        if isnothing(epoch)
            slot != 0 && return cognitive_slot(slot,compact)
            slot = length(nodes)+1
            push!(nodes,nothing)
            objects[x] = slot
        else
            frozen_suffix=x isa Union{NamedTuple{(:numeric_cover,)},NamedTuple{(:cover_only,:numeric_cover)}} &&
                x.numeric_cover isa FrozenNumericBody && get(x,:cover_only,false) isa Bool
            if frozen_suffix
                proof_references[]+=1
                slot==0 || (proof_reuses[]+=1)
            end
            if slot == 0
                new_slots[]+=1
                if isempty(epoch.free)
                    slot = length(nodes)+1
                    push!(nodes,nothing)
                    push!(epoch.edges,Int[])
                    push!(epoch.by_slot,x)
                else
                    slot = pop!(epoch.free)
                    epoch.by_slot[slot]=x
                end
                objects[x] = slot
                push!(epoch.live,slot)
            end
            edge_slot!=0 || isempty(enclosing) || push!(epoch.edges[last(enclosing)],slot)
            slot in seen && return cognitive_slot(slot,compact)
            # Only a previously validated, immutable proof suffix can take this branch.
            if frozen_suffix && !full_walk && !isnothing(nodes[slot])
                push!(reused,slot)
                sealed[]+=1
                return cognitive_slot(slot,compact)
            end
            # Observations, historical samples, and owned receipt claims are sealed.
            # Scalar records cannot reach mutable owners, even if they carry strings.
            action=(!full_walk && !isnothing(nodes[slot]) && x isa NamedTuple{(:origin,:reads,:watches,:proofs)}) ?
                frozen_reader_action(x) : nothing
            if !full_walk && !isnothing(nodes[slot]) && (isbits(x) || !isnothing(action) ||
                    x isa Union{PublicObservation,PublicEffects,RelationSample,FrozenReceiptClaims,SharedReceiptClaims,CognitiveScalarRecord,FrozenProofColumn,FrozenReadColumn,FrozenNumericBody,FrozenNumericCover} ||
                    x===dispatch_forecasts ||
                    !isnothing(stable_owners) && x in stable_owners)
                x===dispatch_forecasts && slot ∉ reused && (frozen_forecasts[]+=length(x))
                if !isnothing(action)
                    reader_actions[action]=nothing
                    slot ∉ reused && (retained_readers[]+=1)
                end
                push!(reused,slot)
                sealed[] += 1
                return cognitive_slot(slot,compact)
            end
            push!(seen,slot)
            # These leaf vectors cannot have outgoing object references.
            # Compare the current, ordered values to the independently packed
            # copy. Identity alone would miss an in-place edit or a resize.
            if !full_walk && x isa Union{Vector{Int},Vector{String}} && !isnothing(nodes[slot]) &&
                    isempty(epoch.edges[slot]) && isequal(x,nodes[slot][4])
                unchanged_vectors[]+=1
                return cognitive_slot(slot,compact)
            end
            if !full_walk && x isa Vector{<:CognitiveScalarFields} && !isnothing(nodes[slot]) &&
                    same_scalar_edges(x,epoch.edges[slot],epoch.by_slot)
                union!(reused,epoch.edges[slot])
                sealed[]+=length(x)
                unchanged_vectors[]+=1
                return cognitive_slot(slot,compact)
            end
            # A tuple cannot replace its fields in place. Recheck children
            # through the recorded slots, without duplicating parent edges.
            if !full_walk && !isnothing(nodes[slot]) && (
                    (x isa Tuple && nodes[slot][1]=="tuple") ||
                    (x isa NamedTuple && x!==inspected_state[] && nodes[slot][1]=="named" &&
                        (length(x)<4 || !isempty(epoch.edges[slot]) &&
                         epoch.by_slot[first(epoch.edges[slot])]===keys(x))) ||
                    (x isa CheckedWireContainer &&
                        same_wire_container(x,nodes[slot],epoch.edges[slot],epoch.by_slot)))
                revisit_cognitive_edges!(pack,epoch,epoch.edges[slot],seen,unchanged_vectors,
                    stable_owners,dispatch_forecasts)
                return cognitive_slot(slot,compact)
            end
            empty!(epoch.edges[slot])
            push!(enclosing,slot)
        end
        kind = if x isa PublicTrial
            public_trial_node(x,typeid(PublicTrial),pack)
        elseif x isa AssociationOrders
            Any["knowledge_orders",order_checkpoint(x)]
        elseif x isa AssociationIndex
            # Derive process-local hash buckets and synchronization state again.
            # The frozen ranges and independent evidence bindings survive.
            lock(x.orders.lock) do
                entry=Any["associations",pack(x.entries),pack(x.ports),pack(x.inverse_features),order_checkpoint(x.orders),x.next_path_depth]
                isempty(x.guard_bindings) || push!(entry,guard_binding_checkpoint(x.guard_bindings))
                entry
            end
        elseif x isa DependencyIndex
            # Owner declarations define the watch index. Readers can include independent plan edges.
            Any["dependency_index",pack(x.readers),pack(x.invalid),pack(x.owners),x.generation]
        elseif x isa NamedTuple
            # Forecast ports repeat the same field order across many records.
            labels = if !isnothing(epoch) && length(x)>=4
                pack(keys(x))
            else
                names=get(field_labels,typeof(x),nothing)
                if isnothing(names)
                    names=String[String(key) for key in keys(x)]
                    field_labels[typeof(x)]=names
                end
                names
            end
            if x===inspected_state[]
                # Attribute shared nodes to the first state field traversed.
                # Later readers still reference those nodes. This is only a
                # breakdown of the walk, not an estimate of exclusive savings.
                children=Any[]
                names=keys(x)
                for i in eachindex(names)
                    name,owner=names[i],getfield(x,i)
                    prior=length(seen)
                    started=time_ns()
                    push!(children,pack(owner))
                    elapsed_ns=Int(time_ns()-started)
                    first_visits[String(name)]=(;examined=length(seen)-prior,elapsed_ns)
                end
                Any["named",labels,children]
            else
                Any["named",labels,cognitive_record_fields(pack,x)]
            end
        elseif x isa Tuple
            Any["tuple",cognitive_record_fields(pack,x)]
        elseif x isa FrozenReceiptClaims
            Any["struct",typeid(typeof(x)),[pack(x.rows)]]
        elseif x isa SharedReceiptClaims
            Any["struct",typeid(typeof(x)),[pack(getfield(x,i)) for i in 1:fieldcount(typeof(x))]]
        elseif x isa Vector{Tuple} && !isnothing(epoch) && length(x)>=32 && all(k->k isa ScalarClaimKey,x)
            # Work shares both axes with the claim table but has its own order
            # and may revisit the same pair. Never deduplicate the work list.
            packed_scalar_work(x,pack,epoch,seen,slot)
        elseif x isa FrozenProofColumn
            Any["proof_column",typeid(eltype(x)),[pack(v) for v in x]]
        elseif x isa FrozenReadColumn
            Any["read_column",typeid(eltype(x)),[pack(v) for v in x]]
        elseif x isa AbstractArray
            element = eltype(x)
            data = if element === UInt8 && !isnothing(store) && length(x) >= 256
                (;blob=write_blob(store,vec(x)))
            elseif element === UInt8
                bytes2hex(vec(x))
            else
                [pack(v) for v in vec(x)]
            end
            Any["array",typeid(element),size(x),data,x isa BitArray]
        elseif x isa AbstractDict
            # Storage sharing is local. Keep the existing external wire type.
            wire_type=x isa NumericHistory ? Dict{String,Symbol} : typeof(x)
            # Trial caches are recomputed. Direct observations are recorded
            # by their owning trial with references to the exact rules.
            columns=x isa DigestPairTable && !isnothing(epoch) && !isnothing(store) ?
                digest_pair_columns(x,store,epoch,slot) : nothing
            claims=x isa ScalarClaimTable && !isnothing(epoch) ? packed_scalar_claims(x,pack,epoch,slot,full_walk,epoch.edges[slot]) : nothing
            if !isnothing(claims)
                push!(pending,(slot,x,claims))
                claims
            elseif x isa ScalarAnswerMap && !isnothing(epoch) && 2<=length(x)<=32
                # Very long histories avoid specializing Julia on a large tuple.
                Any["answer_map",pack(scalar_answer_snapshot(x))]
            elseif x === canonical_claim_index || (!isnothing(canonical_claim_index) && x isa AbstractDict{String})
                # Standalone scalar snapshots include unordered event, feature,
                # role and answer indexes. A rehash of any one of them affects
                # subsequent reference numbers. Keep the original objects and
                # all vectors, especially order, work, and proof occurrences.
                ordered=collect(keys(x))
                if x===canonical_claim_index
                    sort!(ordered;by=k->(k[1].code,k[1].ports,k[2]))
                else
                    sort!(ordered)
                end
                Any["dict",typeid(wire_type),[[pack(k),pack(x[k])] for k in ordered]]
            elseif x isa Dict{String,Int} && !isnothing(epoch)
                Any["dict",typeid(typeof(x)),integer_image!(integer_images,x)]
            elseif isnothing(columns)
                entries = x isa IdDict ? [] : [[pack(k),pack(v)] for (k,v) in x]
                Any["dict",typeid(wire_type),entries]
            else
                Any["digest_pairs",typeid(typeof(x)),columns.blob,columns.slots,[pack(v) for v in columns.palette]]
            end
        elseif x isa AbstractSet
            Any["set",typeid(typeof(x)),[pack(v) for v in x]]
        else
            Any["struct",typeid(typeof(x)),[pack(getfield(x,k)) for k in fieldnames(typeof(x))]]
        end
        if isnothing(epoch)
            nodes[slot] = kind
        else
            pop!(enclosing)
            if kind[1]!="scalar_claims" && !isequal(nodes[slot],kind)
                isnothing(nodes[slot]) || (changed_slots[]+=1)
                x isa ScalarClaimTable && delete!(epoch.private_tables,slot)
                if x isa CheckedLeafVector
                    if isnothing(nodes[slot])
                        new_leaves[]+=1
                        haskey(epoch.leaf_values,(typeof(x),kind[4])) && (prior_matches[]+=1)
                    else
                        push!(leaf_changes,(typeof(x),nodes[slot][4],-1))
                    end
                    push!(leaf_changes,(typeof(x),kind[4],1))
                end
                nodes[slot] = kind
                mark_cognitive_slot!(epoch,slot)
            end
        end
        return cognitive_slot(slot,compact)
    end
    root = pack(value)
    if !isnothing(epoch)
        # The existing owner -> origin -> action edges survive. Visit each
        # mutable action once, outside all owners, without adding a root edge.
        foreach(pack,keys(reader_actions))
        private=finish_scalar_columns!(pending,epoch,pack,enclosing,changed_slots;full_walk)
        # Packing already marked everything it visited. Only descendants of
        # the reused records can still be missing from the new root.
        examined = length(seen)
        reachable = isempty(reused) ? seen : copy(seen)
        todo = collect(reused)
        while !isempty(todo)
            slot = pop!(todo)
            slot in reachable && continue
            push!(reachable,slot)
            append!(todo,epoch.edges[slot])
        end
        # A previously private answer in a sealed branch might now also be
        # reachable through a new table or a direct reader. Rebuild the
        # whole graph before publication so both paths name the same node.
        # With no table candidate and no answer object in the visited
        # graph the two possible alias paths are both empty. Do not rescan
        # millions of closed declarations in unrelated intervention commits.
        if !isempty(reused) && !isempty(epoch.private_tables) &&
                (!isempty(private) || any(s->epoch.by_slot[s] isa ScalarAnswerMap,seen))
            for slot in epoch.private_tables
                slot ∉ seen && slot in reachable || continue
                x=epoch.by_slot[slot]::ScalarClaimTable
                if any(c->haskey(private,c.answers) || get(objects,c.answers,0) in seen,values(x))
                    update_leaf_index!(epoch,leaf_changes)
                    return pack_cognition(value;store,epoch,full_walk=true)
                end
            end
        end
        for slot in setdiff(epoch.live,reachable)
            owner=epoch.by_slot[slot]
            owner isa CheckedLeafVector && push!(leaf_changes,(typeof(owner),nodes[slot][4],-1))
            delete!(objects,epoch.by_slot[slot])
            epoch.by_slot[slot]=nothing
            delete!(epoch.private_tables,slot)
            nodes[slot] = nothing
            # The next owner of a free slot may have no edges. An empty
            # vector otherwise keeps the entire retired queue's allocation.
            sizehint!(empty!(epoch.edges[slot]),0)
            delete!(epoch.digest_columns,slot)
            push!(epoch.free,slot)
            # A slot outside the new root no longer affects the saved graph.
            # Reusing that slot marks its page dirty before the next publication.
        end
        update_leaf_index!(epoch,leaf_changes)
        epoch.live=reachable
        incremental=(;new_slots=new_slots[],changed_slots=changed_slots[],
            new_leaf_slots=new_leaves[],new_leaf_prior_matches=prior_matches[],
            unchanged_slots=examined-new_slots[]-changed_slots[],full_walk,proof_references=proof_references[],
            proof_reuses=proof_reuses[],dispatch_forecasts=frozen_forecasts[],
            retained_readers=retained_readers[],reader_actions=length(reader_actions))
        return (;root,examined,sealed=sealed[],reachable=length(reachable),unchanged_vectors=unchanged_vectors[],first_visits,incremental)
    end
    return (;schema_version=1,types,nodes,root)
end

# Visit a heterogeneous row once, in wire order. A generator over these
# values repeatedly widens its intermediate array and specializes on the
# observed type sequence. Only the final tuple needs the concrete types.
function restore_cognitive_tuple(unpack,fields)
    fields isa AbstractVector || error("Invalid cognitive tuple fields")
    # The native short-tuple path needs no scratch array.
    length(fields)<=10 && firstindex(fields)==1 && return ntuple(i->unpack(fields[i]),length(fields))
    values=Vector{Any}(undef,length(fields))
    for (i,v) in enumerate(fields)
        values[i]=unpack(v)
    end
    Tuple(values)
end

function unpack_cognition(wire;store=nothing,epoch=nothing)
    wire["schema_version"] == 1 || error("Unsupported cognitive checkpoint")
    types = restore_type.(wire["types"])
    nodes = wire["nodes"]
    # Row ids already address the node array. A slot is unassigned until
    # its value is complete. Seen but unassigned means a back edge.
    objects = Vector{Any}(undef,length(nodes))
    integer_images=IntegerImages()
    seen = BitSet()
    edges = isnothing(epoch) ? nothing : [Int[] for _ in nodes]
    enclosing = Ref(0)
    function unpack(row)
        !(row isa AbstractVector) && return row
        tag = row[1]
        if tag=="substring"
            length(row)==2 && row[2] isa String || error("Invalid cognitive substring")
            return SubString(row[2])
        end
        tag == "char" && return Char(row[2])
        tag == "ratio" && return types[row[2]](parse(BigInt,row[3]),parse(BigInt,row[4]))
        tag == "symbol" && return Symbol(row[2])
        tag == "enum" && return types[row[2]](row[3])
        tag == "number" && return parse(types[row[2]],row[3])
        tag=="ref" && length(row)==2 || error("Invalid cognitive reference")
        slot=row[2]
        strict_integer(slot) && 1<=slot<=length(nodes) || error("Invalid cognitive reference")
        id=Int(slot)::Int
        parent = enclosing[]
        isnothing(edges) || parent == 0 || push!(edges[parent],id)
        isassigned(objects,id) && return objects[id]
        id in seen && error("Cyclic cognitive data")
        push!(seen,id)
        enclosing[] = id
        entry = nodes[id]
        kind = entry[1]
        result = if kind == "trial_labels"
            restore_public_trial(entry,types,unpack)
        elseif kind == "knowledge_orders"
            restore_orders(entry[2])
        elseif kind == "associations"
            depth=length(entry)>=6 ? Int(entry[6]) : 2
            depth>=2 || error("Invalid relation path depth in cognition")
            index=AssociationIndex(unpack(entry[2]),unpack(entry[3]),unpack(entry[4]),restore_orders(entry[5]),depth)
            length(entry)>=7 && restore_guard_bindings!(index.guard_bindings,entry[7])
            restore_association_domain_ports!(index)
        elseif kind == "dependency_index"
            length(entry)==5 || error("Invalid cognitive dependency index")
            restore_dependency_index(unpack(entry[2]),unpack(entry[3]),unpack(entry[4]),entry[5])
        elseif kind == "named"
            length(entry)==3 && entry[2] isa AbstractVector && entry[3] isa AbstractVector ||
                error("Invalid cognitive record")
            labels=entry[2]
            names = if length(labels)==2 && labels[1]=="ref" && strict_integer(labels[2])
                unpack(labels)
            else
                all(v->v isa AbstractString,labels) || error("Invalid cognitive field label")
                Tuple(Symbol.(labels))
            end
            names isa Tuple{Vararg{Symbol}} && length(names)==length(entry[3]) ||
                error("Invalid cognitive field names")
            NamedTuple{names}(restore_cognitive_tuple(unpack,entry[3]))
        elseif kind == "tuple"
            length(entry)==2 || error("Invalid cognitive tuple")
            restore_cognitive_tuple(unpack,entry[2])
        elseif kind == "proof_column"
            length(entry)==3 && strict_integer(entry[2]) && entry[3] isa AbstractVector ||
                error("Invalid immutable proof column")
            FrozenProofColumn{types[entry[2]]}(unpack(v) for v in entry[3])
        elseif kind == "read_column"
            length(entry)==3 && strict_integer(entry[2]) && entry[3] isa AbstractVector ||
                error("Invalid receipt read column")
            FrozenReadColumn{types[entry[2]]}(unpack(v) for v in entry[3])
        elseif kind == "array"
            element = types[entry[2]]
            dims = Tuple(Int.(entry[3]))
            raw = if element === UInt8
                entry[4] isa AbstractDict ? read_blob(store,entry[4]["blob"]) : hex2bytes(entry[4])
            else
                element[unpack(v) for v in entry[4]]
            end
            if !isnothing(epoch)
                # Keep the same in-memory representation as the writer. The
                # verified page remains responsible for the exact disk bytes.
                entry[3] = dims
                entry[4] isa AbstractDict && (entry[4] = (;blob=entry[4]["blob"]))
            end
            shaped = reshape(raw,dims)
            entry[5] ? BitArray(shaped) : shaped
        elseif kind == "scalar_work"
            restore_scalar_work(entry,unpack,!isnothing(epoch),length(nodes))
        elseif kind == "scalar_claims"
            restore_scalar_claims(entry,unpack,!isnothing(epoch))
        elseif kind == "answer_map"
            restore_scalar_answers(entry,unpack)
        elseif kind == "digest_pairs"
            restore_digest_pairs(entry,types,store,unpack)
        elseif kind == "dict" && !isnothing(epoch) && types[entry[2]]===Dict{String,Int}
            restore_integer_table!(integer_images,entry)
        elseif kind == "dict"
            dict = types[entry[2]]()
            for (k,v) in entry[3]
                dict[unpack(k)] = unpack(v)
            end
            dict
        elseif kind == "set"
            types[entry[2]]([unpack(v) for v in entry[3]])
        elseif kind == "struct"
            T = types[entry[2]]
            T===PublicTrial && length(entry)!=3 && error("Invalid trial observation tag")
            T <: AbstractString && error("Strings require their closed value encoding")
            fields=entry[3]
            if T in (ActiveMechanism,JointTrialAssessment,MotionBinding,MotionExample,GuardSearch) && length(fields)==fieldcount(T)-1
                T((unpack(v) for v in fields)...)
            elseif T===GuardSearch
                restore_guard_proofs(T((unpack(v) for v in fields)...))
            elseif T===PublicTrial && length(fields)==5
                sample,action,effects,assessments,_=map(unpack,fields)
                # Old null and port-level memo entries lack a binding version.
                filter!(pair->!isnothing(last(pair)) && isempty(last(pair).ports),assessments)
                PublicTrial(sample,action,effects,assessments,IdDict())
            elseif T===ProjectionMemory && length(fields)==fieldcount(T)-1
                ProjectionMemory((unpack(v) for v in fields)...)
            elseif T===TransitionMemory && length(fields)==fieldcount(T)-1
                TransitionMemory((unpack(v) for v in fields)...,SlotSearch())
            elseif T===TransitionMemory && length(fields) in (fieldcount(T)-2,fieldcount(T)-3)
                values=Any[unpack(v) for v in fields]
                length(values)==fieldcount(T)-3 && push!(values,SupportRelationSearch())
                restore_support_dependencies!(TransitionMemory(values...,DependencyIndex(),SlotSearch()))
            elseif T===RelationPredicate && length(fields)==7
                # Preserve pre-publication snapshots without assigning a later head.
                RelationPredicate((unpack(v) for v in fields)...,nothing)
            elseif T===RelationEvaluation && 10<=length(fields)<fieldcount(T)
                values=Any[unpack(v) for v in fields]
                length(values)==10 && push!(values,DependencyIndex())
                length(values)==11 && push!(values,0)
                RelationEvaluation(values...,IdDict())
            elseif T===RelationExecution && length(fields)==fieldcount(T)-1
                T((unpack(v) for v in fields)...,0)
            elseif T===EffectConfirmationState && length(fields)==3
                EffectConfirmationState(map(unpack,fields)...)
            elseif T===DependencyIndex && length(fields)==5
                readers,invalid,owners,watches,generation=map(unpack,fields)
                restore_dependency_index(readers,invalid,owners,generation,watches)
            elseif T===DependencyIndex && length(fields)==2
                restore_dependency_index(unpack(fields[1]),unpack(fields[2]),Dict{String,NamedTuple}(),0)
            elseif T===KnowledgeAccess && length(fields) in (fieldcount(T)-2,fieldcount(T)-1)
                KnowledgeAccess((unpack(v) for v in fields)...,(Dict() for _ in length(fields)+1:fieldcount(T))...)
            elseif T===RelationConstructionBank && length(fields)==12
                # The generator branch appended method_tasks directly after effect_failures.
                RelationConstructionBank((unpack(v) for v in fields[1:11])...,
                    (Dict() for _ in 1:4)...,unpack(fields[12]),Dict(),Dict())
            elseif T===RelationConstructionBank && length(fields) in (3,5,6,7,8,10,11,15,16)
                RelationConstructionBank((unpack(v) for v in fields)...,(Dict() for _ in length(fields)+1:fieldcount(T))...)
            elseif T===VisualContinuation && length(fields)==fieldcount(T)-1
                VisualContinuation((unpack(v) for v in fields)...)
            elseif T===VisualTransition && length(fields)==3
                VisualTransition((unpack(v) for v in fields)...)
            elseif T===FrontierRoute && length(fields)==5
                FrontierRoute((unpack(v) for v in fields)...)
            elseif T===GoalProjection && length(fields)==9
                # Old snapshots did not carry command-boundary evidence.
                GoalProjection((unpack(v) for v in fields)...,nothing)
            elseif T===ProjectedEdge && length(fields) in (3,4)
                ProjectedEdge((unpack(v) for v in fields)...)
            elseif T===OnlineKnowledge && fieldcount(T)-4<=length(fields)<fieldcount(T)
                values=Any[unpack(v) for v in fields]
                lacked_index=length(values)<fieldcount(T)-2
                length(values)==fieldcount(T)-4 && push!(values,Dict{String,NamedTuple}())
                lacked_index && push!(values,DependencyIndex())
                length(values)==fieldcount(T)-2 && push!(values,RelationConstructionBank())
                knowledge=OnlineKnowledge(values...,KnowledgeAccess())
                if lacked_index
                    for owner in Base.values(knowledge.open_repairs)
                        watch_open_repair!(knowledge,owner.request)
                    end
                end
                knowledge
            elseif T===RelationTable && length(fields)==7
                RelationTable((unpack(v) for v in fields)...,:observation)
            else
                length(fields)==fieldcount(T) || error("Cognitive field schema changed for $T")
                T((unpack(v) for v in fields)...)
            end
        else
            error("Unknown cognitive data tag")
        end
        objects[id] = result
        enclosing[] = parent
        return result
    end
    root = unpack(wire["root"])
    if !isnothing(epoch)
        # Do not specialize Pair{typeof(value),Int} for every decoded shape.
        # IdDict accepts heterogeneous keys and preserves last-slot wins.
        identities = IdDict{Any,Int}()
        sizehint!(identities,length(seen))
        for id in seen
            identities[objects[id]]=id
        end
        # Decoder interning can make equal immutable values share an identity.
        # In that case retain the decoded graph and start a fresh writer.
        if length(identities)==length(seen)
            epoch.objects = identities
            epoch.nodes = nodes
            epoch.edges = edges
            epoch.free = Int[]
            epoch.live=seen
            epoch.by_slot=objects
            epoch.private_tables=BitSet(i for i in epoch.live if
                nodes[i][1]=="scalar_claims" && length(nodes[i])==7)
            empty!(epoch.leaf_values)
            update_leaf_index!(epoch,((typeof(objects[i]),nodes[i][4],1)
                for i in epoch.live if objects[i] isa CheckedLeafVector))
            for slot in eachindex(nodes)
                isassigned(objects,slot) && continue
                objects[slot]=nothing
                # Shared pages can still carry older, unreachable rows.
                nodes[slot] = nothing
                push!(epoch.free,slot)
            end
            epoch.types = wire["types"]
            epoch.type_ids = IdDict{Any,Int}(t=>i for (i,t) in enumerate(types))
        end
    end
    return root
end

function cognitive_build(store,config=nothing)
    supervision = store_path(store,"supervision.json")
    if !isfile(supervision)
        isnothing(config) && error("Direct cognitive recovery requires its original run configuration")
        root = dirname(dirname(dirname(@__DIR__)))
        files = String[joinpath(root,"scripts","run.jl"),joinpath(root,"Cargo.lock"),config.path]
        append!(files,[joinpath(@__DIR__,f) for f in sort(readdir(@__DIR__)) if endswith(f,".jl")])
        for field in ("policy_file","engine")
            push!(files,config.learning[field])
        end
        for path in values(something(config.compute,Dict()))
            push!(files,path)
        end
        return (;build=content_hash(JSON.json([content_hash(read(p)) for p in files])),
            config=content_hash(read(config.path)),julia=string(VERSION))
    end
    launch = read_json(supervision)
    # Both identities are pinned at process launch by the supervisor.
    sources = [content_hash(read(joinpath(@__DIR__,f))) for f in sort(readdir(@__DIR__)) if endswith(f,".jl")]
    return (;build=launch["learning_build"],config=launch["config_sha256"],
        engine=launch["engine_identity"],policy=launch["policy_sha256"],julia=string(VERSION),
        julia_sources=content_hash(JSON.json(sources)))
end

# Content boundaries depend only on the trailing bytes. Inserting a new
# observation therefore does not shift the rest of the snapshot's chunks.
const COGNITIVE_GEAR = ntuple(256) do i
    x = UInt64(i) * 0x9e3779b97f4a7c15
    x = (x ⊻ (x >> 30)) * 0xbf58476d1ce4e5b9
    x = (x ⊻ (x >> 27)) * 0x94d049bb133111eb
    x ⊻ (x >> 31)
end

function cognitive_duration(f,metrics,label)
    isnothing(metrics) && return f()
    start=time_ns()
    value=f()
    metrics[label]=get(metrics,label,0)+Int(time_ns()-start)
    return value
end

function write_cognitive_owner(store,bytes;metrics=nothing)
    return write_cognitive_chunks(store,bytes,false;metrics)
end

# libdeflate emits ordinary zlib frames. Probe once at runtime so precompilation
# cannot bind the optional encoder to a different machine. Readers are unchanged.
function cognitive_zlib_available(name)
    handle=Base.Libc.Libdl.dlopen_e(name)
    handle==C_NULL && return false
    try
        all(s->Base.Libc.Libdl.dlsym_e(handle,s)!=C_NULL,
            (:libdeflate_alloc_compressor,:libdeflate_free_compressor,
             :libdeflate_zlib_compress_bound,:libdeflate_zlib_compress))
    finally
        Base.Libc.Libdl.dlclose(handle)
    end
end

const COGNITIVE_LIBDEFLATE=Base.OncePerProcess{Bool}(() -> cognitive_zlib_available("libdeflate.so.0"))

function cognitive_zlib_encode(source::Vector{UInt8},native::Bool)
    native || return transcode(CodecZlib.ZlibCompressor(;level=1),source)
    compressor=ccall((:libdeflate_alloc_compressor,"libdeflate.so.0"),Ptr{Cvoid},(Cint,),7)
    compressor==C_NULL && throw(OutOfMemoryError())
    try
        bound=ccall((:libdeflate_zlib_compress_bound,"libdeflate.so.0"),Csize_t,
                    (Ptr{Cvoid},Csize_t),compressor,length(source))
        data=Vector{UInt8}(undef,Int(bound))
        n=ccall((:libdeflate_zlib_compress,"libdeflate.so.0"),Csize_t,
                (Ptr{Cvoid},Ptr{UInt8},Csize_t,Ptr{UInt8},Csize_t),
                compressor,source,length(source),data,bound)
        0<n<=bound || error("Invalid compressed cognitive chunk")
        resize!(data,Int(n))
    finally
        ccall((:libdeflate_free_compressor,"libdeflate.so.0"),Cvoid,(Ptr{Cvoid},),compressor)
    end
end


const COGNITIVE_LARGE_MIN=131_072
const COGNITIVE_LARGE_MAX=1_048_576
const COGNITIVE_LARGE_MASK=0x3ffff

# Both a materialized page and a streaming producer use the same codec contest,
# verification receipts, raw fallbacks and content addresses.
function publish_cognitive_chunk!(store,chunks,raw_chunks,source,whole,metrics)
    whole_digest=nothing
    # The raw receipt remains independently addressable. This choice
    # controls the physical representation read by cognitive recovery.
    native=length(source)>=65_536 && COGNITIVE_LIBDEFLATE()
    encoded = () -> cognitive_duration(metrics,"codec_ns") do
        cognitive_zlib_encode(source,native)
    end
    certified = Ref{Any}(nothing)
    decision = if isnothing(COMPRESSION_RUN[])
        (;value=encoded(),alternate=true)
    else
        digest = if whole
            whole_digest=cognitive_duration(()->content_hash(source),metrics,"raw_hash_ns")
        else
            content_hash(source)
        end
        ledger=COMPRESSION_RUN[]
        # Same run, codec, compression level and sealed byte string.
        # The physical winner is reconsidered on every use: material
        # already on disk and the metadata cost may have changed.
        key=(store.public_dir,digest,length(source),native ? 7 : 1)
        prior=lock(() -> get(ledger.certified_zlib,key,nothing),ledger.lock)
        hit=!isnothing(prior) && isfile(blob_path(store,prior))
        built = @timed if hit
            count_work!("chunk_encodes_skipped")
            cognitive_duration(()->read_blob(store,prior),metrics,"codec_ns")
        else
            encoded()
        end
        raw_live = isfile(store_path(store,"blobs",digest))
        # read_blob verified the compressed bytes on this use.
        # Recheck physical presence even when the bytes were reused.
        hit && count_work!("checkpoint_codec_hash_reuses")
        coded_id=hit ? prior : content_hash(built.value)
        coded_live = isfile(store_path(store,"blobs",coded_id))
        before = isempty(raw_chunks) ? (;codec="zlib-gear-v1") : (;codec="gear-v2",raw_chunks)
        after = (;codec="gear-v2",raw_chunks=[raw_chunks;length(chunks)+1])
        metadata = ncodeunits(JSON.json(after))-ncodeunits(JSON.json(before))
        reads = [digest,string(raw_live,"/",coded_live,"/",metadata)]
        selected=cognitive_duration(metrics,"compression_verification_and_receipts_ns") do
            compression_choice(:raw,"cognitive-chunk-"*digest,reads,()->source,()->built.value,
                (plain,coded)->transcode(CodecZlib.ZlibDecompressor,coded)==plain;
                consumer="cognitive-owner-reader",objective=:stored_bytes,
                size_cost=(plain,coded)->((raw_live ? 0 : length(plain))+metadata,coded_live ? 0 : length(coded)),
                setup_ns=compression_ns(built),setup_allocated=built.bytes,certified_operands=certified)
        end
        if !isnothing(certified[]) && certified[].alternative.storage=="blobs"
            lock(() -> ledger.certified_zlib[key]=certified[].alternative.sha256,ledger.lock)
        end
        selected
    end
    stored = if decision.alternate && !isnothing(certified[])
        # A fresh reversible certificate already sealed its compressed operand.
        certified[].alternative.sha256
    else
        cognitive_duration(()->write_blob(store,decision.value),metrics,"content_write_and_verify_ns")
    end
    push!(chunks,stored)
    decision.alternate || push!(raw_chunks,length(chunks))
    return whole_digest
end

function write_cognitive_chunks(store,bytes,single;metrics=nothing)
    first = 1
    rolling = zero(UInt64)
    chunks = String[]
    raw_chunks = Int[]
    large=length(bytes)>=COGNITIVE_LARGE_MIN
    min_bytes,max_bytes,mask=large ? (COGNITIVE_LARGE_MIN,COGNITIVE_LARGE_MAX,COGNITIVE_LARGE_MASK) : (16_384,262_144,0xffff)
    # Packed pages already supply their one exact boundary. No rolling
    # hash, per-byte scan or temporary slice is needed for that case.
    whole_digest=nothing
    indices=single && !isempty(bytes) ? (lastindex(bytes):lastindex(bytes)) : eachindex(bytes)
    for i in indices
        single || (rolling = (rolling << 1) + COGNITIVE_GEAR[Int(bytes[i])+1])
        count = i-first+1
        if i==lastindex(bytes) || !single && (count>=max_bytes || (count>=min_bytes && iszero(rolling & mask)))
            source = count==length(bytes) && bytes isa Vector{UInt8} ? bytes :
                Vector{UInt8}(@view bytes[first:i])
            digest=publish_cognitive_chunk!(store,chunks,raw_chunks,source,source===bytes,metrics)
            isnothing(digest) || (whole_digest=digest)
            first = i+1
            rolling = zero(UInt64)
        end
    end
    isnothing(whole_digest) || count_work!("checkpoint_source_hash_reuses")
    digest=isnothing(whole_digest) ? cognitive_duration(()->content_hash(bytes),metrics,"raw_hash_ns") : whole_digest
    return cognitive_chunk_owner(chunks,raw_chunks,length(bytes),digest)
end

function cognitive_chunk_owner(chunks,raw_chunks,bytes,digest)
    owner = (;codec="zlib-gear-v1",chunks,bytes,sha256=digest)
    return isempty(raw_chunks) ? owner : merge(owner,(;codec="gear-v2",raw_chunks))
end

function read_cognitive_owner(store,owner)
    owner isa String && return read_blob(store,owner)
    if owner["codec"]==COGNITIVE_PACK
        return JSON.json(Vector{UInt8},read_cognitive_page(store,owner))
    end
    owner["codec"] in ("zlib-gear-v1","gear-v2") || error("Unsupported cognitive owner encoding")
    raw = owner["codec"]=="gear-v2" ? Set{Int}(owner["raw_chunks"]) : Set{Int}()
    all(i->1<=i<=length(owner["chunks"]),raw) || error("Invalid raw cognitive chunk position")
    bytes = UInt8[]
    for (i,key) in enumerate(owner["chunks"])
        payload = read_blob(store,key)
        append!(bytes,i in raw ? payload : transcode(CodecZlib.ZlibDecompressor,payload))
    end
    length(bytes)==owner["bytes"] && content_hash(bytes)==owner["sha256"] ||
        error("Cognitive owner identity mismatch")
    return bytes
end

include("CognitiveStream.jl")
include("CognitivePages.jl")
include("ConstructionCursors.jl")

"""Bind the completed source prefix and any unfinished source work to the epoch."""
function source_watermarks!(store,event,phase,previous,parent)
    prior = isnothing(previous) ? nothing : get(previous,"source_watermarks",nothing)
    confirmed = event["event_id"]
    if phase=="source_semantics"
        !isnothing(prior) && previous["changes"]["phase"]=="dispatch" &&
            prior["completed"]==previous["event"]==event["before_ref"] ||
            error("Source continuation lacks its original dispatch epoch")
        scope = (;confirmed,completed=prior["completed"],proof=prior["proof"],
            continuation=(;event=confirmed,stage=phase,dispatch=parent))
        return haskey(prior,"proof_storage") ? merge(scope,(;proof_storage=prior["proof_storage"])) : scope
    end
    if !isnothing(prior) && prior["completed"]==confirmed
        return prior
    end
    phase in ("event_fit","settled") || error("Dispatch would read an unverified source phase")
    if event["action"]["id"]!=0
        !isnothing(prior) && prior["confirmed"]==confirmed &&
            prior["continuation"]["event"]==confirmed ||
            error("Ordinary source semantics have no committed ingestion")
    end
    file = read(store_path(store,"grounding",confirmed*".json"))
    artifact = parse_json(String(copy(file)))
    artifact["event"]==confirmed && artifact["before"]==event["before_ref"] &&
        artifact["response_blob"]==event["response_blob"] &&
        artifact["source_semantics"]["event"]==confirmed ||
        error("Source completion references a different confirmed receipt")
    # The grounding receipt was already published atomically. Keep its exact
    # content identity in the epoch so replay can verify the original file.
    return (;confirmed,completed=confirmed,proof=content_hash(file),proof_storage="grounding",continuation=nothing)
end

# These checks read only selected fields. A new concrete ticket type
# should not compile another copy of the whole progress calculation.
Base.@nospecializeinfer function cognitive_progress(event,phase,previous,parent,@nospecialize(run),@nospecialize(work))
    prior = isnothing(previous) ? nothing : get(previous,"cognitive_progress",nothing)
    pending = isnothing(prior) ? Dict{String,Any}() : Dict{String,Any}(prior["open"])
    totals = Dict(k=>(isnothing(prior) ? 0 : prior["counts"][k]) for k in ("N","L","R","T","F","O"))
    settled = isnothing(prior) ? nothing : prior["latest"]
    closed = NamedTuple[]
    closure = run.state.intervention_closure
    ref = event["event_id"]
    if !isnothing(work)
        prior_work = get(pending,ref,nothing)
        if isnothing(prior_work)
            phase=="source_semantics" && !isnothing(previous) && previous["changes"]["phase"]=="dispatch" ||
                error("Cognitive work has no original dispatch")
            totals["N"] += 1
            dispatch = parent
            pending[ref] = Dict("before"=>work.before,"response"=>work.response,"sequence"=>event["sequence"],
                "dispatch"=>dispatch,"decision"=>work.ticket.decision_sha256,"status"=>nothing)
        end
    elseif phase=="settled" && event["action"]["id"]!=0
        !isnothing(prior) && prior["confirmed"]==ref ||
            error("Ordinary cognition cannot close an unregistered intervention")
    end
    for key in sort!(collect(keys(pending));by=k->pending[k]["sequence"])
        root=pending[key]
        status=root["status"]
        isnothing(status) || (totals[status]-=1)
        if haskey(closure.verdicts,key)
            certificate=closure.verdicts[key]
            totals[certificate.verdict]+=1
            settled=(;event=key,certificate...,dispatch=root["dispatch"])
            push!(closed,settled)
            delete!(pending,key)
        else
            next=closure.unfinished[key]
            next.before==root["before"] && next.response==root["response"] &&
                next.ticket.decision_sha256==root["decision"] || error("An unfinished intervention changed its original reads")
            status=intervention_work_status(next)
            root=merge(root,Dict("stage"=>String(next.stage),"status"=>status,"failure"=>next.failure))
            if hasproperty(next,:first_timeout)
                root["first_timeout"]=next.first_timeout
            end
            if hasproperty(next,:endpoint_timeout)
                root["endpoint_timeout"]=next.endpoint_timeout
                root["timeout_binding"]=get(next,:timeout_binding,nothing)
            end
            if hasproperty(next,:endpoint_failure)
                root["endpoint_failure"]=next.endpoint_failure
                root["timeout_binding"]=get(next,:timeout_binding,nothing)
            end
            if hasproperty(next,:required_endpoints)
                root["required_endpoints"]=next.required_endpoints
            end
            observations=get(get(next,:fit,(;)),:output_observation_gains,())
            if !isempty(observations)
                root["output_observation_gains"]=verified_output_observation_gains(run.state.knowledge.constructions,observations)
            end
            required_open=get(get(next,:fit,(;)),:required_open,())
            if !isempty(required_open)
                root["required_open"]=[(;d.parent,queries=getproperty.(d.queries,:query_ref)) for d in required_open]
                root["completed_open"]=getproperty.(get(next,:completed_open_repairs,NamedTuple[]),:parent)
            end
            continuations=get(get(next,:fit,(;)),:continuations,())
            if !isempty(continuations)
                root["open_continuations"]=[c.answer.request for c in continuations]
                root["completed_continuations"]=getproperty.(get(next,:continued_open,NamedTuple[]),:request)
            end
            required_program=get(get(next,:fit,(;)),:required_program,nothing)
            if !isnothing(required_program)
                root["required_program"]=required_program.root
                root["completed_program"]=get(next,:completed_program_condition,nothing)
            end
            recovered=get(get(next,:fit,(;)),:required_recovered_programs,())
            if !isempty(recovered)
                root["required_recovered_programs"]=[d.root for d in recovered]
                root["completed_recovered_programs"]=get(next,:completed_recovered_programs,[])
            end
            if hasproperty(next,:endpoint_fit_memory)
                root["isolated_endpoint_fits"]=sort!(collect(keys(next.endpoint_fit_memory.candidates)))
            end
            pending[key]=root
            totals[status]+=1
        end
    end
    Set(keys(pending))==Set(keys(closure.unfinished)) || error("Checkpoint lost a required work root")
    if phase=="dispatch" && get(run,:enforce_ordinary_closure,false) && run.ticket.kind==:action
        totals["F"]==0 || error("Ordinary dispatch blocked by a failed confirmed intervention (F)")
        all(r->timed_dispatch_exception(r["failure"],get(r,"endpoint_timeout",nothing),r["status"]),values(pending)) ||
            error("Ordinary dispatch requires completed cognition or a measured optimization timeout")
    end
    if phase=="dispatch" && !isempty(pending)
        independent=get(run.ticket,:cognitive_independence,nothing)
        !isnothing(independent) && independent.before==ref && independent.decision==run.ticket.decision_sha256 &&
            independent.unfinished==sort!(collect(keys(pending))) &&
            all(w->w.stage==:event_fit && (intervention_work_status(w)=="T" ||
                intervention_work_status(w)=="O" && !isnothing(get(w,:endpoint_timeout,nothing)) ||
                !isnothing(endpoint_failure_evidence(w))),values(closure.unfinished)) ||
            error("Dispatch would read unfinished intervention work")
    end
    totals["N"]==sum(totals[k] for k in ("L","R","T","F","O")) && all(>=(0),values(totals)) ||
        error("Cognitive verdicts lost a confirmed intervention")
    completed=isempty(pending) ? ref : argmin(r->r["sequence"],values(pending))["before"]
    return (;confirmed=ref,completed,counts=totals,open=pending,latest=settled,closed,
        independent=phase=="dispatch" ? get(run.ticket,:cognitive_independence,nothing) : nothing)
end

# Only bounded intervention writers supply a write set. Other checkpoints inspect all mutable owners.
const INTERVENTION_WRITES=Base.ScopedValues.ScopedValue{Union{Nothing,Set{Symbol}}}(nothing)

function mark_cognitive_write!(name)
    writes=INTERVENTION_WRITES[]
    isnothing(writes) || push!(writes,name)
end

Base.@nospecializeinfer function stable_intervention_owners(@nospecialize(owners),phase,previous,event)
    writes=INTERVENTION_WRITES[]
    isnothing(writes) && return nothing
    isnothing(previous) && return nothing
    previous["event"]==event["event_id"] && haskey(owners,:run) || return nothing
    stable=Base.IdSet()
    for (name,owner) in pairs(owners.run.state)
        name in writes || name==:generator || push!(stable,owner)
    end
    return stable
end

# Follow a field in the previous committed graph without deserializing its
# subgraph. The previous manifest may be a pre-column or migrated checkpoint.
function prior_cognitive_field(epoch,ref,name)
    ref isa AbstractVector && length(ref)==2 && ref[1]=="ref" && strict_integer(ref[2]) &&
        checkbounds(Bool,epoch.nodes,ref[2]) || return nothing
    row=epoch.nodes[ref[2]]
    !isnothing(row) && row[1]=="named" || return nothing
    labels=row[2]
    if length(labels)==2 && labels[1]=="ref" && strict_integer(labels[2])
        entries=epoch.nodes[labels[2]]
        entries[1]=="tuple" || return nothing
        k=findfirst(x->x[1]=="symbol" && x[2]==name,entries[2])
    else
        k=findfirst(==(name),labels)
    end
    return isnothing(k) ? nothing : row[3][k]
end

"""Reuse only the original dispatch's read-only forecast list. Live aliases
outside that list still pass through the normal writer and keep their edges."""
function prior_dispatch_forecasts(epoch,previous,work,progress)
    (isnothing(previous) || isnothing(work) || isnothing(progress) ||
        !haskey(previous,"graph") || isempty(epoch.nodes)) && return nothing
    ticket=work.ticket
    get(ticket,:kind,nothing)===:action && hasproperty(ticket,:item) || return nothing
    forecasts=get(ticket.item,:forecasts,nothing)
    forecasts isa Vector && !isempty(forecasts) || return nothing
    anchor=get(progress.open,work.event,nothing)
    !isnothing(anchor) && anchor["decision"]==ticket.decision_sha256 || return nothing
    field(ref,name)=prior_cognitive_field(epoch,ref,name)
    run=field(previous["graph"]["root"],"run")
    prior=if previous["changes"]["phase"]=="dispatch"
        anchor["dispatch"]==epoch.parent || return nothing
        field(run,"ticket")
    else
        task=field(run,"intervention")
        field(task,"event")==work.event || return nothing
        field(task,"ticket")
    end
    field(prior,"decision_sha256")==ticket.decision_sha256 || return nothing
    list=field(field(prior,"item"),"forecasts")
    id=get(epoch.objects,forecasts,0)
    id>0 && list==Any["ref",id] || return nothing
    saved=epoch.nodes[id]
    saved[1]=="array" && length(saved[4])==length(forecasts) || return nothing
    for (group,ref) in zip(forecasts,saved[4])
        get(group,:claims,nothing) isa Union{FrozenReceiptClaims,SharedReceiptClaims} &&
            ref isa AbstractVector && ref[1]=="ref" && get(epoch.objects,group,0)==ref[2] || return nothing
    end
    return forecasts
end

Base.@nospecializeinfer function knowledge_release(@nospecialize(owners),tx,previous)
    prior=isnothing(previous) ? Dict{String,Any}() : get(get(previous,"knowledge_release",Dict()),"library",Dict())
    tx.base==prior || error("Library preparation belongs to a different committed cognitive root")
    return release_descriptor(owners.run.state,tx.head)
end

function release_descriptor(state,head;construction=true)
    knowledge=state.knowledge
    memory=state.relations.transitions
    target=get(state,:transfer_version,0)
    if target===1
        memory.dependencies!==knowledge.dependencies || error("Frozen source shares a target dependency index")
        state.target_withdrawals isa Set{String} || error("Missing target withdrawal ledger")
    else
        target===0 || error("Invalid target relation protocol")
        memory.dependencies===knowledge.dependencies || error("Scientific owners do not share their dependency index")
    end
    relation_work=sort!([key for key in keys(knowledge.relation_publications) if !isempty(get(relation_learning_state(knowledge,key),:pending_definitions,()))])
    queued=[interpretation_work_id(r.source,"support_role_interpretation",r.scope,r.reads) for r in memory.role_reopen]
    pending=(;relation_work,open_revisions=sort!(collect(keys(knowledge.open_repairs))),role_interpretations=queued)
    construction && (pending=merge(pending,(open_construction=construction_release(knowledge.constructions),)))
    release=(;library=copy(head),generation=knowledge.dependencies.generation,pending)
    target===0 && return release
    return merge(release,(;target_generation=memory.dependencies.generation,
        target_withdrawals=sort!(collect(state.target_withdrawals))))
end

Base.@nospecializeinfer function checkpoint_cognition!(store,event,@nospecialize(owners),build;
        response_refs=nothing,epoch=CognitiveEpoch())
    # Lock callbacks otherwise capture the entire concrete run type.
    snapshot=Ref{Any}(owners)
    tx=library_transaction(store_path(store,"publication"))
    if isnothing(tx)
        dir=store_path(store,"publication")
        if !isnothing(committed_library_head(dir))
            return with_library_writer(store) do
                checkpoint_cognition!(store,event,snapshot[],build;response_refs,epoch)
            end
        end
        return commit_cognitive_graph!(store,event,owners,build,response_refs,epoch,nothing)
    end
    return lock(tx.lock) do
        state=snapshot[].run.state
        if !isempty(tx.added)
            mark_cognitive_write!(:knowledge)
            stage_relation_reinterpretations!(state.knowledge,tx.directory,tx.added)
        end
        if tx.head!=tx.base || any(get(state.relations.transitions.role_language,id,nothing)!=role
                for (id,role) in state.knowledge.role_language)
            mark_cognitive_write!(:relations)
            mark_cognitive_write!(:knowledge)
            sync_support_language!(state.relations.transitions,state.knowledge.role_language)
        end
        digest=commit_cognitive_graph!(store,event,snapshot[],build,response_refs,epoch,tx)
        empty!(tx.added)
        return digest
    end
end

"""Only a subsequent committed root can seal its parent's completed publication."""
function parent_checkpoint_timing(epoch,parent)
    isnothing(parent) && return nothing
    epoch.parent==parent || return nothing
    previous=epoch.metrics
    total=get(previous,"total_before_publication_ns",nothing)
    sync=get(previous,"publish_and_sync_ns",nothing)
    (isnothing(total) || isnothing(sync)) && return nothing
    stages=Dict(k=>v for (k,v) in previous if k ∉ ("total_before_publication_ns","publish_and_sync_ns"))
    return (;manifest=parent,total_before_publication_ns=total,stages_ns=stages,publish_and_sync_ns=sync)
end

function record_release_cost!(metrics,children,elapsed)
    # Chunk compression, hashing and publication execute inside the release
    # interval. Keep them separate from page costs, then charge its remainder.
    remaining=elapsed
    for (label,cost) in children
        0<=cost<=remaining || error("Overlapping construction cursor timing")
        key="construction_cursor_"*label
        !haskey(metrics,key) || error("Duplicate construction cursor timing")
        metrics[key]=cost
        remaining-=cost
    end
    metrics["knowledge_release_ns"]=remaining
end

Base.@nospecializeinfer function commit_cognitive_graph!(store,event,@nospecialize(value),build,response_refs,epoch,tx)
    started=time_ns()
    snapshot=Ref{Any}(value)
    lock(epoch.lock) do
        base = store_path(store,"learning")
        mkpath(base)
        open(joinpath(base,"cognitive-writer.lock"),"a") do gate
            owners=snapshot[]
            systemerror("Acquire cognitive writer",ccall(:flock,Cint,(Cint,Cint),fd(gate),2) != 0)
            current = joinpath(base,"cognitive-current.json")
            pointer() = isfile(current) ? read_json(current)["manifest"] : nothing
            raw_event=read_json(store_path(store,"events",event["event_id"] * ".json"))
            raw_event==event || error("Cognitive transaction does not match its persisted public receipt")
            parent = pointer()
            !isnothing(epoch.parent) && epoch.parent != parent && error("Cognitive epoch parent changed")
            migrated,previous = nothing,nothing
            if !isnothing(parent)
                previous = parse_json(String(read_blob(store,parent)))
                previous["build"] == parse_json(JSON.json(build)) || error("Cognitive checkpoint build changed")
                (previous["event"]==event["event_id"] && previous["response"]==event["response_blob"] ||
                    previous["event"]==event["before_ref"] && previous["sequence"]<event["sequence"]) ||
                    error("Cognitive checkpoint skips the confirmed event watermark")
                if previous["schema_version"] in (1,2)
                    # The old owner format is checked once at migration and is
                    # retained with its original bytes and parent manifest.
                    for ref in values(previous["owners"])
                        unpack_cognition(parse_json(String(read_cognitive_owner(store,ref)));store)
                    end
                    migrated = previous["schema_version"]
                elseif previous["schema_version"] != 3
                    error("Unsupported cognitive epoch parent")
                end
            end
            # These disjoint intervals exclude the walker and page writer.
            # Measure at the call site to include first-use compilation too.
            boundary=time_ns()
            metrics=Dict{String,Int}("acquire_and_validate_parent_ns"=>Int(boundary-started))
            pending = haskey(owners,:run) && !isnothing(owners.run.ticket)
            work = haskey(owners,:run) ? get(owners.run,:intervention,nothing) : nothing
            if !isnothing(work)
                !pending && work.stage in (:source_semantics,:event_fit) && work.event==event["event_id"] &&
                    work.before==event["before_ref"] && work.response==event["response_blob"] ||
                    error("An ingested intervention must own the current confirmed receipt")
            end
            phase = !isnothing(work) ? (isnothing(work.failure) ? String(work.stage) :
                get(work.failure,:reason,nothing)=="required_cognition_deadline" ? "cognitive_timeout" : "cognitive_failure") :
                pending ? "dispatch" : "settled"
            tracked = haskey(owners,:run) && get(owners.run,:track_source_prefix,false)
            sources = !tracked ? nothing : phase in ("cognitive_failure","cognitive_timeout") ? previous["source_watermarks"] :
                source_watermarks!(store,event,phase,previous,parent)
            progress = haskey(owners,:run) && hasproperty(owners.run.state,:intervention_closure) ?
                cognitive_progress(event,phase,previous,parent,owners.run,work) : nothing
            now=time_ns()
            metrics["source_and_progress_ns"]=Int(now-boundary)
            boundary=now
            revision=generator_transaction(store,event,phase,previous,owners,progress)
            to_pack=if isnothing(revision)
                owners
            else
                state=merge(owners.run.state,(generator=revision.next,))
                merge(owners,(run=merge(owners.run,(;state)),))
            end
            stable=stable_intervention_owners(to_pack,phase,previous,event)
            forecasts=prior_dispatch_forecasts(epoch,previous,work,progress)
            metrics["prepare_checkpoint_owners_ns"]=Int(time_ns()-boundary)
            walk_start=time_ns()
            packed = pack_cognition(to_pack;store,epoch,stable_owners=stable,dispatch_forecasts=forecasts)
            metrics["walk_and_evidence_refs_ns"]=Int(time_ns()-walk_start)
            changed = copy(epoch.dirty)
            pages = copy(epoch.pages)
            storage = publish_cognitive_pages!(pages,epoch,store,changed,metrics)
            boundary=time_ns()
            count = cld(length(epoch.nodes),epoch.page_nodes)
            all(i->haskey(pages,i),1:count) || error("Missing cognitive node page")
            type_ref=length(epoch.types)==epoch.saved_types ? epoch.types_ref : write_blob(store,codeunits(JSON.json(epoch.types)))
            graph = (;page_size=epoch.page_nodes,nodes=length(epoch.nodes),root=packed.root,
                types=type_ref,pages=[pages[i] for i in 1:count])
            manifest = (;schema_version=3,parent,migrated_from=migrated,event=event["event_id"],
                sequence=event["sequence"],response=event["response_blob"],build,graph,response_refs,
                source_watermarks=sources,cognitive_progress=progress,
                changes=(;phase,writers=isnothing(INTERVENTION_WRITES[]) ? nothing : sort!(string.(collect(INTERVENTION_WRITES[]))),examined=packed.examined,sealed=packed.sealed,reachable=packed.reachable,
                    changed_pages=collect(changed),reused_pages=count-length(changed),storage,packed.unchanged_vectors,packed.first_visits,packed.incremental))
            if haskey(owners,:run) && hasproperty(owners.run,:recovery)
                manifest=merge(manifest,(recovery=owners.run.recovery,))
            end
            isnothing(revision) || (manifest=merge(manifest,(generator_revision=revision.receipt,)))
            parent_timing=parent_checkpoint_timing(epoch,parent)
            isnothing(parent_timing) || (manifest=merge(manifest,(;parent_timing)))
            now=time_ns()
            metrics["manifest_fields_ns"]=Int(now-boundary)
            boundary=now
            release=isnothing(tx) ? nothing : knowledge_release(owners,tx,previous)
            cursor_costs=Dict{String,Int}()
            if !isnothing(release)
                stored=store_construction_cursors(store,release,previous;metrics=cursor_costs)
                manifest=merge(manifest,(knowledge_release=stored,))
            end
            now=time_ns()
            record_release_cost!(metrics,cursor_costs,Int(now-boundary))
            boundary=time_ns()
            diagnosis=haskey(owners,:run) ? next_window_diagnosis(store,event,phase,progress,previous,parent,to_pack.run,release) : nothing
            isnothing(diagnosis) || (manifest=merge(manifest,(self_diagnosis=diagnosis,)))
            now=time_ns()
            metrics["window_diagnosis_ns"]=Int(now-boundary)
            boundary=now
            digest = write_blob(store,codeunits(JSON.json(manifest)))
            pointer()==parent || error("Cognitive epoch changed during commit")
            ref=(;manifest=digest)
            metrics["manifest_write_verify_ns"]=Int(time_ns()-boundary)
            timing=(;total_before_publication_ns=Int(time_ns()-started),stages_ns=copy(metrics))
            all(>=(0),values(metrics)) && sum(values(metrics))<=timing.total_before_publication_ns ||
                error("Invalid or overlapping checkpoint stage timing")
            cognitive_duration(metrics,"publish_and_sync_ns") do
                atomic_json(joinpath(base,"cognitive-journal",event["event_id"] * "-" * phase * ".json"),(;ref...,timing))
                if !isnothing(progress)
                    for c in progress.closed
                        atomic_json(joinpath(base,"cognitive-journal",c.event * "-adjudication.json"),ref)
                    end
                end
                atomic_json(current,ref)
                if !isnothing(revision)
                    empty!(revision.ledger)
                    merge!(revision.ledger,revision.next)
                end
            end
            activate_exact_join_window_requests!(diagnosis)
            isnothing(tx) || (tx.base=copy(tx.head))
            epoch.parent=digest
            epoch.pages=pages
            for page in changed
                (pages[page] isa AbstractDict && haskey(pages[page],"base")) || delete!(epoch.replacements,page)
            end
            epoch.types_ref,epoch.saved_types=type_ref,length(epoch.types)
            metrics["total_before_publication_ns"]=timing.total_before_publication_ns
            epoch.metrics=metrics
            setdiff!(epoch.dirty,changed)
            return digest
        end
    end
end

function unpack_epoch_graph(store,graph;epoch=nothing)
    n,width = graph["nodes"],graph["page_size"]
    valid_cognitive_page_width(width) && length(graph["pages"])==cld(n,width) || error("Invalid cognitive page directory")
    nodes = Any[]
    blocks=Dict{Tuple{String,Bool},Vector{UInt8}}()
    for (i,page) in enumerate(graph["pages"])
        rows = read_cognitive_page(store,page;blocks,epoch,page_number=i)
        length(rows)==min(width,n-length(nodes)) || error("Truncated cognitive object page")
        append!(nodes,rows)
    end
    types = parse_json(String(read_blob(store,graph["types"])))
    root = unpack_cognition(Dict("schema_version"=>1,"types"=>types,"nodes"=>nodes,"root"=>graph["root"]);store,epoch)
    if !isnothing(epoch) && !isempty(epoch.nodes)
        epoch.page_nodes=width
        epoch.saved_types,epoch.types_ref = length(types),graph["types"]
        for (i,page) in enumerate(graph["pages"])
            epoch.pages[i] = page
        end
    end
    return Dict(String(name)=>root[name] for name in keys(root))
end

function recover_cognition(store,events;build=cognitive_build(store),reuse_epoch=false)
    file = store_path(store,"learning","cognitive-current.json")
    isfile(file) || return nothing
    digest = read_json(file)["manifest"]
    manifest = parse_json(String(read_blob(store,digest)))
    manifest["schema_version"] in (1,2,3) || error("Unsupported cognitive manifest")
    manifest["build"] == parse_json(JSON.json(build)) || error("Cognitive checkpoint build differs")
    pos = findfirst(e->e.event["event_id"] == manifest["event"],events)
    isnothing(pos) && error("Cognitive checkpoint lacks its raw receipt")
    event = events[pos].event
    (manifest["sequence"],manifest["response"]) == (event["sequence"],event["response_blob"]) ||
        error("Cognitive checkpoint receipt changed")
    epoch = reuse_epoch ? CognitiveEpoch() : nothing
    owners = manifest["schema_version"] == 3 ? unpack_epoch_graph(store,manifest["graph"];epoch) :
        Dict(name=>unpack_cognition(parse_json(String(read_cognitive_owner(store,ref)));store)
            for (name,ref) in manifest["owners"])
    if haskey(manifest,"knowledge_release")
        release=manifest["knowledge_release"]
        actual=release_descriptor(owners["run"].state,release["library"];construction=haskey(release["pending"],"open_construction"))
        descriptor=parse_json(JSON.json(checked_cursor_release(store,actual,release)))
        if haskey(release["pending"],"open_construction") && release["pending"]["open_construction"]["cursors"] isa AbstractVector
            old=release["pending"]["open_construction"]["cursors"]
            current=descriptor["pending"]["open_construction"]["cursors"]
            for (prior,cursor) in zip(old,current)
                if !haskey(prior,"execution") && isnothing(get(cursor,"execution",nothing))
                    delete!(cursor,"execution")
                end
            end
        end
        descriptor==release || error("Knowledge root differs from its recovered owners")
        current_learning_library(store_path(store,"publication");head=release["library"])
    end
    isnothing(epoch) || (epoch.parent = digest)
    return (;manifest,digest,owners,remaining=events[pos+1:end],epoch)
end


function verify_cognitive_decision(store,ticket;verify_storage=false)
    if !isnothing(ticket) && hasproperty(ticket,:decision_sha256)
        id = ticket.decision_record["command_id"]
        occursin(r"^c[0-9]+\z",id) || error("Invalid cognitive dispatch command")
        path = store_path(store,"decisions",id * ".json")
        content_hash_file(path) == ticket.decision_sha256 ||
            error("Public decision differs from its frozen cognitive ticket")
        if verify_storage
            record=read_json(path)
            check_scoped_dispatch(record,ticket.decision_record)
            for key in ("step_review_version","step_review","generated_objects","unified_search",
                        "search_experiment_version","search_experiment","factor_uses","reverse_experiment")
                haskey(record,key)==haskey(ticket.decision_record,key) &&
                    (!haskey(record,key) || compute_digest(record[key])==
                        response_digest(ticket.decision_record[key])) ||
                    error("Changed step review: "*key)
            end
            haskey(record,"generated_methods")==haskey(ticket.decision_record,"generated_methods") &&
                get(record,"generated_methods",nothing)==parse_json(JSON.json(get(ticket.decision_record,"generated_methods",nothing))) ||
                error("Changed frozen method applications")
            check_motion_ticket(record,ticket)
            get(record,"member_observer",nothing)==parse_json(JSON.json(get(ticket.decision_record,"member_observer",nothing))) ||
                error("Changed original membership receipt")
            haskey(record,"generated_route")==haskey(ticket.decision_record,"generated_route") &&
                get(record,"generated_route",nothing)==parse_json(JSON.json(get(ticket.decision_record,"generated_route",nothing))) ||
                error("Changed frozen generated route")
            haskey(record,"adjacent_effect")==haskey(ticket.decision_record,"adjacent_effect") &&
                get(record,"adjacent_effect",nothing)==parse_json(JSON.json(get(ticket.decision_record,"adjacent_effect",nothing))) ||
                error("Changed frozen adjacent public effect")
            haskey(record,"action_effect_task")==haskey(ticket.decision_record,"action_effect_task") &&
                get(record,"action_effect_task",nothing)==parse_json(JSON.json(get(ticket.decision_record,"action_effect_task",nothing))) ||
                error("Changed frozen phase effect task")
            haskey(record,"timing_effects")==haskey(ticket.decision_record,"timing_effects") &&
                compute_digest(get(record,"timing_effects",nothing))==
                response_digest(get(ticket.decision_record,"timing_effects",nothing)) ||
                error("Changed frozen timing rivals")
            haskey(record,"timing_effects") && verify_timing_initial(store,ticket.decision_record["timing_effects"])
            haskey(record,"timing_experiment")==haskey(ticket.decision_record,"timing_experiment") &&
                compute_digest(get(record,"timing_experiment",nothing))==
                response_digest(get(ticket.decision_record,"timing_experiment",nothing)) ||
                error("Changed frozen timing experiment")
            get(record,"receipt_guard_version",0)===get(ticket.decision_record,"receipt_guard_version",0) ||
                error("Receipt guard protocol changed after dispatch")
            check_inventory_ticket(record,ticket.decision_record)
            check_stationary_dispatch(record,ticket.decision_record)
            get(record,"policy_evidence_version",0)===get(ticket.decision_record,"policy_evidence_version",0) ||
                error("Policy evidence contract changed")
            get(record,"information_route_version",0)===get(ticket.decision_record,"information_route_version",0) ||
                error("Information comparison contract changed")
            get(record,"source_route_version",0)===get(ticket.decision_record,"source_route_version",0) ||
                error("Proposal counterfactual protocol changed after dispatch")
            get(record,"join_pair_version",0)===get(ticket.decision_record,"join_pair_version",0) ||
                error("Join routing changed after dispatch")
            get(record,"component_key_version",0)===get(ticket.decision_record,"component_key_version",0) ||
                error("Component inclusion changed after dispatch")
            get(record,"phase_branch_version",0)===get(ticket.decision_record,"phase_branch_version",0) ||
                error("Phase branches changed after dispatch")
            get(record,"effect_transport_version",0)===get(ticket.decision_record,"effect_transport_version",0) ||
                error("Effect transport changed after dispatch")
            get(record,"read_generation_version",0)===get(ticket.decision_record,"read_generation_version",0) ||
                error("Read generation changed after dispatch")
            get(record,"read_factor_version",0)===get(ticket.decision_record,"read_factor_version",0) ||
                error("Read execution changed after dispatch")
            get(record,"read_opportunity_version",0)===get(ticket.decision_record,"read_opportunity_version",0) ||
                error("Read opportunity changed after dispatch")
            get(record,"phase_route_version",0)===get(ticket.decision_record,"phase_route_version",0) ||
                error("Generated relation comparison changed after dispatch")
            get(record,"observation_service_version",0)===get(ticket.decision_record,"observation_service_version",0) &&
                get(record,"observation_forecast",nothing)==parse_json(JSON.json(get(ticket.decision_record,"observation_forecast",nothing))) ||
                error("Observation audience changed after dispatch")
            get(record,"unclaimed_version",0)===get(ticket.decision_record,"unclaimed_version",0) ||
                error("Observation protocol changed after dispatch")
            get(record,"generated_read_version",0)===get(ticket.decision_record,"generated_read_version",0) &&
                get(record,"generated_reads",nothing)==parse_json(JSON.json(get(ticket.decision_record,"generated_reads",nothing))) ||
                error("Generated readers changed after dispatch")
            get(record,"regulation_experiment_version",0)===get(ticket.decision_record,"regulation_experiment_version",0) &&
                get(record,"regulation_research",nothing)==parse_json(JSON.json(get(ticket.decision_record,"regulation_research",nothing))) ||
                error("Regulation experiment changed after dispatch")
            version=get(record,"context_source_version",0)
            version isa Int && version in (0,1) &&
                get(ticket,:context_source_version,0)===version &&
                get(ticket.decision_record,"context_source_version",0)===version ||
                error("Recovered context protocol differs from the public decision")
            relevance=get(record,"numeric_relevance_version",0)
            relevance isa Int && relevance in (0,1) &&
                get(ticket.decision_record,"numeric_relevance_version",0)===relevance ||
                error("Recovered numerical grammar differs from the public decision")
            for key in ("numeric_role_demand_version","count_branch_demand_version","count_guard_plan_version","count_partition_version", "count_plan_version","count_pair_version","count_capability_version")
                flag=get(record,key,0)
                (flag===0 || (flag===1 && relevance===1)) &&
                    get(ticket.decision_record,key,0)===flag || error("Recovered demand version mismatch for $key")
            end
            count_version=get(record,"count_expression_reads_version",0)
            count_version isa Int && count_version in (0,1) &&
                get(ticket.decision_record,"count_expression_reads_version",0)===count_version ||
                error("Recovered count source protocol differs from the public decision")
            capability=get(record,"source_capability_version",0)
            capability isa Int && capability in (0,1) &&
                get(ticket.decision_record,"source_capability_version",0)===capability ||
                error("Recovered source capability differs from the public decision")
            paid=get(record,"paid_check_version",0)
            (paid===0 || paid===PAID_CHECK_VERSION) && get(ticket.decision_record,"paid_check_version",0)===paid ||
                error("Recovered payment differs from the public decision")
            derivations=get(record,"origin_derivations_version",0)
            derivations isa Int && derivations in (0,1,2,ORIGIN_FORECAST_VERSION) &&
                get(ticket.decision_record,"origin_derivations_version",0)===derivations ||
                error("Recovered origin routing differs from the public decision")
            replication=get(record,"spatial_replication_version",0)
            replication isa Int && replication in (0,1) &&
                get(ticket.decision_record,"spatial_replication_version",0)===replication ||
                error("Recovered spatial proof protocol differs from the public decision")
            check_decision_blobs(store,record)
        end
    end
    return nothing
end

# Ordinary dispatch and recovery serialize exactly the same protocol. Only
# the real owners and the purpose of the write may change at a checkpoint.
function cognitive_run_protocol(session,frozen)
    required=(self_diagnosis_version=3,preservation_feedback_version=1,
        method_pair_version=METHOD_PAIR_VERSION,generator_lineage_version=GENERATOR_LINEAGE_VERSION,
        cover_modifier_version=COVER_MODIFIER_VERSION,recursive_discovery_version=7,
        window_effect_reference_version=1)
    if haskey(session,"unified_cognition_version") || get(session,"recursive_discovery_version",0)==7
        get(session,"frozen",nothing)===frozen || error("Changed cognitive session frozen status")
        for (name,version) in pairs(required)
            get(session,String(name),nothing)===version ||
                error("Missing or changed cognitive session protocol: $name")
        end
    end
    context_version=get(session,"session_execution_version",0)
    context_version===0 || context_version===1 || error("Unknown execution context protocol")
    scoped=get(session,"scoped_use_version",0)
    scoped isa Int && scoped in 0:SCOPED_USE_VERSION || error("Unknown scoped checkpoint protocol")
    fields=scoped>0 ? (scoped_use_version=scoped,) : (;)
    paths=get(session,"quotient_path_version",0)
    paths===0 || paths===1 && scoped in (5,6) || error("Unknown quotient path protocol")
    paths===1 && (fields=merge(fields,(quotient_path_version=paths,)))
    paid=get(session,"paid_check_version",0)
    paid===0 || paid===PAID_CHECK_VERSION && scoped>=2 && get(session,"source_capability_version",0)===1 ||
        error("Unknown paid check protocol")
    paid>0 && (fields=merge(fields,(paid_check_version=paid,)))
    inventory=get(session,"dispatch_inventory_version",0)
    inventory isa Int && inventory in (0,1) || error("Unknown inventory checkpoint protocol")
    inventory>0 && (fields=merge(fields,(dispatch_inventory_version=inventory,)))
    probability=get(session,"goal_probability_version",0)
    probability isa Int && (probability==0 || probability==1 && inventory==1 && scoped>0) ||
        error("Unknown probability checkpoint protocol")
    probability>0 && (fields=merge(fields,(goal_probability_version=probability,)))
    motion=get(session,"metered_motion_version",0)
    motion isa Int && (motion==0 || motion==1 && inventory==1) || error("Unknown metered motion protocol")
    motion>0 && (fields=merge(fields,(metered_motion_version=motion,)))
    experiment=get(session,"motion_experiment_version",0)
    experiment isa Int && (experiment==0 || experiment in (1,2) && motion==1) || error("Unknown return experiment protocol")
    experiment>0 && (fields=merge(fields,(motion_experiment_version=experiment,)))
    application=get(session,"motion_application_version",0)
    application===0 || ((application===1 || (application===2 || application===3) && get(session,"motion_priority_version",0)===1) &&
        !frozen && experiment==2) || error("Unknown applied motion protocol")
    application>0 && (fields=merge(fields,(motion_application_version=application,)))
    routes=get(session,"source_route_version",0)
    routes===0 || (routes===1 && !frozen && experiment==2) || error("Unknown proposal comparison protocol")
    routes>0 && (fields=merge(fields,(source_route_version=routes,)))
    phase_routes=get(session,"phase_route_version",0)
    phase_routes===0 || (phase_routes===1 && routes===1 &&
        get(session,"effect_invention_version",0)===EFFECT_CONSTRUCTION_VERSION) ||
        error("Unknown generated relation comparison protocol")
    phase_routes===0 || (fields=merge(fields,(phase_route_version=phase_routes,)))
    policy_evidence=get(session,"policy_evidence_version",0)
    policy_evidence===0 || (policy_evidence===1 && routes==1) || error("Unknown policy evidence protocol")
    policy_evidence>0 && (fields=merge(fields,(policy_evidence_version=policy_evidence,)))
    info=get(session,"information_route_version",0)
    info===0 || (info===INFORMATION_ROUTE_VERSION && routes==1) || error("Unknown information comparison protocol")
    info>0 && (fields=merge(fields,(information_route_version=info,)))
    priority=get(session,"motion_priority_version",0)
    priority===0 || (priority===1 && application in (1,2,3) && routes==1) || error("Unknown motion priority protocol")
    priority>0 && (fields=merge(fields,(motion_priority_version=priority,)))
    if haskey(session,"withdraw_scoped_use")
        value=session["withdraw_scoped_use"]
        selector=scoped_withdrawal(value)
        !frozen && scoped>=2 && !haskey(session,"withdraw_click_sequence") &&
            (!startswith(selector.use,"motion-") || (application>=2 && scoped in (4,5,6))) ||
            error("Invalid scoped withdrawal protocol")
        application>=2 && (fields=merge(fields,(withdraw_scoped_use=value,)))
    end
    if haskey(session,"withhold_motion_priority_sequence")
        sequence=session["withhold_motion_priority_sequence"]
        priority==1 && sequence isa Int && sequence>0 &&
            !any(k->haskey(session,k),("withdraw_click_sequence","withdraw_scoped_use",
                "withhold_motion_grant_sequence","withhold_regulation_sequence")) ||
            error("Invalid motion priority exclusion protocol")
        fields=merge(fields,(withhold_motion_priority_sequence=sequence,))
    end
    observations=get(session,"unclaimed_version",0)
    observations isa Int && (observations in 0:2 || observations in 3:UNCLAIMED_VERSION && routes==1) ||
        error("Unknown observation companion protocol")
    observations>=3 && (fields=merge(fields,(unclaimed_version=observations,)))
    delivery=get(session,"observation_service_version",0)
    delivery===0 || delivery===OBSERVATION_SERVICE_VERSION && observations>=4 && !frozen ||
        error("Invalid service observation contract")
    delivery==1 && (fields=merge(fields,(observation_service_version=delivery,)))
    regulation=get(session,"regulation_experiment_version",0)
    regulation===0 || (regulation===REGULATION_EXPERIMENT_VERSION && observations in 3:UNCLAIMED_VERSION &&
        get(session,"operator_monitor_version",0)===OPERATOR_MONITOR_VERSION) ||
        error("Unknown regulation experiment protocol")
    regulation>0 && (fields=merge(fields,(regulation_experiment_version=regulation,)))
    counts=get(session,"count_capability_version",0)
    counts===0 || (counts===1 && !frozen && get(session,"count_pair_version",0)===COUNT_PAIR_VERSION) ||
        error("Unknown count proof protocol")
    counts>0 && (fields=merge(fields,(count_capability_version=counts,)))
    if haskey(session,"withhold_regulation_sequence")
        sequence=session["withhold_regulation_sequence"]
        regulation===1 && sequence isa Int && sequence>0 &&
            !any(k->haskey(session,k),("withdraw_click_sequence","withdraw_scoped_use","withhold_motion_grant_sequence")) ||
            error("Invalid regulated experiment exclusion protocol")
        fields=merge(fields,(withhold_regulation_sequence=sequence,))
    end
    if haskey(session,"withhold_motion_grant_sequence")
        sequence=session["withhold_motion_grant_sequence"]
        !frozen && motion==1 && sequence isa Int && sequence>0 &&
            !haskey(session,"withdraw_click_sequence") && !haskey(session,"withdraw_scoped_use") ||
            error("Invalid motion grant exclusion protocol")
        fields=merge(fields,(withhold_motion_grant_sequence=sequence,))
    end
    confirmation=get(session,"confirmation_source_version",0)
    confirmation isa Int && confirmation in 0:CONFIRMATION_SOURCE_VERSION || error("Unknown confirmation protocol")
    confirmation==0 || (fields=merge(fields,(confirmation_source_version=confirmation,)))
    factors=get(session,"method_factor_version",0)
    factors===0 || ((factors===1 || factors===METHOD_FACTOR_VERSION) && get(session,"method_pair_version",0)===METHOD_PAIR_VERSION &&
        get(session,"cover_modifier_version",0)===COVER_MODIFIER_VERSION) || error("Unknown search comparison protocol")
    factors>0 && (fields=merge(fields,(method_factor_version=factors,)))
    reader=get(session,"cover_reader_version",0)
    reader===0 || (reader===COVER_READER_VERSION && get(session,"generator_lineage_version",0)===GENERATOR_LINEAGE_VERSION &&
        get(session,"recursive_discovery_version",0)===7) || error("Unknown cover reader protocol")
    reader>0 && (fields=merge(fields,(cover_reader_version=reader,)))
    pair_method=join_pair_protocol(session)
    pair_method==2 || (fields=merge(fields,(join_pair_version=pair_method,)))
    component_key_protocol(session,frozen) && (fields=merge(fields,(component_key_version=COMPONENT_KEY_VERSION,)))
    branches=get(session,"phase_branch_version",0)
    branches===0 || ((branches===1 || (branches===2 && !frozen && get(session,"effect_transport_version",0)===6)) &&
        get(session,"effect_invention_version",0)===EFFECT_CONSTRUCTION_VERSION) ||
        error("Unknown phase branch protocol")
    branches===0 || (fields=merge(fields,(phase_branch_version=branches,)))
    transport=get(session,"effect_transport_version",0)
    transport===0 || (supported_effect_transport(transport) && !frozen &&
        confirmation===CONFIRMATION_SOURCE_VERSION && get(session,"effect_invention_version",0)===EFFECT_CONSTRUCTION_VERSION) ||
        error("Unknown effect transport protocol")
    transport===0 || (fields=merge(fields,(effect_transport_version=transport,)))
    read_version=get(session,"read_generation_version",0)
    read_version===0 || (read_version===READ_GENERATOR_VERSION && !frozen &&
        confirmation===CONFIRMATION_SOURCE_VERSION && get(session,"effect_invention_version",0)===EFFECT_CONSTRUCTION_VERSION) ||
        error("Unknown read generation protocol")
    read_version===0 || (fields=merge(fields,(read_generation_version=read_version,)))
    factor=get(session,"read_factor_version",0)
    factor===0 || (factor===1 && read_version===READ_GENERATOR_VERSION) ||
        error("Unknown read execution protocol")
    factor===0 || (fields=merge(fields,(read_factor_version=factor,)))
    opportunity=read_opportunity_contract(session)
    opportunity===0 || (fields=merge(fields,(read_opportunity_version=opportunity,)))
    if haskey(session,"unified_search_version") || haskey(session,"unified_search_mode")
        mode=checked_search_mode(session["unified_search_mode"])
        session["unified_search_version"]===(frozen ? 0 : UNIFIED_SEARCH_VERSION) &&
            get(session,"step_review_version",nothing)===(frozen ? 0 : 1) ||
            error("Incomplete search protocol")
        fields=merge(fields,(;unified_search_version=session["unified_search_version"],unified_search_mode=String(mode),
            unified_search_build=session["unified_search_build"]))
    end
    if haskey(session,"step_review_version")
        step=session["step_review_version"]
        step===(frozen ? 0 : 1) && (frozen || get(session,"fibre_invention_version",0)===1 &&
            get(session,"scoped_use_version",0)===6) || error("Incomplete step protocol")
        fields=merge(fields,(step_review_version=step,))
    end
    if haskey(session,"reverse_experiment")
        fields=merge(fields,(;directed=ReverseExperiments.protocol(session)))
    end
    if haskey(session,"search_experiment_version")
        ExperimentSearch.session(session,frozen;expected=get(session,"unified_search_mode",nothing))
        fields=merge(fields,(;search_experiment_version=session["search_experiment_version"],
            search_experiment_mode=session["search_experiment_mode"]))
    end
    if haskey(session,"fibre_invention_version")
        v=session["fibre_invention_version"]
        v===(frozen ? 0 : 1) && (frozen || get(session,"common_action_version",0)===COMMON_ACTION_VERSION) ||
            error("Invalid method generation contract")
        fields=merge(fields,(fibre_invention_version=v,))
    end
    membership=get(session,"member_observer_version",0)
    membership===0 || (!frozen && membership===MEMBER_OBSERVER_VERSION &&
        confirmation===CONFIRMATION_SOURCE_VERSION) || error("Unknown membership observation protocol")
    membership===0 || (fields=merge(fields,(member_observer_version=membership,)))
    paired=get(session,"member_pair_version",0)
    paired===0 || (paired===1 && membership===MEMBER_OBSERVER_VERSION) ||
        error("Unknown membership pricing protocol")
    paired===0 || (fields=merge(fields,(member_pair_version=paired,)))
    checkpoint=get(session,"member_checkpoint_version",0)
    checkpoint===0 || (checkpoint===1 && membership===MEMBER_OBSERVER_VERSION) ||
        error("Unknown membership settlement protocol")
    checkpoint===0 || (fields=merge(fields,(member_checkpoint_version=checkpoint,)))
    review=get(session,"member_review_version",0)
    review===0 || (membership===MEMBER_OBSERVER_VERSION && review===MEMBER_REVIEW_VERSION) ||
        error("Unknown membership review protocol")
    review===0 || (fields=merge(fields,(member_review_version=review,)))
    revision=get(session,"member_revision_version",0)
    revision===0 || (revision===MEMBER_REVISION_VERSION && review===MEMBER_REVIEW_VERSION &&
        checkpoint===1 && paired===1) || error("Unknown observer revision protocol")
    revision===0 || (fields=merge(fields,(member_revision_version=revision,)))
    count_request=get(session,"cardinality_request_version",0)
    count_request===0 || (count_request===CARDINALITY_REQUEST_VERSION && revision===MEMBER_REVISION_VERSION) ||
        error("Missing count request dependencies")
    count_request===0 || (fields=merge(fields,(cardinality_request_version=count_request,)))
    gates=get(session,"cardinality_gate_version",0)
    gates===0 || (gates===CARDINALITY_GATE_VERSION && count_request===CARDINALITY_REQUEST_VERSION) ||
        error("Unknown count gate protocol")
    gates===0 || (fields=merge(fields,(cardinality_gate_version=gates,)))
    if haskey(session,"effect_invention_version")
        version=session["effect_invention_version"]
        version===EFFECT_CONSTRUCTION_VERSION && haskey(session,"action_effect_task_version") ||
            error("Unknown phase relation contract")
        fields=merge(fields,(effect_invention_version=version,))
    end
    if haskey(session,"action_effect_task_version")
        version=session["action_effect_task_version"]
        version===ACTION_EFFECT_TASK_VERSION || error("Unknown action effect task contract")
        fields=merge(fields,(action_effect_task_version=version,))
    end
    timing=get(session,"timing_effect_version",0)
    timing===0 || (timing===TIMING_EFFECT_VERSION && get(session,"response_operator_version",0)===RESPONSE_OPERATOR_VERSION) ||
        error("Unknown timing protocol")
    timing>0 && (fields=merge(fields,(timing_effect_version=timing,)))
    if haskey(session,"timing_origin_version")
        origin=session["timing_origin_version"]
        origin===TIMING_ORIGIN_VERSION && timing===1 || error("Invalid timing origin protocol")
        fields=merge(fields,(timing_origin_version=origin,))
    end
    if haskey(session,"timing_probe_version")
        probe=session["timing_probe_version"]
        probe===get(session,"primitive_probe_version",nothing) && (probe===0 ||
            probe===TIMING_PROBE_VERSION && timing===1 && !frozen) || error("Invalid timing probe protocol")
        fields=merge(fields,(timing_probe_version=probe,))
    end
    exact=get(session,"exact_response_version",0)
    exact===0 || (exact===EXACT_RESPONSE_VERSION && !frozen && paid===PAID_CHECK_VERSION &&
        get(session,"unclaimed_version",0)>=9) || error("Invalid exact response protocol")
    exact>0 && (fields=merge(fields,(exact_response_version=exact,)))
    guard=get(session,"receipt_guard_version",0)
    guard===0 || (guard===RECEIPT_GUARD_VERSION && reader==1 && !frozen) || error("Unknown receipt guard solver")
    guard>0 && (fields=merge(fields,(receipt_guard_version=guard,)))
    if haskey(session,"reader_derivation_version")
        v=session["reader_derivation_version"]
        v===guard && (v===0 || v===READER_DERIVATION_VERSION) || error("Invalid fold transport protocol")
        fields=merge(fields,(reader_derivation_version=v,))
    end
    if haskey(session,"self_forecast_version")
        v=session["self_forecast_version"]
        (frozen ? v===0 : v===1 || v===2) && (frozen || (get(session,"window_carry_version",0)===3 &&
            get(session,"generator_lineage_version",0)===1)) || error("Unknown self-forecast contract")
        fields=merge(fields,(self_forecast_version=v,))
    end
    if haskey(session,"window_carry_version")
        v=session["window_carry_version"]
        v===0 || (v===1 || v===2 || v===3) && !frozen && get(session,"recursive_discovery_version",0)==7 &&
            get(session,"self_diagnosis_version",0)==3 && get(session,"request_order_version",0)==1 ||
            error("Unsupported window evidence protocol")
        fields=merge(fields,(window_carry_version=v,))
    end
    return (;fields...,track_source_prefix=true,enforce_ordinary_closure=!frozen,
        session_digest=response_digest(session),
        diagnosis_version=get(session,"self_diagnosis_version",0),
        preservation_feedback_version=get(session,"preservation_feedback_version",0),
        method_pair_version=get(session,"method_pair_version",0),
        generator_lineage_version=get(session,"generator_lineage_version",0),
        cover_modifier_version=get(session,"cover_modifier_version",0),
        recursive_discovery_version=get(session,"recursive_discovery_version",0),
        window_effect_reference_version=get(session,"window_effect_reference_version",0))
end

function cognitive_run_record(protocol,state,jobs,ticket,intervention;diagnosis_final=false,recovery=nothing)
    run=(;state,jobs,ticket,intervention,protocol...,diagnosis_final)
    return isnothing(recovery) ? run : (;run...,recovery)
end

function checked_recovery_protocol(session,run,frozen)
    # A missing contract must fail before writing a new head, even if the
    # archived state contains the generator ledger or pending intervention.
    if hasproperty(run.state,:unified_cognition_version) || get(run,:recursive_discovery_version,0)==7
        get(session,"unified_cognition_version",nothing)===1 || error("Missing unified cognition session")
    end
    expected=cognitive_run_protocol(session,frozen)
    get(run,:step_review_version,nothing)===get(expected,:step_review_version,nothing) ||
        error("Changed step review protocol")
    for key in (:unified_search_version,:unified_search_mode,:unified_search_build)
        get(run,key,nothing)==get(expected,key,nothing) || error("Changed search protocol")
    end
    reviewing=get(expected,:step_review_version,0)===1
    get(run,:search_experiment_version,nothing)===get(expected,:search_experiment_version,nothing) &&
        get(run,:search_experiment_mode,nothing)==get(expected,:search_experiment_mode,nothing) ||
        error("Changed search experiment protocol")
    directed=get(expected,:directed,nothing)
    get(run,:directed,nothing)==directed && hasproperty(run.state,:reverse_journal)==!isnothing(directed) &&
        (isnothing(directed) || ReverseExperiments.flags(run.state.reverse_journal.current.options)==directed) ||
        error("Changed directed experiment protocol")
    probing=get(expected,:search_experiment_version,0)===1
    hasproperty(run.state,:step_followup)==reviewing || error("Missing or unsolicited step history")
    reviewing && StepFollowup.verify(run.state.step_followup)
    ticket=get(run,:ticket,nothing)
    if !isnothing(ticket) && hasproperty(ticket,:decision_record)
        order=ticket.decision_record
        haskey(order,"step_review")==reviewing && haskey(order,"step_review_version")==reviewing &&
            (!reviewing || order["step_review_version"]===1) || error("Wrong restored step owner")
        get(order,"search_experiment_version",nothing)===(probing ? 1 : nothing) &&
            haskey(order,"factor_uses")==haskey(order,"search_experiment") &&
            haskey(order,"search_experiment")==(probing && order["step_review"].scope.route) ||
            error("Wrong restored search experiment")
        haskey(order,"search_experiment") && ExperimentSearch.checked(order["search_experiment"])
        if !isnothing(directed) || haskey(order,"reverse_experiment")
            ReverseExperiments.check_owner(run.state,order,ticket.before,action_key(order["action"]),ticket.arbitration)
        end
    end
    get(run,:fibre_invention_version,nothing)===get(expected,:fibre_invention_version,nothing) ||
        error("Changed method generator on recovery")
    get(run,:self_forecast_version,nothing)===get(expected,:self_forecast_version,nothing) ||
        error("Missing or changed self-forecast protocol")
    get(run,:window_carry_version,0)===get(expected,:window_carry_version,0) ||
        error("Missing or changed window evidence protocol")
    get(run,:motion_priority_version,0)===get(expected,:motion_priority_version,0) &&
        get(run,:withhold_motion_priority_sequence,nothing)===get(expected,:withhold_motion_priority_sequence,nothing) ||
        error("Missing or changed motion priority protocol")
    if hasproperty(run.state,:knowledge) && hasproperty(run.state.knowledge,:constructions)
        history=get(run.state.knowledge.constructions.method_tasks,REVISION_HISTORY,nothing)
        isnothing(history) || (revision_version(history)===8)==(get(expected,:fibre_invention_version,0)===1) ||
            error("Method history belongs to a different protocol")
        verify_revision_tasks(run.state.knowledge)
    end
    journal=get(run.state,:read_generation,nothing)
    get(run,:join_pair_version,0)===get(expected,:join_pair_version,0) ||
        error("Changed binary join checkpoint")
    get(run,:component_key_version,0)===get(expected,:component_key_version,0) ||
        error("Changed component inclusion checkpoint")
    get(run,:phase_branch_version,0)===get(expected,:phase_branch_version,0) ||
        error("Changed phase branch checkpoint")
    get(run,:effect_transport_version,0)===get(expected,:effect_transport_version,0) ||
        error("Changed effect transport checkpoint")
    get(run,:read_generation_version,0)===get(expected,:read_generation_version,0)===
        (isnothing(journal) ? 0 : journal.version) || error("Missing read generation checkpoint")
    get(run,:read_factor_version,0)===get(expected,:read_factor_version,0) ||
        error("Changed read execution checkpoint")
    get(run,:read_opportunity_version,0)===get(expected,:read_opportunity_version,0)===
        read_opportunity_version(journal) || error("Changed read opportunity checkpoint")
    isnothing(journal) || restore_read_generation(journal,run.state.confirmations.seen)
    get(run,:member_observer_version,0)===get(expected,:member_observer_version,0) &&
        (isnothing(get(run.state,:membership,nothing)) ? 0 : run.state.membership.version)===
            get(expected,:member_observer_version,0) || error("Missing or changed membership observation protocol")
    get(run,:member_pair_version,0)===get(expected,:member_pair_version,0) ||
        error("Different membership pricing protocol")
    get(run,:member_checkpoint_version,0)===get(expected,:member_checkpoint_version,0) ||
        error("Missing or changed membership settlement protocol")
    review=isnothing(get(run.state,:membership,nothing)) ? 0 : get(run.state.membership,:review_version,0)
    get(run,:member_review_version,0)===get(expected,:member_review_version,0)===review ||
        error("Missing or changed membership review protocol")
    revision=isnothing(get(run.state,:membership,nothing)) ? 0 : get(run.state.membership,:revision_version,0)
    get(run,:member_revision_version,0)===get(expected,:member_revision_version,0)===revision ||
        error("Changed or missing observer revision protocol")
    scalar=isnothing(get(run.state,:membership,nothing)) ? 0 : cardinality_version(run.state.membership)
    get(run,:cardinality_request_version,0)===get(expected,:cardinality_request_version,0)===scalar ||
        error("Changed or missing count acquisition protocol")
    gates=isnothing(get(run.state,:membership,nothing)) ? 0 : cardinality_gate_version(run.state.membership)
    get(run,:cardinality_gate_version,0)===get(expected,:cardinality_gate_version,0)===gates ||
        error("Changed or missing count gate protocol")
    get(run,:effect_invention_version,0)===get(expected,:effect_invention_version,0) ||
        error("Missing or changed phase relation contract")
    get(run,:phase_route_version,0)===get(expected,:phase_route_version,0) ||
        error("Missing or changed generated relation comparison protocol")
    get(run,:action_effect_task_version,0)===get(expected,:action_effect_task_version,0) ||
        error("Missing or changed action effect task protocol")
    get(run,:timing_effect_version,0)===get(expected,:timing_effect_version,0) ||
        error("Missing or changed timing protocol")
    get(run,:timing_probe_version,nothing)===get(expected,:timing_probe_version,nothing) ||
        error("Missing or changed timing probe protocol")
    get(run,:timing_origin_version,nothing)===get(expected,:timing_origin_version,nothing) ||
        error("Missing or changed timing origin protocol")
    get(run,:policy_evidence_version,0)===get(expected,:policy_evidence_version,0) ||
        error("Missing or changed policy confirmation protocol")
    get(run,:motion_application_version,0)===get(expected,:motion_application_version,0) ||
        error("Missing or changed applied motion protocol")
    get(run,:withdraw_scoped_use,nothing)==get(expected,:withdraw_scoped_use,nothing) ||
        error("Missing or changed scoped withdrawal")
    for (field,value) in pairs(expected)
        get(run,field,nothing)===value || error("Missing or changed checkpoint protocol: $field")
    end
    get(run,:diagnosis_final,nothing) isa Bool || error("Missing checkpoint protocol: diagnosis_final")
    hasproperty(run,:intervention) || error("Missing checkpoint intervention owner")
    if expected.recursive_discovery_version==7
        hasproperty(run.state,:generator) || error("Missing checkpoint generator ledger")
    end
    return expected
end

function verify_recovery_cursor(store,manifest,run)
    get(run,:generator_lineage_version,0)==1 || return
    cursor=get(run.state.generator,"cursor",nothing)
    head=get(manifest,"self_diagnosis",nothing)
    ref=isnothing(head) ? nothing : head["record"]
    seen=Set{String}()
    while !isnothing(ref)
        ref in seen && error("Cyclic recovered diagnosis chain")
        push!(seen,ref)
        record=parse_json(String(read_blob(store,ref)))
        ref==cursor && return
        isnothing(cursor) && return
        ref=record["previous_record"]
    end
    isnothing(cursor) || error("Lost committed revision cursor at recovery")
end

include("EffectJobRecovery.jl")

"""Continue ingested work and settle a confirmed tail against its original dispatch ticket."""
function recover_cognitive_watermarks!(store,sources,config;frozen)
    isfile(store_path(store,"learning","cognitive-current.json")) || return nothing
    session_path=store_path(store,"learning","session.json")
    session=isfile(session_path) ? read_json(session_path) : Dict{String,Any}()
    return with_session_learning(session,frozen) do
        recover_session_watermarks!(store,sources,config,session,frozen)
    end
end

function recover_session_watermarks!(store,sources,config,session,frozen)
    build = cognitive_build(store,config)
    saved = recover_cognition(store,sources;build,reuse_epoch=true)
    run = saved.owners["run"]
    state,jobs,ticket = run.state,run.jobs,run.ticket
    work = get(run,:intervention,nothing)
    protocol=checked_recovery_protocol(session,run,frozen)
    !haskey(session,"exact_response_version") ||
        session["exact_response_version"]===exact_response_version(config,frozen) ||
        error("Changed response circuit budget")
    !haskey(session,"receipt_guard_version") ||
        session["receipt_guard_version"]===receipt_guard_version(config,frozen) ||
        error("Changed receipt guard budget")
    get(session,"unclaimed_version",0)<7 ||
        session["unclaimed_version"]===observation_version(config,frozen) ||
        error("Changed member method budget")
    verify_recovery_cursor(store,saved.manifest,run)
    track_source_prefix=protocol.track_source_prefix
    verify_cognitive_decision(store,ticket;verify_storage=true)
    entry = only(s for s in sources if s.event["event_id"] == saved.manifest["event"])
    if get(protocol,:scoped_use_version,0)>=2
        verify_scoped_prefix(store,state,sources,entry.event["sequence"];frozen,version=protocol.scoped_use_version,
            paths_version=get(protocol,:quotient_path_version,0),
            application_version=get(protocol,:motion_application_version,0),paid_version=get(protocol,:paid_check_version,0),
            exact_version=get(protocol,:exact_response_version,0),withdrawal=get(protocol,:withdraw_scoped_use,nothing))
        if !isnothing(ticket) && ticket.kind!=:reset
            record=ticket.decision_record
            get(record,"exact_response_version",0)===get(protocol,:exact_response_version,0) ||
                error("Missing response circuit ticket")
            get(record,"paid_check_version",0)===get(protocol,:paid_check_version,0) ||
                error("Missing payment ticket")
            get(record,"scoped_use_version",0)==protocol.scoped_use_version || error("Missing scoped ticket")
            get(record,"quotient_path_version",0)===get(protocol,:quotient_path_version,0) ||
                error("Missing quotient path ticket")
            check_effect_task_ticket(record,protocol)
            check_member_ticket(record,protocol)
            haskey(record,"effect_invention")==haskey(protocol,:effect_invention_version) ||
                error("Lost generated effect binding")
            haskey(record,"timing_effects")==(
                get(protocol,:timing_effect_version,0)===1 && haskey(record,"response_operator")) ||
                error("Missing or unexpected timing ticket")
            !haskey(record,"timing_effects") || hasproperty(record["timing_effects"],:initial)==
                (get(protocol,:timing_origin_version,0)===1) || error("Missing or unexpected timing origin")
            !haskey(record,"timing_experiment") || (get(protocol,:timing_probe_version,0)===1 &&
                haskey(record,"timing_effects")) || error("Unexpected timing experiment")
            get(record,"receipt_guard_version",0)===get(protocol,:receipt_guard_version,0) ||
                error("Missing adopted reader protocol")
            get(record,"dispatch_inventory_version",0)===get(protocol,:dispatch_inventory_version,0) ||
                error("Missing command inventory ticket")
            get(record,"goal_probability_version",0)===get(protocol,:goal_probability_version,0) ||
                error("Missing probability ticket")
            get(record,"motion_experiment_version",0)===get(protocol,:motion_experiment_version,0) ||
                error("Missing return experiment ticket")
            get(record,"motion_priority_version",0)===get(protocol,:motion_priority_version,0) ||
                error("Missing motion priority ticket")
            get(record,"motion_application_version",0)===get(protocol,:motion_application_version,0) ||
                error("Missing applied motion ticket")
            get(record,"policy_evidence_version",0)===get(protocol,:policy_evidence_version,0) ||
                error("Missing policy evidence protocol")
            get(record,"information_route_version",0)===get(protocol,:information_route_version,0) ||
                error("Missing information comparison protocol")
            get(record,"source_route_version",0)===get(protocol,:source_route_version,0) ||
                error("Missing proposal comparison ticket")
            get(record,"join_pair_version",0)===get(protocol,:join_pair_version,0) ||
                error("Missing binary join ticket")
            get(record,"component_key_version",0)===get(protocol,:component_key_version,0) ||
                error("Missing component inclusion ticket")
            get(record,"phase_branch_version",0)===get(protocol,:phase_branch_version,0) ||
                error("Missing phase branch ticket")
            get(record,"effect_transport_version",0)===get(protocol,:effect_transport_version,0) ||
                error("Missing effect transport ticket")
            get(record,"read_generation_version",0)===get(protocol,:read_generation_version,0) ||
                error("Missing read generation ticket")
            get(record,"read_factor_version",0)===get(protocol,:read_factor_version,0) ||
                error("Missing read execution ticket")
            get(record,"read_opportunity_version",0)===get(protocol,:read_opportunity_version,0) ||
                error("Missing read opportunity ticket")
            get(record,"phase_route_version",0)===get(protocol,:phase_route_version,0) ||
                error("Missing generated relation comparison ticket")
            get(record,"regulation_experiment_version",0)===get(protocol,:regulation_experiment_version,0) ||
                error("Missing regulation research ticket")
            get(record,"observation_service_version",0)===get(protocol,:observation_service_version,0) ||
                error("Missing observation service ticket")
            if hasproperty(protocol,:unclaimed_version) || get(record,"unclaimed_version",0)>=3
                get(record,"unclaimed_version",0)===get(protocol,:unclaimed_version,0) ||
                    error("Missing observation companion ticket")
            end
            get(record,"count_capability_version",0)===get(protocol,:count_capability_version,0) ||
                error("Missing count proof ticket")
            get(record,"metered_motion_version",0)===get(protocol,:metered_motion_version,0) ||
                error("Missing metered motion ticket")
            scoped_prior_reads(state.knowledge.dependencies,record["scoped_uses"])==get(record,"scoped_history",NamedTuple[]) ||
                error("Restored readers differ from the original dispatch")
        end
    end
    length(saved.remaining) <= 1 || error("Missing frozen decisions in cognitive journal")
    responses = ResponseLearning()
    commands = records(store,"commands")
    reprocessed = String[]
    continued_interventions = String[]
    commits=String[]
    committed_refs=saved.manifest["response_refs"]
    function commit(entry,state,intervention)
        reason = !isnothing(intervention) ? "intervention" : entry.event["action"]["id"]==0 ? "reset" :
            GENERATOR_SETTLEMENT[]==entry.event["event_id"] ? "settlement" : "maintenance"
        refs=response_artifact_refs(responses)
        next=cognitive_run_record(protocol,state,jobs,nothing,intervention;recovery=reason)
        result=checkpoint_cognition!(store,entry.event,(;run=next),build;response_refs=refs,epoch=saved.epoch)
        committed_refs=parse_json(JSON.json(refs))
        push!(commits,reason)
        return result
    end
    model_status = with_compute(config) do backends
        worker = get(backends,"circuit_python",nothing)
        status = restore_response_artifacts!(responses,store,state.relations,worker;
            refs=saved.manifest["response_refs"],change_process=circuit_change_process(config),resume_pending=false)
        if !isnothing(work)
            isnothing(ticket) && isempty(saved.remaining) &&
                saved.manifest["changes"]["phase"] in ("source_semantics","event_fit","cognitive_failure","cognitive_timeout") ||
                error("Unfinished intervention precedes an unexpected dispatch")
            before = only(s for s in sources if s.event["event_id"]==work.before)
            verify_intervention_work_origin(store,work,saved.manifest)
            limit=work.stage==:source_semantics && isnothing(work.failure) ?
                get(config.execution,"required_cognition_seconds",nothing) : nothing
            resume_intervention_semantics!(store,before,entry,state,work;commit,limit)
            push!(continued_interventions,work.event)
        end
        for resulting in saved.remaining
            event = resulting.event
            !isnothing(ticket) && event["before_ref"] == entry.event["event_id"] ||
                error("A confirmed receipt has no matching frozen cognition")
            if ticket.kind == :reset
                settled = settle_cognitive_reset!(store,entry,resulting,state,ticket,config,responses;frozen)
            else
                seq = event["sequence"]
                sent = filter(c->c["sequence"] <= seq && c["kind"] in ("reset","action") &&
                    c["completion"] != "explicit_rejection",commands)
                cap = config.execution["max_public_commands"]
                action_cap = get(config.execution,"max_ordinary_actions",nothing)
                remaining = min(cap=="unlimited" ? typemax(Int) : cap-length(sent),
                    isnothing(action_cap) ? typemax(Int) : action_cap-count(c->c["kind"]=="action",sent))
                settled = settle_confirmed_intervention!(store,entry,resulting,state,ticket,config,responses,backends;
                    frozen,remaining,elapsed=nothing,commit,replay=true)
            end
            # Replace only scalar/rebound owners. In-place mutations already
            # belong to the same restored graph, including shared program cursors.
            state = merge(state,Base.structdiff(settled,(;entry=nothing)))
            entry = resulting
            ticket.kind==:reset && commit(entry,state,nothing)
            push!(reprocessed,event["event_id"])
        end
        # A still unpaid dispatch owns a frozen service and its original
        # knowledge root. Do not advance delayed work underneath its ticket.
        if isnothing(ticket) || !isempty(reprocessed)
            append!(continued_interventions,filter(ref->ref ∉ reprocessed,resume_closed_source_fits!(store,entry,state,commit)))
        end
        if !isempty(commits) && !isnothing(worker)
            collect_response_model!(responses,store,state.relations)
            collect_history_model!(responses,store,state.relations)
        end
        status
    end
    if !isempty(commits) && parse_json(JSON.json(response_artifact_refs(responses))) != committed_refs
        commit(entry,state,nothing)
    end
    response_refs=committed_refs
    unresolved_ticket = isempty(reprocessed) ? ticket : nothing
    effect=if !frozen && isnothing(unresolved_ticket)
        resume_effect_job!(store,config,entry,state,jobs;sources) do next_jobs
            jobs=next_jobs
            commit(entry,state,nothing)
        end
    end
    report = (;watermark=entry.event["event_id"],reprocessed,continued_interventions,model_status,
        source_completed=track_source_prefix ? entry.event["event_id"] : nothing,
        awaiting_receipt=!isnothing(unresolved_ticket),service_round=state.service.number,
        outstanding=sort!(collect(state.service.remaining)),blocked=sort!(collect(keys(state.service.blocked))),
        pending_questions=sort!(collect(keys(state.service.pending))),
        ordinary_actions=state.count,relation_events=length(state.relations.samples),
        transport="offline",online_resume="unverified_public_session",sent=0,
        original_checkpoint=saved.digest,checkpoint=saved.epoch.parent,commits)
    isnothing(effect) || (report=merge(report,(;effect)))
    atomic_json(store_path(store,"learning","cognitive-recovery.json"),report)
    return (;state,jobs,report,response_refs,build,ticket=unresolved_ticket,epoch=saved.epoch,track_source_prefix)
end
