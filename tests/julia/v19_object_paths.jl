using Test, TddESCat
@testset "对象控制必须依赖发前解释、读取和真实回执，各完整证明单独失效" begin
    T=TddESCat
    index=T.DependencyIndex()
    action=Dict("id"=>2)
    obs(id)=T.PublicObservation("game","session",[zeros(UInt8,4,4)],"NOT_FINISHED",0,1,Dict("id"=>id),[1,2],false)
    event=Dict("event_id"=>"event","before_ref"=>"before","response_blob"=>"blob","sequence"=>5,"completion"=>"confirmed","action"=>action)
    groups=Dict("event"=>"a","first"=>"b","second"=>"c")
    role=(;event="event",scope="key",window=(;readable=true),anchors=[(2,1)])
    read=(;unit="unit",source="old",version="v1",scope="key",before_ref="before",action)
    def=(;owner=:relation,context=T.control_use_context(obs(1)),action,ports=(),
        target=(;binding="key",expected=role.anchors,interpretation=(;read.unit,read.version)))
    function prepare(q)
        use=merge(T.proposed_control_use(index,def,[q]),(;question=q,participation=q=="first" ? :dispatch : :accompanying_validation,
            before_ref="before",cutoff=4,ports=NamedTuple[]))
        probe=(;premise=(;joint=true),action_object=(;read))
        use=T.freeze_control_object((;role_binding_probe=probe,control_use=use)).control_use
        id="action-object-read/"*T.semantic_hash(["event",q,"unit","v1"])
        T.register_consumer!(index,id,(;kind=:action_object_interpretation_read,event="event",response_blob="blob",
            question=q,read.unit,read.version,read.scope,read.source,result="supported");reads=["event","v1","old"])
        row=(;question=q,event="event",read.source,read.version,read.scope,read.action,group="a",source_outside=true,
            result="supported",missing=Int[],consumer=id)
        return use,row
    end
    a,r=prepare("first")
    b,s=prepare("second")
    settle(x,rows)=T.settle_control_uses!(x,[a,b],obs(1),obs(2),event,4,groups;
        stability=(;rows),role_bindings=Dict("first"=>role,"second"=>role))["first"]
    for rows in ([],[r],[s],[r,s,s])
        answer=settle(deepcopy(index),rows)
        @test !answer.source_outside && isnothing(answer.admitted)
    end
    @test_throws ErrorException settle(deepcopy(index),[r,merge(s,(version="v0",))])
    single=deepcopy(index)
    T.settle_control_uses!(single,[a],obs(1),obs(2),event,4,groups;stability=(rows=[r],),role_bindings=Dict("first"=>role))
    @test a.scope in T.invalidate_dependents!(single,[r.consumer])
    grant=settle(index,[r,s]).admitted
    @test !isnothing(grant)
    @test a.scope in T.invalidate_dependents!(deepcopy(index),["v1"])
    @test a.scope ∉ T.invalidate_dependents!(index,[r.consumer])
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(index))))
    @test T.active_control_grant(restored,a.scope)==grant
    @test a.scope in T.invalidate_dependents!(restored,[s.consumer])
    @test isnothing(T.active_control_grant(restored,a.scope))
    @test "event" ∉ restored.invalid
end
