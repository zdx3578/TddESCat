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
