# Read existing original public SDK responses only; all predictions are frozen on the predecessor.
include("audit_partial_public_queries.jl")

function raw_rectangles(frame)
    found=Dict{NTuple{4,Int},Int}()
    for component in pixel_components(frame)
        x,u=extrema(first,component);y,v=extrema(p->p[2],component)
        length(component)==(u-x+1)*(v-y+1) && (found[(x,y,u,v)]=Int(first(component)[3]))
    end
    return found
end

function raw_port(q,pre,frame,boxes)
    op=q.operand
    op[1]=="part" && (op=op[3])
    if op[1] in ("pixel","color")
        x,y=op[2:3]
        return checkbounds(Bool,frame,y+1,x+1) ? Int(frame[y+1,x+1]) : nothing
    elseif op[1]=="rectangle" || op[1]=="slot"
        return get(boxes,op[1]=="rectangle" ? op[2] : op[3],nothing)
    elseif op[1]=="edge"
        old,target,c=op[2:4]
        domain(b,f)=0<=b[1]<=b[3]<size(f,2) && 0<=b[2]<=b[4]<size(f,1)
        all(b->domain(b,pre)&&domain(b,frame),(old,target)) || return nothing
        get(boxes,target,nothing)==c || return false
        larger=prod((old[3]-old[1]+1,old[4]-old[2]+1))>prod((target[3]-target[1]+1,target[4]-target[2]+1))
        outer,inner,other=larger ? (old,target,frame) : (target,old,pre)
        return all((inner[1]<=x<=inner[3] && inner[2]<=y<=inner[4]) || other[y+1,x+1]!=c
            for x in outer[1]:outer[3], y in outer[2]:outer[4])
    end
    return nothing
end

function raw_response_projection(initial,frames;indexed=false)
    points=Tuple{Int,Int,Int,Int}[]
    bytes=UInt8[]
    origin=nothing
    prior=initial
    for f in frames
        empty!(points)
        for x in axes(f,2), y in axes(f,1)
            prior[y,x]==f[y,x] || push!(points,(x-1,y-1,prior[y,x],f[y,x]))
        end
        if !isempty(points) || indexed
            push!(bytes,0)
            if !isempty(points) && isnothing(origin)
                origin=first(points)[1:2]
            end
            for (x,y,old,new) in points
                append!(bytes,UInt8[x-origin[1]+64,y-origin[2]+64,old,new])
            end
        end
        prior=f
    end
    return (pattern=bytes2hex(T.SHA.sha256(bytes)),origin=something(origin,(0,0)),changed=!isnothing(origin))
end

