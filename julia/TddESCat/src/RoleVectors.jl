# Complex phase codes can change verification order only. Neither a high
# score nor an exact phase match identifies a member or licenses a command.
const VectorBinding=Tuple{String,String}

struct RoleVectorSpace
    dimensions::Int
    tolerance::Float64
    words::Dict{VectorBinding,Vector{ComplexF64}}
    function RoleVectorSpace(config)
        get(config,"version",nothing)===1 &&
            get(config,"generator",nothing)=="sha256-big-endian-u32-phase-v1" ||
            throw(ArgumentError("Unsupported phase encoding"))
        d=config["dimensions"]
        tol=config["tie_tolerance"]
        strict_integer(d) && d>=1 && tol isa AbstractFloat && 0<tol<1 ||
            throw(ArgumentError("Invalid phase precision"))
        new(d,tol,Dict())
    end
end

function phase_word!(space,domain,value)
    get!(space.words,(domain,value)) do
        d=space.dimensions
        result=Vector{ComplexF64}(undef,d)
        for block in 0:cld(d,8)-1
            bytes=sha256(canonical_bytes(("phase-v1",d,domain,value,block)))
            for offset in 0:min(7,d-8block-1)
                a=4offset+1
                bits=foldl((x,b)->(x<<8)|b,@view(bytes[a:a+3]);init=UInt32(0))
                result[8block+offset+1]=cispi(ldexp(Float64(bits),-31))
            end
        end
        return result
    end
end

function phase_structure(space,bindings)
    v=zeros(ComplexF64,space.dimensions)
    for (slot,attribute) in bindings
        r=phase_word!(space,"role",slot)
        a=phase_word!(space,"attribute",attribute)
        @. v+=r*a
    end
    return v
end

function unbind_phase(space,v,slot)
    length(v)==space.dimensions || throw(DimensionMismatch("Different phase spaces"))
    magnitude=sqrt(sum(abs2,v))
    isfinite(magnitude) && magnitude>space.tolerance || return nothing
    code=phase_word!(space,"role",slot)
    return (v .* conj.(code)) ./ (magnitude*sqrt(space.dimensions))
end

function phase_similarity(space,unbound,value)
    isnothing(unbound) && return nothing
    atom=phase_word!(space,"attribute",value)
    score=0.0
    for k in eachindex(atom,unbound)
        score+=real(unbound[k]*conj(atom[k]))
    end
    return score
end

# Preserve the entire input order inside overlapping uncertainty intervals.
# Equal or interchangeable members never acquire a unique identity by index.
function phase_ranking(scores,tolerance)
    ids=collect(eachindex(scores))
    isempty(ids) && return (;order=ids,groups=Int[],status=:empty)
    if any(s->isnothing(s) || !isfinite(s),scores)
        return (;order=ids,groups=[length(ids)],status=:unknown)
    end
    sort!(ids;by=i->-scores[i],alg=Base.Sort.MergeSort)
    groups=Int[]
    start=1
    for i in 2:length(ids)+1
        i<=length(ids) && scores[ids[i-1]]-scores[ids[i]]<=tolerance && continue
        push!(groups,i-start)
        i>start+1 && sort!(@view ids[start:i-1])
        start=i
    end
    return (;order=ids,groups,status=first(groups)>1 ? :ambiguous : :ranked)
end

function phase_proposals(space,bindings,options)
    # An unobserved port has no negative reading. Compare only witnessed
    # slots. Unknown or zero-norm queries leave the original order intact.
    present=Set(first(item) for item in bindings)
    v=phase_structure(space,bindings)
    queries=Dict{String,Union{Nothing,Vector{ComplexF64}}}()
    matches=Dict{VectorBinding,Union{Nothing,Float64}}()
    function similarity(word)
        get!(matches,word) do
            slot,attribute=word
            u=get!(()->unbind_phase(space,v,slot),queries,slot)
            phase_similarity(space,u,attribute)
        end
    end
    function score(option)
        isempty(option) && return nothing
        total=0.0
        n=0
        for item in option
            first(item) in present || continue
            value=similarity(item)
            isnothing(value) && return nothing
            total+=value
            n+=1
        end
        return n==0 ? nothing : total/n
    end
    scores=map(score,options)
    return (;phase_ranking(scores,space.tolerance)...,scores,
        unbindings=length(queries),comparisons=length(matches))
end

