using Test, TddESCat
const T=TddESCat
const CLICK=Dict("id"=>6,"x"=>2,"y"=>2)
const REFRESH=Dict("id"=>3)

function screen(ink)
    f=zeros(UInt8,10,14)
    f[3,3]=ink
    return f
end
function entry(id,parent,ink,action)
    obs=T.PublicObservation("public","session",[screen(ink)],"NOT_FINISHED",0,4,action,[3,6],nothing)
    return (;event=Dict("event_id"=>id,"before_ref"=>parent),observation=obs)
end
groups(row)=T.public_components(last(row.observation.frames))

@testset "A visited representative can still settle a specific new effect question" begin
    agenda=T.RelationAgenda()
    memory=T.InterventionMemory()
    a=entry("a",nothing,4,Dict("id"=>0))
    b=entry("b","a",5,CLICK)
    c=entry("c","b",4,REFRESH)
    function record(before,after,proposal=nothing)
        effect=T.observed_effects(before,after)
        T.observe_relations!(agenda,before,after,effect,nothing,NamedTuple[],proposal;
            groups=groups(before),after_groups=groups(after))
    end
    @test !isnothing(record(a,b).producer)
    record(b,c)
    parts=groups(c)
    scene=T.intervention_scene(last(c.observation.frames),parts)
    familiar=only(r for r in scene if r.point==(2,2))
    memory.probes[(0,familiar.instance)]=1
    context=T.relation_context(c.observation)
    @test haskey(agenda.visits,(context,T.action_key(CLICK)))

    function experiments(row)
        offers=T.intervention_offers(memory,scene,row.observation,NamedTuple[],Dict();
            explore=true,goal_learning=false,confirmed_count=length(agenda.samples),agenda,groups=parts)
        return filter(r->r.action==CLICK && r.reason=="extend_observed_object_effect",offers)
    end
    check=only(experiments(c))
    proof=(action=CLICK,intent=:test_concrete_effect,tests=check.tests,reads=String[],obligation=check.effect_experiment)
    d=entry("d","c",5,CLICK)
    result=record(c,d,proof)
    @test result.feedback.result==:established
    @test !isempty(agenda.checked_effects)
    e=entry("e","d",4,REFRESH)
    record(d,e)
    @test isempty(experiments(e))

    old=only(check.tests)
    next=merge(old,(conditions=[(version="new-condition",reads=["e"])],))
    history=T.relation_history_key(agenda,context,agenda.previous)
    @test T.effect_experiment_scope(0,T.action_key(CLICK),history,old) in agenda.checked_effects
    @test T.effect_experiment_scope(0,T.action_key(CLICK),history,next) ∉ agenda.checked_effects
end
