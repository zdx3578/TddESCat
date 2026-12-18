using Test, TddESCat

@testset "同一端点的不同响应阶段不能互证预测分歧" begin
    T = TddESCat
    function test_result(rows; source=:endpoint)
        contract = (;source, reason="test_endpoint_transform", queries=collect(eachindex(rows)))
        T.question_result(contract, Dict(pairs(rows)), (;))
    end
    function pixel(window, phase, expected, actual; x=2)
        r = T.endpoint_read(("pixel",x,1,1,10), expected, actual)
        merge(r, (;window,phase))
    end
    pending = (:pending,:requires_further_evidence)
    resolved = (:resolved,:distinguished_predictions)
    early = pixel(:indexed,0,10,9)
    later = pixel(:indexed,1,10,10)
    final = pixel(:final,-1,10,10)
    @test test_result([early,later]) == pending
    @test test_result([final,early]) == pending
    @test test_result([final,pixel(:recovery,-1,9,10)]) == pending
    @test test_result([later,pixel(:indexed,1,10,9;x=3)]) == pending
    @test test_result([early,early]) == pending
    @test test_result([early,pixel(:indexed,0,9,9)]) == resolved
    @test test_result([final,pixel(:final,-1,9,10)]) == resolved
    @test test_result([final,merge(final,(;status=:refuted,agreement=:unresolved))]) == pending
    effects = [(;channel="color",status) for status in (:supported,:refuted)]
    @test test_result(effects;source=:effect_discrimination) == resolved
end
