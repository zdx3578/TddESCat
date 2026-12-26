module V22NodeConsumers
using Test, TddESCat, Random
const T=TddESCat
const N=T.NativeActionCategory
function issue()
    t=T.ScopedReuse{Int,Int}(:method_cover,1)
    run(k;kw...)=T.reuse_value!(() -> k^2,t,k;kw...)
    run(1)
    run(2)
    run(2;mode=:verify)
    run(1;mode=:observe)
    run(2)
    run(1;licensed=false)
    run(3;bound=false)
    run(1;binding=2)
    run(1)
    close(t)
end
@testset "在作用域内逐消费者复算纯结点" begin
    N.with_backend(N.contract()) do
        mktempdir() do dir
            trace=T.ExecutionTrace(T.RunStore(dir))
            Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
                T.execution_stage!("startup")
                issue();issue()
                work=trace.reuse[:method_cover]
                proof=T.producer_witness(work)
                @test proof.patterns==[[0,0,9,6,8,7,1,-1,0,4]]
                @test proof.runs==[(1,2)]
                @test proof.native==[[2,9,3,2,1,1,1,1,1,2,5,3,3]]
                T.execution_stage!("ranking")
                @test isempty(trace.reuse)
                issue()
                T.execution_stage!("closed")
            end
            events=T.parse_json.(readlines(trace.path))
            @test isempty(events[1]["reuse_nodes"])
            @test events[2]["reuse"]["method_cover"]["requests"]==18
            @test events[2]["reuse_nodes"]["method_cover"]["runs"]==[[1,2]]
            @test events[3]["reuse_nodes"]["method_cover"]["runs"]==[[1,1]]
        end
        worker=N.CHANNEL[]
        for bad in ([4],[1,4],[0,8],[0,-1,4],[0,4,8],[2],[3],[-3])
            @test only(T.native_node_rows(worker,[bad]))==zeros(Int,13)
        end
        rng=MersenneTwister(601)
        for _ in 1:80
            inputs=rand(rng,1:12,rand(rng,1:120))
            firsts=Dict{Int,Int}()
            edges=Int[]
            for (k,v) in enumerate(inputs)
                push!(edges,haskey(firsts,v) ? 4firsts[v] : 0)
                get!(firsts,v,k)
            end
            v=only(T.native_node_rows(worker,[edges]))
            @test v[3]==length(unique(inputs))
            @test v[4]==length(inputs)-length(firsts)
            @test v[13]==count(k->count(==(k),inputs)>1,keys(firsts))
            @test v[12]==(v[4]==0 ? 0 : maximum(k->count(==(k),inputs),keys(firsts)))
        end
    end
end
end
