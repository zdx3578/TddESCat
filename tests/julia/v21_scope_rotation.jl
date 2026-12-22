using Test,TddESCat
let T=TddESCat
    @testset "Public turns survive renamed receipts without merging scopes" begin
        function item(scope,id;reason="test_delayed_effect",x=nothing)
            action=isnothing(x) ? Dict("id"=>id) : Dict("id"=>id,"x"=>x,"y"=>2)
            (;comparison_scope=scope,source=:relation,action,reason,unit=:observation)
        end
        offers=[item("a",2),item("g",1),item("c",1),item("g",1),item("b",6;x=2),
            item("e",6;x=1),item("d",1),item("d",2)]
        function order(rows,v=1)
            scopes=sort!(unique(p.comparison_scope for p in rows))
            T.rotate_scopes!(scopes,rows,v)
        end
        public(rows)=map(order(rows)) do s
            sort!(unique(T.action_key(p.action) for p in rows if p.comparison_scope==s))
        end
        @test order(offers,0)==["a","b","c","d","e","g"]
        @test order(offers)==["c","d","a","e","b","g"]
        @test order(reverse(offers))==order(offers)
        rotated=Dict(zip(order(offers),reverse(order(offers))))
        @test public([merge(p,(comparison_scope=rotated[p.comparison_scope],)) for p in offers])==public(offers)
        @test_throws ErrorException order(offers,true)
        @test_throws ErrorException T.rotate_scopes!(["a","b"],offers,1;eligible=p->p.action["id"]==2)
        @test length(order([item("s1",3),item("s2",3)]))==2
    end
end

@testset "Delay comparisons retain both source identities" begin
    T=TddESCat
    item=(action=Dict("id"=>3),reason="ordinary",rank=(0,))
    function run(prefix,v)
        offers=[(;action=Dict("id"=>id),intent=:test_delayed_effect,reads=[prefix],
            obligation=(;prefix,prefix_before=prefix*"-prior",action=Dict("id"=>4),history=nothing,
                baseline=item.action)) for id in (2,1)]
        T.task_arbitration(item,nothing,nothing,offers,nothing;program=false,continuing_contact=false,
            conditional=false,object_probes=false,scope_rotation_version=v)
    end
    left,right=run("session-a",1),run("session-b",1)
    @test left.candidates==run("session-a",0).candidates
    @test left.choice.action==right.choice.action==Dict("id"=>1)
    @test left.choice.question!=right.choice.question
    @test left.choice.comparison_scope!=right.choice.comparison_scope
    @test isempty(intersect(left.served,right.served))
    @test left.relation_offer.reads==["session-a"]
    @test right.relation_offer.reads==["session-b"]
end
