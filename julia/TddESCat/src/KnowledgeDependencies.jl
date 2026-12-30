mutable struct DependencyIndex
    readers::Dict{String,Set{String}}
    invalid::Set{String}
    owners::Dict{String,NamedTuple}
    watches::Dict{Tuple,Set{String}}
    generation::Int
end

DependencyIndex(readers,invalid) = DependencyIndex(readers,invalid,Dict(),Dict(),0)
DependencyIndex() = DependencyIndex(Dict(),Set())

function post_reads!(index::DependencyIndex,consumer,reads)
    for ref in reads
        push!(get!(Set{String},index.readers,ref),consumer)
    end
    return consumer
end

# Anonymous plan edges are mandatory. A late subscriber cannot use a
# premise which was already withdrawn before its very first read.
function track_reads!(index::DependencyIndex,consumer,reads)
    changed=false
    for ref in reads
        group=get!(Set{String},index.readers,ref)
        if consumer ∉ group
            push!(group,consumer)
            changed=true
        end
        ref in index.invalid && consumer ∉ index.invalid && invalidate_dependents!(index,(consumer,))
    end
    if changed && consumer ∉ index.invalid && haskey(index.readers,consumer)
        check_proof_roots!(index,(consumer,))
    end
    return consumer
end

# Serialize only the induced slice. All outside inputs are live (0) or
# already invalid (-1). Keep original identities in the owner records.
function native_grounded_consumers(index,affected,incoming)
    isempty(incoming) && return Set{String}()
    names=collect(keys(incoming))
    positions=Dict(id=>i for (i,id) in pairs(names))
    rows=NTuple{3,Int}[]
    for (i,id) in pairs(names)
        owner=get(index.owners,id,nothing)
        paths=isnothing(owner) ? () : get(owner.origin,:proof_paths,())
        required=isempty(paths) ? () : mandatory_proof_reads(owner,paths)
        start=length(rows)
        if !isdisjoint(required,index.invalid)
            push!(rows,(i,0,-1))
            continue
        end
        for ref in incoming[id]
            isempty(paths) || ref in required || ref ∉ owner.reads || continue
            push!(rows,(i,0,get(positions,ref,-1)))
        end
        for (path,refs) in enumerate(paths)
            offset=length(rows)
            for ref in refs
                if ref in index.invalid
                    push!(rows,(i,path,-1))
                    break
                elseif ref in affected
                    push!(rows,(i,path,get(positions,ref,-1)))
                end
            end
            length(rows)==offset && push!(rows,(i,path,0))
        end
        length(rows)==start && push!(rows,(i,0,0))
    end
    answer=authority_request(10,rows).reply
    selected=answer[2:end]
    first(answer)==10 && issorted(selected) && allunique(selected) &&
        all(in(eachindex(names)),selected) || error("Invalid native proof support")
    Set(names[selected])
end

# Affected consumers start without support. An outside live path can seed
# the slice. A cycle cannot seed itself. Count each local edge once, including
# ownerless plan dependencies installed by track_reads!.
function grounded_consumers(index,affected,forced;roots=())
    incoming=Dict{String,Vector{String}}()
    for ref in affected, id in get(index.readers,ref,())
        (id in forced || id in index.invalid) && continue
        push!(get!(Vector{String},incoming,id),ref)
    end
    for id in roots
        (id in forced || id in index.invalid) && continue
        get!(Vector{String},incoming,id)
    end
    if !isnothing(NativeActionCategory.CHANNEL[])
        return native_grounded_consumers(index,affected,incoming)
    end
    isnothing(LIVE_AUTHORITY[]) || error("Live proof validation lost the native owner")
    # Frozen evidence and offline replay retain an independent work queue.
    waits=Dict{String,Vector{Tuple{String,Int}}}()
    missing=Dict{String,Int}()
    path_missing=Int[]
    satisfied=Set{String}()
    queue=String[]
    for (id,refs) in incoming
        owner=get(index.owners,id,nothing)
        paths=isnothing(owner) ? () : get(owner.origin,:proof_paths,())
        need_path=false
        if !isempty(paths)
            required=mandatory_proof_reads(owner,paths)
            isdisjoint(required,index.invalid) || continue
            # An explicit direct input remains necessary even when it is also
            # in a path. Extra tracked edges outside the owner are direct.
            filter!(r->r in required || r ∉ owner.reads,refs)
            need_path=!any(p->isdisjoint(p,index.invalid) && isdisjoint(p,affected),paths)
            if need_path
                for path in paths
                    isdisjoint(path,index.invalid) || continue
                    push!(path_missing,0)
                    slot=length(path_missing)
                    for ref in path
                        ref in affected || continue
                        path_missing[slot]+=1
                        push!(get!(Vector{Tuple{String,Int}},waits,ref),(id,slot))
                    end
                end
            end
        end
        # Slot zero is a mandatory input. Any complete alternative can
        # discharge the one additional requirement shared by all paths.
        missing[id]=length(refs)+need_path
        for ref in refs
            push!(get!(Vector{Tuple{String,Int}},waits,ref),(id,0))
        end
        iszero(missing[id]) && push!(queue,id)
    end
    grounded=Set{String}()
    while !isempty(queue)
        ref=pop!(queue)
        push!(grounded,ref)
        for (id,slot) in get(waits,ref,())
            if slot!=0
                id in satisfied && continue
                path_missing[slot]-=1
                iszero(path_missing[slot]) || continue
                push!(satisfied,id)
            end
            missing[id]-=1
            iszero(missing[id]) && push!(queue,id)
        end
    end
    return grounded
