using Test
using TddESCat
const Rf=TddESCat.GeneratedReads

@testset "竞争解释共同失败，保留单次失败和证据撤回" begin
    question(x,y; other=false)=(;command=(6,x,y),options=other ?
        [(;id="a",origin=(6,x-1,y)),(;id="b",origin=(6,x+1,y))] : [(;id="a",origin=(6,x-1,y))])
    qs=[question(2,1;other=true),question(2,2),question(2,3;other=true),question(3,3)]
    rows=[(;command=(6,2,1),scope="s",event="e1",answer="c"),
          (;command=(6,2,2),scope="s",event="e2",answer="c")]
    Rf.N.with_backend(Rf.N.contract()) do
        before=Rf.repair_region("s",qs,rows[1:1])
        @test isempty(before.claims)
        fixed=Rf.repair_region("s",qs,rows)
        @test only(fixed.claims).command==(6,2,3)
        @test only(fixed.claims).answer=="c"
        @test only(only(fixed.claims).proofs).events==["e1","e2"]
        @test isempty(Rf.repair_region("s",qs,rows;retired=["e1"]).claims)
        @test isempty(Rf.repair_region("s",qs,rows;retired=["e2"]).claims)
        @test isempty(Rf.repair_region("s",qs,[rows[1],merge(rows[2],(;answer="b"))]).claims)
        @test isempty(Rf.repair_region("s",[question(2,i) for i in 1:3],rows).claims)
        @test isempty(Rf.repair_region("s",qs,[rows[1],merge(rows[2],(;answer="a"))]).claims)
        @test_throws ErrorException Rf.repair_region("other",qs,rows)
        @test_throws ErrorException Rf.repair_region("s",qs,[rows;rows])
        @test_throws ErrorException Rf.repair_region("s",[qs;qs],rows)
    end
end
