# Revisions share syntax only. A witness, permission or refutation must never
# transfer merely because two ports use the same arithmetic expression.
const REVISION_TERM_FORMAT="mechanism-numeric-terms/v1"
const REVISION_COLUMN_FORMAT="mechanism-numeric-terms/v2"
const REVISION_SIDES=("parent","replacement")

# A receipt owns the syntax table. Project a model as soon as its sorted
# expressions are available, without retaining a second full syntax tree for
# its semantic digest. Conditions and all proof fields stay on their own rows.
struct RevisionSyntax
    indices::Dict{ScalarEffectExpression,Int}
    terms::Vector{ScalarEffectExpression}
    canonical::Vector{String}
end
RevisionSyntax() = RevisionSyntax(Dict{ScalarEffectExpression,Int}(),ScalarEffectExpression[],String[])

struct RevisionColumn <: AbstractVector{ScalarEffectExpression}
    syntax::RevisionSyntax
    slots::Vector{Int}
end
Base.size(column::RevisionColumn)=size(column.slots)
Base.getindex(column::RevisionColumn,i::Int)=column.syntax.terms[column.slots[i]]
Base.IndexStyle(::Type{RevisionColumn})=IndexLinear()

function canonical_write(io,column::RevisionColumn)
    print(io,'[')
    for (i,slot) in enumerate(column.slots)
        i==1 || print(io,',')
        write(io,column.syntax.canonical[slot])
    end
    print(io,']')
end

# An owned copy of the actual predicate vector, never a decision or proof.
# The version uses predicate_records, while semantic evidence has different
# lowering rules. Keep both byte sequences separate and local to one receipt.
mutable struct RevisionGuardText
    atoms::Vector{MotionPredicate}
    version::JSON.JSONText
    meaning::Union{Nothing,String}
end

# A group owns its term order. Share the immutable strings without
# expanding each group into another byte buffer. Keep canonical evidence
# separate from the field-ordered JSON used for version identity.
struct RevisionCanonicalColumn
    parts::Vector{String}
end
struct RevisionVersionColumn <: AbstractVector{JSON.JSONText}
    parts::Vector{String}
end
Base.size(col::RevisionVersionColumn)=size(col.parts)
Base.getindex(col::RevisionVersionColumn,i::Int)=JSON.JSONText(col.parts[i])
Base.IndexStyle(::Type{RevisionVersionColumn})=IndexLinear()

function write_revision_parts(io,parts)
    write(io,'[')
    for (j,part) in pairs(parts)
        j==1 || write(io,',')
        write(io,part)
    end
    write(io,']')
end
canonical_write(io,col::RevisionCanonicalColumn)=write_revision_parts(io,col.parts)

# Local to one call of mechanism_revisions!. Compare the complete set of
# qualified (program, guard) pairs *after* checking every frontier separately.
# Numbering for this grouping is private. Public slots still follow the first
# actual appearance in a changed meaning, even if earlier pairs were unchanged.
mutable struct RevisionReadings
    single_indices::Dict{SingleNumericKey,Int}
    indices::Dict{ScalarClaimKey,Int}
    expressions::Vector{ScalarEffectExpression}
    order::Vector{Int}
    rank::Vector{Int}
    histories::IdDict{Dict{String,Symbol},Bool}
    groups::Dict{Vector{Int},Vector{ScalarEffectExpression}}
    projections::IdDict{Vector{ScalarEffectExpression},Vector{Int}}
    ordered_ids::IdDict{Vector{ScalarEffectExpression},Vector{Int}}
    term_text::Vector{String}
    # These buffers belong to freshly sorted, read-only groups in this
    # receipt only. Row evidence and condition order remain model-local.
    version_text::IdDict{Vector{ScalarEffectExpression},Union{JSON.JSONText,RevisionVersionColumn}}
    semantic_text::IdDict{Vector{ScalarEffectExpression},RevisionCanonicalColumn}
    scratch::Vector{UInt8}
    rows::Dict{Tuple,String}
    seen_rows::Int
    separate_rows::Int
    columns::Int
    claims::Int
    guards::Dict{Int,RevisionGuardText}
    publication::Union{Nothing,RevisionSyntax}
    public_ids::Vector{Int}
    guard_reuses::Int
    slot_reuses::Int
