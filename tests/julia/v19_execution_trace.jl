using Test,TddESCat
@testset "阶段计量和数值单值约束不共享资格" begin
    t=TddESCat
    @test isnothing(t.positive_numeric_guard([("x",0),("x",1)],3))
    @test t.positive_numeric_guard([("x",0),("x",0),("y",1)],7)==(("x",0),("y",1))
    mktempdir() do dir
        trace=t.ExecutionTrace(t.RunStore(dir))
        Base.ScopedValues.with(t.ACTIVE_EXECUTION=>trace,t.NUMERIC_RELEVANCE=>true) do
            t.execution_stage!("startup")
            for (id,elapsed) in enumerate((0,true,4,nothing,-1,typemax(UInt64),typemax(Int)))
                t.bridge_work!(trace,"worker","op","completed",id,fill(time_ns(),7),elapsed)
            end
            counts=only(values(trace.calls))
            @test counts["calls"]==7
            @test counts["service_reports"]==2 && counts["service_ns"]==4
            f=t.ScalarFrontier()
            state(x)=(;slots=Dict{String,Int}(),features=Dict("x"=>x))
            t.observe_numeric!(f,"a",0,0,state(0))
            t.observe_numeric!(f,"b",0,1,state(1))
            t.advance_numeric!(f,5)
            @test f.grammar_cursor==5
            term=t.ScalarProgram(4)
            @test f.claims[(term,())].answers==Dict("a"=>:positive,"b"=>:counterexample)
            @test f.claims[(term,())].answers!==f.claims[(t.ScalarProgram(0),())].answers
            @test all(i->i.term!=term,t.numeric_successors(f,state(0),0))
            @test any(i->i.term==term && i.value==2,t.numeric_successors(f,state(0),1))
            t.observe_numeric!(f,"c",1,1,state(0))
            @test f.claims[(term,(("x",0),))].answers["c"]==:counterexample
            @test f.claims[(t.ScalarProgram(0),())].answers["c"]==:positive
            before=copy(f.order)
            t.observe_numeric!(f,"a",0,1,state(3))
            @test f.order==before && ("x",3) in f.literals
            @test f.claims[(term,())].answers["a"]==:counterexample
            t.execution_stage!("closed")
        end
        rows=t.parse_json.(readlines(trace.path))
        @test length(rows)==2 && rows[end]["previous_ns"]==rows[2]["monotonic_ns"]-rows[1]["monotonic_ns"]
        @test rows[end]["counters"]["reopened_uniform_history_terms"]>0
    end
end

@testset "结算阶段逐纳秒对账，异步完成不重复计入当前任务等待" begin
    t=TddESCat
    mktempdir() do dir
        trace=t.ExecutionTrace(t.RunStore(dir))
        Base.ScopedValues.with(t.ACTIVE_EXECUTION=>trace) do
            t.execution_stage!("startup")
            for phases in (t.SETTLEMENT_PHASES, [t.SETTLEMENT_PHASES[i] for i in [1:4;8:length(t.SETTLEMENT_PHASES)]])
                t.execution_stage!("settle_queries")
                marks=UInt64[time_ns()-UInt64(20-i) for i in 1:7]
                t.bridge_work!(trace,"worker","op","completed",1,marks,0)
                @sync @async t.bridge_work!(trace,"worker","op","completed",2,marks,0)
                for name in phases[2:end]
                    t.settlement_phase!(name)
                end
                t.execution_stage!("persist_check")
                row=t.parse_json(last(readlines(trace.path)))
                entries=row["settlement"]["phases"]
                @test row["settlement"]["complete"] && row["settlement_version"]==1
                @test Tuple(p["phase"] for p in entries)==Tuple(phases)
                @test sum(p["wall_ns"] for p in entries)==row["previous_ns"]
                @test sum(p["owner_wait_read_ns"] for p in entries)==marks[5]-marks[4]
                @test only(row["calls"])["counts"]["wait_read"]==2*(marks[5]-marks[4])
                @test all(p->all(v->v isa AbstractString || v>=0,values(p)),entries)
                @test isnothing(trace.settlement)
            end
            t.execution_stage!("settle_queries")
            t.execution_stage!("failed")
            last_row=t.parse_json(last(readlines(trace.path)))
            @test !last_row["settlement"]["complete"]
            @test only(last_row["settlement"]["phases"])["wall_ns"]==last_row["previous_ns"]
            @test isnothing(trace.settlement)
        end
    end
end

