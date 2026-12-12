using Test, TddESCat

@testset "Online startup measurement" begin
    T=TddESCat
    @test isnothing(T.finish_startup!(nothing))
    @test_throws ErrorException T.with_startup_measurement() do
        error("interrupt startup")
    end
    @test isnothing(T.ONLINE_STARTUP[])
    record=T.with_startup_measurement() do
        for _ in 1:3
            T.record_startup_point!()
        end
        result=T.finish_startup!(nothing)
        @test !T.ONLINE_STARTUP[].active
        result
    end
    @test isnothing(T.ONLINE_STARTUP[])
    points=[record.invoke,record.online,record.recorded,record.before_checkpoint,record.settled]
    for k in 1:4
        @test issorted([p[k] for p in points])
    end
    @test record.settled[1]>record.invoke[1]
end
