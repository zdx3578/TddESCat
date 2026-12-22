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

# Intersect the goal with each rule before expanding click positions.
# This filter is independent of cursor, history qualification and gate
# satisfaction. In particular, typed claims need no pixel projection.
function goal_producer_domain(knowledge,access,pending,before,meters,screen;audit=nothing)
    typed=[joint_goal_output(r.goal) for r in pending]
    pixels=!all(typed)
    writes=screen && pixels ? [necessary_goal_writes(r.goal,before.frame) for r in pending] : nothing
    domain=Dict{Int,Vector{NamedTuple}}()
    rules=excluded=pairs=0
    for code in unique(before.available_actions)
        for id in access_ids(access,"producer",(mechanism=[("action",code)],))
            model=knowledge.active[access.producers[id]]
            isempty(model.condition.atoms) && continue
            rules+=1
            reason,capacity=screen && pixels ? pixel_write_evidence(model,before.frame,meters) : (:not_screened,nothing)
            accepted=eachindex(pending)
            exclusions=isnothing(audit) ? nothing : NamedTuple[]
            if screen && pixels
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