end
RevisionReadings()=RevisionReadings(Dict(),Dict(),ScalarEffectExpression[],Int[],Int[],IdDict(),Dict(),
    IdDict(),IdDict(),String[],IdDict(),IdDict(),UInt8[],Dict(),0,0,0,0,Dict(),nothing,Int[],0,0)

# A single private workspace for the two encodings. Every preimage is
# written from offset zero. Only the digest escapes, never a slice of the
# reusable storage. Use the same JSON and canonical writers as uncached ids.
function revision_digest!(writer,work,value)
    io=IOBuffer(work.scratch;read=false,write=true,truncate=true)
    writer(io,value)
    work.scratch=take!(io)
    content_hash(work.scratch)
end
revision_json(io,value)=JSON.json(io,value;bufsize=16384)

# A fallback JSONText contains the entire array. For an indexed column
# the current digest buffer receives each field-ordered term in sequence,
# including the exact commas and brackets used by the ordinary JSON writer.
function revision_version_json(io,fields)
    write(io,'[')
    for (i,field) in pairs(fields)
        i==1 || write(io,',')
        if field isa Tuple && length(field)==3 && field[2] isa Union{JSON.JSONText,RevisionVersionColumn}
            write(io,'[')
            revision_json(io,field[1])
            write(io,',')
            column=field[2]
            if column isa RevisionVersionColumn
                write_revision_parts(io,column.parts)
            else
                write(io,column.value)
            end
            write(io,',')
            revision_json(io,field[3])
            write(io,']')
        else
            revision_json(io,field)
        end
    end
    write(io,']')
end

# A version uses field order. A meaning uses the canonical key order.
# Neither representation is accepted from the caller as raw text.
function revision_version_column!(work,terms)
    terms isa Vector{ScalarEffectExpression} || return terms
    get!(work.version_text,terms) do
        ids=get(work.ordered_ids,terms,nothing)
        isnothing(ids) && return JSON.JSONText(JSON.json(terms))
        ordered_version_column!(work,ids)
    end
end

# A term can occur in many different columns. Lower its syntax once in
# this receipt, independently of eligibility and the owner's row evidence.
function ordered_version_column!(work,ids)
    while length(work.term_text)<length(work.expressions)
        push!(work.term_text,JSON.json(work.expressions[length(work.term_text)+1]))
    end
    RevisionVersionColumn(work.term_text[ids])
end

# Assign local ranks to the language once, independently of the order
# in which a model happened to enumerate its claims. Extending the order
# never changes the relative order or slot number of earlier expressions.
function rank_revision_terms!(work)
    n=length(work.expressions)
    old=work.order
    length(old)==n && return work.rank
    key(i)=numeric_order_key(work.expressions[i])
    additions=collect(length(old)+1:n)
    sort!(additions;by=key)
    ordered=Vector{Int}(undef,n)
    start=1
    for (offset,id) in pairs(additions)
        stop=searchsortedfirst(old,id,start,length(old),Base.Order.By(key))
        copyto!(ordered,start+offset-1,old,start,stop-start)
        ordered[stop+offset-1]=id
        start=stop
    end
    copyto!(ordered,start+length(additions),old,start,length(old)-start+1)
    work.order=ordered
    resize!(work.rank,n)
    for (i,id) in pairs(ordered)
        work.rank[id]=i
    end
    work.rank
end

