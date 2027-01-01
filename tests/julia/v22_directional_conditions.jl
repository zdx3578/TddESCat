module TestDirectionalConditions
using TddESCat, Test
const T=TddESCat
const D=T.DirectionalConditions
const N=T.NativeActionCategory
const yes=T.proven
const no=T.disproven
const missing_value=T.unknown_truth

@testset "分向判断、未知项与合取删项" begin
    @test D.directions(true,true)==(necessary=:supported,sufficient=:supported)
    @test D.directions(true,false)==(necessary=:untriggered,sufficient=:refuted)
    @test D.directions(false,true)==(necessary=:refuted,sufficient=:untriggered)
    @test D.directions(false,false)==(necessary=:untriggered,sufficient=:untriggered)
    @test D.directions(nothing,true).necessary==:missing_condition
    @test D.directions(true,nothing).sufficient==:missing_effect
    @test D.directions(nothing,nothing).necessary==:missing_both
    for literals in Iterators.product(ntuple(_->(true,false,nothing),4)...)
        vals=collect(literals)
        @test D.deletions(vals)==[D.conjunction(deleteat!(copy(vals),i)) for i in eachindex(vals)]
    end
    @test D.consequences(false)==(necessary=no,sufficient=missing_value)
    @test D.consequences(true)==(necessary=missing_value,sufficient=yes)
    a=(;definition="a",definition_version=1,qualification="covered",
       action=(1,-1,-1),window=:final,phase=0,port=1,semantics=:measured)
    key(q,p)=T.scoped_implication(q,p,"reader",1,"condition","effect")
    @test key(a,"local").scope!=key(a,"world").scope
    @test key(a,"local").scope!=key(merge(a,(;phase=1)),"local").scope
    @test key(a,"local").scope!=key(merge(a,(;definition_version=2)),"local").scope
    @test key(a,"local").scope!=key(merge(a,(;action=(2,-1,-1))),"local").scope
end

function test_ledger()
    @testset "路径可替代、命题反证不可被旧正例抵消" begin
        l=D.Ledger()
        claim(x)=D.Statement("level","effect","v1",x,"count")
        a,b,z=claim.(["a","b","z"])
        prec=D.support!(l,a,:necessary,["p"])
        @test D.support!(l,a,:necessary,["q","r"])==prec
        suff=D.support!(l,a,:sufficient,["z"])
        both=D.support!(l,b,:necessary,[prec,suff])
        other=D.support!(l,z,:sufficient,[both])
        @test_throws ArgumentError D.support!(l,a,:necessary,[other])
        @test_throws ArgumentError D.support!(l,a,:sufficient,[suff])
        @test length(D.active(l,prec))==2
        D.withdraw!(l,"p")
        @test D.active(l,prec)==[["q","r"]]
        @test !isempty(D.active(l,other))
        act=(6,2,2)
        alt=(6,2,3)
        outside=(2,-1,-1)
        legal=[act,alt,(7,-1,-1)]
        offer(v,cmd=act,q=a)=D.Opportunity(q,cmd,"object",v)
        frozen(v)=D.freeze!(l,"f","prefix",legal,[offer(v),offer(v,alt),offer(v,outside),offer(true,act,b)])
        r=frozen(true)
        pay(g,e,m;ticket=r,c=act,echo=c,h="prefix",comparable=true)=
            D.settle!(l,ticket,"f",h,c,echo,e,g,m;comparable)
        read=(k,p)->true
        @test_throws ArgumentError pay("g","x",read;echo=alt)
        @test_throws ArgumentError pay("g","x",read;h="replacement")
        @test_throws ArgumentError pay("g","x",read;c=outside)
        tampered=deepcopy(r)
        pop!(tampered.data.records)
        @test_throws ArgumentError pay("g","x",read;ticket=tampered)
        @test_throws ErrorException pay("g","x",(k,p)->error("unread"))
        @test isempty(l.facts) && isempty(l.receipts)
        p=pay("g","x",read)
        @test p.readings==1 && p.outside==p.skipped==1 && length(p.facts)==4
        @test !p.facts[1].voted && !p.facts[1].independent && p.facts[2].independent
        @test [f.independent_test for f in p.facts]==[true,true,true,false]
        @test_throws ArgumentError pay("g","x",read)
        @test D.judgment(l,a,:necessary).status==:supported
        r=frozen(true)
        @test_throws ArgumentError pay("g","x",read)
        repeated=pay("g","y",read)
        @test !any(f->f.independent,repeated.facts)
        @test !any(f->f.independent_test,repeated.facts)
        r=frozen(true)
        overlapping=pay("z","z2",read)
        @test !any(f->f.independent,overlapping.facts)
        @test [f.independent_test for f in overlapping.facts]==[true,false,false,false]
        r=frozen(false)
        @test r.data.records[1].excludes && !r.data.records[1].expects
        p=pay("q","e",read)
        @test p.denied==[prec] && !p.facts[1].independent
        @test D.judgment(l,a,:necessary).refuted && D.judgment(l,a,:necessary).status==:conflict
        @test D.judgment(l,a,:sufficient).status==:supported
        @test isempty(D.active(l,prec)) && isempty(D.active(l,both)) && isempty(D.active(l,other))
        @test !isempty(D.active(l,suff))
        D.support!(l,a,:necessary,["another-proof"])
        @test isempty(D.active(l,prec))
        D.support!(l,b,:necessary,[suff])
        @test !isempty(D.active(l,other))
        r=frozen(false)
        @test !r.data.records[1].excludes
        paid=pay("independent","e2",read)
        @test paid.readings==1 && paid.facts[1].outcome==:refuted && !paid.facts[1].voted
        @test !paid.facts[1].independent_test
        @test !paid.facts[1].independent
        r=frozen(true)
        D.withdraw!(l,"z")
        p=pay("other","e3",read)
        @test p.facts[2].voted && !p.facts[2].independent
        @test !p.facts[2].independent_test
        @test isempty(D.active(l,other))
        r=frozen(nothing)
        @test pay("u","e4",read).facts[1].outcome==:missing_condition
        r=frozen(false)
        @test pay("u","e5",(k,p)->nothing).facts[1].outcome==:missing_effect
        r=frozen(false)
        @test all(f->f.outcome==:incomparable,pay("g","e6",(k,p)->error();comparable=false).facts)
        r=frozen(false)
        @test isempty(pay("reset","e7",(k,p)->error();c=(7,-1,-1)).facts)
        @test_throws ArgumentError D.freeze!(l,"f","h",legal,[offer(true),offer(false)])
    end
