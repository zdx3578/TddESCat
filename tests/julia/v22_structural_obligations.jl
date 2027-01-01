module TestStructuralObligations
using Test, TddESCat
include("../bench/v22_structural_prefix.jl")
const T=TddESCat
const N=T.NativeActionCategory
const D=T.DirectionalConditions
const R=T.StructuralObligations
const command=(3,-1,-1)
const binding="binding"

function case(nodes;observed=false,antecedent=true,history=[false,true,true])
    ledger=D.Ledger()
    q=D.Statement("domain","forecast","1","test","effect")
    other=D.Statement("another","forecast","1","test","effect")
    scope=D.support!(ledger,q,:sufficient,["support"])
    dependent=D.support!(ledger,other,:necessary,[scope])
    ticket=D.freeze!(ledger,"frame","previous",[command],[D.Opportunity(q,command,binding,antecedent)])
    snap()=R.snapshot(ledger,ticket,scope,command,binding,["a","b","c"],["g1","g2","g3"],history,nodes,"root")
    graph=snap()
    D.settle!(ledger,ticket,"frame","previous",command,command,"d","g4",(k,p)->observed)
    @test_throws ArgumentError snap()
    (;ledger,graph,scope,dependent,q)
end

function check()
    @testset "沿共享依赖反传，重开所有可替代的极小读数" begin
        n=R.node
        nodes=[n("raw",[],[1,2,3],4;selectable=false),
            n("x",["raw"],[0,0,1],1),n("y",["raw"],[0,1,0],1),
            n("copy",["raw"],[0,0,1],1),n("unused",[],[0,0,0],0),
            n("joined",["x","y"],[0,1,1],1;selectable=false),
            n("root",["joined"],[0,1,1],1;selectable=false)]
        x=case(nodes)
        book=R.Book()
        trace(graph=x.graph;kwargs...)=T.trace_structural_obligations!(book,x.ledger,graph,"d";kwargs...)
        broken=deepcopy(x.graph)
        reverse!(broken.identity.groups)
        @test_throws ArgumentError trace(broken)
        replaced=merge(broken,(;seal=R.signature(broken.identity,broken.nodes)))
        @test_throws ArgumentError trace(replaced)
        @test trace(;limit=1).reason==:limited
        @test_throws ArgumentError trace(;limit=1)
        result=trace()
        @test result.reason==:trial && Set(result.affected)==Set([x.scope,x.dependent])
        @test_throws ArgumentError trace()
        # For 2 vs 4, x keeps the distinction until the join; y already
        # lost it when reading raw. For 3 vs 4 these roles are reversed.
        @test Set((z.parent,z.child,z.i) for z in result.losses)==Set([
            ("x","joined",2),("raw","y",2),("y","joined",3),("raw","x",3)])
        @test length(result.proof.alternatives)==1 && only(result.proof.alternatives).key==[1,2]
        @test all(!isnothing,only(result.proof.alternatives).deletions)
        @test [1,3] in result.proof.aliases
        try_at(z;cmd=command)=R.retry(book,result.trial,x.scope,binding,cmd,Dict("x"=>1,"y"=>0,"copy"=>z))
        @test_throws ArgumentError try_at(true)
        @test_throws ArgumentError try_at(1.0)
        @test try_at(1).outcome==1
        @test try_at(0).status==:disagreement
        @test try_at(nothing).status==:missing_read
        @test try_at(1;cmd=(2,-1,-1)).status==:outside
        updated=R.register!(x.ledger,book,result.trial,x.q)
        @test updated.version!=x.q.version && isempty(D.active(x.ledger,x.scope))
        @test all(s->!isempty(D.active(x.ledger,D.claim_key(updated,s))),D.SIDES)
        @test R.withdraw!(book,x.ledger,["g2"])==[result.trial]
        @test all(s->isempty(D.active(x.ledger,D.claim_key(updated,s))),D.SIDES)
        @test_throws ArgumentError R.register!(x.ledger,book,result.trial,x.q)
        @test try_at(1).status==:withdrawn
        book.trials[result.trial].answers[1]=100
        @test_throws ErrorException try_at(1)

        trace_new(t)=T.trace_structural_obligations!(R.Book(),t.ledger,t.graph,"d")
        @test trace_new(case(nodes;observed=true)).reason==:supported
        @test trace_new(case(nodes;observed=nothing)).reason==:missing_effect
        @test trace_new(case(nodes;history=fill(false,3))).reason==:rule_refuted
        @test trace_new(case([n("root",[],[0,1,1],1)])).reason==:unresolved
        @test trace_new(case([n("root",[],[0,1,1],1;selectable=false)])).reason==:no_read
        @test_throws ArgumentError case([n("root",["not-yet"],[0,1,1],1)])
        @test_throws ArgumentError case(nodes;antecedent=false)
    end
end
N.with_backend(N.contract()) do
    check()
    @testset "公开输入先撤销失效方向，再冻结新程序并逐笔复用" begin
        r=StructuralPrefix.compare()
        println((;r.repair.event,r.repair.atom,r.repair.side,r.repair.programs,r.retries,r.receipt))
        @test r.repair.event=="final/11" && r.repair.atom==(1,"column",63)
        @test r.repair.side==:necessary && r.repair.programs==5
        @test Set(p.i for p in r.repair.losses)==Set([2,3,4])
        @test r.reasons==Dict("outside_image"=>1,"disagreement"=>1,"defined"=>1)
        @test r.tested==3 && r.undecided==2
        @test r.receipt==(;event="final/23",guess=true,actual=true,old=false,earned=true,lost=false)
    end
end
end
