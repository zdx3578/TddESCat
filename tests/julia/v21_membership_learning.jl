using Test,TddESCat

function learner_fixture()
    T=TddESCat
    sig=Dict{String,Any}("schema_version"=>3,"signature_id"=>"membership-live",
        "sorts"=>Dict{String,Any}[],"operators"=>Dict{String,Any}[])
    atom=T.relation_atom!(sig,"rows",fill(("Integer","before"),2))
    q=T.relation_project!(sig,atom,[0])
    c=T.prepare_relation_query(q.term,sig;slots=["SceneBefore"])
    function reading(i;rows=[(2,1),(2,2),(3,1)],closed=true)
        ref="e$i"
        e=T.RelationEvaluation(T.RelationScope("visible-frame",ref,"role","before-view","before"),Dict(ref=>i),i+1)
        T.observe_relation!(e,"rows",fill(("Integer","before"),2),rows;event_reads=[ref],domain_complete=closed)
        return (;context=e,subjects=Dict(4=>2))
    end
    groups=Dict{String,Union{Nothing,String}}("e$i"=>"g$i" for i in 1:16)
    function open(i)
        entry=(;event=Dict("event_id"=>"e$i","sequence"=>i))
        T.open_member_command!(entry,i+1)
    end
    function close(i;action=1,completion="confirmed")
        event=Dict("event_id"=>"e$(i+1)","before_ref"=>"e$i","action"=>Dict("id"=>action),
            "sequence"=>i+1,"completion"=>completion)
        state=(;membership=T.MEMBER_ROUTER[].learning.journal)
        T.close_member_command!(state,event)
    end
    return (;compiled=c,reading,groups,open,close)
end

function roundtrip_member(x)
    T=TddESCat
    return T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(x))))
end

@testset "首个真实调用、提交、计价与恢复的权限边界" begin
    T=TddESCat
    (;compiled,reading,groups,open,close)=learner_fixture()
    journal=T.member_journal()
    service=T.new_member_router(journal)
    key=T.member_series_id(T.member_family(compiled),:effect_condition)
    Base.ScopedValues.with(T.MEMBER_ROUTER=>service) do
        @test T.bind_member_journal!(groups,Set{String}())===journal
        @test !T.membership_route_live()
        open(1)
        @test T.membership_route_live()
        @test T.relation_truth(compiled,reading(1),4;caller=:effect_condition).verdict==T.proven
        @test isempty(journal.seed) && only(journal.pending).kind=="seed"
        @test_throws ErrorException close(1;completion="pending")
        close(1;action=7)
        @test isempty(journal.seed) && isempty(journal.active)
        open(2)
        @test T.relation_truth(compiled,reading(2),4).verdict==T.proven && isempty(journal.pending)
        @test T.relation_truth(compiled,reading(2),4;caller=:effect_condition).verdict==T.proven
        close(2)
        @test only(journal.seed).event=="e2" && only(journal.seed).settlement=="e3"
        close(2)
        @test journal.totals["generated"]==1
        open(3)
        @test T.relation_truth(compiled,reading(2),4;caller=:effect_condition).verdict==T.proven
        @test isempty(journal.pending)
        for _ in 1:3
            @test T.relation_truth(compiled,reading(3),4;caller=:effect_condition).verdict==T.proven
        end
        @test length(journal.pending)==journal.totals["paid_pairs"]==1
        probe=Dict{String,Any}("before_ref"=>"e3")
        T.record_member_decision!(probe;tentative=true)
        @test T.membership_route_live()
        record=Dict{String,Any}("before_ref"=>"e3")
        T.record_member_decision!(record)
        protocol=(;member_observer_version=1)
        @test isnothing(T.check_member_ticket(roundtrip_member(record),protocol))
        @test !T.membership_route_live()
        @test isnothing(T.check_member_dispatch!((;membership=journal),record,4,"e3"))
        @test_throws ErrorException T.check_member_dispatch!((;membership=journal),record,5,"e3")
        @test_throws ErrorException T.record_member_decision!(record)
        @test_throws ErrorException T.seal_member_decision!(probe)
        @test_throws ErrorException T.check_member_ticket(record,(;))
        altered=deepcopy(record)
        altered["member_observer"].counters["eligible"]+=1
        @test_throws ErrorException T.check_member_ticket(altered,protocol)
        close(3)
        @test length(journal.series[key].calibration)==1 && isempty(journal.series[key].discovery)
        @test isempty(service.permits)
    end
    recovered=roundtrip_member(journal)
    @test only(recovered.seed).seal==only(journal.seed).seal
    restored=T.new_member_router(recovered)
    @test restored.owner===current_task() && restored!==service && isempty(restored.permits)
    altered=deepcopy(recovered)
    altered.seed[1]=merge(only(altered.seed),(;event="forged"))
    @test_throws ErrorException T.new_member_router(altered)
    Base.ScopedValues.with(T.MEMBER_ROUTER=>restored) do
        invalid=Set{String}()
        T.bind_member_journal!(groups,invalid)
        # Controlled price records isolate the admission state machine.
        # The prior test and the public replay use measured prices.
        for i in 4:7
            open(i)
            state=recovered.series[key]
            for warm in (true,false)
                values=(warm,false,true,false,false)
                input=(;id=key,event="e$i",group="g$i",order=i,fields=values,phase=state.phase)
                price=T.member_sample(state.family,only(recovered.seed).program.definition,input.event,input.group,
                    values,warm ? 10 : 100,50,1;order=i)
                push!(recovered.pending,(;kind="paired",input,price))
            end
            @test isempty(restored.permits)
            close(i)
            @test recovered.series[key].phase==(i==4 ? "discovery" : i==7 ? "ready" : "validation")
            @test isempty(restored.permits)
        end
        ready=roundtrip_member(recovered)
        @test length(T.new_member_router(ready).permits)==1
        altered=deepcopy(ready)
        original=altered.series[key]
        altered.series[key]=merge(original,(approval=merge(original.approval,(;definition="tampered")),))
        @test_throws ErrorException T.new_member_router(altered)
        open(8)
        @test length(restored.permits)==1
        logs=NamedTuple[]
        answer=Base.ScopedValues.with(T.RELATION_REQUEST_TRACE=>logs) do
            T.relation_truth(compiled,reading(8),4;caller=:effect_condition)
        end
        @test answer.verdict==T.proven && only(logs).route==:demand
        @test length(recovered.pending)==1 && only(recovered.pending).input.phase=="ready"
        decision=Dict{String,Any}("before_ref"=>"e8")
        T.record_member_decision!(decision)
        @test isnothing(T.check_member_dispatch!((;membership=recovered),decision,9,"e8"))
        @test isnothing(T.membership_change((;membership=recovered),decision))
        push!(invalid,"e4")
        @test_throws ErrorException T.check_member_dispatch!((;membership=recovered),decision,9,"e8")
        cancelled=T.membership_change((;membership=recovered),decision)
        @test cancelled.reason===:member_methods && isempty(cancelled.methods)
        @test cancelled.previous==T.semantic_hash(decision["member_observer"].methods)!=cancelled.current
        @test T.relation_truth(compiled,reading(8),4;caller=:effect_condition).verdict==T.proven
        close(8)
        @test isempty(restored.permits) && recovered.series[key].phase=="retired"
        @test isempty(T.new_member_router(roundtrip_member(recovered)).permits)
    end
