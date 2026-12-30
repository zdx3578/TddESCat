module GuardClauseOrderTests
using Test, TddESCat
const T=TddESCat

@testset "守卫的有效约束和搜索顺序不随行宽变化" begin
    rows=BitSet[BitSet(),BitSet((1,65)),BitSet((2,3)),BitSet((2,4)),BitSet((1,64)),
        BitSet((4,)),BitSet(1:73),BitSet(3:75),BitSet((2,3)),BitSet((1,))]
    repeated=copy(rows)
    @test T.same_guard_constraints(rows,reverse(unique(rows)))
    @test !T.same_guard_constraints(rows,rows[2:end])
    @test !T.same_guard_constraints(rows,vcat(rows,[BitSet((1,63))]))
    @test T.same_guard_constraints(BitSet[],BitSet[])
    @test !T.same_guard_constraints(BitSet[],[BitSet()])
    for priority in (nothing,zeros(75),[-0.0;ones(74)],Float64[mod(i,3) for i in 1:75])
        expected=sort(rows;by=c->(length(c),isnothing(priority) ? 0.0 :
            -maximum((priority[i] for i in c);init=0.0),Tuple(c)))
        actual=copy(rows)
        @test T.order_guard_constraints!(actual,priority)===actual
        @test actual==expected
        @test all(a===b for (a,b) in zip(actual,expected))
    end
    @test rows==repeated
end
end
