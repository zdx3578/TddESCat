using Test,TddESCat
@testset "同主体异果触发外部条件，冻结后在新位置复算并撤回错误条件" begin
    T=TddESCat
    function trial(id,x,side,moved;history=[2,3],gap=1)
        before=zeros(UInt8,14,24)
        before[5:6,x+1:x+2].=4
        before[5:6,x+(side==:left ? 1-gap : 2+gap)].=7
        after=copy(before)
        if moved
            after[5:6,x+1:x+2].=0
            after[5:6,x+5:x+6].=4
        end
        sample=T.MotionExample(id,"pre"*id,1,before,after,history)
        return T.PublicTrial(sample,Dict("id"=>1))
    end
    p=trial("p",4,:left,true)
    n=trial("n",4,:right,false)
    rows=[p,n]
    shape=T.point_component(T.public_components(p.sample.before),(4,4))
    effect=T.EffectModel(:translation,T.shape_template(shape),nothing,[4,0],T.MotionShape(),false)
    rule=T.JointMechanism("contrast",1,[effect],[],p.sample.event_id,[T.anchor(shape)],[(0,0)],UInt8[0],nothing,nothing)
    limits=(;allow_full_frame=false,context_radii=(),history_lengths=(1,2))
    assess(rows)=[T.evaluate_joint_trial(rule,t) for t in rows]
    @test [r.verdict for r in assess(rows)]==[T.proven,T.disproven]
    fit(rows)=T.fit_joint_condition(rule,rows,limits)
    model=fit(rows)
    atoms(m)=[T.inner_predicate(a) for group in m.condition.atoms for a in T.guard_leaves(group)]
    derived(m)=filter(a->a isa T.ContrastGuard,atoms(m))
    @test model.condition.complete && model.condition.feasible
    @test any(a->a.op==:entry_count && a.shift==(1,0) && a.member==7 && !a.positive,derived(model))
    @test any(a->a.op==:entry_count && a.shift==(-1,0),derived(model))
    @test model.condition.excluded==["n"]
    @test !isempty(model.condition.origins) && all(o->isempty(o.missing) && isempty(o.exceptions),model.condition.origins)
    @test Set(T.contrast_guard_reads(model.condition))==Set(["p","n","prep","pren"])
    @test all(o->all(s->s.refines && s.scope.slot==1 && s.kind=="joint",o.sources),model.condition.origins)
    function predict(row)
        f=row.sample.before
        groups=T.public_components(f)
        T.candidate_evaluation(model,f,groups,T.enclosure_pairs(groups),row.action,row.sample.previous_actions;
            relative_transfer=true).truth
    end
    @test predict(trial("pp",12,:left,true))==T.proven
    @test predict(trial("np",12,:right,false))==T.disproven
    contrary=trial("refute",4,:left,false)
    revised=fit([rows;contrary])
    @test !revised.condition.feasible && isempty(derived(revised))
    @test isempty(revised.condition.origins)
    @test T.active_id(revised)!=T.active_id(model)
    # A different landing colour cannot authorize the rule. Only a
    # measured contradiction may be added to the discovery population.
    at_entry=trial("entry",4,:right,false;gap=3)
    @test T.evaluate_joint_trial(rule,at_entry).verdict==T.disproven
    @test !isempty(derived(fit([p,at_entry])))
    outside=trial("entry-success",4,:right,true;gap=3)
    @test isnothing(T.evaluate_joint_trial(rule,outside))
    @test predict(outside)==T.disproven
    # Two equally coloured neighbours. Only a non-adjacent contact differs.
    far=fit([trial("pp",4,:left,true;gap=2),trial("nn",4,:right,false;gap=2)])
    @test any(a->a.op==:first_contact && a.shift==(1,0) && a.width==2,derived(far))
    # A different full click cannot supply a contrast for this click.
    chosen=assess(rows)
    @test isempty(T.contrast_slices(getproperty.(rows,:sample),chosen,[(6,1,2),(6,1,3)],1))
    @test T.contrast_slices(getproperty.(rows,:sample),chosen,[(6,1,2),(6,1,2)],1)==[[1,2]]
    temporal=fit([p,trial("delayed",4,:left,false;history=[3,3])])
    @test any(a->a.op==:command_count && a.width==2,derived(temporal))
    t=first(derived(temporal))
    @test T.guard_history_width(t)==2
    @test T.evaluate_predicate(t,nothing,nothing,nothing,[2,3])==T.proven
    for history in ([0,3],[7,3],[3])
        @test T.evaluate_predicate(t,nothing,nothing,nothing,history)==T.unknown_truth
    end
    @test T.restore_dimension(T.parse_json(T.canonical_bytes(T.dimension_material(T.contrast_definition(t)))))==T.contrast_definition(t)
    # Mirror an equally distant peer outside the swept area. Local entry,
    # nearest-pigment distances and the command suffix still coincide.
    function remote(id,x,left;moved=left,height=2)
        s=trial(id,x,:left,moved)
        u=x+(left ? -4 : 5)
        s.sample.before[2:1+height,u+1].=4
        s.sample.after[2:1+height,u+1].=4
        return s
    end
    # A scaled square is a second legal mover. Disambiguating it with
    # post-action evidence would leak the answer into the condition.
    @test isnothing(T.evaluate_joint_trial(rule,remote("tie",7,true;height=1)))
    lessons=[remote("a",7,true),remote("b",7,false)]
    @test getproperty.(assess(lessons),:verdict)==[T.proven,T.disproven]
    learned=fit(lessons)
    cuts=[a for a in derived(learned) if a.op==:peer_edge]
    @test !isempty(cuts) && !isempty(learned.condition.origins)
    @test T.contrast_slices(getproperty.(lessons,:sample),assess(lessons),[T.action_key(s.action) for s in lessons],1)==[[1,2]]
    removed=T.fit_joint_condition(rule,lessons,merge(limits,
        (;contrast_ablation=Set(String(T.contrast_definition(p).name) for p in cuts))))
    function apply(m,example)
        f=example.sample.before
        groups=T.public_components(f)
        T.candidate_evaluation(m,f,groups,T.enclosure_pairs(groups),example.action,example.sample.previous_actions;
            relative_transfer=true).truth
    end
    future=remote("unseen",14,true)
    @test apply(learned,future)==T.proven
    @test apply(learned,remote("unseen-other",14,false))==T.disproven
    @test apply(removed,future)!=T.proven
    @test all(o->"unseen" ∉ o.reads,learned.condition.origins)
    @test !fit([lessons;remote("contrary",7,true;moved=false)]).condition.feasible
    if haskey(ENV,"TDDE_PEER_CASE")
        function capture(s)
            frame=s.sample.before
            support=T.point_component(T.public_components(frame),(14,4))
            (;frame=[collect(r) for r in eachrow(frame)],support)
        end
        T.atomic_json(ENV["TDDE_PEER_CASE"],(;atoms=T.predicate_record.(cuts),
            first=capture(future),other=capture(remote("later",14,false))))
    end
