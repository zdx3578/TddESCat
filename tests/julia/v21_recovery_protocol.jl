using Test,TddESCat

@testset "在线及恢复检查点保留同一诊断、方法和发布合同" begin
    T=TddESCat
    for frozen in (false,true)
        session=Dict{String,Any}("frozen"=>frozen,"unified_cognition_version"=>1,
            "self_diagnosis_version"=>3,"preservation_feedback_version"=>1,
            "method_pair_version"=>T.METHOD_PAIR_VERSION,"generator_lineage_version"=>T.GENERATOR_LINEAGE_VERSION,
            "cover_modifier_version"=>T.COVER_MODIFIER_VERSION,"recursive_discovery_version"=>7,
            "window_effect_reference_version"=>1)
        p=T.cognitive_run_protocol(session,frozen)
        state=(;unified_cognition_version=1,generator=Dict{String,String}(),pending=["q"])
        jobs=(;inflight="source")
        original=T.cognitive_run_record(p,state,jobs,nothing,nothing;diagnosis_final=true)
        @test p.enforce_ordinary_closure===!frozen
        @test T.checked_recovery_protocol(session,original,frozen)===p
        @test_throws ErrorException T.checked_recovery_protocol(session,original,!frozen)
        for key in keys(session)
            @test_throws ErrorException T.checked_recovery_protocol(delete!(copy(session),key),original,frozen)
        end
        for key in (keys(p)...,:diagnosis_final,:intervention)
            partial=Base.structdiff(original,NamedTuple{(key,)}((nothing,)))
            @test_throws ErrorException T.checked_recovery_protocol(session,partial,frozen)
        end
        for task in ("intervention","settlement","maintenance","reset")
            work=task=="intervention" ? (;stage=:event_fit) : nothing
            run=T.cognitive_run_record(p,state,jobs,nothing,work;recovery=task)
            @test T.checked_recovery_protocol(session,run,frozen)===p
            @test run.state===original.state && run.jobs===original.jobs && run.intervention===work
            @test !run.diagnosis_final && run.recovery==task
        end
        mktempdir() do root
            T.with_run(joinpath(root,"restore")) do store
                blob(previous)=T.write_blob(store,codeunits(T.JSON.json((previous_record=previous,))))
                cursor=blob(nothing)
                state.generator["cursor"]=cursor
                head=blob(cursor)
                manifest=Dict("self_diagnosis"=>Dict("record"=>head))
                @test isnothing(T.verify_recovery_cursor(store,manifest,original))
                @test_throws ErrorException T.verify_recovery_cursor(store,Dict(),original)
                state.generator["cursor"]=repeat("a",64)
                @test_throws ErrorException T.verify_recovery_cursor(store,manifest,original)
            end
        end
    end
end