end

function mandatory_proof_reads(record,paths)
    return get(record.origin,:required_reads) do
        setdiff(union(record.reads,record.proofs),Iterators.flatten(paths))
    end
end

"""Quarantine lost proofs and affected negative reads before their owners can retry.

Withdrawn refs include superseded versions and narrowed scopes. A new tuple
can contradict a negative range read without retiring the underlying table.
Interest postings are for scheduling only and never revoke a proof.
"""
function revalidate_consumers!(index::DependencyIndex;withdrawn=(),updates=())
    result=withdrawal_projection(index;withdrawn,updates)
    union!(index.invalid,result.isolated)
    result
end

function withdrawal_projection(index::DependencyIndex;withdrawn=(),updates=())
    forced=Set{String}(withdrawn)
    pending=Set{String}()
    preserved=Set{String}()
    if !isempty(updates)
        for hit in affected_by(index;updates)
            any(c->c.kind==:range,hit.causes) || continue
            push!(pending,hit.id)
            push!(forced,hit.id)
        end
    end
    queue=collect(forced)
    isolated=copy(forced)
    alternatives=false
    while !isempty(queue)
        ref=pop!(queue)
        for id in get(index.readers,ref,())
            id in isolated && continue
            push!(isolated,id)
            push!(queue,id)
            if !alternatives
                owner=get(index.owners,id,nothing)
                alternatives=!isnothing(owner) && !isempty(get(owner.origin,:proof_paths,()))
            end
        end
    end
    if alternatives
        grounded=grounded_consumers(index,isolated,forced)
        setdiff!(isolated,grounded)
        # Report only consumers that actually lost a proof, not every
        # downstream reader whose inputs remained valid.
        for ref in isolated, id in get(index.readers,ref,())
            id in grounded && push!(preserved,id)
        end
    end
    return (;isolated=sort!(collect(isolated)),preserved=sort!(collect(preserved)),recheck=sort!(collect(pending)))
end

invalidate_dependents!(index::DependencyIndex,changed)=revalidate_consumers!(index;withdrawn=changed).isolated

"""A watch names its exact relation or typed interface and its bound columns."""
function watch_keys(watch)
    root=(watch.kind,watch.space)
    anchor=findfirst(!isnothing,watch.pattern)
    return isnothing(anchor) ? (root...,:any) : (root...,anchor,watch.pattern[anchor])
end

watch_postings(watches)=unique([key for w in watches for key in ((w.kind,w.space,:all),watch_keys(w))])

# Updating a proof can remove its last outside justification without
# withdrawing a root explicitly. Check only the affected downstream slice.
function check_proof_roots!(index,roots)
    isempty(roots) && return
    affected=Set{String}(roots)
    queue=collect(affected)
    while !isempty(queue)
        for id in get(index.readers,pop!(queue),())
            (id in affected || id in index.invalid) && continue
            push!(affected,id)
            push!(queue,id)
        end
    end
    supported=grounded_consumers(index,affected,();roots)
    union!(index.invalid,setdiff!(affected,supported))
    return
end

