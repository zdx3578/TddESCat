using Test, TddESCat
@testset "端点实验身份保持模型次序且与数量无关" begin
    key(ids;predicate=:distinguish)=TddESCat.endpoint_offer_identity(predicate,[(;definition=id) for id in ids])
    ids=["a","b","a"]
    seen=Set([key(ids)])
    @test key(copy(ids)) in seen
    @test key(["a","a","b"]) ∉ seen
    @test key(["a","b"]) ∉ seen
    @test key(ids;predicate=:check_prediction) ∉ seen
    for n in (1,16,64,512,2048)
        rows=[string(i) for i in 1:n]
        @test typeof(key(rows))===typeof(key(ids))
        @test last(key(rows))==rows
        push!(seen,key(rows))
        @test key(copy(rows)) in seen
    end
end
