module FiniteCapabilityTests
using Test, TddESCat
const T=TddESCat
const N=T.NativeActionCategory
const ops=[[1,2,2,1],[2,1,0,1,1,0],[3,1,1,1,0,0,0,1]]
const facts=[[0,0,0,0,0,0],[0,0,1,0,0,1],[0,1,0,1,0,0],[0,1,1,0,1,0],[0,1,2,0,0,1]]
function sources(rows,source)
    return [(;before="before/"*source,event="receipt/"*source,at=1,rows=rows)]
end
restore(x)=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(x))))
@testset "去名程序的闭包、时点、按用途读取与撤证" begin
    sig=T.finite_signature([2,16],[2,2,2],[1,1,1],ops;available=[0,0,1],phase=1)
    @test_throws ArgumentError T.finite_signature([2,16],[2,2,2],[1],ops;available=[0,0,1],phase=0)
    @test_throws ArgumentError T.finite_signature([2,16],[2],[1],[[2,2,0,1,1]];available=[0],phase=1)
    N.with_backend(N.contract()) do
        cursor=T.finite_synthesis(sig,facts;work=1)
        @test cursor.status==:pending
        result=T.finite_synthesis(sig,facts;work=80,cursor)
        @test result.status==:complete && result.examined==35 && result.covered==5
        @test !isempty(result.derivations)
        def=result.program
        @test length(def.roots)==3
        @test all(T.execute_finite(def,r[1:3])==r[4:6] for r in facts)
        @test T.execute_finite(def,[7,13,7])==[1,0,0]
        @test_throws ArgumentError T.execute_finite(def,[0,16,0])
        @test_throws ArgumentError T.execute_finite(def,[0,0])
        @test T.finite_read_plan(def,[0,0],[1,2]).constant==[0,0]
        @test T.finite_read_plan(def,[0,0],[3]).needed==[3]
        @test T.finite_read_plan(def,[4,0],[1,2]).needed==[3]
        @test sum(!isempty(T.finite_read_plan(def,[i,j],[1,2]).needed) for i in 0:15,j in 0:15)==240
        @test all(!isempty(T.finite_read_plan(def,[i,j],[3]).needed) for i in 0:15,j in 0:15)
        @test_throws ArgumentError T.finite_read_plan(def,[4,4,1],[1,2])
        partial=T.finite_synthesis(sig,facts[1:4])
        @test partial.status==:partial && partial.covered==4
        @test isnothing(T.execute_finite(partial.program,[0,1,2]))
        @test T.execute_finite(partial.program,[6,6,1])==[0,0,1]
        @test T.finite_read_plan(partial.program,[2,1],[3]).status==:partial
        conflict=T.finite_synthesis(sig,[facts;[[1,1,1,0,0,1]]])
        @test conflict.status==:conflict && conflict.witness==(1,6)
        ternary=T.finite_signature([2,3],[2],[2],[[2,2,0,2,1,2,0]];phase=0)
        new=T.finite_synthesis(ternary,[[0,2],[1,0],[2,1]])
        @test T.execute_finite(new.program,[2])==[1]
        @test T.finite_read_plan(new.program,[2],[1]).constant==[1]

        k=T.OnlineKnowledge()
        request=T.register_finite_requirement!(k,sig,"scope",sources(facts[1:1],"first"))
        @test request.status==:observed && length(k.constructions.demands)==1
        pub=T.register_output_construction!(k,sig,"scope",sources(facts,"a"))
        again=T.construct_finite!(k,sig,"scope",sources(reverse(facts),"b"))
        @test pub.definition==again.definition
        @test length(k.constructions.capabilities)==1
        @test pub.status==:complete && again.status==:reused
        synonyms=deepcopy(k)
        renamed=[[r[1]+6,r[2]+6,r[3]+6,r[4:end]...] for r in facts]
        @test T.construct_finite!(synonyms,sig,"scope",sources([facts;renamed],"names")).status==:reused
        deps=synonyms.constructions.capabilities[pub.definition].dependencies
        for id in deps
            paths=synonyms.dependencies.owners[id].origin.proof_paths
            @test count(x->last(x)=="receipt/names",paths)==1
            @test length(paths)==length(Set(last.(paths)))
        end
        # A contradictory substitution must survive binder deduplication.
        changed=[renamed;[[9,9,9,1,0,0]]]
        conflict2=T.construct_finite!(synonyms,sig,"scope",sources(changed,"renamed"))
        @test conflict2.status==:conflict && "receipt/renamed" in conflict2.sources
        @test !isempty(conflict2.removed)
        read(k,at,reader;scope="scope",args=[7,4,4])=T.apply_finite!(k,pub.definition,scope,reader,
            at,"before2",(6,3,0),args,[1,2])
        @test read(k,1,"new").status==:future_source
        @test read(k,2,"other";scope="other").status==:wrong_use
        one=read(k,2,"new")
        @test one.value==[0,1]
        @test read(k,2,"new")==one
        two=read(k,2,"another")
        @test one.receipt.id!=two.receipt.id && one.value==two.value
        @test length(k.constructions.capability_uses)==2
        @test_throws ErrorException T.register_finite_requirement!(k,sig,"scope",sources(facts[1:2],"a"))
        @test_throws ErrorException T.finite_synthesis(sig,facts[2:end];cursor)
        @test T.construct_finite!(k,sig,"other-scope",sources(facts,"u")).definition!=pub.definition
        later=T.OnlineKnowledge()
        T.construct_finite!(later,sig,"scope",sources(facts,"a"))
        T.construct_finite!(later,sig,"scope",[merge(only(sources(facts,"b")),(;at=4))])
        T.invalidate_dependents!(later.dependencies,["receipt/a"])
        @test read(later,3,"late").status==:future_source
        @test read(later,5,"late").status==:read
        old=restore(k)
        @test read(old,2,"new")==one
        T.invalidate_dependents!(k.dependencies,["receipt/a"])
        @test read(k,3,"survives").status==:read
        T.invalidate_dependents!(k.dependencies,["receipt/b"])
        @test read(k,4,"withdrawn").status==:withdrawn
        @test one.receipt.id in k.dependencies.invalid
        @test T.apply_finite!(k,pub.definition,"scope","withdrawn",4,"before3",(6,1,1),[5,1,5],[3]).status==:withdrawn
        @test read(old,4,"still_live").status==:read
        empty!(k.constructions.capabilities)
        rebuilt=T.construct_finite!(k,sig,"scope",sources(facts,"c"))
        @test rebuilt.definition==pub.definition
        @test read(k,5,"rebuilt").status==:read
        @test one.receipt.id in k.dependencies.invalid
        bad=T.construct_finite!(k,sig,"scope",sources([[9,9,9,1,1,1]],"d"))
        @test bad.status==:conflict && !isempty(bad.removed)
        @test read(k,6,"invalid").status==:withdrawn
        example=(;before_ref="x",event="y",effect=(family=:unlisted,values=[4,5,6]))
        n=length(k.constructions.demands)
        T.register_output_construction!(k,(;ref="unseen"),[example],nothing,nothing)
        @test length(k.constructions.demands)==n+1
        @test any(r->haskey(r.evidence,"y"),values(k.constructions.demands))
    end
