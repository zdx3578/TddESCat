using Test, TddESCat

@testset "混色目标须完整重绑同一作用，按原前色独立冻结与撤证" begin
    T=TddESCat
    viewof(f)=T.EndpointView(f,T.public_components(f))
    function example(x,colors)
        f=zeros(UInt8,7,10)
        f[6,x:x+3].=9
        f[2,x:x+3].=colors
        g=copy(f)
        g[2,x:x+3].=9
        return viewof(f),viewof(g)
    end
    a,b=example(3,[2,2,4,4])
    l=T.synthesize_effect_programs(a,b)
    @test isempty(l.rules) && isempty(l.uncovered)
    joint=only(l.compositions)
    @test [p.input_color for p in joint.parts]==[2,4]
    @test all(p->p.operation==("copy",0,4),joint.parts)
    @test only(first(joint.parts).selectors).palette==(2,4)
    @test isempty(T.synthesize_effect_programs(a,a).compositions)
    @test isempty(T.synthesize_effect_programs(a,viewof(b.frame[1:end-1,:]),Dict()).compositions)
    c,d=example(5,[4,2,4,4])
    input=T.endpoint_input(joint,c,(1,1))
    @test length.(input)==[1,3]
    expected=T.endpoint_expectation(joint,input,c,(1,1))
    @test expected.known==expected.total==4 && isempty(expected.pending)
    @test length(T.residual_image_cells(joint,expected))==4
    @test T.endpoint_agreement(joint,expected,c,d).status==:established
    bad=copy(d.frame)
    bad[2,5]=1
    outcome=T.endpoint_agreement(joint,expected,c,viewof(bad))
    @test outcome.status==:refuted && count(q->q.status==:refuted,outcome.queries)==1
    for colors in ([4,4,4,4],[2,6,2,4])
        e,_=example(1,colors)
        @test all(isnothing,T.endpoint_input(joint,e,(0,0)))
    end
    cropped=viewof(c.frame[3:end,:])
    @test all(isnothing,T.endpoint_input(joint,cropped,(0,0)))
    enlarged=copy(a.frame)
    enlarged[3,1:4].=9
    @test all(isnothing,T.endpoint_input(joint,viewof(enlarged),(0,0)))
    @test isempty(T.synthesize_effect_programs(viewof(enlarged),b).compositions)
    action=Dict("id"=>1)
    obs=(game_id="example",levels_completed=0,available_actions=[1,2])
    memory=T.TransitionMemory()
    problems=[(;id=string(old),old,new=9,points,game=obs.game_id,level=0,shape=size(a.frame),
        available=[1,2],action,window="final",phase=-1,event="source",before_ref="origin")
        for ((old,_),points) in T.support_changes(a,b,nothing)]
    T.queue_supports!(memory,a,b,(0,1,"1"),0,(0,0),"source","origin","context";residuals=problems)
    keys=T.expand_support_transitions!(memory,4)
    key=only(k for k in keys if T.support_syntax(memory.candidates[k].rule)==T.support_syntax(joint))
    @test memory.residual_claims[key]==Set(["2","4"])
    memory=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(memory))))
    @test T.support_syntax(memory.candidates[key].rule)==T.support_syntax(joint)
    trials=T.transition_trials(memory,obs,action,a,"context";before_ref="next")
    trial=only(t for t in trials if t.key==key)
    @test !trial.supported_here && isempty(trial.residual_qualified)
    frozen=T.freeze_endpoint_trial(memory,trial,"context","next",action)
    @test length(frozen.residual_contracts)==2
    @test all(p->length(p.queries)==2,frozen.residual_contracts)
    rows=[(;q.query_ref,observable=true,independent=true,applicability=:applicable,
        agreement=q.operand[2]==1 ? :established : :refuted) for q in frozen.query_refs if q.window==:final]
    @test isempty(T.settle_residual_ports!(memory,frozen,rows,"next","source","context"))
    checks=T.settle_residual_ports!(memory,frozen,rows,"next","held","context")
    @test Dict(c.problem=>c.status for c in checks)==Dict("2"=>:supported,"4"=>:refuted)
    @test all(c->c.status==:unknown,T.settle_residual_ports!(memory,frozen,[],"next","missing","context"))
    @test_throws ErrorException T.settle_residual_ports!(memory,frozen,rows,"next","missing","context")
end
