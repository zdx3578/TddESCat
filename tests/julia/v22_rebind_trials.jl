module RebindingTests
using Test,TddESCat
const T=TddESCat
const G=T.GeneratedReads
const N=T.NativeActionCategory
const A=T.AdjacentEffects

function exercise(final)
    d=G.begin!(G.History(),"a0",UInt8[0 1 1])
    for (i,(m,v)) in enumerate(((1,4),(0,1),(2,4),(final,1)))
        G.advance!(d,A.action_frame_diff("a$i",d.before,(2,-1,-1),d.frame,[UInt8[m v v]]))
    end
    obs=T.PublicObservation("anon","ep",[d.frame],"NOT_FINISHED",0,1,Dict("id"=>2),[1,2,3],false)
    plan=G.freeze(d,T.DependencyIndex(),obs,d.before,(2,-1,-1))
    old=only(r for r in plan.rows if r.sites==[2,3])
    @test old.status==(final==3 ? "unseen" : "inapplicable")
    @test isnothing(old.projection)
    claim=G.rebind_terminal(d,plan,())
    @test claim.control===false && claim.source==plan.seal
    row=only(r for r in claim.rows if r.sites==[2,3])
    @test row.mode=="strict" && row.caller==old.id && row.value==4
    @test row.matches==row.support==[1,3] && row.prior==1
    @test !any(r->r.caller==old.id,G.rebind_terminal(d,plan,(old.id,)).rows)
    @test !any(r->r.caller==old.id,G.rebind_terminal(d,plan,(row.program,)).rows)
    @test_throws ErrorException G.rebind_terminal(d,plan,("a1",))
    @test_throws ErrorException G.rebind_terminal(d,merge(plan,(;before="a2")),())
    @test_throws ErrorException G.rebind_terminal(d,merge(plan,(;rows=[merge(old,(;sites=[2]))])),())
    after=UInt8[3 4 4]
    index=T.DependencyIndex()
    paid=G.close_rebindings!(index,claim,after,"a5")
    @test only(u for u in paid.uses if u.caller==old.id).status=="supported"
    T.invalidate_dependents!(index,["a3"])
    @test claim.id in index.invalid
    @test_throws ErrorException G.close_rebindings!(index,claim,after,"a6")
    split=G.close_rebindings!(T.DependencyIndex(),claim,UInt8[3 1 4],"a5")
    @test only(u for u in split.uses if u.caller==old.id).status=="refuted"
    unknown=G.close_rebindings!(T.DependencyIndex(),claim,nothing,"a5")
    @test all(u->u.status=="unknown",unknown.uses)
    claim
end

@testset "原始单组拒答产生的候选改色，旧投影和旧用途保持不变" begin
    N.with_backend(N.contract()) do
        exercise(3)
        exercise(1)
    end
end

@testset "保留所有偏序极大分支，不能暗选一个样本或消灭竞争解释" begin
    N.with_backend(N.contract()) do
        check(masks,values)=G.rebind_frontier(masks,values,collect(eachindex(values)),1)
        a=check([[1],[1],[2],[2],Int[]],[3,3,3,3,4])
        @test a.mode=="diagnostic" && a.support==[1,2,3,4] && a.keys==[[1],[2]]
        @test check([[1],[1],[2],[2]],[3,3,4,4]).mode=="conflict"
        @test check([[1],[1],[2]],[3,3,3]).mode=="strict"
        @test check([[1],[1],[2],Int[]],[3,3,3,4]).mode=="insufficient"
        @test check([[1],[1],Int[]],[1,1,4]).mode=="unchanged"
        @test check([[1],[1],Int[]],[3,4,4]).mode=="conflict"
    end
end
end
