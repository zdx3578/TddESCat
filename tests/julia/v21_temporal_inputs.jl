using Test, TddESCat

@testset "程序接口与响应电路只读同段前驱，覆盖记录与因果条件分开" begin
    T=TddESCat
    frame=zeros(UInt8,5,5)
    function receipt(i,id;level=0,scene=frame)
        action=Dict("id"=>id)
        observation=T.PublicObservation("temporal","guid",[scene],"NOT_FINISHED",level,2,action,[1,2,3,7],false)
        event=Dict("event_id"=>"e$i","before_ref"=>i==0 ? nothing : "e$(i-1)","action"=>action,
            "response_blob"=>"blob-$i","sequence"=>i)
        return (;event,observation)
    end
    snapshots=Dict{String,Any}[]
    agenda=T.RelationAgenda()
    memory=T.ResponseLearning()
    events=[receipt(i-1,a) for (i,a) in enumerate((0,1,2,7,7,1,3,1))]
    context=T.relation_context(events[1].observation)
    agenda.history_scopes[context]=T.RelationHistoryScope(2,true)
    expected=Any[nothing,1,nothing,nothing,nothing,1,3]
    for (i,(before,after)) in enumerate(zip(events,events[2:end]))
        key=before.event["event_id"]
        cell=T.confirmed_history_read(agenda,before.observation,key)
        item=(;action=after.observation.action,state_history=cell)
        decision=(;public_observation=before.observation)
        facts=T.program_decision_snapshot(decision,item)
        @test facts["previous_action"]===expected[i]
        @test isnothing(facts["history"])==isnothing(expected[i])
        @test any(q->q["kind"]=="previous_public_action",T.program_conditions(facts))==!isnothing(expected[i])
        @test all(q->T.program_query_truth(facts,Dict("kind"=>"previous_public_action","action"=>q))==T.unknown_truth,
                  (0,7))
        push!(snapshots,facts)
        effect=T.observed_effects(before,after)
        prior=i<2 ? nothing : events[i-1]
        step=T.sequence_evidence(before,merge(after,(;pre_history=cell)),effect;prior)
        @test step["interface_observation"]==facts
        @test step["interface_reads"]==unique([key;isnothing(expected[i]) ? String[] : cell.reads])
        T.observe_relations!(agenda,before,after,effect,nothing,NamedTuple[],nothing)
        T.observe_response!(memory,agenda)
        @test T.response_encoding(memory,agenda,last(agenda.samples)).previous===expected[i]
    end
    @test !memory.history_feature
    @test all(k->k[2]!=7,keys(memory.contrasts))
    @test T.program_query_truth(snapshots[5],Dict("kind"=>"previous_public_action","action"=>1))==T.unknown_truth
    @test T.program_query_truth(snapshots[6],Dict("kind"=>"previous_public_action","action"=>1))==T.proven
    @test T.program_query_truth(snapshots[7],Dict("kind"=>"previous_public_action","action"=>1))==T.disproven
    @test snapshots[6]["history"]["reads"]==["e5"]
    for action in (0,7)
        stale=merge(snapshots[2],Dict("previous_action"=>action))
        @test !any(q->q["kind"]=="previous_public_action",T.program_conditions(stale))
        @test T.program_query_truth(stale,Dict("kind"=>"previous_public_action","action"=>1))==T.unknown_truth
    end
    # The first changed response cannot contrast with the absent reset key.
    changed=copy(frame)
    changed[2,2]=4
    next=receipt(8,1;scene=changed)
    T.observe_relations!(agenda,last(events),next,T.observed_effects(last(events),next),nothing,NamedTuple[],nothing)
    T.observe_response!(memory,agenda)
    @test memory.history_feature && Set(keys(memory.contrasts[(context,1)]))==Set([1,3])
    column(k)=only(findall(v->v.kind==k,memory.schema))
    prior=column("last_action")
    state=column("public_history")
    @test memory.schema[prior].domain==collect(1:6)
    @test T.response_digest(()) ∉ memory.schema[state].domain
    for (i,row) in enumerate(agenda.samples[1:7])
        encoded=T.response_encoding(memory,agenda,row)
        @test encoded.values[1]==row.effects.action["id"]-1
        @test encoded.values[prior]==(isnothing(expected[i]) ? nothing : expected[i]-1)
        @test isnothing(encoded.values[state])==isnothing(expected[i])
    end
    design=T.circuit_design_input(memory,agenda,context,(;action=Dict("id"=>7)),nothing,())
    @test design.conditions[1]==6 && isnothing(design.conditions[prior]) && isnothing(design.conditions[state])
    @test isnothing(design.history_value) && isempty(design.reads) && isempty(design.outside)
    ordinary=T.circuit_design_input(memory,agenda,context,(;action=Dict("id"=>2)),nothing,())
    @test ordinary.conditions[prior]==0 && ordinary.reads==["e7","e8"]
    corpus=T.response_history_task(agenda,0)
    @test [[s.event for s in ep.steps] for ep in corpus.episodes]==[["e1","e2"],["e5","e6","e7","e8"]]
    @test all(s->!startswith(s.input,"7:"),Iterators.flatten(ep.steps for ep in corpus.episodes))
    memory.history_ref="synthetic-only"
    @test isnothing(T.freeze_history_prediction(memory,agenda,context,Dict("id"=>7),"e8","c9"))
    crossing=receipt(9,2;level=1)
    fresh=receipt(10,3;level=1)
    T.observe_relations!(agenda,next,crossing,T.observed_effects(next,crossing),nothing,NamedTuple[],nothing)
    @test isnothing(T.sequence_previous_action(next,crossing,fresh))
    @test T.sequence_previous_action(crossing,fresh,receipt(11,1;level=1))==3
    cell=T.confirmed_history_read(agenda,crossing.observation,"e9")
    @test isnothing(T.program_previous_action(crossing.observation,cell))
    @test isnothing(T.program_decision_snapshot((;public_observation=crossing.observation),(;action=fresh.observation.action))["previous_action"])
    @test isnothing(T.circuit_design_input(memory,agenda,context,(;action=Dict("id"=>2)),nothing,()).conditions[prior])
    @test isnothing(T.sequence_previous_action(next,receipt(9,0),receipt(10,1)))
    @test isnothing(T.sequence_previous_action(next,receipt(9,1;scene=zeros(UInt8,6,6)),receipt(10,2)))