# This finite rule table is local to the current dispatch. Every caller
# still measures its own inputs and updates only its own postings. In
# particular, live grants and evidence identities never enter this table.
function native_registration(row::NTuple{9,Int})
    w=NativeActionCategory.CHANNEL[]
    lock(w.kernel.guard) do
        process_running(w.kernel.process) || error("Missing native registration worker")
        get!(w.ledger.registrations,row) do
            answer=authority_request(12,(row,)).reply
            length(answer)==3 && answer[1]==12 && answer[2] in (row[1]==3 ? (1,2) : (-1,0,1,2)) &&
                answer[3] in (row[1]==3 ? (0,1) : (0,)) || error("Invalid native registration decision")
            (answer[2],Bool(answer[3]))
        end
    end
end

function restored_registration(readers,id,owner)
    paths=get(owner.origin,:proof_paths,())
    missing=any(r->id ∉ get(readers,r,()),owner.reads)
    separate=isempty(paths) && any(r->id ∉ get(readers,r,()),owner.proofs)
    if isnothing(NativeActionCategory.CHANNEL[])
        isnothing(LIVE_AUTHORITY[]) || error("Live restoration lost the native owner")
        if !isempty(paths)
            required=mandatory_proof_reads(owner,paths)
            declared=union(required,Iterators.flatten(paths))
            missing |= any(isempty,paths) || !issetequal(declared,owner.reads) ||
                !issubset(owner.proofs,hasproperty(owner.origin,:required_reads) ? required : declared)
        end
        return missing,separate
    end
    facts=(0,0,0,0,0)
    if !isempty(paths)
        required=mandatory_proof_reads(owner,paths)
        declared=Set(owner.reads)
        facts=(Int(any(isempty,paths)),Int(!issubset(required,declared)),
            Int(any(p->!issubset(p,declared),paths)),
            Int(!issubset(declared,union(required,Iterators.flatten(paths)))),
            Int(!issubset(owner.proofs,hasproperty(owner.origin,:required_reads) ? required : declared)))
    end
    decision,repair=native_registration((3,Int(missing),Int(separate),Int(!isempty(paths)),facts...))
    return decision==2,repair
end

function restore_dependency_index(readers,invalid,owners,generation,watches=Dict{Tuple,Set{String}}())
    empty!(watches)
    index=DependencyIndex(readers,invalid,owners,watches,generation)
    for (id,owner) in owners
        for key in watch_postings(owner.watches)
            push!(get!(Set{String},watches,key),id)
        end
        # The former flat schema did not post its separate proof vector.
        # A missing declared read is damage, not permission to invent an edge.
        damaged,repair=restored_registration(readers,id,owner)
        damaged && push!(invalid,id)
        repair && post_reads!(index,id,owner.proofs)
    end
    isempty(invalid) || revalidate_consumers!(index;withdrawn=invalid)
    # A cycle can pass through mandatory proofs and anonymous plan edges.
    # Only a reader with subscribers can belong to such a cycle. Recheck
    # these intermediates together to visit shared downstream edges once.
    roots=Set{String}()
    for group in values(readers), id in group
        haskey(readers,id) && push!(roots,id)
    end
    check_proof_roots!(index,roots)
    return index
end

function detach_consumer!(index,id)
    owner=pop!(index.owners,id,nothing)
    isnothing(owner) && return
    for (table,keys) in ((index.readers,owner.reads),(index.readers,owner.proofs),
                         (index.watches,watch_postings(owner.watches)))
        for key in keys
            group=get(table,key,nothing)
            isnothing(group) && continue
            delete!(group,id)
            isempty(group) && delete!(table,key)
        end
    end
    index.generation+=1
end

function forget_consumer!(index,id)
    haskey(index.owners,id) || return
    # Retiring a source also retires its consumers. The id remains a
    # tombstone while any such reader can still refer to the lost source.
    haskey(index.readers,id) && invalidate_dependents!(index,(id,))
    detach_consumer!(index,id)
    return
end

# Preserve only references that disappeared during quarantine. They are
# not active reads and must never create new dependency edges. Keeping this
# difference prevents dropping an input and re-adding it after a restart.
function prior_registration_inputs(previous)
    seen=Set{String}(previous.reads)
    union!(seen,previous.proofs,get(previous,:retired_inputs,()))
end

function retained_registration_inputs(entry,previous)
    removed=prior_registration_inputs(previous)
    setdiff!(removed,entry.reads,entry.proofs)
    isempty(removed) ? entry : merge(entry,(retired_inputs=sort!(collect(removed)),))
