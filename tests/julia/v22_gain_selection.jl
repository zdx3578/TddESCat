using Test, Random
include(joinpath(@__DIR__,"../../julia/TddESCat/src/AdjacentEffects.jl"))
const Effects=AdjacentEffects
include(joinpath(@__DIR__,"../bench/v22_test_kernel.jl"))
with_test_kernel(only(ARGS)) do worker
    @testset "消费已核验的生成方法" begin
        rng=MersenneTwister(222)
        learning=Effects.QuotientLearning(worker)
        for n in 2:32, trial in 1:6
            group=rand(rng,1:5,n)
            group[2]=group[1]
            answer=rand(rng,1:4,n)
            answer[1:2]=[1,2]
            cols=[rand(rng,0:5,n) for i in 1:trial]
            for col in cols
                col[1:2]=[0,3]
            end
            push!(cols,7 .-first(cols))
            expected=[count(group[i]==group[j] && answer[i]!=answer[j] && col[i]!=col[j]
                            for i in 1:n for j in 1:i-1) for col in cols]
            top=findall(==(maximum(expected)),expected)
            @test Effects.separating_reads(learning,group,cols,answer)==top
            @test Effects.separating_reads(nothing,group,cols,answer)==top
        end
        @test Effects.separating_reads(learning,fill(1,12),[1:12,mod.(1:12,2),12:-1:1],1:12)==[1,3]
        @test learning.counts[:gain_requests]==learning.counts[:gain_schedule_requests]>0
        @test learning.counts[:gain_restricted_uses]>0
        @test learning.counts[:gain_restricted_histograms]>0
        @test learning.counts[:gain_reused_columns]>0
        @test learning.counts[:gain_guard_visits]>0
        @test learning.counts[:gain_nodes_built]<learning.counts[:gain_nodes_planned]
        @test learning.counts[:gain_nodes_built]+learning.counts[:gain_restricted_histograms]==
            learning.counts[:gain_histograms]
        @test learning.counts[:gain_pair_uses]>0
        @test learning.counts[:gain_pair_fallbacks]>0
        @test learning.counts[:gain_pair_uses]+learning.counts[:gain_pair_fallbacks]+
            learning.counts[:gain_restricted_uses]==learning.counts[:gain_requests]
        @test learning.counts[:gain_pair_rows]>learning.counts[:gain_requests]
        @test learning.counts[:gain_pair_tests]>=learning.counts[:gain_pair_uses]
        @test learning.counts[:gain_pair_comparisons]>0
        @test learning.counts[:gain_row_visits]>0
        @test learning.counts[:gain_definitions]>learning.counts[:gain_partitions]
        @test learning.counts[:gain_histograms]<4*learning.counts[:gain_definitions]
        @test_throws ArgumentError Effects.separating_reads(learning,[1],[[1,2]],[1])
        @test_throws ArgumentError Effects.separating_reads(learning,[1],[[1]],Int[])
        println(learning.counts)
    end
end
