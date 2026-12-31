module JointFactorTests
using TddESCat, Test
const T=TddESCat
const N=T.NativeActionCategory
source=["r1","r2","r3","r4"]
snapshot=(;prefix="now",phase=:before,anchor="root",generation=3,build="v",catalog="c",
    permissions=source,protection=(),menu=[1])
function exercise()
    k=T.OnlineKnowledge()
    b=T.joint_workspace(k)
    cols=[[10,10,10,20],[0,0,0,0]]
    sets=[Set([1,2]),Set([2,3]),Set([1,3]),Set([4,5])]
    request(id,q,choices=sets;columns=cols,limit=4096)=
        T.JointUse("now",source,columns,choices;purpose=id,query=q,limit)
    run(e)=T.advance_search!(b,snapshot,e)
    a=run(request("first",[20,0]))
    @test a.status==:exhausted && a.factor.scope=="local"
    @test a.factor.options==[4,5] && only(a.factor.images).support==[4]
    @test run(request("second",[10,0])).factor.core==[1,2,3]
    @test run(request("third",[2,0])).factor.need=="transfer"
    @test length(b.joint_cache)==1
    @test_throws ArgumentError run(request("first",[10,0]))
    @test_throws ArgumentError run(request("first",[20,0],reverse(sets)))
    @test_throws ArgumentError T.advance_search!(b,merge(snapshot,(;permissions=["r1"])),request("fake",[20,0]))
    @test run(request("no",[20,0],[sets[1:3];[Set{Int}()]])).factor.need=="operation"
    @test run(request("missing",[20,0],[sets[1:3];nothing])).factor.need=="evidence"
    distinct=[Set([0]),Set([0]),Set([0]),Set([7])]
    @test run(request("raw",[20,0],distinct)).factor.options==[7]
    @test run(request("outside",[2,0],distinct)).factor.need=="transfer"
    a1=request("a",[20,0],distinct;limit=1)
    b1=request("b",[20,0],distinct;limit=1)
    x,y=run(a1),run(b1)
    @test x.status==y.status==:pending && x.continuation!=y.continuation
    @test_throws ArgumentError run(T.resume_search(b1,x))
    @test_throws ArgumentError T.advance_search!(b,merge(snapshot,(;generation=4)),T.resume_search(a1,x))
    @test run(T.resume_search(a1,x)).factor.options==[7]
    @test_throws ArgumentError run(T.resume_search(a1,x))
    push!(k.dependencies.invalid,"r2")
    @test run(T.resume_search(b1,y)).status==:withdrawn
    @test isempty(k.constructions.search_events)
end
@testset "同拍用途、原值回代、局部许可与续算隔离" begin
    exercise()
    N.with_backend(N.contract()) do
        exercise()
    end
end
end
