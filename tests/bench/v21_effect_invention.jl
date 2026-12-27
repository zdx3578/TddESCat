# Replay original public commands. Select and seal the entire menu before
# loading the next response. Only the judge opens its confirmation record.
include(joinpath(@__DIR__,"..","julia","audit_partial_public_queries.jl"))

function replay_effect_invention(public,limit;verify=true,learn=false,release=false,opportunity=false)
    game=pinned_source(public)
    knowledge=(;trials=NamedTuple[],constructions=T.RelationConstructionBank(),dependencies=T.DependencyIndex())
    origins=Dict{String,Union{String,Nothing}}()
    opportunity && !learn && error("Missing read generation")
    journal=learn ? T.read_generation_journal(;opportunity_version=Int(opportunity)) : nothing
    before=nothing
    rows=NamedTuple[]
    pending=Ref{Any}(nothing)
    function prepare(q)
        q.action["id"]==0 && return
        isnothing(pending[]) && before.event["event_id"]==q.before || error("Changed effect predecessor")
        ranked=NamedTuple[(;action=Dict("id"=>i)) for i in before.observation.available_actions if 1<=i<=5]
        q.action["id"]==6 && push!(ranked,(;q.action))
        result=@timed T.effect_menu(knowledge,before,ranked;verify,release,admitted_only=true,repair_probes=release)
        release && T.check_release_calls(knowledge,before,result.value.menu;admitted_only=true)
        decision=T.bind_effect_menu(result.value.menu,q.action)
        pending[]=(;decision,eval_ns=round(Int,1e9*result.time),eval_bytes=result.bytes)
    end
    each_receipt(public,limit;before_action=prepare) do entry
        (;event,observation)=entry
        game==observation.game_id || error("Changed game")
        if event["action"]["id"]==0
            empty!(knowledge.trials)
            empty!(knowledge.constructions.effect_images)
            # Ledger sources stay bound across independent reset windows.
            learn || empty!(origins)
        else
            p=T.receipt_pattern(before,entry)
            if T.receipt_query_boundary(before.observation,observation).history==:continuous
                sample=(;event_id=p.event,before_id=p.before,action=event["action"]["id"],
                    before=last(before.observation.frames),after=last(observation.frames))
                push!(knowledge.trials,(;sample,action=event["action"],effects=(pattern=p,)))
            else
                empty!(knowledge.trials)
            end
            check=T.read_json(joinpath(public,"checks",event["command_ref"]*".json"))
            check["event_ref"]==p.event || error("Unbound original confirmation")
            group=get(check,"repeat_confirmation",nothing)
            origins[p.event]=isnothing(group) ? nothing : group["group"]
            proposal=pending[]
            outcome=@timed T.settle_invented_response!(knowledge,proposal.decision,before,entry,p,origins;
                read_generation=journal)
            if learn && haskey(outcome.value.generation,:read_generation)
                # Mandatory cold recovery of every exposed grant and sample.
                saved=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(journal))))
                journal=T.restore_read_generation(saved,origins)
            end
            push!(rows,(;proposal...,judgment=outcome.value,learn_ns=round(Int,1e9*outcome.time),learn_bytes=outcome.bytes))
            pending[]=nothing
        end
        before=entry
    end
    isnothing(pending[]) || error("Pending effect action")
    base=(;game,rows,phase_branch_version=release ? 2 : 1)
    opportunity && (base=merge(base,(;read_opportunity_version=1)))
    return learn ? (;base...,read_generation_version=1,read_factor_version=1) : base
end

function export_effect_invention(args)
    release=first(args)=="--transport-release"
    boundary=release || first(args)=="--transport-boundary"
    motion=boundary || first(args)=="--transport-motion"
    departure=motion || first(args)=="--transport-departures"
    guard=departure || first(args)=="--transport-guards"
    transport=guard || first(args)=="--transport"
    transport && (args=args[2:end])
    opportunity=first(args)=="--read-opportunity"
    learn=opportunity || first(args)=="--read-generation"
    learn && (args=args[2:end])
    dest,limit,paths=args[1],parse(Int,args[2]),args[3:end]
    !ispath(dest) && !isempty(paths) && limit>0 || error("Require new report, a positive bound and public paths")
    results=map(paths) do public
        report=Base.ScopedValues.with(T.EFFECT_TRANSPORT=>transport,T.EFFECT_TRANSPORT_GUARDS=>guard,
                                     T.EFFECT_DEPARTURES=>departure,T.EFFECT_MOTION=>motion,
                                     T.EFFECT_BOUNDARY=>boundary) do
            replay_effect_invention(public,limit;learn,release,opportunity)
        end
        transport && (report=merge(report,(;effect_transport_version=release ? 6 : boundary ? 5 : motion ? 4 : departure ? 3 : guard ? 2 : 1)))
        println((;report.game,actions=length(report.rows),
            images=sum(r->length(r.judgment.generation.accepted),report.rows),
            offers=sum(r->count(c->c.proposed,r.decision.menu.calls),report.rows)))
        flush(stdout)
        report
    end
    T.atomic_json(dest,results)
end

abspath(PROGRAM_FILE)==abspath(@__FILE__) && export_effect_invention(ARGS)