end
@testset "前沿全支撑相交、越界和缺读" begin
    T=TddESCat
    frame=UInt8[1 1 4;1 1 0;0 0 0]
    shape=only(s for s in T.public_components(frame) if first(s)[3]==1)
    b=T.MotionBinding(shape,T.anchor(shape))
    read(p,x=b)=T.evaluate_predicate(p,frame,x,(1,0),Int[])
    p=T.ContrastGuard(:entry_count,(1,0),1,4,1,true)
    @test read(p)==T.proven
    @test read(T.ContrastGuard(:entry_count,(1,0),1,4,2,true))==T.disproven
    @test read(T.ContrastGuard(:entry_count,(1,0),1,1,1,true))==T.disproven
    @test read(T.ContrastGuard(:entry_count,(-1,0),1,1,1,true))==T.unknown_truth
    @test read(p,nothing)==T.unknown_truth
    @test read(T.ContrastGuard(:first_contact,(1,0),2,4,1,true))==T.proven
    @test read(T.ContrastGuard(:first_contact,(1,0),2,2,1,true))==T.unknown_truth
    frame[1,1]=2
    @test read(p)==T.unknown_truth
    @test_throws ArgumentError T.ContrastGuard(:first_contact,(2,0),2,2,1,true)
    @test_throws ArgumentError T.ContrastGuard(:command_count,(0,0),1,7,1,true)
end
