using Test, TddESCat

@testset "有类型绑定按独立祖先归纳、选型、保留、应用和撤回" begin
    T=TddESCat
    groups=Dict{String,String}()
    m=T.BindingMethodState()
    agenda=T.RelationAgenda()
    frontier=T.PublicFrontier()
    function entry(i)
        grid=zeros(UInt8,4,4)
        grid[1,1+mod(i,2)]=0x04
        observation=T.PublicObservation("binding","session",[grid],"NOT_FINISHED",0,2,
            Dict("id"=>i==0 ? 0 : 1),[1,2],false)
        return (;event=Dict("event_id"=>"e$i","before_ref"=>"e$(i-1)"),observation)
    end
    invalid=Set{String}()
    function advance(i)
        before,after=entry(i-1),entry(i)
        group=groups["e$i"]="g$i"
        T.observe_relations!(agenda,before,after,T.observed_effects(before,after),nothing,NamedTuple[],nothing;
            confirmation_group=group)
        T.frontier_observe!(frontier,agenda)
        return T.binding_probe_index!(m,agenda,groups,invalid,after.observation)
    end
    proofs=NamedTuple[]
    for i in 1:10
        v=advance(i)
        push!(proofs,v.audit)
        @test v.audit.scope==(i>=8)
        @test !v.audit.parameters
        @test T.frozen_context_coverage(frontier,agenda,entry(i).observation;lookup=v)==
            T.frozen_context_coverage(frontier,agenda,entry(i).observation)
        i in (3,7,9) && (m=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(m)))))
    end
    @test only(proofs[1].trials).status==:missing_origin
    @test only(only(proofs[3].trials).steps).status==:shared_ancestor
    @test [only(only(proofs[i].trials).steps).phase for i in 2:2:10]==[:induction,:induction,:selection,:holdout,:ordinary]
    @test only(proofs[8].epochs).sources==["e2","e4","e6","e8"]
    @test only(only(proofs[8].trials).steps).result.new_solution
    @test !isempty(proofs[8].matches)
    push!(invalid,"e4")
    revoked=advance(11)
    @test !revoked.audit.scope && isempty(revoked.index)
    @test only(revoked.audit.withdrawals).reason.causes==["e4"]
    @test only(revoked.audit.epochs).parent==only(revoked.audit.withdrawals).id
    haskey(ENV,"TD_BINDING_CASES") && write(ENV["TD_BINDING_CASES"],T.JSON.json(proofs))

    f=T.binding_fields("a",(6,1,2))
    other=T.binding_fields("a",(6,2,1))
    different=T.binding_fields("b",(6,1,2))
    tied=T.binding_fields("b",(6,2,1))
    task=(;fact=f,probes=[f,different,other])
    @test only(T.binding_repair(task).solutions).fields==[:context,:point]
    @test T.binding_repair(merge(task,(probes=[f,tied],))).status==:needs_distinction
    @test T.binding_repair(merge(task,(probes=[f],))).status==:no_conflict
    @test !T.binding_comparison(task,[T.binding_op(:context)]).new_solution
    @test T.binding_comparison(task,T.binding_op.(T.binding_columns())).new_solution
    @test_throws ErrorException T.binding_key(merge(T.binding_op(:point),(input=:public_context,)),f)
    @test T.binding_coverage((audit=(scope=true,parameters=false),index=Dict()),Dict((6,1,2)=>[1]))==Dict((6,1,2)=>[1])
end

@testset "同一公开输入的点击参数独立取得资格" begin
    T=TddESCat
    board=fill(UInt8(0),6,6)
    function entry(i)
        command=i==0 ? Dict("id"=>0) : T.click_action((i%2,1))
        observation=T.PublicObservation("click","live",[board],"NOT_FINISHED",0,2,command,[1,6],false)
        (;event=Dict("event_id"=>"p$i","before_ref"=>"p$(i-1)"),observation)
    end
    search=T.PublicFrontier()
    agenda=T.RelationAgenda()
    memory=T.BindingMethodState()
    groups=Dict{String,String}()
    for i in 1:13
        before,after=entry(i-1),entry(i)
        group=groups["p$i"]="g$i"
        T.observe_relations!(agenda,before,after,T.observed_effects(before,after),nothing,NamedTuple[],nothing;
            confirmation_group=group)
        T.frontier_observe!(search,agenda)
        look=T.binding_probe_index!(memory,agenda,groups,Set{String}(),after.observation)
        @test !look.audit.scope
        @test look.audit.parameters==(i>=12)
        @test T.frozen_context_coverage(search,agenda,after.observation;lookup=look)==
            T.frozen_context_coverage(search,agenda,after.observation)
        if i==12
            @test look.audit.consumer==:frontier_coverage
            @test only(look.audit.epochs).sources==["p3","p6","p9","p12"]
            @test only(keys(look.index))==(6,1,1)
            mixed=T.binding_coverage(look,Dict((1,-1,-1)=>[1],(6,0,1)=>[2]))
            @test haskey(mixed,(1,-1,-1)) && !haskey(mixed,(6,0,1))
            memory=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(memory))))
        end
    end
end
