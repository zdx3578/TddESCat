module PortfolioLifecycle
using Test, TddESCat
const T=TddESCat
const N=T.NativeActionCategory
obs(f,level=0)=T.PublicObservation("g","game",[f],"NOT_FINISHED",level,3,Dict("id"=>1),[1,2,3],false)
function sample(n;after=UInt8[0 1 0; 1 2 0],level=0)
    before=n==1 ? zeros(UInt8,2,3) : UInt8[0 1 0; 1 2 0]
    event=Dict{String,Any}("sequence"=>n,"action"=>Dict("id"=>1),"event_id"=>"e$n","before_ref"=>"e$(n-1)",
        "response_blob"=>"archive/$n","completion"=>"confirmed")
    pair=(plain=[0,0,0,0,0,0],last=[0,0,1,1,1,2])
    (;event,pair,before=obs(before),reply=obs(after,level),reads=["e$j" for j in 0:n-1])
end
freeze(k,s)=T.freeze_portfolio(k,last(s.before.frames),s.event["before_ref"],s.event["action"],s.event["sequence"],s.pair,s.reads)
pay(k,s,plan)=T.settle_portfolio!(k,s.before,s.reply,s.event,plan)
wire(x)=T.parse_json(T.JSON.json(x))
@testset "独立消费者共用生成定义、原件付款、缺席和撤证" begin
    N.with_backend(N.contract()) do
        bank=T.OnlineKnowledge()
        a=sample(1)
        issue=freeze(bank,a)
        @test isnothing(issue.proof.definition) && isnothing(issue.selected)
        receipt=pay(bank,a,issue)
        @test receipt.status=="learning" && receipt.revision.status=="complete"
        @test pay(bank,a,issue)==receipt
        @test_throws ErrorException pay(bank,sample(1;after=zeros(UInt8,2,3)),issue)
        b=sample(2)
        issued=freeze(bank,b)
        @test issued.proof.definition==receipt.revision.definition
        @test issued.selected==2 && issued.plan.needed==[4,6]
        same=T.portfolio_plan(issued.proof.program,b.pair.plain,b.pair.plain)
        @test same.needed==[0,6]
        precomputed=T.portfolio_values(issued.proof.program,same.groups,nothing;audience=(1,))
        @test precomputed.totals==[0,0,0] && precomputed.evaluations==0
        paid_counts=T.portfolio_counts(b.pair.plain,b.pair.plain,fill(2,6))
        both=T.portfolio_values(issued.proof.program,same.groups,paid_counts)
        @test both.totals==[0,0,6] && both.evaluations==1
        calls=T.portfolio_dispatch(issued,"e1",(1,-1,-1))
        @test length(calls)==2 && calls[1].definition==calls[2].definition
        @test T.portfolio_dispatch(wire(issued),"e1",(1,-1,-1))==calls
        @test_throws ErrorException T.portfolio_dispatch(issued,"e1",(2,-1,-1))
        @test_throws ErrorException T.portfolio_dispatch(merge(issued,(;selected=1)),"e1",(1,-1,-1))
        result=pay(bank,b,issued)
        @test result.status=="settled" && all(x->x.status=="supported",result.uses)
        d=Dict{String,Any}("scoped_use_version"=>6,"action"=>b.event["action"],"before_ref"=>"e1",
            "generated_reads"=>(;reads=issued.reads),"capability"=>issued,
            "scoped_uses"=>T.freeze_scoped_uses((),(),(),()))
        T.finalize_scoped_uses!(d,bank.dependencies)
        @test isempty(d["scoped_uses"].services) && length(d["scoped_uses"].applications)==2
        @test T.check_scoped_dispatch(wire(d),d)==6
        for (decision,settled) in ((d,result),(wire(d),wire(result)))
            uses=T.scoped_program_receipts(decision,b.event,nothing,nothing,b.before,b.reply;capability=settled)
            @test [x.use for x in uses]==[x.id for x in result.uses] && all(x->x.status=="supported",uses)
        end
        @test_throws ErrorException T.scoped_program_receipts(d,b.event,nothing,nothing,b.before,b.reply)
        @test_throws ErrorException T.scoped_program_receipts(d,b.event,nothing,nothing,b.before,b.reply;
            capability=merge(result,(;uses=reverse(result.uses))))
        @test_throws ErrorException T.scoped_applications(merge(d,Dict("scoped_use_version"=>5)))
        @test_throws ErrorException T.scoped_applications(delete!(copy(d),"capability"))
        bad=deepcopy(d)
        pop!(bad["scoped_uses"].applications)
        @test_throws ErrorException T.verify_program_dispatch(bad)
        @test result.values.totals==[2,1,2] && result.values.evaluations==5
        @test result.errors==[3,4,4] && result.delta==1
        @test pay(bank,b,issued)==result && length(bank.constructions.capability_uses)==2
        c=sample(3)
        @test freeze(bank,c).selected==1
        k=T.unpack_cognition(wire(T.pack_cognition(bank)))
        @test pay(k,b,issued)==result && freeze(k,c)==freeze(bank,c)
        @test pay(k,sample(3;level=1),freeze(k,c)).status=="boundary"
        if !isempty(ARGS)
            open(ARGS[1],"w") do file
                println(file,T.JSON.json((;issue,receipt,issued,result)))
            end
        end
        T.invalidate_dependents!(bank.dependencies,["e0"])
        replacement=merge(c,(reads=["e1","e2"],))
        @test freeze(bank,replacement).proof.definition==issued.proof.definition
        T.invalidate_dependents!(bank.dependencies,["e1"])
        last=merge(c,(reads=["e2"],))
        @test isnothing(freeze(bank,last).proof.definition)
        empty!(bank.constructions.capabilities)
        rebuilt=pay(bank,last,freeze(bank,last))
        @test rebuilt.revision.definition==issued.proof.definition
        @test isempty(intersect(keys(bank.constructions.capability_uses),setdiff(keys(bank.dependencies.owners),bank.dependencies.invalid)))
        other=T.OnlineKnowledge()
        s=sample(1;after=zeros(UInt8,2,3))
        @test pay(other,s,freeze(other,s)).revision.status=="partial"
        partial=pay(other,b,freeze(other,b))
        @test partial.status=="partial" && partial.values.open==[3,3]
        @test partial.delta==0 && partial.revision.status=="complete"
    end
end
end
