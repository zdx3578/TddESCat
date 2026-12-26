using TddESCat, Test
TddESCat.NativeActionCategory.with_backend(TddESCat.NativeActionCategory.contract()) do
    Base.include(Main,joinpath(@__DIR__,"v22_operational_round.jl"))
    w=TddESCat.NativeActionCategory.CHANNEL[]
    @test w.kernel.sequence>0
end
