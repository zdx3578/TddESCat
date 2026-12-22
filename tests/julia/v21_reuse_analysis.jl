using Test, TddESCat

@testset "相同键、范围、复查义务和撤证区分，未知结果安全复用" begin
    T=TddESCat
    c=T.ScopedReuse{Int,Union{Nothing,Int}}(:probe,:old)
    attempts=Int[]
    run(k,v;kw...)=T.reuse_value!(() -> (push!(attempts,k);v),c,k;kw...)
    @test isnothing(run(1,nothing)) && isnothing(run(1,0))
    @test run(2,7)==run(2,7;mode=:verify)==run(2,7;mode=:observe)==7
    @test run(2,8;licensed=false)==8
    @test run(2,9;bound=false)==9
    @test run(2,12;binding=:new)==12 && run(2,13;binding=:old)==13
    @test attempts==[1,2,2,2,2,2,2,2]
    summary=T.reuse_summary(c.work)
    @test (summary.requests,summary.first,summary.same,summary.eligible)==(9,4,4,3)
    @test (summary.reused,summary.compared,summary.declined,summary.unlicensed,summary.unbound)==(1,1,1,1,1)
    @test summary.executions==length(attempts) && summary.invalidations==2
    @test summary.largest==(scope=1,source=3,last_use=6,uses=4)
    @test_throws ErrorException run(2,11;mode=:verify)
    @test isempty(c.values) && run(2,11)==11
    @test_throws ArgumentError run(2,11;mode=:bogus)
    @test fetch(@async try run(1,1) catch e; e isa ErrorException end)
    close(c)
    @test_throws ErrorException run(2,11)
end

@testset "数值算式与方法损失矩阵各自共享，守卫和候选仍逐个检查" begin
    T=TddESCat
    trace=T.ExecutionTrace("","a",ReentrantLock(),"","",0,0,Dict(),Dict())
    Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
        f=T.ScalarFrontier()
        push!(f.order,"training")
        f.rows["training"]=(;reads=["training"])
        term=T.ScalarProgram(0)
        for guard in ((),(("feature",1),),(("missing",1),))
            f.claims[term,guard]=(;answers=Dict("training"=>:positive))
        end
        state=(slots=Dict{String,Int}(),features=Dict("feature"=>1))
        for x in (3,5)
            images=T.numeric_images(f,state,x)
            @test length(images)==3 && all(i->i.value==x,images)
            @test count(i->i.applicable==T.unknown_truth,images)==1
            @test images[1].reads!==images[2].reads
        end
        numeric=T.reuse_summary(trace.reuse[:numeric_term])
        @test numeric.requests==trace.counters["numeric_read_requests"]==6
        @test (numeric.scopes,numeric.first,numeric.reused,numeric.largest.uses)==(2,2,4,3)
        checks=Ref(0)
        proof=T.generate_cover_program(T.base_cover_search(),[(;key=2)],[(;options=[1])],["a"]) do _
            checks[]+=1
            false
        end
        method=T.reuse_summary(trace.reuse[:method_cover])
        @test proof.status==:unresolved && checks[]==length(proof.paths)==method.requests
        @test method.reused==count(p->p.reused,proof.paths)>0
        @test method.first==proof.executions && method.scopes==1
    end
end

@testset "复用记录由实际完成阶段消费，下一段无残留" begin
    T=TddESCat
    mktempdir() do dir
        trace=T.ExecutionTrace(T.RunStore(dir))
        Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
            T.execution_stage!("startup")
            trace.command="c000000021"
            trace.before="e-demo-c000000020"
            T.execution_stage!("programs")
            # This fixture tests a single close irrespective of compilation time.
            trace.program.next=typemax(UInt64)
            k=T.OnlineKnowledge()
            frame=zeros(UInt8,4,5)
            frame[2,2]=3
            history=Int[]
            obs=T.PublicObservation("game","guid",[frame],"NOT_FINISHED",0,1,Dict("id"=>0),[1,2],false)
            cursor=(;next_step=1,program=(;steps=NamedTuple[]))
            root=T.ProgramRankingRoot()
            rank()=T.program_ranking(root,k,obs,history,cursor,0,(),nothing,(;),nothing)
            @test rank()===rank()
            close(root)
            for n in (1,4,2)
                table=T.ScopedReuse{Int,Int}(:numeric_term)
                for _ in 1:n
                    @test T.reuse_value!(() -> n,table,1)==n
                end
                close(table)
            end
            T.generate_cover_program(_->false,T.base_cover_search(),[(;x=2)],[(;xs=[1])],["a"])
            T.execution_stage!("arbitration")
            T.execution_stage!("closed")
        end
        rows=T.parse_json.(readlines(trace.path))
        @test all(r->isempty(r["reuse"]),rows[[1,2,4]])
        @test rows[3]["counters"]["numeric_read_requests"]==7
        @test rows[3]["reuse"]["numeric_term"]["largest"]==Dict("source"=>1,"scope"=>2,"uses"=>4,"last_use"=>4)
        @test rows[3]["reuse"]["program_root"]["reused"]==1
        @test rows[3]["reuse"]["guard_components"]["first"]==1
        @test rows[3]["reuse"]["method_cover"]["reused"]>0
        if haskey(ENV,"TDDE_REUSE_CASES")
            cp(trace.path,ENV["TDDE_REUSE_CASES"])
        end
    end
