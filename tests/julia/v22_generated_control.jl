module GeneratedControlTests
using TddESCat, Test
const T=TddESCat
const N=T.NativeActionCategory
const G=T.GeneratedRoutes

function verification()
    @testset "共同签名上的自然性、漏生成元及末端反例" begin
        components=[(;image=[2,1],size=2),(;image=[1,3,2],size=3),(;image=[1,2],size=2)]
        signature=[(1,2),(2,3),(1,3)]
        arrows=[(;slot=1,left=[2,1],right=[1,3]),(;slot=2,left=[1,2,1],right=[1,1,2]),
                (;slot=3,left=[2,1],right=[1,2])]
        ok=G.transport(components,signature,arrows)
        @test ok.status==:natural && isempty(ok.missing) && isempty(ok.failures)
        @test first(ok.squares).left==first(ok.squares).right==[3,1]
        @test G.transport(components,signature,reverse(arrows))==ok
        @test G.transport(components,signature,arrows[1:2]).status==:partial
        @test G.transport(components,signature,arrows[1:2]).missing==[3]
        broken=copy(arrows)
        broken[3]=merge(last(arrows),(right=[1,1],))
        x=G.transport(components,signature,broken)
        @test x.status==:rejected && x.failures==[(3,1,2,1)]
        @test length(x.squares)==3 && x.squares[2]==ok.squares[2]
        @test_throws ArgumentError G.transport(components,signature,[arrows;last(arrows)])
        @test_throws ArgumentError G.transport(components,signature,[(;slot=1,left=[2,1],right=[1,4])])
    end
    @testset "关系合成只联结同一中间对象，保留方向及重复路径" begin
        left=[(5,8),(5,8),(4,2),(9,7)]
        right=[(2,6),(8,5),(8,6),(9,8)]
        r=G.compose(left,right)
        @test r.image==[(4,6),(5,5),(5,6)]
        @test r.witnesses==[(1,2,2),(1,3,3),(2,2,2),(2,3,3),(3,1,1)]
        @test r.left_open==[4] && r.right_open==[4]
        @test G.compose(left,[(3,1)]).left_open==[1,2,3,4]
        @test isempty(G.compose(Tuple{Int,Int}[],right).image)
        @test G.compose(left,[(i,i) for i in 1:8]).image==sort(unique(left))
        @test G.compose([(i,i) for i in 1:9],left).image==sort(unique(left))
    end
    @testset "完整命令纤维区分可达、已知后继全满足、无覆盖和不可共同满足" begin
        req=[4,7]
        rows=[[[4,7]],[[4,7],[4,6]],[[4,7]],[[4,7]],[],[[4,nothing]],[[8,8]]]
        x=G.preimage([true,true,true,false,true,true,true],rows,req;covered=[true,true,false,true,true,true,true])
        @test x.possible==[1,2,3] && x.universal==[1]
        @test x.unknown==[3,5,6] && x.negative==[7] && isempty(x.conflict)
        @test G.preimage(trues(3),[[[1]],[[2]],[[1]]],[1]).universal==[1,3]
        @test G.preimage(trues(3),[[[1]],[[2]],[[1]]],[2]).universal==[2]
        # The two sampled successors must not be mixed into a fictitious solution.
        bad=G.preimage(trues(2),[[[4,6],[3,7]],[[3,6]]],req)
        @test bad.negative==[1,2] && bad.conflict==[1,2] && isempty(bad.possible)
        @test isempty(G.preimage(trues(2),[[[4,6]],[]],req).conflict)
        @test_throws ArgumentError G.preimage([true],[[[1]]],req)
    end
    @testset "只对后续决定的风险变化计收益，不将分歧数当成概率" begin
        loss=[[0,1],[1,0],[1,0]]
        known=G.information([7,9,9],loss;weights=[2,1,1])
        @test known.groups==2 && known.changes && known.before==0.5 && known.after==0 && known.gain==0.5
        flat=G.information([7,9,9],[[0,1],[0,8],[0,2]];weights=[2,1,1])
        @test flat.groups==2 && !flat.changes && flat.gain==0
        @test G.information([7,7,7],loss;weights=[2,1,1]).gain==0
        raw=G.information([7,9,9],loss)
        @test raw.groups==2 && raw.changes && isnothing(raw.gain) && isnothing(raw.after)
        @test_throws ArgumentError G.information([7,9,9],loss;weights=[2,-1,1])
    end
end

verification()
N.with_backend(N.contract()) do
    verification()
end
end