end

# Equal, changed, or changed with a new input. A new reference occurring
# only in incomplete alternatives (3) cannot serve as fresh evidence.
function registration_delta(now,old,seen)
    now==old && return 0
    !isnothing(seen) && !issubset(now,seen) && return 2
    1
end

function registration_decision(index,id,entry,previous,paths)
    closed=id in index.invalid
    if isnothing(NativeActionCategory.CHANNEL[])
        isnothing(LIVE_AUTHORITY[]) || error("Live registration lost the native owner")
        if !isnothing(previous)
            previous.origin==entry.origin && previous.watches==entry.watches &&
                previous.reads==entry.reads && previous.proofs==entry.proofs && return 0
        end
        if !isempty(paths)
            isdisjoint(entry.origin.required_reads,index.invalid) &&
                any(path->isdisjoint(path,index.invalid),paths) || return -1
        elseif !isdisjoint(entry.reads,index.invalid) || !isdisjoint(entry.proofs,index.invalid)
            return 2
        end
        closed || return 1
        isnothing(previous) && return 2
        old=union(previous.reads,previous.proofs,get(previous,:retired_inputs,()))
        live=isempty(paths) ? union(entry.reads,entry.proofs) :
            union(entry.origin.required_reads,Iterators.flatten(p for p in paths if isdisjoint(p,index.invalid)))
        return issubset(live,old) ? 2 : 1
    end
    if isnothing(previous)
        row=(1,Int(closed),0,0,0,0)
    else
        seen=closed ? prior_registration_inputs(previous) : nothing
        reads=registration_delta(entry.reads,previous.reads,seen)
        proofs=registration_delta(entry.proofs,previous.proofs,seen)
        if reads==2 && !isempty(paths) && issubset(entry.origin.required_reads,seen) &&
                !any(p->isdisjoint(p,index.invalid) && !issubset(p,seen),paths)
            reads=3
        end
        row=(2,Int(closed),Int(previous.origin==entry.origin),Int(previous.watches==entry.watches),reads,proofs)
    end
    if isempty(paths)
        missing=!isdisjoint(entry.reads,index.invalid) || !isdisjoint(entry.proofs,index.invalid)
        return first(native_registration((row...,Int(missing),0,0)))
    end
    missing=!isdisjoint(entry.origin.required_reads,index.invalid)
    intact=!missing && any(path->isdisjoint(path,index.invalid),paths)
    first(native_registration((row...,Int(missing),1,Int(intact))))
end

function register_consumer!(index,id,origin;reads=String[],watches=(),proofs=String[],receipt_columns=nothing)
    paths=get(origin,:proof_paths,())
    if !isempty(paths)
        any(isempty,paths) && throw(ArgumentError("Empty alternative proof"))
        paths=[collect(String,path) for path in paths]
        required=sort!(unique(String[reads...;proofs...]))
        origin=merge(origin,(proof_paths=paths,required_reads=required))
        reads=union(required,Iterators.flatten(paths))
    end
    entry=(;origin,reads=sort!(unique(String[reads...])),watches=unique(collect(NamedTuple,watches)),
        proofs=sort!(unique(String[proofs...])))
    previous=get(index.owners,id,nothing)
    decision=registration_decision(index,id,entry,previous,paths)
    decision==0 && return id
    all(w->w.kind in (:range,:interest),entry.watches) || error("Unknown knowledge watch")
    decision==-1 && throw(ArgumentError("No complete live proof for consumer"))
    isnothing(receipt_columns) || (entry=freeze_effect_reader(entry,receipt_columns))
    if decision==2 && !isnothing(previous)
        entry=retained_registration_inputs(entry,previous)
    end
    detach_consumer!(index,id)
    post_reads!(index,id,entry.reads)
    isempty(paths) && !isempty(entry.proofs) && post_reads!(index,id,entry.proofs)
    for w in entry.watches
        for key in ((w.kind,w.space,:all),watch_keys(w))
            push!(get!(Set{String},index.watches,key),id)
        end
    end
    index.owners[id]=entry
    if decision==2
        invalidate_dependents!(index,(id,))
    else
        delete!(index.invalid,id)
        # Check after posting to catch a first self-read. A leaf with no
        # subscribers cannot close a cycle through any kind of dependency.
        if haskey(index.readers,id) && (!isempty(entry.reads) || !isempty(entry.proofs))
            check_proof_roots!(index,(id,))
        end
    end
    get(origin,:kind,nothing)===:discovery_source && remember_role_source!(index,id,origin)
    index.generation+=1
    return id
