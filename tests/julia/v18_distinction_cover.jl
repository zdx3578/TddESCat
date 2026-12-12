using Test
using TddESCat

@testset "有限子句的必要区别与删项见证" begin
    # Exhaust the powerset of all subsets of three columns. No environment
    # observations, actions or receipts are constructed by this test.
    for family in 0:255
        rows=[BitSet(i for i in 1:3 if !iszero(bits & (1<<(i-1))))
              for bits in 0:7 if !iszero(family & (1<<bits))]
        proof=TddESCat.minimal_distinction_cover(rows)
        @test proof.unresolved==findall(isempty,rows)
        if isempty(rows) || any(isempty,rows)
            @test proof.status==(isempty(rows) ? :no_conflict : :unseparated)
            @test isempty(proof.selected) && isempty(proof.deletion)
            continue
        end
        @test proof.status==:covered
        @test all(row->!isdisjoint(proof.selected,row),rows)
        @test [w.column for w in proof.deletion]==proof.selected
        @test all(w->intersect(proof.selected,rows[w.source])==[w.column],proof.deletion)
        @test proof.selected==TddESCat.minimal_distinction_cover(reverse(rows)).selected
    end
    repeated=TddESCat.minimal_distinction_cover([[1,2],[1,2],[2]];sources=[:a,:b,:c])
    @test repeated.selected==[2]
    @test [r.source for r in repeated.requirements]==[:a,:b,:c]
    @test_throws ArgumentError TddESCat.minimal_distinction_cover([[0]])
    @test_throws DimensionMismatch TddESCat.minimal_distinction_cover([[1]];sources=[])
end
