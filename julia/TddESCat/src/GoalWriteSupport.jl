# These are necessary writes only. Passing a bound never grants a
# projection, a guard, a complete rectangle, or a typed output.
function necessary_goal_writes(goal,before)
    goal isa PublicPreparation || return ColorCell[]
    c=goal.condition
    if c.kind in (:observed_context,:admissible_contact)
        # The frame-only trial has no successor menu to bind.
        return nothing
    end
    required=if c.kind==:solid_rectangle
        box_in_frame(c.box,before) || return nothing
        x,y,u,v=c.box
        ((a,b,c.color) for a in x:u for b in y:v)
    elseif c.kind==:joint_public_rows
        c.rows
    elseif c.kind==:role_output
        c.role
    else
        return ColorCell[]
    end
    writes=Set{ColorCell}()
    for (x,y,color) in required
        checkbounds(Bool,before,y+1,x+1) && 0<=color<=typemax(UInt8) || return nothing
        before[y+1,x+1]==color || push!(writes,(x,y,color))
    end
    return sort!(collect(writes))
end

function pixel_write_evidence(model,before,meters)
    patch=model.rule.patch
    # New writers do not inherit a proof for the five known effect families.
    any(e->e.family ∉ (:pigment,:selection,:translation,:count,:measurement),model.rule.effects) &&
        return (:unknown_writer,nothing)
    isnothing(patch) && return (:missing_patch,nothing)
    model.condition.complete || return (:incomplete_condition,nothing)
    size(before)==patch.shape || return (:wrong_shape,nothing)
    fixed=Set{ColorCell}()
    for (x,y,old,new) in patch.fixed
        checkbounds(Bool,before,y+1,x+1) && before[y+1,x+1]==old || return (:fixed_mismatch,nothing)
        push!(fixed,(x,y,new))
    end
    strips=MeterBinding[]
    for effect in model.rule.effects
        effect.family==:measurement || continue
        isnothing(effect.measurement) && return (:no_meter_source,nothing)
        binding=match_meter(effect.measurement,meters)
        isnothing(binding) && return (:unbound_meter,nothing)
        push!(strips,binding)
    end
    # Every translated write keeps its before/after pigments. Ignoring
    # shared shifts can only make this capacity test more permissive.
    movable=Dict{Tuple{UInt8,UInt8},Int}()
    for (_,_,old,new) in patch.moving
        movable[(old,new)]=get(movable,(old,new),0)+1
    end
    return (:available,(;fixed,strips,movable))
end

pixel_producer_capacity(model,before,meters)=last(pixel_write_evidence(model,before,meters))

function strip_may_write(binding,x,y,color)
    b=binding.face.box
    return b.x<=x<b.x+b.width && b.y<=y<b.y+b.height && color in (binding.face.fill,binding.blank)
end

function missing_goal_write(capacity,writes,before)
    isempty(writes) && return nothing
    # Touch only requested old/new pairs. A large moving patch need not be
    # copied once per goal.
    used=Dict{Tuple{UInt8,UInt8},Int}()
    for (x,y,color) in writes
        (x,y,color) in capacity.fixed && continue
        any(strip->strip_may_write(strip,x,y,color),capacity.strips) && continue
        key=(before[y+1,x+1],color)
        n=get(used,key,0)+1
        limit=get(capacity.movable,key,0)
        n<=limit || return (;x,y,old=first(key),color,required=n,capacity=limit)
        used[key]=n
    end
    return nothing
end

can_supply_goal(capacity,writes,before)=!isnothing(capacity) && !isnothing(writes) &&
    isnothing(missing_goal_write(capacity,writes,before))

function goal_rejection(goal,writes,reason,capacity,frame)
    reason==:unknown_writer && return nothing
    if isnothing(writes)
        menu=goal isa PublicPreparation && goal.condition.kind in (:observed_context,:admissible_contact)
        return (;reason=menu ? :no_successor_menu : :outside_frame,missing=nothing)
    end
    reason==:available || return (;reason,missing=nothing)
    missing=missing_goal_write(capacity,writes,frame)
    return isnothing(missing) ? nothing : (;reason=:insufficient_writes,missing)
end

