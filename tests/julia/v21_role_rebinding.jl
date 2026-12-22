using Test,TddESCat

@testset "独立角色回执只提出可撤销的局部平移，不升级原证据" begin
    T=TddESCat
    function picture(coords)
        m=zeros(UInt8,5,18)
        for x in coords
            m[2,x+1]=3
        end
        T.PublicObservation("game","session",[m],"NOT_FINISHED",0,1,Dict("id"=>1),[1,2],false)
    end
    function step(n)
        Dict{String,Any}("event_id"=>"e$n","before_ref"=>"e$(n-1)","sequence"=>n,
            "response_blob"=>"blob$n","completion"=>"confirmed","action"=>Dict("id"=>1))
    end
    function origin!(bank,n,x)
        left=(event=step(n-1),observation=picture([x,13]))
        right=(event=step(n),observation=picture([x+2,15]))
        output=T.observed_effects(left,right)
        missed=T.unclaimed_observations(left.observation,right.observation,right.event,output.pattern,(),[],[],nothing;
            role_questions=T.competing_role_questions(output))
        T.publish_observations!(bank,left.observation,right.event,"g$n",missed.rows,())
    end
    function test_read!(bank,n,x,result,group)
        before=picture([x])
        after=picture(result)
        event=step(n)
        probe=only(T.pending_observations(bank.dependencies,before,event["before_ref"];rebind=true))
        contract=(question="question$n",observation_probe=probe)
        pattern=(boundary=:continuous,windows=[T.receipt_window(last(before.frames),last(after.frames),:aligned)])
        checked=Dict("public_relation_feedback"=>nothing,"coverage"=>Dict("confirmation_group"=>group))
        reads=T.read_observation_probes([contract],nothing,before,after,event,pattern,String[])
        answer=T.close_observations!(bank,before,after,event,(;pattern,residual=T.Pixel[],alternatives=String[]),
            reads,Dict("unclaimed_version"=>4),checked)
        @test length(answer.fresh)==1
        return (;probe,contract,ack=only(answer.answers),before,event)
    end
    bank=T.OnlineKnowledge()
    for (n,x) in ((2,2),(4,4),(6,6),(8,8))
        origin!(bank,n,x)
    end
    old=deepcopy(bank)
    paid=test_read!(bank,10,2,[4],"g10")
    @test paid.ack.status=="refuted" && paid.ack.outside
    @test !hasproperty(paid.ack,:role_rebinding) && isnothing(paid.probe.role_rebinding)
    prior=deepcopy(bank)
    further=test_read!(bank,12,4,[6],"g10")
    plan=further.probe.role_rebinding
    @test plan.status=="forecast" && plan.expected==1 && plan.offset==(2,0)
    @test plan.groups==["g10","g2"] && plan.events==["e10","e2"]
    @test further.ack.status=="refuted" && further.ack.role_rebinding.status=="supported"
    @test further.ack.outside && !further.ack.role_rebinding.independent
    @test T.check_role_permissions(bank.dependencies,[further.contract])===nothing
    data=T.parse_json(T.JSON.json((answers=[further.ack],)))
    readers=Dict("question12"=>T.parse_json(T.JSON.json(further.probe)))
    verify()=T.verify_role_record!(bank.dependencies,further.before,further.event,readers,data,"g10")
    @test verify()===nothing
    data["answers"][1]["role_rebinding"]["independent"]=true
    @test_throws ErrorException verify()
    data["answers"][1]["role_rebinding"]["independent"]=false
    readers["question12"]["role_rebinding"]["expected"]=2
    @test_throws ErrorException verify()
    independent=test_read!(bank,14,6,[15],"g14")
    @test independent.ack.role_rebinding.independent && independent.ack.role_rebinding.status=="refuted"
    remaining(b)=only(T.pending_observations(b.dependencies,picture([8]),"e15";rebind=true))
    @test remaining(bank).role_rebinding.status=="conflict"
    @test !hasproperty(only(T.pending_observations(bank.dependencies,picture([8]),"e15")),:role_rebinding)
    T.invalidate_dependents!(bank.dependencies,["e14"])
    @test remaining(bank).role_rebinding.status=="forecast"
    for source in ("e10","e2")
        copy=deepcopy(prior)
        T.invalidate_dependents!(copy.dependencies,[source])
        @test isnothing(remaining(copy).role_rebinding)
        @test_throws ErrorException T.check_role_permissions(copy.dependencies,[further.contract])
    end
    test_read!(old,10,2,[4],"g2")
    @test remaining(old).role_rebinding.status=="dependent"
    if haskey(ENV,"TDDE_TRANSLATED_ROLE")
        T.atomic_json(ENV["TDDE_TRANSLATED_ROLE"],(;paid,further,independent))
    end
end