# Only the two frozen snapshots in the current comparison are read here.
# A changed reading, capacity, phase, state or source vector gets a new row.
function revision_row!(work,row)
    work.seen_rows+=1
    # Compare the exact canonical inputs. Independent snapshots normally
    # have different Julia object identities. Avoid widening Bool to Int
    # (Julia's numerical dictionary comparison considers them equal).
    state=row.state
    if !(state isa NamedTuple && length(state)==2 &&
        get(state,:features,nothing) isa Dict{String,Int} &&
        get(state,:slots,nothing) isa Dict{String,Int} && row.reads isa Vector{String} &&
        row.before isa Union{Nothing,Int} && row.after isa Union{Nothing,Int} &&
        row.capacity isa Union{Nothing,Int} && row.phase isa Symbol)
        work.separate_rows+=1
        return numeric_row_version(row)
    end
    image=(row.before,row.after,row.capacity,row.phase,state.features,state.slots,row.reads)
    version=get(work.rows,image,nothing)
    isnothing(version) || return version
    # Keep only private keys. Mutating one owner's dictionaries can never
    # change the lookup key of an already encoded row.
    frozen=(row.before,row.after,row.capacity,row.phase,copy(state.features),copy(state.slots),copy(row.reads))
    work.rows[frozen]=numeric_row_version(row)
end

# Decide version equality before allocating sorted syntax. This proof is
# local to the two read-only owners being compared. A different key order
# merely falls back to full construction. No verdict, source or permission
# is ever transferred between owners.
function same_revision_claim(a,b,k,x,h,y,images)
    k isa ScalarClaimKey && h isa ScalarClaimKey && k==h || return false
    x===y || valid_numeric_claim(a,x,images)==valid_numeric_claim(b,y,images)
end

# A grammar step can enqueue new programs without establishing them. Prove
# that the smaller table is a subset and *each* additional claim is still
# unqualified. The larger table can be either owner, including withdrawal.
function revision_extension(a,b,k,x,images)
    k isa ScalarClaimKey || return -1
    h=getkey(b.claims,k,nothing)
    if isnothing(h)
        return valid_numeric_claim(a,x,images) ? -1 : 0
    end
    same_revision_claim(a,b,k,x,h,b.claims[h],images) ? 1 : -1
end

function same_revision_frontier!(work,a,b)
    a===b && return true
    a.order==b.order || return false
    for event in a.order
        x,y=a.rows[event],b.rows[event]
        x===y || revision_row!(work,x)==revision_row!(work,y) || return false
    end
    a.claims===b.claims && return true
    if length(a.claims)!=length(b.claims)
        large,small=length(a.claims)>length(b.claims) ? (a,b) : (b,a)
        matches=0
        for (k,x) in large.claims
            found=revision_extension(large,small,k,x,work.histories)::Int
            found<0 && return false
            matches+=found
        end
        return matches==length(small.claims)
    end
    for ((k,x),(h,y)) in zip(a.claims,b.claims)
        same_revision_claim(a,b,k,x,h,y,work.histories) || return false
    end
    true
end

# An unchanged colour guard can have thousands of offsets. Compare these
# concrete ordered fields before building records. Unsupported or different
# forms go through the complete version computation. No numerical coercion
# is possible in the typed Pixel and Int vectors below.
same_revision_atom(x,y)=x===y
same_revision_atom(x::ComponentColor,y::ComponentColor)=
    x.at==y.at && x.pigment==y.pigment && x.offsets==y.offsets
same_revision_atom(x::HistorySuffix,y::HistorySuffix)=x.actions==y.actions
function same_revision_atom(x::CompetingGuards,y::CompetingGuards)
    a,b=x.alternatives,y.alternatives
    length(a)==length(b) && all(same_revision_atoms(u,v) for (u,v) in zip(a,b))
end
function same_revision_atoms(a,b)
    a===b || length(a)==length(b) && all(same_revision_atom(x,y) for (x,y) in zip(a,b))
end