# Work on only those writes left after fixed positions and meter strips.
# Demand above the total movable patch plus one cannot affect the first
# exclusion witness. Keep original positions separate from the pure rule.
function native_goal_producers(pending,typed,writes,reason,capacity,frame;retain=false)
    writer=reason===:available ? 0 : reason===:unknown_writer ? 1 : 2
    bound=writer==0 ? sum(values(capacity.movable);init=0)+1 : 0
    rows=NTuple{6,Int}[]
    positions=Vector{Int}[]
    for i in eachindex(pending)
        goal=pending[i].goal
        kind=if typed[i]
            3
        elseif !isnothing(writes[i])
            0
        elseif goal isa PublicPreparation && goal.condition.kind in (:observed_context,:admissible_contact)
            2
        else
            1
        end
        header=length(rows)+1
        push!(rows,(1,i,kind,writer,0,0))
        local_indices=Int[]
        retain && push!(positions,local_indices)
        (writer==0 && kind==0) || continue
        slots=Dict{Tuple{UInt8,UInt8},Int}()
        n=0
        for (j,(x,y,color)) in pairs(writes[i])
            (x,y,color) in capacity.fixed && continue
            any(strip->strip_may_write(strip,x,y,color),capacity.strips) && continue
            key=(frame[y+1,x+1],color)
            slot=get!(slots,key,length(slots)+1)
            n+=1
            push!(rows,(2,i,n,slot,get(capacity.movable,key,0),0))
            retain && push!(local_indices,j)
            n==bound && break
        end
        rows[header]=(1,i,kind,writer,n,0)
    end
    w=NativeActionCategory.CHANNEL[]
    answer=lock(w.kernel.guard) do
        process_running(w.kernel.process) || error("Missing native goal producer worker")
        get!(w.ledger.producers,rows) do
            result=authority_request(28,rows).reply
            length(result)==2+3*length(pending) && result[1]==28 && result[2]==length(pending) ||
                error("Invalid producer domain")
            result
        end
    end
    accepted=Int[]
    refusals=NamedTuple[]
    for i in eachindex(pending)
        verdict=answer[3i]
        verdict in 0:4 || error("Unknown producer verdict")
        if verdict==0
            push!(accepted,i)
        elseif retain
            missing=if verdict==4
                j=positions[i][answer[3i+1]]
                x,y,color=writes[i][j]
                old=frame[y+1,x+1]
                (;x,y,old,color,required=answer[3i+2],capacity=get(capacity.movable,(old,color),0))
            end
            push!(refusals,(;index=i,reason=(:outside_frame,:no_successor_menu,reason,:insufficient_writes)[verdict],missing))
        end
    end
    return (;accepted,refusals)
end

# Intersect the goal with each rule before expanding click positions.
# This filter is independent of cursor, history qualification and gate
# satisfaction. In particular, typed claims need no pixel projection.
function goal_producer_domain(knowledge,access,pending,before,meters,screen;audit=nothing)
    typed=[joint_goal_output(r.goal) for r in pending]
    pixels=!all(typed)
    writes=screen && pixels ? [typed[i] ? nothing : necessary_goal_writes(r.goal,before.frame) for (i,r) in enumerate(pending)] : nothing
    domain=Dict{Int,Vector{NamedTuple}}()
    rules=excluded=pairs=0
    for code in unique(before.available_actions)
        for id in access_ids(access,"producer",(mechanism=[("action",code)],))
            model=knowledge.active[access.producers[id]]
            planning_model_live(knowledge,model) || continue
            isempty(model.condition.atoms) && continue
            rules+=1
            reason,capacity=screen && pixels ? pixel_write_evidence(model,before.frame,meters) : (:not_screened,nothing)
            accepted=eachindex(pending)
            exclusions=isnothing(audit) ? nothing : NamedTuple[]
            if screen && pixels && goal_authority_active()
                filtered=native_goal_producers(pending,typed,writes,reason,capacity,before.frame;retain=!isnothing(audit))
                accepted=filtered.accepted
                for r in filtered.refusals
                    push!(exclusions,(;target=audit.pending[r.index],r.reason,r.missing))
                end
            elseif screen && pixels
                accepted=filter(accepted) do i
                    typed[i] && return true
                    refusal=goal_rejection(pending[i].goal,writes[i],reason,capacity,before.frame)
                    isnothing(refusal) && return true
                    isnothing(audit) || push!(exclusions,(;target=audit.pending[i],refusal...))
                    return false
                end
            end
            isnothing(audit) || register_goal_rule!(audit,model,code,reason,accepted,exclusions)
            if isempty(accepted)
                excluded+=1
                continue
            end
            pairs+=length(accepted)
            targets=length(accepted)==length(pending) ? pending : pending[accepted]
            need_pixels=any(i->!typed[i],accepted)
            need_values=any(i->typed[i],accepted)
            push!(get!(Vector{NamedTuple},domain,code),(;model,targets,need_pixels,need_values,index=rules))
        end
    end
    count_work!("goal_filter_rules",rules)
    count_work!("goal_filter_excluded",excluded)
    count_work!("goal_filter_pairs",rules*length(pending))
    count_work!("goal_filter_retained",pairs)
    return domain
end