end

for (name,session,indices,expected) in (
        ("TDDE_BP35_PREFIX","e-5930c4120e399e57-",76:81,Any[nothing,nothing,nothing,6]),
        ("TDDE_LP85_PREFIX","e-8dec5c682091e68f-",8:12,Any[6,nothing,6]))
    haskey(ENV,name) || continue
    @testset "真实公开指令，程序与电路时序边界 $name" begin
        T=TddESCat
        store=T.RunStore(ENV[name])
        receipt(n)=T.experiment_entry(store,T.experiment_event(store,session*T.command_id(n)))
        events=receipt.(indices)
        agenda=T.RelationAgenda()
        memory=T.ResponseLearning()
        for (i,(before,after)) in enumerate(zip(events,events[2:end]))
            cell=T.confirmed_history_read(agenda,before.observation,before.event["event_id"])
            effect=T.observed_effects(before,after)
            T.observe_relations!(agenda,before,after,effect,nothing,NamedTuple[],nothing)
            T.observe_response!(memory,agenda)
            i>1 || continue
            row=last(agenda.samples)
            step=T.sequence_evidence(before,merge(after,(;pre_history=cell)),effect;prior=events[i-1])
            facts=T.program_decision_snapshot((;public_observation=before.observation),(;action=row.effects.action,state_history=cell))
            @test step["interface_observation"]==facts
            @test facts["previous_action"]===expected[i-1]
            @test T.response_encoding(memory,agenda,row).previous===expected[i-1]
            println(after.event["event_id"]," action=",row.effects.action["id"]," previous=",facts["previous_action"])
        end
    end
end
