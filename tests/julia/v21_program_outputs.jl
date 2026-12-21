using Test, TddESCat

@testset "同命令的程序按实际执行版本、调用和步号各自结算" begin
    T=TddESCat
    service=Any["release","definition","call",2,"version"]
    contract=(;source=:program,question="port",subject=(service,nothing),queries=["p","q"],
        reason="revalidated_learned_program",before_ref="prior",action=Dict("id"=>2))
    supported=Dict("p"=>(status=:supported,),"q"=>(status=:established,))
    function result(key,checks=supported;feedback="advance",request=contract)
        T.question_result(request,checks,(;program=feedback,program_service=key);event="current")
    end
    for outcome in ("advance","completed")
        @test result(copy(service);feedback=outcome)==(:resolved,:required_step_outputs_observed)
    end
    for i in eachindex(service)
        changed=copy(service)
        changed[i]=i==4 ? 1 : "other"
        @test result(changed)==(:pending,:requires_further_evidence)
    end
    @test result(nothing)==(:pending,:requires_further_evidence)
    @test first(result(service,Dict("q"=>supported["q"])))==:pending
    @test first(result(service,merge(supported,Dict("p"=>(status=:refuted,)))))==:pending
    @test first(result(service;request=merge(contract,(queries=["p","p"],))))==:pending
    @test first(result(service;feedback="effect_query_unknown"))==:pending
end
