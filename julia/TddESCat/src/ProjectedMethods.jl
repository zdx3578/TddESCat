# A program exported to a new prefix contains the operator and its type.
# The example, action, role labels, coordinate axis, stride and cut stay local.
function scene_method_sample(sample,action,pattern)
    isnothing(pattern) && return nothing
    pattern.boundary==:continuous && pattern.event==sample.event_id && pattern.before==sample.before_id &&
        !isempty(pattern.windows) && all(w->w.alignment==:aligned,pattern.windows) &&
        !isnothing(pattern.public_before) && pattern.public_before.state==pattern.public_after.state=="NOT_FINISHED" &&
        pattern.public_before.levels_completed==pattern.public_after.levels_completed &&
        size(sample.before)==size(sample.after) && sample.action==action["id"] && sample.action in 1:6 &&
        sample.action in pattern.public_before.available_actions || return nothing
    return (;before=sample.before_id,event=sample.event_id,command=action_key(action),
        first=sample.before,last=sample.after,level=pattern.public_before.levels_completed,
        menu=sort!(collect(pattern.public_before.available_actions)))
end

scene_method_sample(t::PublicTrial)=isnothing(t.effects) ? nothing :
    scene_method_sample(t.sample,t.action,t.effects.pattern)

function scene_method_run(samples,invalid)
    isempty(samples) && return false
    any(isnothing,samples) && return false
    start=first(samples)
    seen=Set([start.before])
    start.before in invalid && return false
    previous=nothing
    for row in samples
        (row.event in seen || row.event in invalid) && return false
        row.command==start.command && row.menu==start.menu && row.level==start.level || return false
        isnothing(previous) || row.before==previous.event && row.first==previous.last || return false
        previous=row
        push!(seen,row.event)
    end
    return true
end

function scene_method_offset(code,roles)
    a=get(roles,code["subject"],())
    b=get(roles,code["reference"],())
    length(a)==length(b)==1 || return nothing
    i=code["axis"]
    return only(a)[i]-only(b)[i]
end

function scene_method_anchor(sample;calibration=nothing)
    a,b=projected_roles(sample.first).roles,projected_roles(sample.last).roles
    # Keep the v1 stationary reference fixed, even when it later disappears.
    reference=nothing
    moving=false
    for (role,points) in a
        length(points)==length(get(b,role,()))==1 || continue
        if points==b[role]
            (isnothing(reference) || role<reference) && (reference=role)
        else
            moving=true
        end
    end
    moving && !isnothing(reference) || return nothing
    c=isnothing(calibration) ? nothing : projected_roles(calibration.last).roles
    isnothing(c) || length(get(c,reference,()))==1 || return nothing
    preferred=chosen=nothing
    for (subject,points) in a
        length(points)==length(get(b,subject,()))==1 || continue
        for axis in 1:2
            x=only(points)[axis]-only(a[reference])[axis]
            y=only(b[subject])[axis]-only(b[reference])[axis]
            x==y && continue
            key=(subject,axis)
            (isnothing(preferred) || key<preferred) && (preferred=key)
            !isnothing(chosen) && key>=chosen.key && continue
            if isnothing(c)
                # Target binding only has its own first transition.
                chosen=(;key,x,y)
            else
                length(get(c,subject,()))==1 || continue
                z=only(c[subject])[axis]-only(c[reference])[axis]
                slope,remainder=divrem(z-y,y-x)
                iszero(remainder) && slope in -1:1 || continue
                chosen=(;key,x,y,z,slope)
            end
        end
    end
    isnothing(chosen) && return nothing
    subject,axis=chosen.key
    x,y=chosen.x,chosen.y
    code=(;op="relative_anchor_threshold",subject,reference,axis,threshold=fld(x+y,2),lower=y<x)
    anchor=(;code=parse_json(canonical_bytes(code)),x,y)
    isnothing(c) && return anchor
    return (;anchor,chosen.z,chosen.slope,version=chosen.key==preferred ? 1 : 2)
end

scene_method_refs(rows)=[first(rows).before;getproperty.(rows,:event)]
scene_operator(slope)=slope==1 ? :translate : slope== -1 ? :reflect : :constant

function discover_scene_method(samples;invalid=())
    # Two distinct measured inputs fit the map. A third independent receipt
    # in the same command run has to verify it before any operator is reused.
    length(samples)==3 && scene_method_run(samples,invalid) || return nothing
    fit=scene_method_anchor(first(samples);calibration=samples[2])
    isnothing(fit) && return nothing
    (;anchor,z,slope,version)=fit
    intercept=anchor.y-slope*anchor.x
    # Freeze one fit before reading the held-out outcome. Never retune on it.
    w=scene_method_offset(anchor.code,projected_roles(samples[3].last).roles)
    slope*z+intercept==w || return nothing
    method=(;version,operator=scene_operator(slope),unit=:public_pixel,frame=:scene,clock=:command,
        quantity=:role_separation,use=:experiment)
    return (;method,sources=scene_method_refs(samples),calibration=(;anchor...,intercept),heldout=(;input=z,answer=w))
end

function scene_method_preimage(slope,intercept,cut,lower)
    # x' <= cut becomes x <= cut-b or x >= b-cut. Use an integer cut
    # in both cases so equality and the complement stay unambiguous.
    if iszero(slope)
        return (;kind="constant",value=(intercept<=cut)==lower)
    end
    return (;kind="threshold",threshold=slope==1 ? cut-intercept : intercept-cut-1,
        lower=slope==1 ? lower : !lower)
