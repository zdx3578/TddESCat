using Test,TddESCat

@testset "同源包含证据只在当前事务付费，区分比较与采用" begin
    T=TddESCat
    frame=UInt8[1 1 2; 1 0 2; 3 2 2]
    one=first(T.color_components(frame,4).groups)
    binding=T.MotionBinding(one,T.anchor(one))
    read(i)=T.observed_relation_context(frame,binding,"e$i")
    sig=Dict{String,Any}("schema_version"=>3,"sorts"=>Dict{String,Any}[],"operators"=>Dict{String,Any}[])
    pattern=T.relation_condition!(sig,4,nothing;neighbor_count=1)
    query=T.prepare_relation_query(pattern.term,sig;slots=["SceneBefore"])
    groups=Dict{String,Union{Nothing,String}}("e$i"=>"g$i" for i in 1:6)
    journal=T.member_journal(;review=1,revision=1)
    service=T.new_member_router(journal)
    host=service.learning
    Base.ScopedValues.with(T.MEMBER_ROUTER=>service,T.COMPONENT_KEY_PROOFS=>true) do
        @test T.bind_member_journal!(groups,Set{String}())===journal
        @test !haskey(read(1).context.count_workspace,:component_keys)
        for i in 1:3
            before="e$i"
            T.open_member_command!((;event=Dict("event_id"=>before,"sequence"=>i)),i+1)
            observed=read(i)
            @test haskey(observed.context.count_workspace,:component_keys)==(i!=1)
            @test get(host.counters,"component_issued",0)==(i==1 ? 0 : 2)
            @test get(host.counters,"component_issue_ns",0)>0 ? i>1 : i==1
            if i==3
                # Drop the old table identity, keep the data and meaning.
                e=observed.context
                e.atoms["adjacent-4"]=deepcopy(e.atoms["adjacent-4"])
            end
            @test T.relation_truth(query,observed,4;caller=:effect_condition).verdict!=T.unknown_truth
            @test get(host.counters,"component_trial_calls",0)==Int(i!=1)
            @test get(host.counters,"component_trial_inclusions",0)==Int(i==2)
            @test (get(host.counters,"component_trial_key_rows",0)>0)==(i==3)
            @test !haskey(host.counters,"component_served_calls")
            dispatch=Dict{String,Any}("before_ref"=>before)
            T.record_member_decision!(dispatch)
            d=dispatch["member_observer"]
            @test !haskey(read(i).context.count_workspace,:component_keys)
            @test d.counters==host.counters
            event=Dict("event_id"=>"e$(i+1)","before_ref"=>before,"action"=>Dict("id"=>1),
                "sequence"=>i+1,"completion"=>"confirmed","response_blob"=>"r$i")
            state=(;membership=journal)
            T.with_member_review(state,event,dispatch) do
                @test haskey(read(i).context.count_workspace,:component_keys)==(i!=1)
            end
            @test get(only(journal.active).review.counters,"component_issued",0)==(i==1 ? 0 : 4)
            @test get(d.counters,"component_issued",0)==(i==1 ? 0 : 2)
            T.close_member_command!(state,event)
        end
        @test journal.totals["component_issued"]==8
        @test journal.totals["component_trial_calls"]==2
        @test journal.totals["component_trial_inclusions"]==1
        @test !T.membership_route_live()
        @test !haskey(read(3).context.count_workspace,:component_keys)
        # Exercise the physical counters with the same authorized input
        # without adding a control decision to the paid record.
        other=T.new_member_router(T.member_journal())
        work=(;counts=(;domain_rows=0,key_rows=0,inclusions=1,rechecks=0,open=0))
        @test isnothing(T.count_member_keys!(other,nothing,true))
        @test T.count_member_keys!(other,work,true)==(;ordinal=1,work.counts)
        @test T.count_member_keys!(other,work,true).ordinal==2
        @test other.learning.counters["component_served_inclusions"]==2
        @test !haskey(other.learning.counters,"component_trial_calls")
    end
end