# Only model-local observations outside the version (e.g. another unknown
# trial) may differ. Shared frontiers need no visits to the grammar. For
# separately restored tables, check every key and its qualification first.
function unchanged_revision_inputs!(work,prior,model)
    left,right=prior.rule.effects,model.rule.effects
    length(left)==length(right) && prior.rule.id==model.rule.id || return nothing
    total=shared=0
    for (x,y) in zip(left,right)
        a,b=x.numeric,y.numeric
        if isnothing(a) || isnothing(b)
            a===b || return nothing
            continue
        end
        a===b || a.order==b.order || return nothing
        n=length(a.claims)+length(b.claims)
        total+=n
        a===b && (shared+=n)
    end
    total>0 || return nothing
    same_revision_atoms(prior.condition.atoms,model.condition.atoms) || return nothing
    # Compare the rest of the same version prefix with a common placeholder
    # for the atom lists whose identical records were just proved.
    JSON.json(mechanism_version_prefix(prior,nothing))==
        JSON.json(mechanism_version_prefix(model,nothing)) || return nothing
    for (x,y) in zip(left,right)
        isnothing(x.numeric) && continue
        same_revision_frontier!(work,x.numeric,y.numeric) || return nothing
    end
    (;total,shared)
end

# Specialize on the concrete program, guard and claim layout at the
# boundary of ScalarFrontier.claims, whose public table is heterogeneous.
function record_revision_slot!(ids,work,frontier,key,claim)
    valid_numeric_claim(frontier,claim,work.histories) || return true
    key isa ScalarClaimKey || return false
    # The two disjoint key domains share one first-seen expression order.
    # Every owner must still prove its own history and coverage first.
    index=key isa SingleNumericKey ? work.single_indices : work.indices
    slot=get(index,key,0)
    if slot==0
        term,guard=key
        expr=(code=string(term.code),ports=term.ports,guard)
        expr isa ScalarEffectExpression || return false
        push!(work.expressions,expr)
        slot=length(work.expressions)
        index[key]=slot
    end
    push!(ids,slot)
    true
end

function revision_claim_slots!(work,frontier)
    ids=Int[]
    sizehint!(ids,length(frontier.claims))
    for (key,claim) in frontier.claims
        record_revision_slot!(ids,work,frontier,key,claim)::Bool || return nothing
    end
    work.columns+=1
    work.claims+=length(ids)
    return ids
end

function revision_reading!(work,frontier)
    ids=revision_claim_slots!(work,frontier)
    isnothing(ids) && return numeric_meaning(frontier)
    sort!(ids)
    return get!(work.groups,ids) do
        rank=rank_revision_terms!(work)
        # The group key stays in slot order. Only its private image is
        # permuted for publication.
        ordered=sort(ids;by=i->rank[i])
        terms=work.expressions[ordered]
        work.ordered_ids[terms]=ordered
        terms
    end
end

revision_readings!(work,model)=[revision_reading!(work,m.numeric) for m in model.rule.effects if !isnothing(m.numeric)]

# Branch count only selects a candidate. Check every ordered predicate and
# every offset against a private image. Unsupported predicates retain their
# ordinary encoding, even if another reader uses a branch of the same size.
function revision_guard_text!(work,atoms)
    length(atoms)==1 && only(atoms) isa CompetingGuards || return nothing
    branches=only(atoms).alternatives
    width=length(branches)
    previous=get(work.guards,width,nothing)
    if !isnothing(previous) && same_revision_atoms(previous.atoms,atoms)
        work.guard_reuses+=1
        return previous
    end
    all(p isa Union{ComponentColor,HistorySuffix,DestinationColor,TransientColor,RecentAction}
        for branch in branches for p in branch) || return nothing
    version=JSON.JSONText(JSON.json(predicate_records(atoms)))
    work.guards[width]=RevisionGuardText(deepcopy(atoms),version,nothing)
end

function revision_version_and_guard!(work,model,numeric)
    atoms=model.condition.atoms
    guard=revision_guard_text!(work,atoms)
    records=isnothing(guard) ? predicate_records(atoms) : guard.version
    fields=mechanism_version_prefix(model,records)
    version=finish_mechanism_version!(fields,model,numeric,work)
    return version,guard
end

