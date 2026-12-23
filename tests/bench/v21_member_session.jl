# Consecutive, additional read-only uses of the live admission transaction.
# Source commands and confirmation groups come from unmodified public files.
include("v21_member_transfer.jl")

# Select a pigment solely from the pre-command frame. This does not
# inspect the number of distinct components of this pigment.
function contact_color(frame,shape,color)
    candidate=nothing
    for (x,y,_) in shape, (dx,dy) in T.FOUR_NEIGHBORS
        u,v=x+dx+1,y+dy+1
        checkbounds(Bool,frame,v,u) || continue
        pigment=Int(frame[v,u])
        pigment==color && continue
        candidate=isnothing(candidate) ? pigment : min(candidate,pigment)
    end
    return something(candidate,color)
end

function session_guard(queries,input,previous,service;count=false,contact=false)
    frame=last(previous.observation.frames)
    ref=previous.event["event_id"]
    ref==input.before || error("Mismatched pre-action frame")
    parts=T.color_components(frame,4).groups
    shape=parts[argmin(length.(parts))]
    color=Int(last(first(shape)))
    pigment=if contact
        contact_color(frame,shape,color)
    else
        palette=sort!(unique(Int.(vec(frame))))
        length(palette)>1 ? first(filter(!=(color),palette)) : color
    end
    roles=[T.effect_role((;family=:selection,basis=shape))]
    query=get!(()->guarded_path(pigment;count),queries,pigment)
    observed=T.observed_relation_context(frame,only(roles).binding,ref)
    target=observed.subjects[4]
    offers=NamedTuple[]
    for hot in (false,true)
        cost=@timed begin
            hot && T.evaluate_prepared_relation(query.compiled,observed.context,:observation)
        end
        result=transfer_arm(query,roles,frame,ref,observed,service;keep_order=count)
        push!(offers,(;hot,result,preparation_ns=T.compression_ns(cost),cost.bytes))
    end
    return (;target,pigment,scope=T.scope_identity(observed.context.scope),offers)
end

function member_session(public,trace;review=false,revision=0,count=false,contact=false)
    game=pinned_source(public)
    groups=Dict{String,Union{Nothing,String}}()
    invalid=Set{String}()
    service=T.new_member_router(T.member_journal(;review=Int(review),revision))
    queries=Dict{Int,NamedTuple}()
    previous=proposal=nothing
    results=NamedTuple[]
    function forecast(input)
        input.action["id"]==0 && return
        ref=previous.event["event_id"]
        group=get(groups,ref,nothing)
        Base.ScopedValues.with(T.MEMBER_ROUTER=>service) do
            journal=T.bind_member_journal!(groups,invalid)
            T.open_member_command!(previous,input.sequence)
            timed=@timed review && !count ? nothing : session_guard(queries,input,previous,service;count,contact)
            decision=Dict{String,Any}("before_ref"=>ref)
            T.record_member_decision!(decision)
            T.check_member_dispatch!((;membership=journal),decision,input.sequence,ref)
            proposal=(;input...,group,query=timed.value,decision=decision["member_observer"],
                preparation_ns=T.compression_ns(timed),timed.bytes)
        end
    end
    each_receipt(public,typemax(Int);before_action=forecast) do current
        event=current.event
        ref=event["event_id"]
        if event["action"]["id"]!=0
            check=T.read_json(joinpath(public,"checks",event["command_ref"]*".json"))
            check["event_ref"]==ref || error("Wrong public check")
            confirmation=get(check,"repeat_confirmation",nothing)
            groups[ref]=isnothing(confirmation) ? nothing : get(confirmation,"group",nothing)
            data=Base.ScopedValues.with(T.MEMBER_ROUTER=>service) do
                state=(;membership=service.learning.journal)
                if review
                    ticket=Dict{String,Any}("member_observer"=>proposal.decision)
                    event["action"]["id"] in 1:6 || error("Isolated input needs a separate task")
                    if count
                        # Price the exact-count query before opening the new
                        # receipt. The review must add no new observations.
                        T.with_member_review(()->nothing,state,event,ticket)
                    else
                        timed=@timed T.with_member_review(state,event,ticket) do
                            session_guard(queries,proposal,previous,service)
                        end
                        proposal=merge(proposal,(;query=timed.value,preparation_ns=T.compression_ns(timed),timed.bytes))
                    end
                end
                T.close_member_command!(state,event)
                T.drain_member_trace!()
            end
            # The restart cannot contribute a second reading or a paid vote.
            restart=nothing
            if length(results)==5
                cost=@timed begin
                    recovered=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(service.learning.journal))))
                    T.new_member_router(recovered)
                end
                service=cost.value
                restart=(;ns=T.compression_ns(cost),cost.bytes,methods=T.issued_member_methods(service))
            end
            push!(results,(;proposal...,activity=data,restart))
            charged=only(item for item in data if item.kind=="settlement")
            println(game," ",event["command_ref"]," ",get(charged.counters,"route_demand",0),
                " ",get(service.learning.journal.totals,"paid_pairs",0)," ",
                [s.phase for s in values(service.learning.journal.series)])
            flush(stdout)
        end
        previous=current
    end
    isempty(results) && error("No original commands")
    data=(;game,results,service.learning.journal.totals,counts=copy(trace.counters),review=Int(review),revision)
    contact && (data=(;data...,contact=1))
    return count ? (;data...,exact_count=1,component_key_version=Int(T.COMPONENT_KEY_PROOFS[])) : data
end

function member_sessions(out,paths;review=false,revision=0,count=false,contact=false)
    ispath(out) && error("Output exists")
    Base.cumulative_compile_timing(true)
    results=NamedTuple[]
    for public in paths
        mktempdir() do dir
            trace=T.ExecutionTrace(T.RunStore(dir))
            cost=@timed Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
                member_session(public,trace;review,revision,count,contact)
            end
            push!(results,(;cost.value...,ns=T.compression_ns(cost),cost.bytes,compile_ns=round(Int,cost.compile_time*1e9)))
        end
    end
    Base.cumulative_compile_timing(false)
    T.atomic_json(out,(;version=T.MEMBER_OBSERVER_VERSION,pair_version=T.exact_join_version(),results))
end
if abspath(PROGRAM_FILE)==abspath(@__FILE__)
    indexed=first(ARGS)=="--indexed"
    indexed && popfirst!(ARGS)
    contact=first(ARGS)=="--count-contact"
    count=contact || first(ARGS) in ("--count","--count-with-keys")
    review=count || first(ARGS) in ("--review","--revision")
    revision=count || first(ARGS)=="--revision" ? T.MEMBER_REVISION_VERSION : 0
    Base.ScopedValues.with(T.JOIN_PAIR_PROTOCOL=>(indexed ? T.INDEXED_PAIR_VERSION : 2),
                           T.COMPONENT_KEY_PROOFS=>(contact || first(ARGS)=="--count-with-keys")) do
        member_sessions(ARGS[1+review],ARGS[2+review:end];review,revision,count,contact)
    end
end
