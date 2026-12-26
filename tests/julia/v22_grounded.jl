module GroundedTests
using TddESCat, Test
const T=TddESCat
const N=T.NativeActionCategory

function trial(drop)
    g=T.DependencyIndex()
    register=(name,paths)->T.register_consumer!(g,name,(;kind=:evidence,proof_paths=paths);reads=["version"])
    register("claim",[["left"],["right"]])
    register("child",[["claim"]])
    register("claim",[["left"],["child"],["right"]])
    T.track_reads!(g,"command",["claim","child"])
    T.track_reads!(g,"outside",["other"])
    prefix=T.pack_cognition(g)
    result=T.revalidate_consumers!(g;withdrawn=drop)
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(prefix)))
    @test T.revalidate_consumers!(restored;withdrawn=drop)==result
    @test restored.invalid==g.invalid && "outside" ∉ g.invalid
    (;result,g.invalid)
end

@testset "独立外根、必需条件、撤证与同一证据重建" begin
    drops=(["left"],["right"],["right","left"],["version"],["version","right"])
    @test isnothing(N.CHANNEL[])
    frozen=map(trial,drops)
    @test "claim" ∉ frozen[1].invalid && "command" ∉ frozen[2].invalid
    @test all(t->all(in(t.invalid),("claim","child","command")),frozen[3:end])
    N.with_backend(N.contract()) do
        w=N.CHANNEL[].kernel
        previous=w.sequence
        live=map(trial,drops)
        @test w.sequence>previous && live==frozen
        for file in ("v21_order_invalidation.jl","v21_dependency_reproof.jl","v21_control_service.jl")
            Base.include(Module(),joinpath(@__DIR__,file))
        end
    end
    @test isnothing(N.CHANNEL[])
end
end