function revision_side!(work,model)
    numeric=revision_readings!(work,model)
    version,guard=revision_version_and_guard!(work,model,numeric)
    (;version,model,numeric,guard)
end

# A relation test asks for a version only. Keep the term order and text
# local to this observation. Each model still admits its own claims before
# sorting, and no complete expression list needs to survive the digest.
function relation_version_inputs()
    Ref{Union{Nothing,RevisionReadings}}(nothing)
end

function relation_version_column!(work,frontier)
    ids=revision_claim_slots!(work,frontier)
    isnothing(ids) && return JSON.JSONText(JSON.json(numeric_meaning(frontier)))
    rank=rank_revision_terms!(work)
    sort!(ids;by=i->rank[i])
    ordered_version_column!(work,ids)
end

function relation_version!(reader,model)
    any(e->!isnothing(e.numeric),model.rule.effects) || return active_id(model)
    work=reader[]
    isnothing(work) && (work=reader[]=RevisionReadings())
    try
        columns=[relation_version_column!(work,e.numeric) for e in model.rule.effects if !isnothing(e.numeric)]
        return first(revision_version_and_guard!(work,model,columns))
    finally
        # A later owner must verify even a shared table against its own rows.
        empty!(work.histories)
    end
end

function revision_term_slot!(syntax,term)
    get!(syntax.indices,term) do
        push!(syntax.terms,term)
        push!(syntax.canonical,canonical_bytes(term))
        length(syntax.terms)
    end
end

# Private expression numbers do not prescribe public order. Assign the
# public number on first use by a published side, even if earlier unchanged
# versions ranked the expression. Keep one independent vector per port.
function publish_revision_slots!(syntax,work,ordered)
    while length(work.public_ids)<length(work.expressions)
        push!(work.public_ids,0)
    end
    slots=Vector{Int}(undef,length(ordered))
    reused=0
    for (i,id) in pairs(ordered)
        slot=work.public_ids[id]
        if iszero(slot)
            slot=revision_term_slot!(syntax,work.expressions[id])
            work.public_ids[id]=slot
        else
            reused+=1
        end
        slots[i]=slot
    end
    work.slot_reuses+=reused
    slots
end

function revision_columns!(syntax,meaning,work=nothing)
    numeric=RevisionColumn[]
    if !isnothing(work) && work.publication!==syntax
        work.publication=syntax
        empty!(work.projections)
        empty!(work.public_ids)
    end
    for group in meaning.numeric
        if !isnothing(work) && haskey(work.projections,group)
            push!(numeric,RevisionColumn(syntax,copy(work.projections[group])))
            continue
        end
        ordered=isnothing(work) ? nothing : get(work.ordered_ids,group,nothing)
        if isnothing(ordered)
            slots=Vector{Int}(undef,length(group))
            for (i,term) in enumerate(group)
                term isa ScalarEffectExpression || return meaning
                slots[i]=revision_term_slot!(syntax,term)
            end
        else
            slots=publish_revision_slots!(syntax,work,ordered)
        end
        # The first published vector is just as mutable as a later one.
        # Never lend a caller the vector used for subsequent publications.
        isnothing(work) || (work.projections[group]=copy(slots))
        push!(numeric,RevisionColumn(syntax,slots))
    end
    return merge(meaning,(;numeric))
end

# The exact serialized condition list is the key. Programs with different
# readings, a new order, or a changed component cannot use the same entry.
# Only normalized bytes are shared. The public row retains its own conditions.
struct RevisionConditionBytes
    canonical::String
end
canonical_write(io,conditions::RevisionConditionBytes)=write(io,conditions.canonical)

revision_evidence!(syntax,meaning,conditions=nothing,work=nothing)=
    publish_revision_evidence!(syntax,meaning,conditions,work,nothing)

function revision_side_evidence!(syntax,side,conditions,work)
    meaning=mechanism_meaning(side.model,side.numeric)
    publish_revision_evidence!(syntax,meaning,conditions,work,side.guard)
end