end
end

module EarlyWithdrawal
using Test,TddESCat
const T=TddESCat
const N=T.NativeActionCategory
source(id,at,rows)=[(;at,before="b"*id,event=id,rows)]
ask(k,id,at)=T.apply_finite!(k,id,"typed","student",at,"b3",(1,-1,-1),[1],[1])
@testset "见到已付反例立即撤销授权，不等待下一页搜索" begin
    N.with_backend(N.contract()) do
        sig=T.finite_signature([2],[1],[1],[[2,1,0,1,1,0]])
        k=T.OnlineKnowledge()
        ok=source("A",1,[[0,0],[1,1]])
        id=T.construct_finite!(k,sig,"typed",ok).definition
        paid=ask(k,id,2)
        @test paid.status==:read && paid.value==[1]
        gap=source("B",2,[[1,0]])
        unrelated=T.construct_finite!(k,sig,"other",ok)
        other()=T.apply_finite!(k,unrelated.definition,"other","independent",3,"b4",(1,-1,-1),[1],[1])
        outside=other()
        @test outside.status==:read
        @test_throws ArgumentError T.construct_finite!(k,sig,"typed",gap;work=0)
        @test_throws ErrorException T.construct_finite!(k,sig,"typed",[gap;source("A",2,[[0,1]])])
        @test_throws ErrorException T.construct_finite!(k,sig,"typed",[gap;source("B",2,[[1,1]])])
        request=k.constructions.demands[k.constructions.capabilities[id].question]
        @test collect(keys(request.evidence))==["A"]
        @test ask(k,id,2)==paid
        changed=deepcopy(k)
        empty!(changed.constructions.capabilities[id].program.observed)
        @test_throws ErrorException T.construct_finite!(changed,sig,"typed",gap;work=1)
        pending=T.construct_finite!(k,sig,"typed",gap;work=1)
        @test pending.status==:pending
        @test T.live_finite(k,id,"typed",3)==:withdrawn
        @test ask(k,id,3).status==:withdrawn
        @test paid.receipt.id in k.dependencies.invalid
        @test paid.receipt.id in pending.removed && outside.receipt.id ∉ pending.removed
        @test other()==outside
        restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(k))))
        @test ask(restored,id,3).status==:withdrawn
        @test paid.receipt.id in restored.dependencies.invalid
        conflict=T.construct_finite!(k,sig,"typed",gap;work=30)
        @test conflict.status==:conflict && conflict.sources==["A","B"]
        @test isempty(conflict.removed) && ask(k,id,4).status==:withdrawn
        @test other()==outside
        # The conflict is outside the first, still partial release. A
        # mismatched shape at the end of the batch is still quarantined.
        k=T.OnlineKnowledge()
        a=source("a",1,[[0,0]])
        b=source("b",2,[[1,1]])
        x=T.construct_finite!(k,sig,"typed",a)
        @test x.status==:partial
        y=T.construct_finite!(k,sig,"typed",b)
        @test y.status==:complete
        oldpaid=T.apply_finite!(k,x.definition,"typed","old",3,"b3",(1,-1,-1),[0],[1])
        newpaid=ask(k,y.definition,3)
        gap=source("c",3,[[0,0],[1,0]])
        p=T.construct_finite!(k,sig,"typed",gap;work=1)
        @test p.status==:pending && newpaid.receipt.id in p.removed
        @test oldpaid.receipt.id ∉ k.dependencies.invalid
        @test T.live_finite(k,x.definition,"typed",4)==:live
        @test ask(k,x.definition,4).status==:uncovered
        @test ask(k,y.definition,4).status==:withdrawn
        @test T.construct_finite!(k,sig,"typed",gap;work=20).status==:conflict
        @test T.live_finite(k,x.definition,"typed",4)==:live
    end
end
end

include("v22_finite_proof_roots.jl")
