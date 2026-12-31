module RelationRevisionTests
using TddESCat, Test
const M=TddESCat.MotionRevisions
const N=TddESCat.NativeActionCategory

function cases()
    before=UInt8[1 2 3 0 0 0 0]
    after=UInt8[0 0 0 2 3 1 0]
    function inspect(a,b,c;event="next",command=(1,-1,-1),limit=4096)
        M.relation_revision(c,"support","origin",event,command,a,b;limit)
    end
    row=inspect(before,after,[1,2,3])
    @test row.same && !row.authority && row.join.step==(3,0) && row.split.protect==[(2,3)]
    block=only(row.join.blocks)
    @test block.solutions==[[1,2],[1,3],[2,3]] && block.basis==[1,2]
    @test block.deletion==[(1,1),(2,1),(3,2)]
    @test row.join.rows==[(1,4,1),(3,6,1),(2,5,1)]
    @test row.seal!=inspect(before,after,[1,2,3];event="other").seal
    @test row.seal!=inspect(before,after,[1,2,3];command=(6,0,1)).seal
    short=only(inspect(before,after,[1,2,3];limit=1).join.blocks)
    @test short.status=="limited" && isempty(short.solutions) && short.basis==block.basis
    @test_throws ErrorException inspect(before,after,[1,1,3])
    @test_throws ErrorException inspect(before,after,[1,2];command=(7,-1,-1))
    @test isnothing(inspect(before,before,[1,2,3]))
    @test isnothing(inspect(before,after,[1]))
    # Both pairs change internally. No observed equation licenses
    # identifying them with one another.
    pairs=inspect(UInt8[1 2 3 4],UInt8[2 1 4 3],[1,2,3,4])
    @test pairs.join.projection==[1,1,2,2] && pairs.join.step==(0,0)
    @test getproperty.(pairs.join.blocks,:solutions)==[[[1]],[[2]]]
    @test first(pairs.join.blocks).independent==[(1,3)]
    @test pairs.join.rows==[(1,1,2),(3,3,2)]
    @test first(pairs.join.blocks).basis==[1]
    # One missing member neither protects nor refutes a known pair.
    partial=inspect(UInt8[1 2 3 0 0],UInt8[0 1 0 0 2],[1,2,3])
    @test !partial.same && isnothing(partial.join) && partial.known==[1,2]
    @test partial.split.colors==[1,2] && partial.split.separate==[(1,2)] && isempty(partial.split.protect)
    hole=inspect(UInt8[1 0 0], UInt8[0 2 0], [1,2])
    @test hole.same && isnothing(hole.split) && isempty(hole.known) && only(hole.join.blocks).members==[1,2]
end

@testset "同令下的共同位移和联合支持分别修订，按成员行审查全部连接" begin
    cases()
    N.with_backend(cases,N.contract())
end
end
