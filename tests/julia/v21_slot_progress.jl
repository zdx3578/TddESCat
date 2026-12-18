using Test, TddESCat

@testset "槽位进展只从同命令前态提问，资格另需独立结算" begin
    T=TddESCat
    action=Dict("id"=>1)
    function obs(values;level=0,act=action,guid="s")
        frame=zeros(UInt8,2,2*length(values)-1)
        frame[1,1:2:end]=values
        T.PublicObservation("g",guid,[frame],"NOT_FINISHED",level,2,act,[1],false)
    end
    event(id,previous,n)=Dict{String,Any}("event_id"=>id,"before_ref"=>previous,"action"=>action,
        "completion"=>"confirmed","sequence"=>n,"response_blob"=>"blob-$n")
    scenes=[obs([1,2,3,4];act=Dict("id"=>0)),obs([4,1,2,3]),obs([3,4,1,2]),obs([8,8,8,8];level=1)]
    entries=[(;event=event("e$i",i==1 ? nothing : "e$(i-1)",i),observation=o) for (i,o) in pairs(scenes)]
    byref=Dict(e.event["event_id"]=>e for e in entries)
    prior,positive=entries[3:4]
    read_entry(ref)=byref[ref]
    proof=T.witnessed_slot_progress(prior,positive,read_entry)
    @test proof.status=="hypothesis" && proof.refs==["e1","e2","e3","e4"]
    @test proof.factored.represented=="4" && only(proof.factored.covers)==[1]
    @test only(proof.deletions).event=="e2"
    @test getproperty.(proof.fields,:sources)==[[4],[1],[2],[3]]
    @test getproperty.(proof.fields,:color)==[3,4,1,2]
    masked=merge(positive,(observation=obs([9,8,7,6];level=1),))
    @test proof==T.witnessed_slot_progress(prior,masked,read_entry)
    @test isnothing(T.witnessed_slot_progress(prior,positive,nothing))
    @test isnothing(T.witnessed_slot_progress(prior,merge(positive,(observation=obs([1,1,1,1]),)),read_entry))
    @test isnothing(T.witnessed_slot_progress(prior,merge(positive,(observation=obs([1,2,3,4];level=1,guid="t"),)),read_entry))
    @test_throws ErrorException T.witnessed_slot_progress(prior,positive,_->byref["e1"])
    @test all(o->isnothing(T.progress_slot_choice(proof,o)),scenes)
    live=obs([3,2,4,1])
    projected=obs([1,2,4,3])
    @test T.progress_slot_choice(proof,live)==1
    @test T.progress_slot_choice(proof,projected)==1
    @test isnothing(T.progress_slot_choice(proof,obs([3,2,4,1];level=1)))
    @test isnothing(T.progress_slot_choice(proof,obs([3,3,3,3])))
    @test isnothing(T.progress_slot_choice(proof,obs([3,2,4,1,5])))
    # A conflicting pre-state with the same command cannot be separated.
    conflict=T.progress_slot_induction(T.progress_slot_view.([scenes[1],obs([4,3,2,1]),scenes[1]],Ref(action)),
        proof.refs,action,"g",0)
    @test conflict.status=="unseparated" && isnothing(T.progress_slot_choice(conflict,live))
    rotation=[obs([1,1,2,2,3]),obs([3,1,1,2,2]),obs([2,3,1,1,2])]
    anchored=T.progress_slot_induction(T.progress_slot_view.(rotation,Ref(action)),proof.refs,action,"g",0)
    @test isnothing(T.progress_slot_choice(anchored,rotation[1]))
    @test T.progress_slot_choice(anchored,rotation[2])==T.progress_slot_choice(anchored,rotation[3])==2
    @test !any(f->length(f.sources)>1,anchored.fields)
    agenda=T.RelationAgenda()
    effects=T.observed_effects(prior,positive)
    feedback=T.observe_relations!(agenda,prior,positive,effects,nothing,NamedTuple[],nothing;progress_entry=read_entry)
    @test feedback.public_outcome.slot_progress==proof
    agenda.outcomes=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(agenda.outcomes))))
    goals=T.public_preparations(agenda,live,nothing,nothing)
    goal=only(g for g in goals if hasproperty(g.condition,:slot_progress))
    @test goal.reads==proof.refs && goal.condition.slot_progress.id==proof.id
    @test T.public_preparation_truth(goal.condition,live)==T.proven
    @test T.public_preparation_truth(goal.condition,projected)==T.disproven
    @test all(g->!hasproperty(g.condition,:slot_progress),T.public_preparations(agenda,last(scenes),nothing,nothing))
    note=Dict("operation"=>"apply_public_goal_producer","goal"=>T.goal_query_record(goal),
        "event_reads"=>goal.reads,"counterexamples"=>String[])
    item=(;action)
    offer=(;note,item)
    index=T.DependencyIndex()
    proposal()=T.goal_control_use(index,offer,live)
    @test isnothing(T.goal_control_use(index,offer,projected))
    @test isnothing(proposal().grant)
    function freeze(proposed,question,prefix,n)
        choice=(;source=:public_goal,question,action,control=!isnothing(proposed.grant))
        return T.freeze_control_use(proposed,choice,item,prefix,n,nothing)
    end
    first=freeze(proposal(),"first","source",5)
    trial=event("trial","source",6)
    groups=Dict(ref=>"A" for ref in proof.refs)
    groups["trial"]="A"
    same=T.settle_control_use!(index,first,live,last(scenes),trial,5,groups)
    @test same.status==:supported && isnothing(same.admitted) && isnothing(proposal().grant)
    validation=event("validation","next",8)
    groups["validation"]="B"
    fresh=freeze(proposal(),"second","next",7)
    supported=T.settle_control_use!(index,fresh,live,last(scenes),validation,7,groups)
    @test !isnothing(supported.admitted)
    @test proposal().grant==supported.admitted && T.control_use_summary(proposal()).mode==:adopt
    @test isnothing(T.goal_control_use(index,offer,obs([3,2,1,4])).grant)
    use=freeze(proposal(),"revisit","last",9)
    groups["counter"]="C"
    withdrew=T.settle_control_use!(index,use,live,live,event("counter","last",10),9,groups)
    @test withdrew.status==:refuted && withdrew.withdrawal.grant==supported.admitted.id
    @test isnothing(proposal().grant)
end
