using Test,TddESCat

@testset "按枢点和方向重绑成员，颜色与尺度改变后只产生新实验" begin
    T=TddESCat
    function viewof(x,y,n,c;extra=false,missing=false)
        local f=fill(UInt8(4),24,24)
        for (dx,dy) in ((0,1),(0,-1),(-1,0))
            for i in 1:n
                f[y+i*dy,x+i*dx]=c
            end
        end
        f[y,x]=7
        extra && (f[1,1]=7)
        missing && (f[y+n,x]=4)
        return T.EndpointView(f,T.public_components(f))
    end
    a,b=viewof(12,11,4,2),viewof(12,10,4,2)
    c,d=viewof(15,17,3,9),viewof(15,16,3,9)
    rule=only(j for j in T.synthesize_effect_programs(a,b).compositions if first(first(j.parts).selectors).kind=="group_translation")
    @test all(isnothing,T.endpoint_input(rule,c,(0,0)))
    @test isnothing(T.translated_role_candidate(rule,a))
    @test isnothing(T.translated_role_candidate(rule,viewof(15,17,3,9;extra=true)))
    @test isnothing(T.translated_role_candidate(rule,viewof(15,17,3,9;missing=true)))
    x=T.translated_role_candidate(rule,c)
    @test !isnothing(x)
    @test x.binding[1].target.width==3 && x.binding[1].target.color==9
    f=copy(c.frame)
    f[13,15]=2
    @test isnothing(T.translated_role_candidate(rule,T.EndpointView(f,T.public_components(f))))
    frontier=T.EndpointView(f,T.public_components(f))
    @test isnothing(T.frontier_observation(rule,c))
    @test isnothing(T.frontier_observation(rule,viewof(15,17,3,9;missing=true)))
    r=T.frontier_observation(rule,frontier)
    @test r.contact==[(14,12,2)]
    @test length(r.source)==length(r.target)==10
    p=(;kind="support",r.source,r.target)
    outcome(g)=T.read_query_probe(p,f,g,(),(),(history=:continuous,))
    @test outcome(d.frame).excluded==["persistence"]
    @test outcome(f).excluded==["displacement"]
    @test outcome(zeros(UInt8,24,24)).status=="neither"
    @test T.read_query_probe(p,f,d.frame,(),(),(history=:boundary,)).status=="interrupted"
    mem=T.TransitionMemory()
    act=Dict("id"=>1)
    obs=(;levels_completed=0,available_actions=[1])
    T.queue_supports!(mem,a,b,(0,1,"1"),0,(0,0),"e2","e1","c1")
    T.expand_support_transitions!(mem,6)
    b1=T.query_batch("e3",obs,"context",false)
    b2=T.query_batch("e4",obs,"context",false)
    b=(;action=act,reads=String[],readers=String[],producers=String[],reason="missing_target_producer")
    probe=T.frontier_observation!(b1,b,(tested=Set{String}(),),mem,(;frames=[f]),frontier.groups)
    @test probe.reads==["e1","e2"] && isempty(probe.producers)
    @test only(values(b1.readers)).probe.frontier.contact==r.contact
    other=T.query_batch("e5",obs,"context",false)
    linked=T.frontier_observation!(other,merge(b,(;reads=["e2","earlier"])),(tested=Set{String}(),),mem,
        (;frames=[f]),frontier.groups)
    @test linked.reads==["e1","e2","earlier"] && linked.readers!=probe.readers
    @test isempty(b.reads)
    prior=(tested=Set([T.query_trial_key(b1.context,probe,b1.readers)]),)
    @test isempty(T.frontier_observation!(b2,b,prior,mem,(;frames=[f]),frontier.groups).readers)
    trials=T.transition_trials(mem,obs,act,c,"c2";before_ref="e3")
    transfer=only(t for t in trials if !isnothing(t.transfer) && hasproperty(t.transfer,:layout))
    @test !transfer.supported_here && transfer.contrast && Set(transfer.reads)==Set(["e1","e2"])
    @test T.endpoint_agreement(x.rule,transfer.expected,c,d).status==:established
    ticket=T.freeze_endpoint_trial(mem,transfer,"c2","e3",act)
    @test ticket.rebound.source==ticket.transfer.source && ticket.rebound.level==0
    @test ticket.key ∉ keys(mem.candidates)
    @test all(p->p.independent,ticket.query_refs)
    if length(ARGS)==1
        record=(;ticket,frame=[Int.(c.frame[i,:]) for i in axes(c.frame,1)])
        open(only(ARGS),"w") do io
            T.JSON.print(io,record)
        end
    end
    T.transition_candidate(mem,ticket;confirmed=true)
    @test !mem.candidates[ticket.key].supported
    mem.candidates[ticket.transfer.source].restricted=true
    @test all(t->t.key!=ticket.key,T.transition_trials(mem,obs,act,c,"c2";before_ref="e4"))
end
