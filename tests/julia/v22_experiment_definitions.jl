module ExperimentDefinitionTests
using TddESCat, Test
const T=TddESCat
const X=T.ExperimentSearch
const N=T.NativeActionCategory
const D=T.GeneratedReads
const G=T.GeneratedRoutes
const a=(1,-1,-1)
const b=(2,-1,-1)

function given(columns,answers,current;arm=a)
    d=D.begin!(D.History(),"r0",fill(UInt8(8),1,length(columns)+1))
    function observe(frame,c)
        id="r"*string(length(d.samples)+1)
        D.advance!(d,T.AdjacentEffects.action_frame_diff(id,d.before,c,d.frame,[frame]))
    end
    for i in eachindex(answers)
        frame=permutedims(UInt8[[col[i] for col in columns];0])
        observe(frame,b)
        frame=copy(frame)
        frame[end]=answers[i]
        observe(frame,arm)
    end
    observe(permutedims(UInt8[current;0]),b)
    q=(;indices=collect(2:2:2length(answers)),answers)
    ports=collect(eachindex(columns))
    cache=Dict{Vector{Int},NamedTuple}()
    X.discover_definitions(d,arm,ports,[q],cache).definitions |> only
end

function replay()
    @testset "从真实有序关系求投影、删除与回代" begin
        old=[5,5,11,11,5,11,5,11,5,11,5,11]
        r=given([fill(2,length(old))],old,[4])
        @test r.trigger.reason=="conflict" && r.conflict==(1,3)
        @test r.ordered.steps==["order","pullback","image","difference","inverse"]
        @test r.ordered.first_local==3 && r.ordered.history[2].conflict==(4,7)
        answer=last(r.ordered.trace).proof
        @test answer.support==[7,9,11] && answer.value==5
        @test all(!isnothing,answer.deletions)
        @test last(answer.deletions)==(4,7)
        @test T.finite_table(answer.body.domain,answer.body.values)([11,5,11])==5
        @test isnothing(T.finite_table(answer.body.domain,answer.body.values)([3,3,3]))
        @test isnothing(X.incidence([(1,3),(2,3)],3))
        @test isnothing(X.incidence([(2,1)],2))
        @test T.finite_obstacle(:unexpressed).wake=="new_expression"
        @test T.finite_obstacle(:outside).reason=="outside"
        @test T.finite_obstacle(:pending).reason=="incomplete"
        @test_throws ArgumentError T.finite_obstacle(:unexpected)
    end
    @testset "消去重复列，保留别名和域外缺答" begin
        p=given([[10,0,10],[10,0,10],[0,0,0]],[0,8,0],[0,0,1])
        @test only(p.inputs).sites==[1,2] && p.rejected.count==1
        @test p.rejected.witness==(3,1,2)
        f=only(p.inputs).proof
        @test f.status=="defined" && f.support==f.eligible==[2] && f.value==8
        @test f.body.domain==[[10],[0]] && f.body.values==[0,8]
        alt=given([[10,0,10]],[0,8,0],[1])
        @test only(alt.inputs).proof.status=="outside" && isnothing(only(alt.inputs).proof.value)
        # A bijection on labels cannot create a new conflict.
        other=given([[2,5,2]],[5,4,5],[5])
        @test only(other.inputs).proof.value==4 && only(other.inputs).proof.support==[2]
        @test other.ordered.history==p.ordered.history
    end
end
replay()
N.with_backend(N.contract()) do
    N.begin_dispatch!()
    replay()
end
end