end
N.with_backend(N.contract()) do
    test_ledger()
end
@testset "首例、替代程序、无解见证、独立效果与单向留出" begin
    first_case=D.propose([[true],[false],[nothing]],[true],["e1"])
    @test length(first_case.candidates)==2
    @test all(p->p.side==:necessary && D.evaluate(p,[true,false,nothing])==yes,first_case.candidates)
    xor=[[true,true,false,false],[true,false,true,false]]
    labels=[false,true,true,false]
    ids=string.(1:4)
    fit=D.propose(xor,labels,ids)
    @test fit.complete && length(fit.candidates)==4
    @test all(p->all(i->getproperty(D.directions(D.evaluate(p,getindex.(xor,i)),labels[i]),
        p.side)!=:refuted,1:4),fit.candidates)
    @test !D.propose(xor,labels,ids;limit=1).complete
    clash=D.propose([[false,false],[true,nothing]],Bool[true,false],["p","n"])
    @test isempty(clash.candidates) && length(clash.conflicts)==2
    @test all(c->c.missing==[2],clash.conflicts)
    @test D.propose([[true]],[nothing],["e1"]).unmeasured==["e1"]
    @test_throws ArgumentError D.propose(xor,labels,["1","2","1","3"])
    a=(;kind="previous_command",value=[1,-1,-1])
    b=(;kind="previous_command",value=[2,-1,-1])
    scene(a)=Dict(T.semantic_hash(a)=>a)
    row(i,a,e)=(;event=string(i),scene=scene(a),effect=e)
    earlier=[row(1,a,true),row(2,b,false)]
    p=T.policy_implications(earlier,[row(3,b,true),row(4,a,false)])
    @test !isempty(p.checks[1]) && all(x->x in (:refuted,:untriggered),p.checks[1])
    @test count(==(:refuted),p.checks[1])==count(==(:untriggered),p.checks[2])>0
    @test_throws ArgumentError T.policy_implications(earlier,[row(1,b,false)])
    frame=zeros(UInt8,4,4)
    frame[1,1]=1
    observation=T.transition_condition_observation(T.EndpointView(frame,T.public_components(frame)),(0,0))
    sample=(;event="only",observation,outcome=(;truth=:refuted))
    @test isempty(T.transition_implications([sample],r->false).discovery.candidates)
    @test !isempty(T.transition_implications([sample],r->true).discovery.candidates)
    term1=T.TransitionConditionLiteral(("rectangle",(0,0,0,0),UInt8(1)),false)
    term2=T.TransitionConditionLiteral(("rectangle",(4,0,4,0),UInt8(1)),false)
    trace=Dict()
    @test isnothing(T.grade_transition_guard([term1,term2],[sample];deletion_audit=trace))
    @test trace["only"].truth==no && trace["only"].removed==[missing_value,no]
end

@testset "缺失信息、候选域与冻结版本检查" begin
    cols=[[true,false],[false,true]]
    target=[10,11]
    f=D.candidates([1,2],cols,target;schema="v1",limit=100)
    partial=D.candidates([1,2],cols,target;schema="v1",limit=1)
    @test !partial.complete && D.consensus(partial,[yes],10)==missing_value
    @test f.complete && length(f.rules)==24
    log=D.Counts(f)
    @test_throws ArgumentError D.test_conditions(f,3,[true,false])
    values=D.test_conditions(f,1,[nothing,false])
    D.observe!(log,f,values,nothing,"a")
    @test all(t->sum(t)==1,log.missing)
    @test isempty(D.retained(log))
    @test_throws ArgumentError D.observe!(log,f,values,11,"a")
    @test_throws ArgumentError D.observe!(log,D.filter_family(f,reverse(eachindex(f.rules))),values,11,"b")
    @test_throws ArgumentError D.observe!(log,D.candidates([2,1],cols,target;schema="v1",limit=100),values,11,"c")
    @test_throws ArgumentError D.observe!(log,D.candidates([1,2],cols,target;schema="v2",limit=100),values,11,"d")
end
end
