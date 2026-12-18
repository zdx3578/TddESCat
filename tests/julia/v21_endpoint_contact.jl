using Test,TddESCat
@testset "点击相对位置内的同形异果按完整前沿接触次数区别" begin
    T=TddESCat
    function sample(x,side,n)
        f=zeros(UInt8,9,14)
        f[4:6,x+1:x+2].=3
        f[4:3+n,x+(side==:right ? 3 : 0)].=4
        v=T.EndpointView(f,T.public_components(f))
        return T.transition_condition_observation(v,(x,3))
    end
    a,b,c=sample(3,:left,2),sample(3,:right,2),sample(3,:right,1)
    make(o,t)=(observation=o,outcome=(truth=t,))
    rows=[make(a,:supported),make(b,:refuted),make(c,:supported)]
    cuts(r)=[p for p in T.transition_condition_pool(r) if first(p.atom)=="contact_count_at_least"]
    @test isempty(cuts(rows[1:1]))
    @test isempty(cuts([rows[1],make(b,:unknown)]))
    @test isempty(cuts([rows[1],rows[3]]))
    atoms=cuts(rows)
    p=only(t for t in atoms if t.atom[2]==(0,0) && t.atom[5]==(1,0) && t.atom[6]==4 &&
        t.atom[7]==2 && !t.required)
    @test T.condition_term(p,a)==T.proven
    @test T.condition_term(p,b)==T.disproven
    @test T.condition_term(p,c)==T.proven
    @test T.condition_term(p,sample(8,:right,2))==T.disproven
    @test T.condition_term(p,sample(8,:left,2))==T.proven
    @test T.condition_term(p,sample(12,:left,2))==T.unknown_truth
    legacy=Base.structdiff(a,(contacts=nothing,))
    @test T.condition_term(p,legacy)==T.unknown_truth
    @test isempty(cuts([rows[2],make(legacy,:supported)]))
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(b))))
    @test T.condition_term(p,restored)==T.disproven
    @test T.condition_term(p,merge(a,(;objects=empty(a.objects))))==T.unknown_truth
end