end

@testset "候选拒绝不能替换原始首条反证和缺失证书" begin
    T=TddESCat
    (;compiled,reading,groups,open,close)=learner_fixture()
    examples=[(;verdict=T.disproven),(;verdict=T.proven),(;verdict=T.disproven)]
    contexts()=[reading(1),reading(2;rows=[(3,1)],closed=false),reading(3)]
    expected=T.judge_member_contexts(compiled,contexts(),4,examples,1:3)
    service=T.new_member_router(T.member_journal())
    mktempdir() do directory
        trace=T.ExecutionTrace(T.RunStore(directory))
        Base.ScopedValues.with(T.MEMBER_ROUTER=>service,T.ACTIVE_EXECUTION=>trace) do
            T.bind_member_journal!(groups,Set{String}())
            open(3)
            current=T.judge_member_contexts(compiled,contexts(),4,examples,1:3)
            @test expected==current
            @test current[1].verdict==T.proven && current[2].verdict==T.unknown_truth
            close(3)
            T.execution_stage!("ready")
            @test length(T.parse_json(readline(trace.path))["member_activity"])>=1
            @test isempty(service.learning.traces)
        end
    end
    @test_throws ErrorException T.with_member_router(()->nothing,Dict("member_observer_version"=>1),true,nothing)
    @test T.with_member_router(()->T.active_member_service(),Dict(),false,nothing)===nothing
end

