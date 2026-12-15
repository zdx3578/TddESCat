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
end
