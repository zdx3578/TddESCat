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
    grants=NamedTuple[]
    for r in rows
        r.game==query.game && r.root!=query.root && r.role.key==role.key &&
            r.action["id"]==query.action["id"] || error("Guard proposal crossed a source boundary")
        address=index_phase_role!(index,r)
        push!(addresses,address)
        # Equivalent phases may share a score after another witness was
        # revoked. Only this exact owner's still-live proof permits use.
        proofs=index.entries[address].proofs
        owner=(r.game,r.event)
        push!(grants,(;proofs,owner,source=proofs[owner]))
        push!(witnesses,(;r.event,r.before,action=copy(r.action),r.role.site,r.role.shape))
    end
    ranked=propose_phase_roles(index,role,addresses)
    return (;witnesses,grants,ranked.order,ranked.groups,ranked.scores,index.space.tolerance,query.before)
end

function apply_role_proposal(recalled,proposal)
    hasproperty(proposal,:positions) && return apply_phase_guard(recalled,proposal)
    length(proposal.order)==length(recalled)==length(proposal.witnesses)==length(proposal.grants) &&
        isperm(proposal.order) ||
        error("Role proposal changed the guard domain")
    ranked=phase_ranking(proposal.scores,proposal.tolerance)
    ranked.order==proposal.order && ranked.groups==proposal.groups || error("Changed guard ranking")
    for (e,w,grant) in zip(recalled,proposal.witnesses,proposal.grants)
        get(grant.proofs,grant.owner,nothing)===grant.source && grant.owner[2]==w.event &&
            (grant.owner[1],w.before) in grant.source || error("Withdrawn guard witness")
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

# Only an open, locally ambiguous binding can ask for a different verification
# order. No index or features survive into the next trial population.
const GUARD_PHASE_RECOVERY=Base.ScopedValues.ScopedValue(false)

role_configuration()=TOML.parsefile(normpath(joinpath(@__DIR__,"../../../config/v21_role_vectors.toml")))

function phase_guard_occurrence(scope,e)
    s,b=e.sample,e.binding
    b isa MotionBinding && isnothing(b.grouping) && !isempty(b.support) &&
        guard_command(s.action) && size(s.before)==scope[3] || return nothing
    site=first(b.support)
    x,y=site[1],site[2]
    checkbounds(Bool,s.before,y+1,x+1) || return nothing
    scene=rebind_scene(s.before)
    i=scene.labels[y+1,x+1]
    i>0 || return nothing
    part=scene.roles[i]
    part.origin==b.anchor && sort(part.cells)==sort(b.support) || return nothing
    action=Dict("id"=>s.action)
    if s.action==6
        isnothing(s.click) && return nothing
        x,y=s.click
        checkbounds(Bool,s.before,y+1,x+1) && scene.labels[y+1,x+1]==i || return nothing
        action["x"],action["y"]=s.click
    end
    # MotionExample does not carry the complete legal menu. It cannot
    # certify absence of a command, or an unobserved mechanism.
    ports=order_value(REBINDING_VIEWS.condition,REBINDING_SCHEMA*"condition",String[];possible=nothing)
    temporal=order_value(REBINDING_VIEWS.time,REBINDING_SCHEMA*"time",
        [relative_command(id,s.action) for id in Iterators.reverse(s.previous_actions)])
    role=before_role_orders(RebindingHistory(scope[1],s.before_id),action,scene,i,temporal,ports)
    root=semantic_hash((scope,frame_key(s.before),s.previous_actions,action))
    return (;game=scope[1],event=s.event_id,before=s.before_id,action,role,root)
end

# An omitted row can later supply the exact binding that closes the question.
# Freeze the eligibility inputs of every occurrence separately. Verdicts
# qualify the need for a comparison and never enter the phase features.
function phase_guard_source(e)
    s,b=e.sample,e.binding
    member=b isa MotionBinding && isnothing(b.grouping) ? (b.anchor,copy(b.support)) : nothing
    (;s.event_id,s.before_id,s.action,s.click,history=copy(s.previous_actions),
        frame=(size(s.before),frame_key(s.before)),member,e.verdict)
end

function phase_guard_recall(scope,sources,current)
    GUARD_PHASE_RECOVERY[] && scope isa Tuple && length(scope)==3 && scope[1] isa String &&
        length(sources)>=3 || return nothing
    b,s=current.binding,current.sample
    b isa MotionBinding && isnothing(b.grouping) && !isempty(b.support) || return nothing
    query=findlast(e->e===current,sources)
    isnothing(query) && return nothing
    positions=Int[]
    for (i,e) in pairs(sources)
        p,t=e.binding,e.sample
        p isa MotionBinding && isnothing(p.grouping) && length(p.support)==length(b.support) &&
            t.action==s.action && t.event_id!=s.event_id && t.before_id!=s.before_id || continue
        # An exact member binding in the same place needs no proposal.
        if p.anchor==b.anchor && t.click==s.click && sort(p.support)==sort(b.support)
            return nothing
        end
        push!(positions,i)
    end
    length(positions)>=2 || return nothing
    q=phase_guard_occurrence(scope,current)
    isnothing(q) && return nothing
    rows=NamedTuple[]
    active=Int[]
    for i in positions
        row=phase_guard_occurrence(scope,sources[i])
        isnothing(row) && continue
        row.root!=q.root && row.role.key==q.role.key || continue
        push!(active,i)
        push!(rows,row)
    end
    length(active)>=2 && any(i->sources[i].verdict==proven,active) &&
        any(i->sources[i].verdict==disproven,active) || return nothing
    proposal=guard_role_proposal(RolePhaseIndex(role_configuration()["symbols"]),
        (;q.game,q.before,q.root,q.action,roles=[q.role]),q.role,rows)
    issorted(proposal.order) && return nothing
    return (;scope,query,focus=q,positions=active,proposal,sources=phase_guard_source.(sources))
end

function apply_phase_guard(recalled,plan)
    active=plan.positions
    GUARD_PHASE_RECOVERY[] && length(plan.sources)==length(recalled) &&
        all(i->plan.sources[i]==phase_guard_source(recalled[i]),eachindex(recalled)) &&
        issorted(active) && allunique(active) && all(i->1<=i<=length(recalled),active) &&
        1<=plan.query<=length(recalled) && plan.query ∉ active ||
        error("Changed local guard population")
    q=phase_guard_occurrence(plan.scope,recalled[plan.query])
    !isnothing(q) && q.root==plan.focus.root && q.role.key==plan.focus.role.key &&
        q.role.site==plan.focus.role.site && q.before==plan.proposal.before ||
        error("Changed local guard query")
    length(active)==length(plan.proposal.witnesses) ||
        error("Changed guard context domain")
    ordered=copy(recalled)
    ordered[active]=apply_role_proposal(recalled[active],plan.proposal)
    return ordered
end

function phase_guard_receipt(plan,first_valid)
    return Dict("query"=>plan.query,"positions"=>plan.positions,"order"=>plan.proposal.order,
        "ties"=>plan.proposal.groups,"prior_events"=>getproperty.(plan.sources,:event_id),
        "first_valid"=>first_valid,"control"=>false)
end