@testset "确认后中断只重建已封存证据，同回执不得结算两次" begin
    T=TddESCat
    (;compiled,reading,groups,open)=learner_fixture()
    journal=T.member_journal()
    Base.ScopedValues.with(T.MEMBER_ROUTER=>T.new_member_router(journal)) do
        T.bind_member_journal!(groups,Set{String}())
        open(1)
        T.relation_truth(compiled,reading(1),4;caller=:effect_condition)
        T.record_member_decision!(Dict{String,Any}("before_ref"=>"e1"))
    end
    event=Dict("event_id"=>"e2","before_ref"=>"e1","action"=>Dict("id"=>1),"sequence"=>2,"completion"=>"confirmed")
    checkpoint()=(;membership=roundtrip_member(journal),confirmations=(;seen=groups),
        knowledge=(;dependencies=(;invalid=Set{String}(),),))
    wrong=checkpoint()
    empty!(wrong.membership.pending)
    @test_throws ErrorException T.close_member_command!(wrong,event)
    revoked=checkpoint()
    push!(revoked.knowledge.dependencies.invalid,"e1")
    T.close_member_command!(revoked,event)
    @test isempty(revoked.membership.seed)
    state=checkpoint()
    T.close_member_command!(state,event)
    @test only(state.membership.seed).event=="e1" && isempty(state.membership.pending)
    totals=copy(state.membership.totals)
    T.close_member_command!(state,event)
    @test state.membership.totals==totals && only(state.membership.settled)==("e2"=>2)
    @test isnothing(T.active_member_service())
end

@testset "回执后的只读窗口另行签封，禁止越过发令证据和重放" begin
    T=TddESCat
    (;compiled,reading,groups,open)=learner_fixture()
    journal=T.member_journal(;review=1)
    @test_throws ErrorException T.member_journal(;review=true)
    record=Dict{String,Any}("before_ref"=>"e1")
    event=Dict("event_id"=>"e2","before_ref"=>"e1","action"=>Dict("id"=>1),"sequence"=>2,
        "completion"=>"confirmed","response_blob"=>"only-response")
    state=(;membership=journal,confirmations=(;seen=groups),knowledge=(;dependencies=(;invalid=Set{String}(),),))
    Base.ScopedValues.with(T.MEMBER_ROUTER=>T.new_member_router(journal)) do
        T.bind_member_journal!(groups,state.knowledge.dependencies.invalid)
        open(1)
        T.record_member_decision!(record)
        frozen=deepcopy(record)
        @test !T.membership_route_live()
        @test isnothing(T.check_member_dispatch!(state,record,2,"e1"))
        @test_throws ErrorException T.check_member_ticket(record,(;member_observer_version=1))
        @test !T.with_member_review(T.membership_route_live,state,event,record;replay=true)
        recovered=roundtrip_member(state)
        T.recover_member_review!(recovered,event,record)
        @test only(recovered.membership.active).review.replayed
        @test_throws ErrorException T.recover_member_review!(recovered,event,record)
        Base.ScopedValues.with(T.MEMBER_ROUTER=>nothing) do
            T.close_member_command!(recovered,event)
        end
        @test isempty(recovered.membership.seed) && isempty(recovered.membership.pending)
        @test !T.with_member_review(T.membership_route_live,state,event,record;frozen=true)
        @test_throws ErrorException T.with_member_review(identity,state,merge(event,Dict("before_ref"=>"x")),record)
        output=T.with_member_review(state,event,record) do
            @test T.membership_route_live()
            @test_throws ErrorException T.with_member_review(identity,state,event,record)
            @test_throws ErrorException T.check_member_dispatch!(state,record,2,"e1")
            @test T.relation_truth(compiled,reading(2),4;caller=:candidate_screen).verdict==T.proven
            @test isempty(journal.pending)
            T.relation_truth(compiled,reading(1),4;caller=:candidate_screen)
        end
        @test output.verdict==T.proven && record==frozen
        @test length(journal.pending)==1 && isempty(journal.seed)
        review=only(journal.active).review
        @test review.prefix==0 && review.samples==T.semantic_hash(journal.pending)
        @test review.counters["eligible"]==2 && review.counters["no_source"]==1
        @test !T.membership_route_live()
        @test_throws ErrorException T.with_member_review(identity,state,event,record)
        @test_throws ErrorException T.check_member_dispatch!(state,record,2,"e1")
        @test_throws ErrorException T.close_member_command!(state,merge(event,Dict("response_blob"=>"other")))
    end
    stored=roundtrip_member(state)
    damaged=deepcopy(stored)
    empty!(damaged.membership.pending)
    @test_throws ErrorException T.close_member_command!(damaged,event)
    T.close_member_command!(stored,event)
    @test only(stored.membership.seed).event=="e1" && isempty(stored.membership.active)
    @test stored.membership.totals["generated"]==1
    T.close_member_command!(stored,event)
    @test stored.membership.totals["generated"]==1
    Base.ScopedValues.with(T.MEMBER_ROUTER=>T.new_member_router(journal)) do
        T.bind_member_journal!(groups,state.knowledge.dependencies.invalid)
        T.close_member_command!(state,event)
        @test only(journal.seed).program==only(stored.membership.seed).program
        open(2)
        next=Dict{String,Any}("before_ref"=>"e2")
        T.record_member_decision!(next)
        isolated=merge(event,Dict("event_id"=>"e3","before_ref"=>"e2","sequence"=>3,"action"=>Dict("id"=>7)))
        @test !T.with_member_review(T.membership_route_live,state,isolated,next)
        @test !only(journal.active).review.ordinary
        T.close_member_command!(state,isolated)
        @test journal.totals["isolated"]==1
    end
