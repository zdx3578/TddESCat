module IntegerInductionTests
using TddESCat,Test,Random
const T=TddESCat
const N=T.NativeActionCategory

function train()
    f=T.ScalarFrontier()
    for (e,x,y,z) in [("first",4,6,2),("next",5,4,-1)]
        T.observe_numeric!(f,e,x,y,(;slots=Dict("peer"=>z),features=Dict("phase"=>1)))
    end
    for amount in (1,0,54,3,76)
        T.advance_numeric!(f,amount)
    end
    # Only the previous public readings are eligible for rebinding.
    T.observe_numeric!(f,"new",3,10,(;slots=Dict("other"=>7,"peer"=>2),features=Dict("phase"=>2)))
    T.advance_numeric!(f,34)
    (;f.terms,f.slots,f.claims,f.work,f.cursor,f.grammar_cursor)
end
reference=train()
N.with_backend(N.contract()) do
    worker=N.CHANNEL[]
    @testset "实际语法先按对角线去重，同一占位符按当前发前读数重绑" begin
        rng=MersenneTwister(5801)
        for _ in 1:90
            empty!(worker.scalar_templates)
            cursor=big(rand(rng,0:1000))
            work=rand(rng,1:90)
            expected=Set(last(T.scalar_children(cursor+i)) for i in 0:work-1)
            start=worker.kernel.sequence
            T.prepare_scalar_slice!(worker,cursor,work)
            @test Set(keys(worker.scalar_templates))==expected
            @test worker.kernel.sequence==start+1
            T.prepare_scalar_slice!(worker,cursor,work)
            @test worker.kernel.sequence==start+1
        end
        empty!(worker.scalar_templates)
        units=BigInt[0:1024;big(2)^170;big(3)^88]
        T.compile_scalar_templates!(worker,units)
        calls=worker.kernel.sequence
        for u in units,slots in (String[],["first"],["a","b","c","d"])
            @test T.scalar_template(worker,u,slots)==T.scalar_template(nothing,u,slots)
        end
        @test worker.kernel.sequence==calls
        @test train()==reference
        @test train()==reference
        @test worker.kernel.sequence==calls
        # After-only variables remain unresolved even if they explain the label.
        invented=T.ScalarProgram(0,("after",))
        row=(;before=4,after=6,state=(;slots=Dict("peer"=>2),features=Dict()))
        @test T.numeric_verdict(invented,(),row)==:unresolved
        bound=T.ScalarProgram(T.scalar_binary(3,big(0),big(0)),("","peer"))
        @test T.numeric_verdict(bound,(),row)==:positive
        @test T.scalar_value(bound,10,Dict("peer"=>3))==13
        @test T.numeric_verdict(bound,(),merge(row,(;after=8)))==:counterexample
        @test isnothing(T.scalar_value(bound,10,Dict()))
    end
end
end
