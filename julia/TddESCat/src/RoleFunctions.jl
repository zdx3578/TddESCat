# A position is always a displacement from one reidentified role, in
# public pixels. Integer labels and button identifiers never enter a phase.
struct RoleFunctionSpace
    lower::Pixel
    upper::Pixel
    period::Pixel
    widths::Vector{Int}
    tolerance::Float64
    function RoleFunctionSpace(lower::Pixel,upper::Pixel,config)
        get(config,"version",nothing)===1 && config["units"]=="relative-public-pixel" &&
            config["basis"]=="full-integer-grid" && config["kernel"]=="squared-dirichlet-product" ||
            throw(ArgumentError("Unsupported position encoding"))
        all(i->-63<=lower[i]<=upper[i]<=63,1:2) || throw(ArgumentError("Invalid public coordinate domain"))
        widths=config["bandwidths"]
        tol=config["tolerance"]
        !isempty(widths) && all(w->strict_integer(w) && w>=1,widths) && issorted(widths) &&
            allunique(widths) && first(widths)==1 && tol isa AbstractFloat && 0<tol<1/4 ||
            throw(ArgumentError("Invalid position kernel"))
        # Zero padding covers every signed difference of two legal points.
        period=2 .* (upper .- lower) .+ 1
        new(lower,upper,period,Int[widths...],tol)
    end
end

struct PositionSample
    point::Pixel
    answer::Union{Nothing,Bool}
    PositionSample(point::Pixel,answer::Union{Nothing,Bool})=new(point,answer)
end

# The source table is the durable representation. Reconstruct both sums
# after restart. A raw request contributes at most once per role/function.
mutable struct RoleFunction
    space::RoleFunctionSpace
    scope::NamedTuple
    sources::Dict{String,PositionSample}
    effects::Matrix{ComplexF64}
    observed::Matrix{ComplexF64}
    function RoleFunction(space,scope)
        scope.action===6 && scope.window=="last" && scope.effect=="support_changed" &&
            !isempty(scope.game) && !isempty(scope.role) && scope.history isa Tuple &&
            all(i->strict_integer(i) && 0<=i<=7,scope.history) && strict_integer(scope.level) && scope.level>=0 ||
            throw(ArgumentError("Unbound position function"))
        new(space,scope,Dict(),zeros(ComplexF64,space.period),zeros(ComplexF64,space.period))
    end
end

function require_position(space,p)
    p isa Pixel && all(i->space.lower[i]<=p[i]<=space.upper[i],1:2) ||
        throw(ArgumentError("Position outside frozen legal grid"))
    return p
end

function position_basis(space,p)
    require_position(space,p)
    return ntuple(2) do i
        w=space.period[i]
        [cispi(2*((p[i]-space.lower[i])*k%w)/w) for k in 0:w-1]
    end
end

function accumulate_position!(field,sample,sign)
    require_position(field.space,sample.point)
    isnothing(sample.answer) && return
    ax,ay=position_basis(field.space,sample.point)
    for j in eachindex(ay),i in eachindex(ax)
        z=sign*ax[i]*ay[j]
        field.observed[i,j]+=z
        sample.answer && (field.effects[i,j]+=z)
    end
end

function observe_position!(field,scope,root,sample::PositionSample)
    field.scope==scope && root isa String && !isempty(root) || error("Unbound position contribution")
    if haskey(field.sources,root)
        field.sources[root]==sample || error("Same confirmed source changed its position or answer")
        return false
    end
    accumulate_position!(field,sample,1)
    field.sources[root]=sample
    return true
end

function revoke_position!(field,root)
    haskey(field.sources,root) || return false
    sample=field.sources[root]
    accumulate_position!(field,sample,-1)
    delete!(field.sources,root)
    return true
end

function restore_positions(space,scope,sources)
    field=RoleFunction(space,scope)
    for root in sort!(collect(keys(sources)))
        observe_position!(field,scope,root,sources[root])
    end
    return field
end

function exact_position(field,p)
    ax,ay=position_basis(field.space,p)
    total=counted=0.0
    for j in eachindex(ay),i in eachindex(ax)
        z=conj(ax[i]*ay[j])
        total+=real(field.effects[i,j]*z)
        counted+=real(field.observed[i,j]*z)
    end
    n=length(ax)*length(ay)
    total/=n
    counted/=n
    tol=field.space.tolerance*max(1,length(field.sources))
    abs(total-round(total))<=tol && abs(counted-round(counted))<=tol &&
        tol<0.5 && 0<=round(total)<=round(counted) || error("Unstable exact position reconstruction")
    value,support=round(Int,total),round(Int,counted)
    return (;value,support,ratio=iszero(support) ? nothing : value/support)