end

# A caller may ask only about the grant or relation on this exact version.
# Materialize one group at a time. Shared inputs retain all their positions,
# but the proof reader runs only once per input in this question.
function native_proof_status(record,paths,vote)
    common=isempty(paths) ? record.proofs : mandatory_proof_reads(record,paths)
    memo=Dict{String,Int}()
    bound=(1,-1)
    for i in 0:length(paths)
        i==0 && isempty(common) && !isempty(paths) && continue
        group=i==0 ? common : paths[i]
        rows=NTuple{2,Int}[(i,length(paths)),bound]
        for (j,ref) in enumerate(group)
            status=get!(memo,ref) do
                value=vote(ref)
                isequal(value,true) ? 1 : isequal(value,false) ? -1 : 0
            end
            push!(rows,(j,status))
            # One actual counterexample refutes this conjunction.
            status<0 && break
        end
        answer=authority_request(11,rows).reply
        if length(answer)==2 && answer[1]==11 && answer[2] in -1:1
            return (:withdrawn,:recheck,:preserved)[answer[2]+2]
        end
        length(answer)==4 && answer[1:2]==[11,2] && i<length(paths) ||
            error("Invalid native proof continuation")
        bound=(answer[3],answer[4])
    end
    error("Unresolved native proof")
end

# Flat proofs remain mandatory. Only explicitly recorded, complete paths
# are alternatives. An unknown path cannot keep an authorization live.
function dependency_proof_status(index,id,record,proof_live)
    id in index.invalid && return :withdrawn
    paths=get(record.origin,:proof_paths,())
    if isempty(paths)
        isdisjoint(record.reads,index.invalid) && isdisjoint(record.proofs,index.invalid) || return :withdrawn
    end
    isnothing(proof_live) && return :recheck
    vote(ref)=ref in index.invalid ? false : proof_live(ref)
    if !isnothing(NativeActionCategory.CHANNEL[])
        return native_proof_status(record,paths,vote)
    end
    isnothing(LIVE_AUTHORITY[]) || error("Live proof query lost the native owner")
    if isempty(paths)
        isempty(record.proofs) && return :recheck
        votes=map(vote,record.proofs)
        return any(isequal(false),votes) ? :withdrawn : all(isequal(true),votes) ? :preserved : :recheck
    end
    required=mandatory_proof_reads(record,paths)
    common=map(vote,required)
    any(isequal(false),common) && return :withdrawn
    pending=false
    for path in paths
        votes=map(vote,path)
        any(isequal(false),votes) && continue
        all(isequal(true),common) && all(isequal(true),votes) && return :preserved
        pending=true
    end
    return pending ? :recheck : :withdrawn
end

"""Return original owners. Only an owner's own proof reader may withdraw its qualification."""
function affected_by(index;changed=(),updates=(),proof_live=nothing)
    hits=Dict{String,Vector{NamedTuple}}()
    for ref in changed, id in get(index.readers,ref,())
        haskey(index.owners,id) || continue
        push!(get!(Vector{NamedTuple},hits,id),(kind=:read,ref))
    end
    for update in updates
        root=(update.kind,update.space)
        # The producer supplies one concrete tuple. A table appearance or a change
        # to its completeness can also affect a previously empty bound tuple.
        candidates=Set{String}()
        if isnothing(update.values)
            union!(candidates,get(index.watches,(root...,:all),()))
        else
            union!(candidates,get(index.watches,(root...,:any),()))
            for (i,v) in enumerate(update.values)
                union!(candidates,get(index.watches,(root...,i,v),()))
            end
        end
        for id in candidates
            any(index.owners[id].watches) do w
                w.kind==update.kind && w.space==update.space && (isnothing(update.values) ||
                    length(w.pattern)==length(update.values) &&
                    all(isnothing(x) || x==y for (x,y) in zip(w.pattern,update.values)))
            end || continue
            push!(get!(Vector{NamedTuple},hits,id),update)
        end
    end
    return map(sort!(collect(keys(hits)))) do id
        record=index.owners[id]
        status=dependency_proof_status(index,id,record,proof_live)
        (;id,record.origin,status,causes=unique(hits[id]))
    end
end