end

@testset "旧观察失效后另收验证，负例祖先撤销必须停用" begin
    T=TddESCat
    (;compiled,reading,groups,open,close)=learner_fixture()
    @test_throws ErrorException T.member_journal(;revision=1)
    @test_throws ErrorException T.member_journal(;review=1,revision=true)
    journal=T.member_journal(;review=1,revision=1)
    service=T.new_member_router(journal)
    key=T.member_series_id(T.member_family(compiled),:effect_condition)
    state=(;membership=journal)
    invalid=Set{String}()
    function settle(i;withdraw=false)
        event=Dict("event_id"=>"e$(i+1)","before_ref"=>"e$i","action"=>Dict("id"=>1),
            "sequence"=>i+1,"completion"=>"confirmed","response_blob"=>"receipt-$i")
        record=Dict{String,Any}("before_ref"=>"e$i")
        T.record_member_decision!(record)
        if withdraw
            push!(invalid,"g3")
            @test_throws ErrorException T.check_member_dispatch!(state,record,i+1,"e$i")
            delete!(invalid,"g3")
        end
        T.check_member_dispatch!(state,record,i+1,"e$i")
        @test_throws ErrorException T.check_member_ticket(record,(;member_observer_version=1,member_review_version=1))
        withdraw && push!(invalid,"g3")
        T.with_member_review(()->nothing,state,event,record)
        T.close_member_command!(state,event)
    end
    Base.ScopedValues.with(T.MEMBER_ROUTER=>service) do
        T.bind_member_journal!(groups,invalid)
        for i in 1:2
            open(i)
            @test T.relation_truth(compiled,reading(i),4;caller=:effect_condition).verdict==T.proven
            if i==2
                sample=only(journal.pending)
                @test sample.input.input_size==sample.price.input_size==3
                @test sample.price.observe_ns>=sample.input.profile_ns>0
            end
            settle(i)
        end
        # Only this transition test controls prices. The actual reader,
        # pairing and read-only production traces have separate checks.
        for i in 3:8
            open(i)
            record=journal.series[key]
            fields=(false,false,true,false,false)
            variables=(;input_size=i<5 ? 1 : 3)
            input=(;id=key,event="e$i",group="g$i",order=i,fields,phase=record.phase,variables...,profile_ns=1)
            r=T.member_sample(record.family,only(journal.seed).program.definition,input.event,input.group,
                fields,i<5 ? 10 : 100,50,2;order=i)
            push!(journal.pending,(;kind="paired",input,price=merge(r,(;variables...,fields_ns=1,route_ns=1))))
            settle(i)
            @test isempty(service.permits)
            if i==6
                updated=journal.series[key]
                @test updated.phase=="validation" && isempty(updated.validation)
                @test updated.program.fields==("rows_at_most_1",) && length(updated.discovery)==4
                @test journal.totals["revised"]==1 && length(updated.revisions)==1
                @test isempty(T.new_member_router(roundtrip_member(journal)).permits)
            end
        end
        @test journal.series[key].phase=="ready"
        @test length(T.new_member_router(roundtrip_member(journal)).permits)==1
        forged=roundtrip_member(journal)
        x=forged.series[key]
        forged.series[key]=merge(x,(;revisions=(merge(only(x.revisions),(;reason="repeated_miss")),)))
        @test_throws ErrorException T.new_member_router(forged)
        open(9)
        @test length(service.permits)==1
        logs=NamedTuple[]
        Base.ScopedValues.with(T.RELATION_REQUEST_TRACE=>logs) do
            @test T.relation_truth(compiled,reading(9),4;caller=:effect_condition).verdict==T.proven
            @test last(logs).route==:demand && last(logs).work.handler.values==(false,)
        end
        settle(9;withdraw=true)
        @test isempty(service.permits) && journal.series[key].reason=="origin_withdrawn"
        @test isempty(T.new_member_router(roundtrip_member(journal)).permits)
    end
end