end

function position_kernel(delta,period,width)
    delta==0 && return 1.0
    width==1 && return 1.0
    return abs2(sinpi(width*delta/period)/(width*sinpi(delta/period)))
end

function direct_position(space,sources,p,width;without=nothing)
    require_position(space,p)
    total=support=0.0
    for (root,r) in pairs(sources)
        (root==without || isnothing(r.answer)) && continue
        dx,dy=p .- r.point
        w=position_kernel(dx,space.period[1],width[1])*position_kernel(dy,space.period[2],width[2])
        support+=w
        r.answer && (total+=w)
    end
    return position_estimate(space,length(sources),total,support)
end

function position_estimate(space,n,total,support)
    tol=space.tolerance*max(1,n)
    support>tol && -tol<=total<=support+tol || return nothing
    return (;total,support,ratio=clamp(total/support,0.0,1.0),error=tol/(support-tol)*2)
end

function smooth_position(field,p,width)
    space=field.space
    require_position(space,p)
    function coefficients(i)
        w=width[i]
        1<=w<=(space.period[i]+1)÷2 || throw(ArgumentError("Aliased frequency band"))
        n=space.period[i]
        # Squaring a sum of w consecutive phases counts w-|k| pairs.
        [(mod(k,n)+1,((w-abs(k))/w^2)*cispi(-2*k*(p[i]-space.lower[i])/n)) for k in (1-w):(w-1)]
    end
    ax,ay=coefficients(1),coefficients(2)
    total=support=0.0
    for (j,v) in ay,(i,u) in ax
        z=u*v
        total+=real(field.effects[i,j]*z)
        support+=real(field.observed[i,j]*z)
    end
    return position_estimate(space,length(field.sources),total,support)
end

# Use exactly the same folds on every band. One unscorable held source
# disqualifies a band. The test point never participates in bandwidth choice.
function train_position_kernels(space,sources)
    known=sort!([k for (k,r) in pairs(sources) if !isnothing(r.answer)])
    length(known)>=2 && !all(k->sources[k].answer==sources[first(known)].answer,known) &&
        !all(k->sources[k].point==sources[first(known)].point,known) || return nothing
    losses=Dict{Pixel,Union{Nothing,Float64}}()
    function loss(width)
        get!(losses,width) do
            err=0.0
            for root in known
                r=sources[root]
                estimate=direct_position(space,sources,r.point,width;without=root)
                (isnothing(estimate) || estimate.error>=1) && return nothing
                err+=(estimate.ratio-Int(r.answer))^2
            end
            err/length(known)
        end
    end
    models=NamedTuple[]
    for family in (:joint,:horizontal,:vertical)
        candidates=Pixel[]
        for w in space.widths
            width=(family==:vertical ? 1 : w,family==:horizontal ? 1 : w)
            any(i->width[i]>(space.period[i]+1)÷2,1:2) && continue
            isnothing(loss(width)) || push!(candidates,width)
        end
        isempty(candidates) && continue
        best=minimum(loss,candidates)
        choices=[width for width in candidates if loss(width)<=best+space.tolerance*length(known)]
        push!(models,(;family,choices,best))
    end
    return (;models,known,losses=[(;width,loss=losses[width]) for width in sort!(collect(keys(losses)))])
end

# Keep tied fits as competing interpretations. Propose a point only if
# the smallest possible gap beats every other point's largest possible gap.
function position_disagreement(evaluate,space,training,points;visits=Ref(0))
    isnothing(training) && return nothing
    fields=unique(w for m in training.models for w in m.choices)
    length(fields)>=2 || return nothing
    groups=[[findfirst(==(width),fields)::Int for width in m.choices] for m in training.models]
    values=Vector{NTuple{2,Float64}}(undef,length(fields))
    intervals=Vector{NTuple{2,Float64}}(undef,length(groups))
    saved=similar(intervals)
    best=runner=ceiling=0.0
    selected=nothing
    for p in points
        visits[]+=1
        for i in eachindex(fields)
            v=evaluate(p,fields[i])
            isnothing(v) && return nothing
            values[i]=(max(0.0,v.ratio-v.error),min(1.0,v.ratio+v.error))
        end
        for i in eachindex(groups)
            low,high=1.0,0.0
            for j in groups[i]
                low=min(low,values[j][1])
                high=max(high,values[j][2])
            end
            intervals[i]=(low,high)
        end
        lower=max(0.0,maximum(first,intervals)-minimum(last,intervals))
        upper=maximum(last,intervals)-minimum(first,intervals)
        if lower>best
            runner=max(runner,ceiling)
            selected,best,ceiling=p,lower,upper
            copyto!(saved,intervals)
        else
            runner=max(runner,upper)
        end
    end
    (isnothing(selected) || best<=runner+space.tolerance) && return nothing
    return (;point=selected,lower=best,upper=ceiling,intervals=saved,runner,permission=:proposal)