function publish_revision_evidence!(syntax,meaning,conditions,work,guard)
    projected=revision_columns!(syntax,meaning,work)
    # Keep the same JSON lowering as mechanism_digest, including symbols.
    if isnothing(conditions)
        normalized=JSON.parse(JSON.json(merge(meaning,(numeric=nothing,))))
    else
        normalized=JSON.parse(JSON.json(merge(meaning,(numeric=nothing,conditions=nothing))))
        key=if isnothing(guard)
            JSON.json(meaning.conditions)
        elseif isnothing(guard.meaning)
            guard.meaning=JSON.json(meaning.conditions)
        else
            guard.meaning
        end
        normalized["conditions"]=get!(conditions,key) do
            RevisionConditionBytes(canonical_bytes(JSON.parse(key)))
        end
    end
    normalized["numeric"]=if !(projected.numeric isa Vector{RevisionColumn})
        JSON.parse(JSON.json(meaning.numeric))
    elseif isnothing(work)
        projected.numeric
    else
        map(meaning.numeric,projected.numeric) do group,column
            get!(work.semantic_text,group) do
                # Own an independent ordered list. Later changes to public
                # slot vectors cannot alter an already projected group.
                RevisionCanonicalColumn(column.syntax.canonical[column.slots])
            end
        end
    end
    digest=isnothing(work) ? semantic_hash(normalized) : revision_digest!(canonical_write,work,normalized)
    return (;meaning=projected,digest)
end

# This scratch is local to the first ranking of a frozen candidate frame.
# Each owner is still checked against its own history, qualifications and
# ordered predicates. No slot, declaration or prediction escapes this pass.
struct RankingNameInputs
    work::RevisionReadings
    syntax::RevisionSyntax
    conditions::Dict{String,RevisionConditionBytes}
end
RankingNameInputs()=RankingNameInputs(RevisionReadings(),RevisionSyntax(),Dict())
ranking_name_inputs()=Ref{Union{Nothing,RankingNameInputs}}(nothing)

function ranking_names!(reader,model)
    if isnothing(reader) || !any(e->!isnothing(e.numeric),model.rule.effects)
        return (active_id(model),mechanism_digest(model))
    end
    inputs=reader[]
    isnothing(inputs) && (inputs=reader[]=RankingNameInputs())
    side=revision_side!(inputs.work,model)
    evidence=revision_side_evidence!(inputs.syntax,side,inputs.conditions,inputs.work)
    (side.version,evidence.digest)
end

function report_ranking_names!(reader)
    inputs=reader[]
    isnothing(inputs) && return
    work=inputs.work
    count_work!("ranking_numeric_columns",work.columns)
    count_work!("ranking_numeric_groups",length(work.groups))
    count_work!("ranking_numeric_claims",work.claims)
    count_work!("ranking_numeric_terms",length(work.expressions))
    count_work!("ranking_guard_record_reuses",work.guard_reuses)
    count_work!("ranking_public_slot_reuses",work.slot_reuses)
end

function revision_slot_table(check,syntax=nothing)
    revisions=get(check,"revisions",())
    isempty(revisions) && return check
    n=sum(length(col) for r in revisions for side in REVISION_SIDES
        for col in r[side*"_meaning"].numeric;init=0)
    n>EFFECT_DECLARATIONS_CHUNK_ROWS || return check
    project=isnothing(syntax)
    project && (syntax=RevisionSyntax())
    !project && 2length(syntax.terms)>n && return check
    packed=Any[]
    for row in revisions
        output=copy(row)
        for side in REVISION_SIDES
            field=side*"_meaning"
            meaning=row[field]
            project && (meaning=revision_columns!(syntax,meaning))
            all(c->c isa RevisionColumn && c.syntax===syntax,meaning.numeric) || return check
            2length(syntax.terms)>n && return check
            slots=[column.slots for column in meaning.numeric]
            output[field]=merge(meaning,(numeric=(;slots),))
        end
        push!(packed,output)
    end
    catalog=(format=REVISION_TERM_FORMAT,count=n,terms=copy(syntax.terms))
    return merge(check,Dict("revisions"=>packed,"revision_terms"=>catalog))
