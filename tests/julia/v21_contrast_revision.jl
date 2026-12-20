using Test,TddESCat
include("audit_contrast_revision.jl")

@testset "同一问题的承诺、实收、修订与新输入独立核验" begin
    T=TddESCat
    A=ContrastRevision
    action=Dict("id"=>1)
    key=T.action_key(action)
    limits=(;allow_full_frame=false,context_radii=(),history_lengths=(1,2))
    function sample(id,at,free,moved)
        before=zeros(UInt8,14,24)
        before[5:6,at+1:at+2].=4
        before[5:6,at+(free ? 0 : 3)].=7
        after=copy(before)
        if moved
            after[5:6,at+1:at+2].=0
            after[5:6,at+5:at+6].=4
        end
        T.PublicTrial(T.MotionExample(id,"p"*id,1,before,after,[2,3]),action)
    end
    start=sample("source",4,true,true)
    conflict=sample("conflict",4,false,false)
    fresh=sample("next",12,true,true)
    trials=[start,conflict]
    role=T.point_component(T.public_components(start.sample.before),(4,4))
    effect=T.EffectModel(:translation,T.shape_template(role),nothing,[4,0],T.MotionShape(),false)
    rule=T.JointMechanism("translation",1,[effect],[],start.sample.event_id,[T.anchor(role)],[(0,0)],UInt8[0],nothing,nothing)
    reader=T.trial_component_reader()
    function freeze(trial)
        s=trial.sample
        observation=T.PublicObservation("roles","session",[s.before],"NOT_FINISHED",0,1,Dict("id"=>3),[1,2],false)
        previous=(;observation,event=Dict("event_id"=>s.before_id))
        input=A.visible_input(previous,action,s.previous_actions,T.MeterContext(),reader)
        return (;observation,input)
    end
    original=freeze(conflict)
    baseline=T.fit_joint_condition(rule,[start],merge(limits,(contrast_ablation=:all,)))
    @test isempty(A.definitions(baseline))
    old=A.forecast(baseline,original.input)
    actual=A.grade(old,conflict,reader)
    @test actual.binding=="disproven" && actual.commitment==old.packet.commitment
    @test !isnothing(A.conflict_scope(rule,trials,key,reader))
    models=A.fit_arms(rule,trials,limits,reader)
    @test !isempty(models.dims) && isempty(A.definitions(models.arms["none"]))
    @test all(name->!haskey(A.definitions(models.arms[name]),name),keys(models.dims))
    @test T.active_id(models.arms["full"])==T.active_id(T.fit_joint_condition(rule,trials,
        merge(limits,(contrast_ablation=Set{String}(),))))
    @test_throws ArgumentError T.contrast_ablation((contrast_ablation="all",))
    revised=A.frozen_arms(models,original.input)
    @test revised["full"].packet.question==old.packet.question==actual.question
    @test revised["full"].packet.verdict.truth=="disproven"
    @test revised["full"].packet.before==old.packet.before
    target=freeze(fresh)
    next=A.frozen_arms(models,target.input)
    @test next["full"].packet.frame!=old.packet.frame
    @test all(next[name].packet.port_revision==revised[name].packet.port_revision==
        T.semantic_hash(A.port_material(model)) for (name,model) in models.arms)
    @test A.grade(next["full"],fresh,reader).status==:supported
    @test A.grade(next["full"],sample("next",12,true,false),reader).status==:refuted
    @test A.verify_commitment(next["full"],target.input)===true
    @test_throws ErrorException A.verify_commitment(next["full"],original.input)
    @test_throws ErrorException A.grade(next["full"],conflict,reader)
    @test_throws ErrorException A.grade(next["full"],T.PublicTrial(fresh.sample,Dict("id"=>2)),reader)
    ranked=A.rank_arms(models,target.observation,target.input,trials,0)
    @test ranked.status==:isolated_public_ranker
    @test all(r->r.menu==ranked.full.menu && r.candidates==2,values(ranked.removed))
    @test Set(keys(A.comparison(next)))==Set(keys(ranked.removed))
    isolated=A.visible_input((;observation=target.observation,event=Dict("event_id"=>"new")),
        Dict("id"=>7),[1,2,3,4],T.MeterContext(),reader)
    @test isempty(isolated.history) && isnothing(isolated.transients)
end

@testset "逐端口独立异果不能绕开生成阶段的消融" begin
    T=TddESCat
    A=ContrastRevision
    function trial(id,moved)
        before=zeros(UInt8,16,24)
        after=copy(before)
        for (i,y) in enumerate((3,10))
            before[y:y+1,5:6].=i
            before[y:y+1,i==moved ? 4 : 7].=7
            after[y:y+1,:].=before[y:y+1,:]
            if i==moved
                after[y:y+1,5:6].=0
                after[y:y+1,9:10].=i
            end
        end
        return T.PublicTrial(T.MotionExample(id,"pre-"*id,1,before,after,[2]),Dict("id"=>1))
    end
    rows=[trial("first",1),trial("second",2)]
    parts=T.public_components(first(rows).sample.before)
    roles=[T.point_component(parts,p) for p in ((4,2),(4,9))]
    effects=[T.EffectModel(:translation,T.shape_template(r),nothing,[4,0],T.MotionShape(),false) for r in roles]
    rule=T.JointMechanism("pair",1,effects,[],"first",T.anchor.(roles),[(0,0),(0,7)],UInt8[0],nothing,nothing)
    reader=T.trial_component_reader()
    limits=(;allow_full_frame=false,context_radii=(),history_lengths=())
    @test all(t->T.evaluate_joint_trial(rule,t).verdict==T.disproven,rows)
    @test all(r->r.kind==:port,A.conflict_scope(rule,rows,(1,-1,-1),reader))
    models=A.fit_arms(rule,rows,limits,reader)
    @test !isempty(models.dims) && isempty(A.definitions(models.arms["none"]))
    @test all(name->!haskey(A.definitions(models.arms[name]),name),keys(models.dims))
    @test all(m->!m.condition.feasible,values(models.arms))
    @test !isempty(A.port_material(models.arms["full"]))
    @test T.semantic_hash(A.port_material(models.arms["full"]))!=T.semantic_hash(A.port_material(models.arms["none"]))
end