function audit_phases(public,limit)
    game=pinned_source(public)
    counts=Dict{String,Int}()
    count!(s,n=1)=(counts[s]=get(counts,s,0)+n)
    witnesses=Dict{String,Any}()
    events=Set{String}()
    memory=T.TransitionMemory()
    previous=nothing
    each_receipt(public,limit) do current
        count!("confirmed")
        obs=current.observation
        if isnothing(previous)
            previous=current; return
        end
        pre=previous.observation; action=obs.action
        id=current.event["event_id"]; prior=previous.event["event_id"]
        origin=last(pre.frames); groups=T.public_components(origin)
        view=T.EndpointView(origin,groups)
        context=T.relation_context(pre)
        # No output frame is passed to trial generation or the freezing operation.
        trials=T.transition_trials(memory,pre,action,view,context)
        bound=[T.freeze_endpoint_trial(memory,t,context,prior,action) for t in trials]
        declarations=Dict(q.query_ref=>q for t in bound for q in t.query_refs)
        result=T.observe_transitions!(memory,pre,obs,id,prior,(transitions=bound,),groups,nothing;context)
        contiguous=pre.game_id==obs.game_id && pre.guid==obs.guid && pre.state=="NOT_FINISHED" &&
            action["id"]!=0 && obs.full_reset!==true && pre.levels_completed==obs.levels_completed
        level_change=obs.levels_completed!=pre.levels_completed
        terminal=obs.state in ("GAME_OVER","WIN")
        level_change && count!("level_changes")
        terminal && count!("terminal_events")
        length(obs.frames)>1 && count!("multi_frame_events")
        response,_=T.confirmation_response(pre,obs)
        @assert response.public_result.state==obs.state && response.public_result.advanced==(obs.levels_completed>pre.levels_completed)
        if contiguous && all(f->size(f)==size(origin),obs.frames)
            before=origin
            changes=Int[]
            for f in obs.frames
                push!(changes,sum(before .!= f)); before=f
            end
            @assert response.final==raw_response_projection(origin,[last(obs.frames)])
            @assert response.ordered==raw_response_projection(origin,obs.frames)
            @assert response.indexed==raw_response_projection(origin,obs.frames;indexed=true)
            @assert response.final.changed==(origin!=last(obs.frames))
            @assert response.ordered.changed==any(!iszero,changes)
            if length(obs.frames)>1 && any(iszero,changes)
                count!("indexed_empty_stages",count(iszero,changes))
            end
        end
        boxes=Dict{Int,Any}()
        for check in result.checks
            for q in check.queries
                frozen=declarations[q.query_ref]
                boundq=(q.definition_version,q.window,q.phase,q.before_ref,q.operand)
                @assert boundq==(frozen.definition_version,frozen.window,frozen.phase,prior,frozen.operand)
                p=q.window==:indexed ? q.phase+1 : length(obs.frames)
                raw = if contiguous && 1<=p<=length(obs.frames)
                    frame=obs.frames[p]
                    lookup=get!(() -> raw_rectangles(frame),boxes,p)
                    raw_port(q,origin,frame,lookup)
                end
                @assert q.raw_value==raw (game,id,q.operand,q.phase,q.raw_value,raw)
                @assert q.observable==!isnothing(raw)
                count!("raw_queries"); push!(events,id)
                name = !contiguous ? "scene_unknown" : isnothing(raw) ? "unknown_port" :
                    q.window==:recovery ? (raw!=q.expected ? "known_nonreturn" : "known_return") :
                    q.window==:indexed ? "known_indexed" : "known_final"
                count!(name)
                terminal && q.observable && count!("terminal_readable")
                level_change && !q.observable && count!("changed_level_unknown")
                detail=(;event=id,prior,query=q.query_ref,q.window,q.phase,raw,q.expected,q.status)
                get!(witnesses,name,detail)
                terminal && q.observable && get!(witnesses,"terminal_readable",detail)
                level_change && !q.observable && get!(witnesses,"changed_level_unknown",detail)
            end
            any(q->q.observable,check.queries) && any(q->!q.observable,check.queries) && count!("mixed_observability")
            if any(q->q.window==:indexed && q.observable,check.queries) &&
                    any(q->q.window==:recovery && !q.observable,check.queries)
                count!("observed_stage_with_unreadable_recovery")
                get!(witnesses,"observed_stage_with_unreadable_recovery",(;event=id,prior,check.key,check.phase))
            end
            if any(q->q.window==:indexed && q.observable,check.queries) &&
                    any(q->q.window==:recovery && q.observable && q.raw_effect===false,check.queries)
                count!("observed_stage_without_return")
                get!(witnesses,"observed_stage_without_return",(;event=id,prior,check.key,check.phase))
            end
        end
        length(declarations)==sum(length(c.queries) for c in result.checks;init=0) || error("Lost or duplicated frozen query")
        # Use the same native, bounded continued synthesis that follows normal settlement.
        T.expand_transition_frontier!(memory,8)
        previous=current
    end
    return (;game,public=abspath(public),counts,distinct_receipts_with_queries=length(events),witnesses)
end

function phase_main(args)
    length(args)>=2 || error("Usage: audit_recorded_phase_queries.jl MAX_CONFIRMED_COMMANDS ORIGINAL_PUBLIC_DIR [...]")
    limit=parse(Int,first(args)); limit>0 || error("Positive command budget required")
    covered=false
    for directory in args[2:end]
        row=audit_phases(directory,limit)
        println(T.JSON.json(row));flush(stdout)
        covered|=get(row.counts,"raw_queries",0)>0
    end
    covered || exit(2)
end

abspath(PROGRAM_FILE)==abspath(@__FILE__) && phase_main(ARGS)