end

# Evaluate all legal positions with two separable transforms instead of
# multiplying every pixel by a two-dimensional frequency grid.
function position_grid(field,origin,size_xy,width)
    space=field.space
    function phases(i)
        w,n=width[i],space.period[i]
        1<=w<=(n+1)÷2 || throw(ArgumentError("Aliased frequency band"))
        band=(1-w):(w-1)
        freq=[mod(k,n)+1 for k in band]
        angles=[((w-abs(k))/w^2)*cispi(-2*k*(x-origin[i]-space.lower[i])/n)
            for x in 0:size_xy[i]-1,k in band]
        return freq,angles
    end
    require_position(space,(-origin[1],-origin[2]))
    require_position(space,size_xy .- origin .- 1)
    ix,x=phases(1)
    iy,y=phases(2)
    project(f)=real.(x*f[ix,iy]*transpose(y))
    return (;effects=project(field.effects),observed=project(field.observed))
end

mutable struct PositionBank
    game::String
    before::String
    prefix::String
    config::Dict{String,Any}
    records::Dict{NamedTuple,Dict{String,PositionSample}}
    witnesses::Dict{String,Tuple{String,String}}
    fields::Dict{NamedTuple,RoleFunction}
end

PositionBank(game,before,config)=PositionBank(game,before,"",copy(config),Dict(),Dict(),Dict())

# A repeated template has no canonical anchor. Do not pick one by screen
# order. The only historical input in this protocol is the preceding port.
function position_roles(obs)
    frame=last(obs.frames)
    scene=rebind_scene(frame)
    size_xy=reverse(size(frame))
    return map(filter(r->length(scene.peers[r.group])==1,scene.roles)) do r
        scope=(;game=obs.game_id,level=obs.levels_completed,action=6,role=r.key,
            pigment=Int(last(r.group)),history=(obs.action["id"],),size_xy,
            window="last",effect="support_changed")
        (;scope,r.origin,r.cells)
    end
end

function position_space(bank,role)
    # The anchor can move while the shape and frame dimensions remain the
    # same. Include every legal displacement, even at the opposite corner.
    shape=(maximum(first,role.cells)-role.origin[1]+1,maximum(c->c[2],role.cells)-role.origin[2]+1)
    return RoleFunctionSpace(shape .- role.scope.size_xy,role.scope.size_xy .- 1,bank.config)
end

function update_positions!(bank,prior,entry)
    current=entry.observation
    ref=entry.event["event_id"]
    bank.game==prior.game_id==current.game_id && entry.event["before_ref"]==bank.before &&
        ref!=bank.before || error("Broken position history")
    action=current.action
    root=order_root(bank,prior,action)
    if action["id"]==6
        frame=last(prior.frames)
        x,y=action["x"],action["y"]
        6 in prior.available_actions && checkbounds(Bool,frame,y+1,x+1) ||
            throw(ArgumentError("Not an available public click"))
        readable=receipt_query_boundary(prior,current).history==:continuous
        for role in position_roles(prior)
            point=(x,y) .- role.origin
            value=readable ? role_change(frame,last(current.frames),role.cells)!=:retained : nothing
            sample=PositionSample(point,value)
            records=get!(Dict{String,PositionSample},bank.records,role.scope)
            get(records,root,sample)==sample || error("Changed click contribution")
            if haskey(bank.fields,role.scope)
                observe_position!(bank.fields[role.scope],role.scope,root,sample)
            end
            records[root]=sample
        end
        bank.witnesses[root]=(bank.before,ref)
    end
    bank.before=ref
    bank.prefix=root
    return root
end

function withdraw_positions!(bank,ref)
    roots=sort!([root for (root,witness) in bank.witnesses if ref in witness])
    for root in roots
        for (scope,records) in bank.records
            haskey(records,root) || continue
            delete!(records,root)
            haskey(bank.fields,scope) && revoke_position!(bank.fields[scope],root)
        end
        delete!(bank.witnesses,root)
    end
    return roots