end

# The slot stream is ordered, with repeats. A negative word -n after slot s
# is exactly s+1 through s+n, inclusive. A repeat or reversal starts a new run.
function revision_runs(slots::Vector{Int})
    words=Int[]
    start=1
    while start<=length(slots)
        stop=start
        while stop<length(slots) && slots[stop+1]==slots[stop]+1
            stop+=1
        end
        push!(words,slots[start])
        stop>start && push!(words,start-stop)
        start=stop+1
    end
    words
end

function pack_revision_terms(check,syntax=nothing)
    wire=revision_slot_table(check,syntax)
    wire===check && return check
    return pack_revision_columns(wire)
end

# Only an exact ordered column or complete serialized condition list is
# shared. Every witness, query binding and semantic digest stays on its row.
function pack_revision_columns(wire)
    table=wire["revision_terms"]
    table.count>=8EFFECT_DECLARATIONS_CHUNK_ROWS || return wire
    columns=Vector{Int}[]
    conditions=Any[]
    ordinals=Dict{Vector{Int},Int}()
    predicates=Dict{String,Int}()
    records=Any[]
    nrefs=0
    for row in wire["revisions"]
        output=copy(row)
        for side in REVISION_SIDES
            field=side*"_meaning"
            meaning=row[field]
            get(meaning,:conditions,nothing) isa AbstractVector || return wire
            slots=meaning.numeric.slots
            refs=Int[]
            for col in slots
                ordinal=get!(ordinals,col) do
                    push!(columns,revision_runs(col))
                    length(columns)
                end
                push!(refs,ordinal)
            end
            index=get!(predicates,JSON.json(meaning.conditions)) do
                push!(conditions,meaning.conditions)
                length(conditions)
            end
            nrefs+=1+length(refs)
            output[field]=merge(meaning,(numeric=(columns=refs,),conditions=index))
        end
        push!(records,output)
    end
    # Do not add another table when there is little or no repetition.
    2(nrefs+sum(length,columns))<=table.count || return wire
    catalog=merge(table,(;format=REVISION_COLUMN_FORMAT,columns,conditions))
    return merge(wire,Dict("revisions"=>records,"revision_terms"=>catalog))
end

function revision_slots(words,limit,remaining)
    words isa AbstractVector || error("Expected revision runs")
    result=Int[]
    continued=false
    for word in words
        word isa Int || error("Invalid revision run")
        if word>0
            word<=limit && (isempty(result) || last(result)+1!=word) &&
                length(result)<remaining || error("Invalid revision slot")
            push!(result,word)
            continued=false
        else
            word<0 && !isempty(result) && !continued || error("Unexpected revision run")
            start=last(result)
            # Check bounds before negation, even for typemin(Int).
            word>=start-limit && word>=length(result)-remaining || error("Excess revision run")
            append!(result,start+1:start-word)
            continued=true
        end
    end
    result
end

function revision_ordinal(k,used,limit)
    k isa Int && 1<=k<=min(used+1,limit) || error("Invalid revision column reference")
    max(used,k)
end

