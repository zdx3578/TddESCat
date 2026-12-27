using Test
include(joinpath(@__DIR__,"../../julia/TddESCat/src/AdjacentEffects.jl"))
const Effects=AdjacentEffects
include(joinpath(@__DIR__,"../bench/v22_test_kernel.jl"))
const A=Effects

function verify_joint(worker)
    physical=Dict{Vector{Vector{Int}},NamedTuple}()
    ask(access,answers)=A.goal_fiber(access,answers;worker,resolve=physical)
    meet=ask([true,true],[[1,-1],[1,1]])
    @test meet.selected==[2] && isempty(meet.unknown) && isempty(meet.core)
    @test ask([false,true],[[1,1],[1,0]]).unknown==[2]
    @test ask([true,false],[[1,0],[1,1]]).selected==[]
    @test ask([false,false],[[1,1],[1,1]]).core==[]
    separated=ask([true,true],[[1,-1,1],[-1,1,-1]])
    @test isempty(separated.selected) && isempty(separated.unknown)
    @test separated.core==[1,2]
    triple=ask(trues(4),[[-1,1,1],[1,-1,1],[1,1,-1],[0,0,-1]])
    @test triple.core==[1,2,3] && isempty(triple.unknown)
    missing=ask(trues(4),[[-1,1,1],[1,-1,1],[1,1,-1],[0,1,1]])
    @test isempty(missing.selected) && missing.unknown==[4] && isempty(missing.core)
    size=length(physical)
    @test ask(trues(4),[[-1,1,1,1],[1,-1,1,1],[1,1,-1,-1],[0,1,1,1]]).unknown==[4]
    @test length(physical)==size
    rows=[i==42 ? [1,1] : i==29 ? [0,1] : [-1,1] for i in 1:67]
    whole=ask(trues(67),rows)
    @test whole.selected==[42] && whole.unknown==[29]
    @test_throws ArgumentError ask([true],[[2]])
    @test_throws ArgumentError ask([true],[[true]])
    @test_throws ArgumentError A.goal_fiber([true],[[1]];worker=nothing,resolve=physical)
    # All six mixed demands and all noisy/unknown observations are
    # independently reconstructed. The memo can share only pure matrices.
    counts=zeros(Int,4)
    for targets in Iterators.product(fill((0,1),3)...)
        all(==(first(targets)),targets) && continue
        for data in Iterators.product(fill((-1,0,1),6)...)
            values=[data[1:3],data[4:6]]
            answers=[[v==-1 ? 0 : v==t ? 1 : -1 for (v,t) in zip(row,targets)] for row in values]
            for access in Iterators.product((false,true),(false,true))
                active=findall(identity,collect(access))
                actual=ask(collect(access),answers)
                hits=filter(i->values[i]==targets,active)
                undecided=filter(i->-1 in values[i] && all(x==-1 || x==t for (x,t) in zip(values[i],targets)),active)
                @test actual.selected==hits && actual.unknown==undecided
                if isempty(hits) && isempty(undecided) && !isempty(active)
                    @test all(any(answers[i][k]<0 for k in actual.core) for i in active)
                    @test all(any(all(j==k || answers[i][j]>=0 for j in actual.core) for i in active) for k in actual.core)
                else
                    @test isempty(actual.core)
                end
                marginal=all(any(values[i][k]==targets[k] for i in active) for k in 1:3)
                simplified=any(all(targets[k]==0 || values[i][k]==1 for k in 1:3) for i in active)
                counts .+= [1,!isempty(hits),marginal && isempty(hits),simplified && isempty(hits)]
            end
        end
    end
    @test counts==[17496,642,432,2976]
    @test worker.traffic[findfirst(==("preimage"),A.ACTION_OPERATIONS)][1]==length(physical)
    println("goal checks ",counts," distinct native matrices ",length(physical))
end

with_test_kernel(only(ARGS)) do worker
    @testset "混合目标按同一命令取交，保留未知和极小冲突" begin
        verify_joint(worker)
    end
end