@testset "历史帧测量与守卫键只在一次拟合批次内复用" begin
    t=TddESCat
    frame=fill(UInt8(0),5,5)
    reader=t.trial_component_reader()
    first_read=t.trial_measurements(frame,reader)
    @test t.trial_measurements(frame,reader)===first_read
    other=t.trial_measurements(copy(frame),reader)
    @test length(reader.measured)==2 && reader.requests==3
    @test other!==first_read
    predicate=t.component_predicate!(reader.keys,only(first_read.groups))
    @test reader.keys(predicate)==t.predicate_key(predicate)
    again=t.component_predicate!(reader.keys,only(other.groups))
    @test reader.keys(again)==t.predicate_key(predicate)
    @test length(reader.keys.encoded)==1 && reader.keys.requests==2
    @test reader.keys(t.RelativeComponentColor(predicate.at,predicate.offsets,predicate.pigment))!=reader.keys(predicate)
    @test length(reader.keys.encoded)==2
    @test isempty(t.trial_component_reader().measured)
end

@testset "仲裁独立计量，共享编译和等待边界，异常尾段不充作完整" begin
    t=TddESCat
    mktempdir() do dir
        trace=t.ExecutionTrace(t.RunStore(dir))
        Base.ScopedValues.with(t.ACTIVE_EXECUTION=>trace) do
            t.execution_stage!("startup")
            t.execution_stage!("arbitration")
            @test t.OnlineDriver.arbitration_phase! === t.arbitration_phase!
            @test_throws ErrorException t.arbitration_phase!("attachment")
            @sync @async @test_throws ErrorException t.arbitration_phase!("common")
            marks=UInt64[time_ns()-UInt64(20-i) for i in 1:7]
            t.bridge_work!(trace,"worker","op","completed",1,marks,0)
            @sync @async t.bridge_work!(trace,"worker","op","completed",2,marks,0)
            for name in t.ARBITRATION_PHASES[2:end]
                t.OnlineDriver.arbitration_phase!(name)
            end
            t.execution_stage!("prediction")
            rows=t.parse_json.(readlines(trace.path))
            phases=rows[end]["arbitration"]["phases"]
            @test rows[2]["arbitration_version"]==1 && rows[3]["arbitration"]["complete"]
            @test Tuple(p["phase"] for p in phases)==t.ARBITRATION_PHASES
            @test sum(p["wall_ns"] for p in phases)==rows[end]["previous_ns"]
            @test sum(p["owner_wait_read_ns"] for p in phases)==marks[5]-marks[4]
            @test only(rows[end]["calls"])["counts"]["wait_read"]==2*(marks[5]-marks[4])
            @test isnothing(trace.arbitration) && isnothing(trace.settlement)
            t.execution_stage!("arbitration")
            t.execution_stage!("failed")
            last_row=t.parse_json(last(readlines(trace.path)))
            @test !last_row["arbitration"]["complete"]
            @test only(last_row["arbitration"]["phases"])["wall_ns"]==last_row["previous_ns"]
            @test isnothing(trace.arbitration)
        end
    end
end

@testset "跨进程电路计数按整份校验" begin
    t=TddESCat
    trace=t.ExecutionTrace("","worker",ReentrantLock(),"","",0,0,Dict(),Dict())
    sample=Dict(k=>1 for k in t.DESIGN_WORK)
    for (id,report) in enumerate((sample,merge(sample,Dict("draws"=>-1)),
            merge(Dict{String,Any}(sample),Dict("draws"=>true)),Dict(),sample))
        t.bridge_work!(trace,"circuit","query_circuit","completed",id,fill(time_ns(),7),1,report)
    end
    values_=only(values(trace.calls))
    @test values_["design_reports"]==2 && values_["invalid_design_reports"]==3
    @test all(k->values_[k]==2,t.DESIGN_WORK)

    trace=t.ExecutionTrace("","worker",ReentrantLock(),"","",0,0,Dict(),Dict())
    mass=Dict("mass_calls"=>2,"mass_blocks"=>1,"mass_values"=>4,"mass_padding"=>125)
    batch=merge(sample,mass,Dict("circuit_calls"=>2,"evaluated_masses"=>4,"design_bindings"=>4))
    reports=Any[mass,batch,merge(mass,Dict("mass_padding"=>124)),
        merge(mass,Dict("mass_blocks"=>2)),merge(batch,Dict("circuit_calls"=>1)),
        merge(batch,Dict("evaluated_masses"=>3)),merge(mass,Dict("foreign"=>0)),
        merge(Dict{String,Any}(mass),Dict("mass_padding"=>false)),
        merge(mass,Dict("mass_calls"=>typemax(Int)))]
    for (id,report) in enumerate(reports)
        t.bridge_work!(trace,"circuit","query_circuit","completed",id,fill(time_ns(),7),1,report)
    end
    values_=only(values(trace.calls))
    @test values_["design_reports"]==1 && values_["mass_reports"]==2
    @test values_["invalid_design_reports"]==length(reports)-2
    @test all(k->values_[k]==2mass[k],t.MASS_WORK)
    @test all(k->values_[k]==batch[k],t.DESIGN_WORK)
end