end

function position_review(bank,role;method=:spectral)
    scope=role.scope
    records=get(bank.records,scope,nothing)
    (isnothing(records) || length(records)<2) && return nothing
    space=position_space(bank,role)
    training=train_position_kernels(space,records)
    isnothing(training) && return nothing
    method in (:direct,:spectral) || throw(ArgumentError("Unknown position comparison"))
    prior=Set(r.point for r in values(records) if !isnothing(r.answer))
    w,h=scope.size_xy
    ox,oy=role.origin
    legal=((-ox+x,-oy+y) for y in 0:h-1 for x in 0:w-1 if (-ox+x,-oy+y) ∉ prior)
    # If every fitted kernel is constant along an axis, unobserved
    # positions on the same line tie exactly. A strict winner needs a
    # singleton on that line. A lower bound on the number of positions
    # suffices to reject entire grids without evaluating a single pixel.
    bands=unique(b for m in training.models for b in m.choices)
    collapsed=length(bands)<2 ||
        (all(b->b[1]==1,bands) && length(prior)<w-1) ||
        (all(b->b[2]==1,bands) && length(prior)<h-1)
    grids=Dict{Pixel,NamedTuple}()
    field=if method==:spectral
        get!(bank.fields,scope) do
            restore_positions(space,scope,records)
        end
    end
    function evaluate(p,width)
        method==:direct && return direct_position(space,records,p,width)
        grid=get!(grids,width) do
            position_grid(field,role.origin,scope.size_xy,width)
        end
        i,j=p[1]+ox+1,p[2]+oy+1
        return position_estimate(space,length(records),grid.effects[i,j],grid.observed[i,j])
    end
    visits=Ref(0)
    proposal=collapsed ? nothing : position_disagreement(evaluate,space,training,legal;visits)
    action=if !isnothing(proposal)
        if !isnothing(field)
            iszero(exact_position(field,proposal.point).support) || error("Position already observed")
        end
        x,y=proposal.point .+ role.origin
        Dict("id"=>6,"x"=>x,"y"=>y)
    end
    reads=sort!(unique([ref for k in training.known for ref in bank.witnesses[k]]))
    known=count(p->0<=p[1]+ox<w && 0<=p[2]+oy<h,prior)
    return (;scope,role.origin,training,proposal,action,reads,legal=w*h-known,evaluated=visits[],collapsed)
end

function position_reviews(bank,obs,before;method=:spectral)
    bank.game==obs.game_id && bank.before==before || error("Unbound position request")
    rows=NamedTuple[]
    obs.state=="NOT_FINISHED" && 6 in obs.available_actions || return rows
    isempty(bank.records) && return rows
    for role in position_roles(obs)
        review=position_review(bank,role;method)
        isnothing(review) || push!(rows,review)
    end
    return rows
end

# A proposal never supplies a predicted value or control grant. Only the
# existing evaluator's evidence can populate a concrete test. With no
# readable model this remains a request to inspect the unknown position.
function position_experiments!(offers,bank,obs,decision,agenda,context,before;
                               meters=(),condition_view=nothing,method=:spectral,reviews=nothing)
    context==relation_context(obs) || error("Unrelated position context")
    for row in position_reviews(bank,obs,before;method)
        isnothing(reviews) || push!(reviews,row)
        isnothing(row.action) && continue
        action=row.action
        evaluated=decision.evaluate_action(action)
        evaluated.action==action || error("Position evaluation changed the posted coordinates")
        tests=prepare_relation_tests(agenda,context,obs,decision.groups,action;meters,condition_view)
        obligation=(;before,scope=semantic_hash(row.scope),row.origin,offset=row.proposal.point,
            sources=row.training.known,query="support_changed",window="last")
        push!(offers,(;action,intent=:test_position_disagreement,tests,reads=row.reads,obligation))
    end
    return offers
end

# A cache hit must be a hit on the actual response, not just its event
# label. A phase, menu or endpoint can be replaced in place. Keep a local
# digest instead of duplicating all prior frames and ordered edits.
function position_source(row)
    c=row.change
    io=IOBuffer()
    write(io,size(row.prior)...,row.prior,length(row.menu),row.menu,length(c.endpoint),c.endpoint)
    for window in c.windows
        write(io,length(window),window)
    end
    dependencies=hasproperty(row,:dependencies) ? copy(row.dependencies) : String[]
    (;c.before,c.event,c.command,c.extent,dependencies,image=content_hash(take!(io)))
end

