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

@testset "用原会话重建数值搜索的读者、工作和缓存边界" begin
    T=TddESCat
    session=Dict{String,Any}("numeric_guard_cover_version"=>1,"count_expression_reads_version"=>1,
        "numeric_relevance_version"=>1,"numeric_role_demand_version"=>1,"count_branch_demand_version"=>1,
        "meter_activation_version"=>3,"count_guard_plan_version"=>1,"count_partition_version"=>1,
        "count_plan_version"=>1,"count_pair_version"=>T.COUNT_PAIR_VERSION,"typed_output_revalidation_version"=>2,
        "joint_count_reads_version"=>1,"count_dependency_version"=>2,"session_execution_version"=>1,
        "guard_attribution_version"=>1,"guard_repair_cover_version"=>1)
    function sample()
        f=T.ScalarFrontier()
        T.observe_numeric!(f,"e",7,6,(;slots=Dict("r"=>0),features=Dict("width"=>1,"length"=>59,"value"=>-18)))
        return f
    end
    @test length(sample().literals)==3
    function use_context()
        @test isnothing(T.OPERATION_RECEIPTS[])
        @test T.NUMERIC_RELEVANCE[] && T.COUNT_EXPRESSION_READS[] && T.NUMERIC_ROLE_DEMAND[]
        @test T.COUNT_BRANCH_DEMAND[] && T.COUNT_GUARD_PLAN[] && T.COUNT_PARTITION[]
        @test T.NUMERIC_GUARD_COVER[] && T.GUARD_ATTRIBUTION[] && T.GUARD_REPAIR_COVER[]
        @test T.JOINT_COUNT_READS_VERSION[]==1 && T.REVALIDATE_TYPED_OUTPUT_HEAD[]
        @test isempty(T.NUMERIC_TRIAL_PROJECTIONS[])
        T.NUMERIC_TRIAL_PROJECTIONS[]["sample"]=1
        return sample(),T.EFFECT_DEFINITION_MEMO[]
    end
    a,m=T.with_session_learning(use_context,session,false)
    b,n=T.with_session_learning(use_context,session,false)
    @test isempty(a.literals) && isempty(b.literals)
    @test T.numeric_meaning(T.advanced_numeric_frontier(a,40))==T.numeric_meaning(T.advanced_numeric_frontier(b,40))
    @test m!==n
    @test !T.NUMERIC_RELEVANCE[] && isnothing(T.NUMERIC_TRIAL_PROJECTIONS[])
    @test_throws ErrorException T.with_session_learning(()->error("halt"),session,false)
    @test !T.NUMERIC_GUARD_COVER[] && isnothing(T.EFFECT_DEFINITION_MEMO[])
    @test_throws ErrorException T.with_session_learning(sample,merge(session,Dict("numeric_relevance_version"=>0)),false)
    p=T.cognitive_run_protocol(session,false)
    state=(;generator=Dict{String,String}())
    run=T.cognitive_run_record(p,state,nothing,nothing,nothing)
    @test T.checked_recovery_protocol(session,run,false)==p
    @test_throws ErrorException T.checked_recovery_protocol(merge(session,Dict("guard_attribution_version"=>0)),run,false)
end