function role_phase_bindings(role)
    words=VectorBinding[("focus",role.shape),("interface",role.kind)]
    isnothing(role.point) || push!(words,("relative-point",canonical_bytes(role.point)))
    for axis in ASSOCIATION_AXES
        v=role.axes[axis]
        order_finite(v) || continue
        # An explicit empty extension is distinct from an unmeasured axis.
        isempty(v.known) && push!(words,(String(axis),"empty"))
        for (i,item) in enumerate(v.known)
            slot=axis==:time ? "time/"*string(i) : String(axis)
            push!(words,(slot,item))
        end
    end
    return words
end

# This index owns no observations. Every contribution is tied to the
# pre-action reader, its source receipt and the complete history it used.
struct RolePhaseIndex
    space::RoleVectorSpace
    entries::Dict{Tuple{String,Pixel},NamedTuple}
    sources::Dict{Tuple{String,String},Set{Tuple{String,Pixel}}}
end

RolePhaseIndex(config)=RolePhaseIndex(RoleVectorSpace(config),Dict(),Dict())

function index_phase_role!(index,row)
    address=(row.root,row.role.site)
    binding=role_phase_bindings(row.role)
    entry=get!(index.entries,address) do
        (;row.role.key,binding,proofs=Dict{Tuple{String,String},Set{Tuple{String,String}}}())
    end
    entry.key==row.role.key && entry.binding==binding || error("Inconsistent phase source")
    dependencies=Set((row.game,id) for id in Iterators.flatten(((row.event,row.before),row.role.reads,row.role.history)))
    get!(entry.proofs,(row.game,row.event),dependencies)==dependencies || error("Changed phase derivation")
    for source in dependencies
        push!(get!(Set{Tuple{String,Pixel}},index.sources,source),address)
    end
    return address
end

function withdraw_phase_roles!(index,game,event)
    affected=pop!(index.sources,(game,event),Set{Tuple{String,Pixel}}())
    removed=Set{Tuple{String,Pixel}}()
    for address in affected
        proofs=index.entries[address].proofs
        stale=Set{Tuple{String,String}}()
        for (owner,deps) in collect(proofs)
            (game,event) in deps || continue
            union!(stale,deps)
            delete!(proofs,owner)
        end
        for source in stale
            haskey(index.sources,source) && !any(d->source in d,values(proofs)) || continue
            delete!(index.sources[source],address)
            isempty(index.sources[source]) && delete!(index.sources,source)
        end
        if isempty(proofs)
            push!(removed,address)
            delete!(index.entries,address)
        end
    end
    return removed
end

function propose_phase_roles(index,role,addresses)
    all(id->haskey(index.entries,id) && index.entries[id].key==role.key,addresses) ||
        throw(ArgumentError("Unbound phase candidate"))
    options=[index.entries[id].binding for id in addresses]
    return phase_proposals(index.space,role_phase_bindings(role),options)
end

# The local guard constructor may inspect paid sources in a new order. Do
# not hand it a foreign frame, a label, or a shortened candidate population.
function guard_role_proposal(index,query,role,rows)
    role in query.roles || error("Outside current public binding")
    addresses=Tuple{String,Pixel}[]
    witnesses=NamedTuple[]
    for r in rows
        r.game==query.game && r.root!=query.root && r.role.key==role.key &&
            r.action["id"]==query.action["id"] || error("Guard proposal crossed a source boundary")
        push!(addresses,index_phase_role!(index,r))
        push!(witnesses,(;r.event,r.before,r.action,r.role.site,r.role.shape))
    end
    ranked=propose_phase_roles(index,role,addresses)
    return (;witnesses,ranked.order,ranked.groups,ranked.scores,query.before)
end

function apply_role_proposal(recalled,proposal)
    length(proposal.order)==length(recalled)==length(proposal.witnesses) && isperm(proposal.order) ||
        error("Role proposal changed the guard domain")
    for (e,w) in zip(recalled,proposal.witnesses)
        s=e.sample
        event=s.event_id
        e.binding isa MotionBinding && !isnothing(e.binding.grouping) &&
            error("A grouped guard needs its own role reader")
        e.binding isa MotionBinding && !isempty(e.binding.support) && event==w.event &&
            s.before_id==w.before && s.action==w.action["id"] &&
            s.click==(s.action==6 ? (w.action["x"],w.action["y"]) : nothing) ||
            error("Changed guard source")
        cells=point_component(public_components(s.before),w.site)
        !isnothing(cells) && sort(cells)==sort(e.binding.support) && anchor(cells)==e.binding.anchor &&
            semantic_hash(sort!([(x,y) for (x,y,_) in shape_template(cells)]))==w.shape ||
            error("Role proposal failed exact support check")
    end
    return recalled[proposal.order]
end