function position_chain_matches(row,item)
    c=row.change
    frames=item.observation.frames
    size(row.prior)==c.extent && length(frames)==length(c.windows)>0 || return false
    prior=row.prior
    for (frame,window) in zip(frames,c.windows)
        AdjacentEffects.edits(prior,frame)==window || return false
        prior=frame
    end
    net=length(frames)==1 ? only(c.windows) : AdjacentEffects.edits(row.prior,last(frames))
    return net==c.endpoint
end

function position_tip(item)
    e,obs=item.event,item.observation
    return (e["event_id"],e["before_ref"],e["completion"],get(e,"response_blob",nothing),
        obs.game_id,obs.guid,obs.levels_completed,obs.state,obs.full_reset,
        action_key(obs.action),copy(obs.available_actions),[(size(f),frame_key(f)) for f in obs.frames])
end

# Disposable view over the effective suffix of the response index. Never
# bridge a reset, a missing receipt or a source withdrawn during revision.
# The only owner of observations is the existing public journal.
function position_backoff!(load,cache,entry,admission,records)
    obs=entry.observation
    before=entry.event["event_id"]
    isnothing(admission) && return nothing
    stamp=admission.report.stamp
    if stamp.before!=before || stamp.menu!=obs.available_actions || stamp.frame!=frame_key(last(obs.frames))
        cache[]=nothing
        error("Position request crossed a decision")
    end
    (stamp.locked || obs.state!="NOT_FINISHED" || 6 ∉ obs.available_actions ||
        any(a->a.row.command[1]==6,admission.allowed)) && return nothing
    events=admission.report.events
    state=cache[]
    # Failed verification cannot leave a partially advanced cursor.
    cache[]=nothing
    length(records)==length(events) && all(i->records[i].change.event==events[i],eachindex(records)) ||
        error("Position sources differ from the admitted prefix")
    start=length(records)+1
    next=before
    clicks=0
    while start>1
        change=records[start-1].change
        change.event==next || break
        start-=1
        clicks+=change.command[1]==6
        next=change.before
    end
    # A disagreement needs two known answers even before scope checking.
    clicks>=2 || return nothing
    lastchange=last(records).change
    entry.event["completion"]=="confirmed" && entry.event["before_ref"]==lastchange.before &&
        action_key(obs.action)==lastchange.command || error("Unconfirmed position cursor")
    domain=(obs.game_id,obs.guid,obs.levels_completed,size(last(obs.frames)))
    if isnothing(state) || state.domain!=domain || state.root!=next ||
            length(state.sources)>length(records)-start+1 ||
            any(i->state.sources[i]!=position_source(records[start+i-1]),eachindex(state.sources))
        config=role_configuration()
        state=(;bank=PositionBank(obs.game_id,next,config["functions"]),root=next,domain,
            sources=NamedTuple[],tip=nothing)
    end
    bank=state.bank
    firstrow=start+length(state.sources)
    if firstrow<=length(records)
        prior=load(bank.before)
        isnothing(state.tip) || state.tip==position_tip(prior) || error("Changed position prefix")
        for i in firstrow:length(records)
            r=records[i]
            c=r.change
            item=i==length(records) ? entry : load(c.event)
            prior.event["event_id"]==c.before==bank.before && item.event["event_id"]==c.event &&
                item.event["before_ref"]==c.before && item.event["completion"]=="confirmed" &&
                prior.event["completion"]=="confirmed" && action_key(item.observation.action)==c.command &&
                last(prior.observation.frames)==r.prior && prior.observation.available_actions==r.menu &&
                receipt_query_boundary(prior.observation,item.observation).history==:continuous &&
                position_chain_matches(r,item) ||
                error("Unbound public position evidence")
            update_positions!(bank,prior.observation,item)
            push!(state.sources,position_source(r))
            prior=item
        end
        state=merge(state,(;tip=position_tip(entry)))
    else
        state.tip==position_tip(entry) || error("Changed position prefix")
    end
    bank.before==before || error("Position reader missed a confirmed edge")
    cache[]=state
    return bank
end

function recover_positions!(cache,store,entry,admission,memory)
    isnothing(memory.quotient) && return nothing
    position_backoff!(cache,entry,admission,memory.quotient.responses.records) do ref
        experiment_entry(store,experiment_event(store,ref))
    end
end

# This record shows the role and candidates actually examined. A strict
# comparison opens a question only. The ordinary action ledger records
# whether a question reached arbitration and obtained a real reply.
function position_readout(bank,trace)
    (;version=1,before=bank.before,prefix=bank.prefix,reviews=trace)
end
