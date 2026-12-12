using Test, TddESCat

@testset "自主准备条件按公开字段计算身份" begin
    actions,reads = [3,1],["b","a"]
    identity_for(condition) = TddESCat.public_preparation_definition(2,1,actions,Dict("id"=>3),condition,reads)
    rows = (;kind=:joint_public_rows,phase=:final,columns=("x","y","color"),
             rows=[(1,2,3),(2,3,5)],producer="p")
    values = (;kind=:joint_effect_values,phase=:final,
               rows=[(;interface="f",operand=(3,4),value=7)],producer="p")
    rectangle = (;kind=:solid_rectangle,box=(1,2,3,4),color=7)

    # SHA-256 of the sorted, compact JSON used by Python semantic_digest.
    @test identity_for(rows) == "9003d6b7195db20ad44638cd08da0fdf0eaed6d26424fa2158aa2b350d571c30"
    @test identity_for(values) == "86b5c3f7e61e97be8b3c8b6c121667d1904dc4a4c6e2a8334b9028b81107fbdd"
    @test identity_for(rectangle) == "05d0e6f66a099ef85c607b1ed7b514b04ef8bc139e2815ff7561f2edae74b846"
    @test identity_for(merge(rows,(;phase=:before))) != identity_for(rows)
    @test identity_for(merge(values,(;producer="q"))) != identity_for(values)
    @test rows.phase === values.phase === :final
    @test actions == [3,1] && reads == ["b","a"]
end
