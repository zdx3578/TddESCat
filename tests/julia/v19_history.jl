using Test, TddESCat

@testset "同一有序回答下的延迟区别与原表重绑" begin
    T=TddESCat
    # Finite rows of the history table only. No game, recorder or submission.
    agenda=T.RelationAgenda()
    frame=fill(UInt8(0),2,2)
    visible=(;frames=[frame],available_actions=[2],levels_completed=0)
    context=T.relation_context(visible)
    function insert(before,after,receipt,command,prev)
        i=length(agenda.samples)+1
        action=Dict("id"=>command)
        effects=T.PublicEffects("r$i",prev==0 ? "root$i" : "r$prev",action,1,1,[],[],[],Dict(),true,0,[],[])
        depth=prev==0 ? 1 : agenda.samples[prev].history_depth+1
        row=T.RelationSample(effects,0,1,before,after,receipt,prev,depth,"NOT_FINISHED",false,false,
            [command],nothing,nothing,nothing,NamedTuple[])
        push!(agenda.samples,row)
        push!(get!(Vector{Int},agenda.visits,(before,T.action_key(action))),i)
        agenda.previous=i
        return i
    end
    start(k;mid="same")=insert("x",context,mid,1,insert("a","x","previous",k,0))
    finish(i,answer)=insert(context,"end",answer,2,i)
    observe()=T.observe_delayed_history!(agenda)
    finish(start(3),"A")
    @test isnothing(observe())
    finish(start(4;mid="different"),"B")
    @test isnothing(observe())
    finish(start(4),"B")
    learned=observe()
    @test learned.status==:proposed && learned.material.selected==[(lag=1,field="command")]
    @test length(learned.material.cases)==2
    decision=(;ranked=[(;action=Dict("id"=>2))])
    function propose()
        before=T.relation_ref(last(agenda.samples))
        T.delayed_history_offers(agenda,visible,decision,before)
    end
    i=start(3)
    offer=only(propose())
    @test offer.obligation.expected==("A","NOT_FINISHED",false)
    @test offer.obligation.definition==learned.definition
    @test "r$i" in offer.reads && "r$i" ∉ offer.obligation.material.training
    item=(;action=offer.action,reason="observe_new_menu")
    arbitration=T.task_arbitration(item,nothing,nothing,[offer],nothing;program=false,
        continuing_contact=false,conditional=false,object_probes=false)
    scheduled=only(T.discovery_offers(arbitration,()))
    @test scheduled.served && scheduled.same_command
    contracts=T.freeze_question_contracts(arbitration,item,"r$i",(),nothing)
    contract=only(c for c in contracts if c.question==scheduled.question)
    @test contract.public_query.kind==:ordered_suffix && !hasproperty(contract,:control_use) && isnothing(contract.model)
    @test scheduled.question==T.semantic_hash(["relation",["ordered_suffix",learned.definition,offer.obligation.key]])
    @test isempty(T.delayed_history_offers(agenda,visible,decision,"wrong"))
    @test isempty(T.delayed_history_offers(agenda,merge(visible,(available_actions=[3],)),decision,"r$i"))
    deps=agenda.transitions.dependencies
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(deps))))
    @test restored.owners==deps.owners
    finish(i,"B")
    # A new visit that missed the learning callback also invalidates reuse.
    before_update=deepcopy(agenda)
    start(3)
    @test isempty(propose())
    agenda=before_update
    @test observe().status==:fixed_conflict
    start(3)
    @test isempty(propose())

    # More than 64 rows and more than 64 paid predecessors. Only the
    # nearest command is necessary, and a partial search grants no use.
    agenda=T.RelationAgenda()
    function deep(k;distance=1)
        i=0
        for lag in 70:-1:1
            i=insert("x","x","previous",lag==distance ? k : 5,i)
        end
        return insert("x",context,"same",1,i)
    end
    for k in 1:65
        finish(deep(isodd(k) ? 3 : 4),isodd(k) ? "A" : "B")
    end
    paused=T.observe_delayed_history!(agenda;max_work=1)
    @test paused.status==:work_limit && paused.remaining>0
    index=agenda.transitions.dependencies
    owner=T.suffix_owner(paused.input,paused.command)
    @test index.owners[owner].origin.kind==:ordered_suffix_search
    saved=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(index))))
    @test saved.owners==index.owners
    agenda.transitions.dependencies=saved
    deep(4)
    resumed=only(propose()).obligation
    @test resumed.material.width==70 && length(resumed.material.cases)==65
    @test resumed.material.selected==[(lag=1,field="command")]
    @test first(resumed.expected)=="B"
    push!(saved.invalid,T.relation_ref(last(agenda.samples)))
    @test isempty(propose())
    @test isnothing(T.suffix_prefix(agenda,(;preceding=0,history_depth=5),4))
    agenda=T.RelationAgenda()
    finish(deep(3;distance=69),"A")
    finish(deep(4;distance=69),"B")
    remote=observe()
    @test remote.material.selected==[(lag=69,field="command")]
    @test only(only(remote.conflicts).ports)==(1,2)
    agenda=T.RelationAgenda()
    finish(deep(3;distance=2),"A")
    finish(deep(4;distance=2),"B")
    @test observe().status==:proposed
    agenda=T.RelationAgenda()
    for k in 3:4
        earlier=insert("x","x","different",k,0)
        barrier=insert("x","x","barrier",7,earlier)
        finish(insert("x",context,"same",1,barrier),"A$k")
    end
    @test observe().status==:fixed_conflict
end