end

function rebind_scene_method(method,samples;invalid=())
    scene_method_run(samples,invalid) || return nothing
    method isa NamedTuple || return nothing
    version=get(method,:version,nothing)
    version isa Int && version in (1,2) || return nothing
    operator=get(method,:operator,nothing)
    slope=operator==:translate ? 1 : operator==:reflect ? -1 : 0
    method==(;version,operator=scene_operator(slope),unit=:public_pixel,frame=:scene,clock=:command,
        quantity=:role_separation,use=:experiment) || return nothing
    anchor=scene_method_anchor(first(samples))
    isnothing(anchor) && return nothing
    code=anchor.code
    intercept=anchor.y-slope*anchor.x
    input=anchor.y
    for row in Iterators.drop(samples,1)
        # Every intervening opportunity is binding. An unread role cannot
        # validate a forecast and a counterexample blocks this calibration.
        actual=scene_method_offset(code,projected_roles(row.last).roles)
        (isnothing(actual) || actual!=slope*input+intercept) && return nothing
        input=actual
    end
    preimage=scene_method_preimage(slope,intercept,code["threshold"],code["lower"])
    answer=preimage.kind=="constant" ? preimage.value : (input<=preimage.threshold)==preimage.lower
    expected=slope*input+intercept
    return (;method,targets=scene_method_refs(samples),command=first(samples).command,
        definition=dimension_material(role_distance_signature(code)),intercept,input,preimage,answer,expected)
end

function transfer_scene_method(source,target;invalid=())
    learned=discover_scene_method(source;invalid)
    isnothing(learned) && return nothing
    bound=rebind_scene_method(learned.method,target;invalid)
    isnothing(bound) && return nothing
    # Two different command runs may share their handoff frame, never actions.
    isdisjoint(learned.sources[2:end],bound.targets[2:end]) || return nothing
    return merge(bound,(;learned.sources))
end

function scene_method_feedback(marker,before,after,matched)
    definition=response_field(marker,:definition)
    code=response_field(definition,:program)
    # A role may still be visible at the same offset on a resized board.
    # Require the same public frame domain as the calibration and binding.
    value=if matched && receipt_query_boundary(before,after).history==:continuous
        scene_method_offset(code,projected_roles(last(after.frames)).roles)
    end
    status=isnothing(value) ? "unread" : value==response_field(marker,:expected) ? "supported" : "refuted"
    answer=isnothing(value) ? nothing : (value<=code["threshold"])==code["lower"]
    return (;value,answer,status)
end

# Only a root-level, already eligible experimental question can request an
# additional forecast. It changes neither the candidate nor its authority.
function attach_scene_method!(note,knowledge,decision,obs)
    haskey(note,"lift_probe") && return # Method validation is pair-specific.
    get(note,"phase",nothing)=="intervention" && get(note,"observable_successor_version",0)==1 &&
        get(note,"operation",nothing)=="test_control_abstraction" || return
    (isnothing(knowledge) || isnothing(obs) || !hasproperty(decision,:family_before)) && return
    sequences=get(get(decision,:projected_effect_evidence,(;)),:sequence_by_event,nothing)
    isnothing(sequences) && return
    trials=knowledge.trials
    length(trials)>=4 || return
    command=Tuple(note["command"])
    last(trials).sample.event_id==decision.family_before && action_key(last(trials).action)==command &&
        last(trials).sample.after==last(obs.frames) || return
    # Rebuild only the latest uninterrupted run. Earlier runs are examined
    # once by adjacency, and only triples with one command read their pixels.
    function contiguous(i,j)
        a,b=trials[i],trials[j]
        return a.sample.event_id==b.sample.before_id && action_key(a.action)==action_key(b.action)
    end
    start=length(trials)
    while start>1 && contiguous(start-1,start)
        start-=1
    end
    start>3 || return
    cutoff=get(sequences,decision.family_before,-1)
    available(t)=0<get(sequences,t.sample.before_id,-1)<get(sequences,t.sample.event_id,-1)<=cutoff
    live=knowledge.dependencies.invalid
    tail=@view trials[start:end]
    all(available,tail) || return
    target=scene_method_sample.(tail)
    scene_method_run(target,live) || return
    last(target).level==obs.levels_completed && last(target).menu==sort(obs.available_actions) || return
    tested=Set{Symbol}()
    for i in start-3:-1:1
        i<start-3 && contiguous(i+2,i+3) && continue
        contiguous(i,i+1) && contiguous(i+1,i+2) || continue
        prefix=@view trials[i:i+2]
        all(available,prefix) || continue
        get(sequences,last(prefix).sample.event_id,-1)<=get(sequences,first(tail).sample.before_id,-1) || continue
        learned=discover_scene_method(scene_method_sample.(prefix);invalid=live)
        isnothing(learned) && continue
        learned.method.operator in tested && continue
        push!(tested,learned.method.operator)
        bound=rebind_scene_method(learned.method,target;invalid=live)
        isnothing(bound) && continue
        marker=merge(bound,(;learned.sources))
        note["scene_method"]=marker
        union!(note["event_reads"],marker.sources,marker.targets)
        return
    end
end
