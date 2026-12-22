# Freeze a guard at the first compatible disagreement. Read every later
# binding of the same command and domain, including unknown and contrary ones.
include("v21_order_prefix.jl")

function entry_binding(scene,role,code)
    x,y=role.site
    id=scene.labels[y+1,x+1]
    part=scene.roles[id]
    adj=Set{Int}()
    for (a,b,_) in part.cells, (dx,dy) in T.FOUR_NEIGHBORS
        i,j=a+dx+1,b+dy+1
        checkbounds(Bool,scene.labels,j,i) || continue
        other=scene.labels[j,i]
        other==id || push!(adj,other)
    end
    colors=sort!([Int(last(first(scene.roles[o].cells))) for o in adj])
    key=(code,role.key,Int(last(first(part.cells))),Tuple(colors))
    return key,T.MotionBinding(sort(part.cells),part.origin)
end

function entry_readers(public,limit)
    groups=Dict{Tuple,Vector{NamedTuple}}()
    models=Dict{Tuple,Any}()
    previous=nothing
    frozen=NamedTuple[]
    history=Int[]
    function prepare(request)
        scene=T.rebind_scene(last(previous.frames))
        empty!(frozen)
        code=request.action["id"]
        cache=T.GuardQueryFrame(request.before,last(previous.frames))
        for role in request.roles
            key,binding=entry_binding(scene,role,code)
            model=get(models,key,nothing)
            answers=isnothing(model) ? nothing : T.relation_predictions(model,cache.frame,binding,cache)
            forecast=isnothing(answers) ? nothing : [answers[k].verdict for k in model.candidates]
            push!(frozen,(;key,binding,forecast))
        end
        return request
    end
    function receive(paid,current)
        # Resolve every binding before making this command a training source.
        length(frozen)==length(paid) || error("Missing paid binding")
        for (ticket,row) in zip(frozen,paid)
            (;key,binding,forecast)=ticket
            truth=isnothing(row.value) ? T.unknown_truth : row.value==:retained ? T.proven : T.disproven
            if !isnothing(forecast)
                println(T.JSON.json((;kind="read",key,row.root,row.event,row.before,site=row.role.site,forecast,truth)))
            elseif !haskey(models,key) && truth!=T.unknown_truth
                bucket=get!(Vector{NamedTuple},groups,key)
                push!(bucket,(;row,binding,truth,frame=last(previous.frames),after=last(current.frames),history=copy(history)))
            end
        end
        return nothing
    end
    state=nothing
    request=nothing
    function before(q)
        request=nothing
        T.guard_command(q.action["id"]) || return
        request=prepare(T.preaction_orders(state,previous,q.action,q.before))
    end
    game=pinned_source(public)
    println(T.JSON.json((;kind="prefix",game,public,limit)))
    each_receipt(public,limit;before_action=before) do entry
        current=entry.observation
        current.game_id==game || error("Changed public source")
        if isnothing(state)
            current.action["id"]==0 || error("Uninitialized prefix")
            state=T.RebindingHistory(game,entry.event["event_id"])
        else
            rows=T.settle_role_orders!(state,request,previous,entry)
            if !isnothing(request)
                receive(rows,current)
                for key in unique(t.key for t in frozen)
                    haskey(models,key) && continue
                    bucket=get(groups,key,())
                    isempty(bucket) && continue
                    length(unique(t.truth for t in bucket))==2 && length(unique(t.row.root for t in bucket))>1 || continue
                    # Require genuinely different contact profiles between
                    # opposite answers on distinct commands.
                    valid=false
                    for (d,shift) in T.ENTRY_DIRECTIONS
                        profiles=[T.entry_profile(t.frame,T.contrast_support(t.frame,t.binding),shift) for t in bucket]
                        any(isnothing,profiles) && continue
                        if any(c->all(i->(profiles[i][c]>0)==(bucket[i].truth==T.proven),eachindex(bucket)),1:16)
                            valid=true
                            break
                        end
                    end
                    if !valid
                        # More examples cannot repair an existing positive
                        # versus negative conflict in this fixed unary class.
                        models[key]=nothing
                        delete!(groups,key)
                        continue
                    end
                    examples=map(bucket) do t
                        a=t.row.action
                        click=a["id"]==6 ? (a["x"],a["y"]) : nothing
                        sample=T.MotionExample(t.row.event,t.row.before,a["id"],t.frame,t.after,t.history,nothing,click)
                        T.AssociationExample(sample,t.binding,t.truth)
                    end
                    prior=T.construct_relation(examples;local_sources=examples,directional=false)
                    current_model=isnothing(prior) ? T.construct_relation(examples;local_sources=examples,directional=true) : prior
                    isnothing(current_model) && error("Readable directional separation lost during compilation")
                    models[key]=current_model
                    delete!(groups,key)
                    packet=(;current_model.signature,current_model.certificate,
                        certificate_sha256=current_model.certificate_sha)
                    println(T.JSON.json((;kind="fit",key,old=!isnothing(prior),packet,
                        sources=[(;t.row.root,t.row.event,site=t.row.role.site,t.truth) for t in bucket])))
                    flush(stdout)
                end
            end
        end
        history=copy(state.commands)
        previous=current
    end
    println(T.JSON.json((;kind="end",game)))
    flush(stdout)
end

if abspath(PROGRAM_FILE)==(@__FILE__)
    for p in ARGS[2:end]
        entry_readers(p,parse(Int,ARGS[1]))
    end
end