end

@testset "长推演在数值批次完成后分段报告，不截断推演也不重复计量" begin
    T=TddESCat
    clock=T.ProgramInterval(current_task(),UInt64(10),UInt64(15))
    @test !T.program_sample_due!(clock,UInt64(14))
    @test T.program_sample_due!(clock,UInt64(16)) && clock.next==22
    @test !fetch(@async T.program_sample_due!(clock,UInt64(24)))
    @test T.program_sample_due!(clock,UInt64(22)) && clock.next==34
    mktempdir() do dir
        t=T.ExecutionTrace(T.RunStore(dir))
        Base.ScopedValues.with(T.ACTIVE_EXECUTION=>t) do
            T.execution_stage!("startup")
            @test_throws ErrorException T.execution_stage!("programs";sample=true)
            for stage in ("observation","ranking","spatial","programs")
                T.execution_stage!(stage)
            end
            # Synthesize an earlier start in the test trace only.
            t.program.start-=UInt64(10^9)
            t.program.next=t.program.start
            for key in (1,2)
                table=T.ScopedReuse{Int,Int}(:numeric_term)
                T.reuse_value!(() -> 3,table,key)
                close(table)
            end
            T.execution_stage!("arbitration")
            @test isnothing(t.program)
        end
        rows=T.parse_json.(readlines(t.path))
        progress=filter(r->haskey(r,"program_sample"),rows)
        @test !isempty(progress) && all(r->r["stage"]=="programs",progress)
        @test sum(get(row["counters"],"numeric_read_requests",0) for row in rows)==2
        @test sum(get(get(row["reuse"],"numeric_term",Dict()),"requests",0) for row in rows)==2
    end
end

@testset "同一画面由候选和守卫共享分量，排序不改像素归属，补算不能借用关闭的作用域" begin
    T=TddESCat
    f=UInt8[1 1 1 1 1;1 4 1 4 1;1 1 1 1 1;1 2 2 2 1]
    obs=T.PublicObservation("game","guid",[f],"NOT_FINISHED",0,1,Dict("id"=>0),[2,6,1],false)
    scope=T.GuardPartition(:guard_components,f)
    ref=T.public_action_candidates(obs,10;object_probes=true)
    ranked=T.public_action_candidates(obs,10;object_probes=true,partition=scope)
    @test ref==ranked
    parts=T.guard_partition(f,scope)
    @test parts==T.color_components(f)
    @test parts.groups!=ranked.groups
    for group in parts.groups
        at=T.anchor(group)
        shape=T.position_offsets(group)
        for pigment in UInt8[1,2,4]
            for p in (T.ComponentColor(at,shape,pigment),T.RelativeComponentColor((0,0),shape,pigment))
                eval_with(c)=T.evaluate_predicate(p,f,(;anchor=at),(1,0),Int[],c,())
                @test eval_with(scope)==eval_with(nothing)==eval_with(parts)
            end
        end
    end
    @test_throws ErrorException T.guard_partition(copy(f),scope)
    close(scope)
    stats=T.reuse_summary(scope.work)
    @test (stats.first,stats.reused,stats.executions)==(1,1+6*length(parts.groups),1)
    @test_throws ErrorException T.guard_partition(f,scope)
    f[2,2]=1
    other=T.GuardPartition(:guard_components,f)
    @test T.guard_partition(f,other)!=parts
    close(other)
    # The returned callable may outlive the shared partition.
    view=T.ranked_public_actions(T.OnlineKnowledge(),obs,Int[],Dict{T.ConcreteAction,Int}(),10)
    @test [view.evaluate_action(x.action).rank for x in view.ranked]==[x.rank for x in view.ranked]
end