# Return a private v1 view, retaining the original on any validation failure.
# The caller still checks every occurrence and both expanded meaning digests.
function restore_revision_columns(check)
    table=check["revision_terms"]
    table isa AbstractDict && get(table,"format",nothing)==REVISION_COLUMN_FORMAT || return check
    length(table)==5 && get(table,"count",nothing) isa Int && table["count"]>=8EFFECT_DECLARATIONS_CHUNK_ROWS &&
        get(table,"terms",nothing) isa AbstractVector && 0<2length(table["terms"])<=table["count"] &&
        get(table,"columns",nothing) isa AbstractVector && get(table,"conditions",nothing) isa AbstractVector ||
        error("Invalid revision column table")
    columns=Vector{Int}[]
    remaining=table["count"]
    for words in table["columns"]
        slots=revision_slots(words,length(table["terms"]),remaining)
        remaining-=length(slots)
        push!(columns,slots)
    end
    conditions=table["conditions"]
    allunique(columns) && all(c->c isa AbstractVector,conditions) && allunique(JSON.json,conditions) ||
        error("Invalid or duplicate revision column")
    used_conditions=used_columns=0
    remaining=table["count"]
    rows=Any[]
    for row in check["revisions"]
        output=copy(row)
        for side in REVISION_SIDES
            field=side*"_meaning"
            meaning=row[field]
            index=get(meaning,"conditions",nothing)
            used_conditions=revision_ordinal(index,used_conditions,length(conditions))
            ref=get(meaning,"numeric",nothing)
            ref isa AbstractDict && length(ref)==1 && get(ref,"columns",nothing) isa AbstractVector ||
                error("Missing revision column references")
            slots=Vector{Int}[]
            for k in ref["columns"]
                used_columns=revision_ordinal(k,used_columns,length(columns))
                remaining-=length(columns[k])
                remaining>=0 || error("Excess revision occurrences")
                push!(slots,columns[k])
            end
            output[field]=merge(meaning,Dict("numeric"=>Dict("slots"=>slots),"conditions"=>deepcopy(conditions[index])))
        end
        push!(rows,output)
    end
    remaining==0 && used_columns==length(columns) && used_conditions==length(conditions) ||
        error("Missing or unused revision columns")
    catalog=Dict("format"=>REVISION_TERM_FORMAT,"count"=>table["count"],"terms"=>table["terms"])
    return merge(check,Dict("revisions"=>rows,"revision_terms"=>catalog))
end

function expand_revision_terms!(check)
    if !haskey(check,"revision_terms")
        for r in get(check,"revisions",()), side in REVISION_SIDES
            meaning=get(r,side*"_meaning",nothing)
            meaning isa AbstractDict && get(meaning,"numeric",nothing) isa AbstractDict &&
                error("Missing numeric revision catalog")
        end
        return check
    end
    source=restore_revision_columns(check)
    table=source["revision_terms"]
    table isa AbstractDict && length(table)==3 && get(table,"format",nothing)==REVISION_TERM_FORMAT &&
        get(table,"count",nothing) isa Int && table["count"]>EFFECT_DECLARATIONS_CHUNK_ROWS &&
        get(table,"terms",nothing) isa AbstractVector || error("Invalid numeric revision catalog")
    terms=table["terms"]
    0<2length(terms)<=table["count"] && allunique(terms) &&
        all(t->t isa AbstractDict && keys(t)==Set(("code","ports","guard")),terms) ||
        error("Invalid or duplicate numeric revision term")
    used=total=0
    revisions=Any[]
    for row in source["revisions"]
        restored=copy(row)
        for side in REVISION_SIDES
            field=side*"_meaning"
            meaning=row[field]
            ref=meaning["numeric"]
            ref isa AbstractDict && length(ref)==1 && get(ref,"slots",nothing) isa AbstractVector ||
                error("Missing numeric revision slots")
            numeric=Any[]
            for slots in ref["slots"]
                slots isa AbstractVector || error("Expected an ordered revision column")
                column=Any[]
                for slot in slots
                    slot isa Int && 1<=slot<=min(used+1,length(terms)) || error("Invalid numeric revision ordinal")
                    used=max(used,slot)
                    total+=1
                    push!(column,deepcopy(terms[slot]))
                end
                push!(numeric,column)
            end
            restored[field]=merge(meaning,Dict("numeric"=>numeric))
            semantic_hash(restored[field])==row[side*"_semantics"] || error("Numeric revision meaning changed")
        end
        push!(revisions,restored)
    end
    total==table["count"] && used==length(terms) || error("Unreferenced or missing numeric revision term")
    delete!(check,"revision_terms")
    check["revisions"]=revisions
    return check
end
