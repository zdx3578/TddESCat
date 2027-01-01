module TestDirectionPrefixes
using TddESCat, Test
include("../bench/v22_directional_prefixes.jl")
const N=TddESCat.NativeActionCategory

@testset "逐笔冻结、同答异程序、两个方向在六份公开档案中独立复核" begin
    r=N.with_backend(N.contract()) do
        DirectionPrefixes.regime(N.CHANNEL[])
    end
    println(r)
    @test (r.started,r.unique_keys,r.missing,r.training,r.tail)==(1026,690,6,4,681)
    @test r.partitions==[(4,57,2,36),(6,73,4,9),(11,75,9,8),(25,97,21,8)]
    @test (r.correct,r.distinct,r.disagreements)==(343,343,181)
    @test r.edits==Dict(28=>7,29=>129)
    first_check,split=r.pilot_log
    @test first_check.event=="final/8" && allequal(first_check.forecasts) && isempty(first_check.revoked)
    @test first_check.goal==:impossible_in_family && first_check.excluded==9
    @test split.event=="final/11" && split.actual==28 && split.readings==1
    @test split.goal==:possible_only && split.support==8 && split.excluded==1
    @test all(r->r.goal==:unknown && r.open==9,r.disabled_log)
    @test sort(split.forecasts)==[fill(28,8);29]
    @test only(split.revoked)==(;atom=(1,"column",63),necessary=true,sufficient=false,last_sufficient=:untriggered)
    @test all(e->isempty(e.forecasts) && e.votes==0 && e.readings==1,r.disabled_log)
    @test last(r.disabled_log).revoked==split.revoked && last(r.disabled_log).event==split.event
    @test r.generated==5760
    @test r.sizes==[6=>436,7=>294,8=>241,9=>115,10=>94,11=>24]
    @test r.progression==[[4,6,12,14],[4,12],[12]]
    @test r.contrasts.row.counts==(186,0,0,500)
    @test r.contrasts.col.counts==(0,0,186,500)
    @test r.contrasts.col.first_necessary=="final/11" && isempty(r.contrasts.col.first_sufficient)
    @test r.contrasts.tests==Dict("without_row"=>168,"without_group"=>158,"outside"=>332)
    @test r.states==Dict((:refuted,:refuted)=>355,(:unrefuted,:refuted)=>53,(:refuted,:unrefuted)=>8,
        (:refuted,:untested)=>4,(:unrefuted,:unrefuted)=>16)
    @test r.results==Dict(28=>(681,0,0),29=>(577,0,104))
    @test r.native==(programs=436,images=6,instances=436*686)
end
end
