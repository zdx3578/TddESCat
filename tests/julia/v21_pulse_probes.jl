using Test,TddESCat

@testset "同图返原脉冲只提出未触域内的重复支撑，跨域预测保持未知" begin
    T=TddESCat
    frame=zeros(UInt8,12,14)
    frame[4:5,5:6].=7
    frame[7:8,8:9].=7
    frame[4,10]=3
    frame[end,:].=12
    flash=copy(frame)
    flash[2,3]=flash[10,12]=2
    function observation(i,point,mid=flash)
        action=T.click_action(point)
        obs=T.PublicObservation("example","same",[frame,mid,frame],"NOT_FINISHED",0,2,action,[6],false)
        event=Dict("event_id"=>"p$i","before_ref"=>i==0 ? nothing : "p$(i-1)","action"=>action,
            "completion"=>"confirmed","response_blob"=>T.content_hash(T.JSON.json(obs.frames)),"sequence"=>i+1)
        return (;event,observation=obs)
    end
    function received(a,b)
        sample=(;event_id=b.event["event_id"],before_id=a.event["event_id"],action=6,before=frame,after=frame)
        return (;sample,action=b.event["action"],effects=(pattern=T.receipt_pattern(a,b),))
    end
    a,b,c=observation(0,(0,0)),observation(1,(1,1)),observation(2,(0,1))
    trials=[received(a,b),received(b,c)]
    function tests(trials)
        offers=NamedTuple[(;candidate=o,action=T.click_action(o.point),goal=nothing,reason="probe_visible_object")
            for o in T.intervention_scene(frame,T.public_components(frame))]
        T.bind_pulse_probes!(offers,c.observation,trials,"p2",IdDict())
        return [p for p in offers if hasproperty(p,:pulse_probe)]
    end
    points=tests(trials)
    @test length(points)==2
    @test all(p->p.pulse_probe.sources==["p1","p2"] && p.pulse_probe.bounds==(2,1,11,9),points)
    @test sort([p.candidate.point for p in points])==[(4,3),(7,6)]
    @test isempty(tests(trials[2:end]))
    for other in (observation(2,(1,1)),observation(2,(5,5)),observation(2,(0,1),frame))
        @test isempty(tests([first(trials),received(b,other)]))
    end
    predict(pos)=T.freeze_response_operator(trials,"p2",frame,T.click_action(pos))
    @test predict((4,3)).status=="unseen" && isnothing(predict((4,3)).phase)
    @test predict((0,5)).phase.scope=="distinct_contacts"
    @test predict((1,1)).phase.scope=="exact"
    probe=(source=:intervention,action=T.click_action((4,3)),reason="probe_visible_object",question="b",
        ready=true,control=false,unit=:observation,unvisited=false,comparison_scope="b",pulse_probe=first(points).pulse_probe)
    other=(source=:base,action=Dict("id"=>1),reason="uncovered",question="a",ready=true,
        control=false,unit=:public_coverage,unvisited=true,comparison_scope="a")
    ready=Set(["a","b"])
    inputs=(;protect=true,compatible=true,enabled=true,remaining=12,experiment_deadline_version=1,
        branches=Set{String}(),history=Set{String}(),coverage_start=false,scientific_domains=Dict())
    rank(;kwargs...)=T.select_action_group(NamedTuple[other,probe],ready,ready,0,merge(inputs,(;kwargs...)))
    result=rank()
    @test result.choice==probe && !result.choice.control
    @test result.comparison.pulse_experiment.changed_command
    @test result.comparison.pulse_experiment.without.action==other.action
    @test rank(;pulse_experiments=false).choice==other
    @test rank(;coverage_start=true).choice==other

    guide=merge(probe,(;question="held",pulse_probe=(;transfer=[(;advance="previous")],same_command=true)))
    relation=merge(other,(;source=:relation,question="b",comparison_scope="b",action=probe.action,
        reason="probe_blocked_query",subject=((;reopened=()),),unit=:controlled_contrast))
    joint(q=guide,r=relation;kwargs...)=T.select_action_group(NamedTuple[other,r,q,q],ready,ready,0,merge(inputs,(;kwargs...)))
    shared=joint()
    @test shared.choice==relation && !shared.choice.control
    @test shared.comparison.pulse_experiment.also_tests==["held"]
    @test shared.comparison.pulse_experiment.without.action==other.action
    @test joint(guide,merge(relation,(;source=:endpoint,reason="test_endpoint_transform"))).choice.source==:endpoint
    @test joint(;pulse_experiments=false).choice==other
    @test joint(;coverage_start=true).choice==other
    @test joint(merge(guide,(;action=T.click_action((4,4))))).choice==other
    @test joint(merge(guide,(;pulse_probe=(;transfer=guide.pulse_probe.transfer)))).choice==other
    @test joint(merge(guide,(;ready=false))).choice==other
    @test joint(guide,merge(relation,(;unit=:observation))).choice==other
    @test joint(guide,merge(relation,(;control=true))).choice==other

    colored=copy(frame)
    colored[4:5,5:6].=8
    colored[end,end-1:end].=11
    sample=(;event_id="p3",before_id="p2",action=6,before=frame,after=colored)
    extension(s)=NamedTuple[trials...,(;sample=s,action=T.click_action((4,3)),effects=nothing)]
    history=extension(sample)
    target=T.click_action((7,6))
    current=T.PublicObservation("example","same",[colored],"NOT_FINISHED",0,2,target,[6],false)
    offers=NamedTuple[merge(probe,(;action=target,candidate=(point=(7,6),),goal=nothing))]
    T.bind_pulse_probes!(offers,current,history,"p3",IdDict())
    updated=only(offers)
    @test updated.pulse_probe.transform==(;color=8,sources=["p3"])
    @test updated.pulse_probe.target==(7,6,2,2,7)
    transfer=T.freeze_response_operator(history,"p3",colored,target)
    @test transfer.status=="forecast" && isempty(transfer.sources)
    @test transfer.scope==["p1","p2","p3"] && isnothing(transfer.phase)
    @test [p.kind for p in transfer.parts]==["recolor","strip"]
    @test transfer.parts[1].writes==[(x,y,7,8) for x in 7:8 for y in 6:7]
    @test transfer.parts[2].writes==[(x,11,12,11) for x in 10:11]
    @test T.freeze_response_operator(history,"p3",colored,target;repaint=false).status=="unseen"
    @test T.freeze_response_operator(history,"p3",colored,T.click_action((8,7))).status=="unseen"
    ordinary=merge(other,(;source=:intervention,reason="distinguish_uncovered_coordinate",unvisited=false))
    round=Set(["a"])
    @test isempty(T.slot_reopen([ordinary,probe],round;repaint=true))
    @test isempty(T.slot_reopen([other,updated],round;repaint=true))
    @test isempty(T.slot_reopen([merge(ordinary,(control=true,)),updated],round;repaint=true))
    admission=T.slot_reopen([ordinary,updated],round;repaint=true)
    @test admission==["b"]
    changed=T.select_action_group(NamedTuple[ordinary,updated],ready,ready,0,merge(inputs,(pulse_reopened=admission,)))
    @test changed.choice==updated
    @test changed.comparison.pulse_experiment.reopened==admission
    @test changed.comparison.pulse_experiment.without.action==ordinary.action
    for (x,y,value) in [(4,3,7),(0,0,2)]
        partial=copy(colored)
        partial[y+1,x+1]=value
        altered=extension(merge(sample,(after=partial,)))
        @test T.freeze_response_operator(altered,"p3",partial,target).status=="unseen"
    end
    failed=(;event_id="p4",before_id="p3",action=6,before=colored,after=colored)
    push!(history,(;sample=failed,action=target,effects=nothing))
    @test isnothing(T.pulse_repaint(T.response_timeline(history,1:4,IdDict())))
end

@testset "从异域示例归纳小图与可试位置，撤证和方向冲突保留未决" begin
    T=TddESCat
    slots=[(i,j) for i in 0:2 for j in 0:2 if (i,j)!=(1,1)]
    function board(examples)
        frame=zeros(UInt8,16,60)
        for (n,signal) in enumerate(examples)
            x,y=15*(n-1)+3,3
            for ((i,j),ink) in zip(slots,signal)
                frame[y+4+j,x+4+i]=parse(Int,ink)
                frame[y+4*j:y+4*j+2,x+4*i:x+4*i+2].=n==4 || ink=='3' ? 7 : 6
            end
        end
        return frame
    end
    function project(frame)
        boxes=T.response_rectangles(frame)
        peers=[b for b in boxes if b[1]>46 && b[3:4]==(3,3)]
        return T.pulse_projection(frame,boxes,peers,(46,1,58,13))
    end
    frame=board(("13313131","33111133","11333331","31133313"))
    projection=project(frame)
    @test projection.examples==[(2,2),(17,2),(32,2)]
    @test projection.hole==(1,1) && projection.symmetries==[(0,0,0)]
    @test projection.colors==[7,6,6,7,7,7,6,7]
    peers=[b for b in T.response_rectangles(frame) if b[1]>46 && b[3:4]==(3,3)]
    eligible(color)=[b for b in peers if !isnothing(T.guided_pulse(
        (;peers,target=b,transform=(;color)),projection))]
    @test T.pulse_center.(eligible(6))==[(48,7),(48,11),(56,7)]
    @test isempty(eligible(5))
    # The intermediate image must independently show the entire final fill.
    source=copy(frame)
    for x in (8,23,38,53)
        source[8,x]=6
    end
    source[11:13,48:50].=6
    source[7:9,56:58].=6
    visible=copy(source)
    visible[7:9,48:50].=6
    action=T.click_action((48,7))
    event=Dict("event_id"=>"next","before_ref"=>"prev","command_ref"=>"c","action"=>action)
    probe=(;peers,target=peers[2],projection,bounds=(46,1,58,13),transform=(;color=6,sources=["test"]))
    d=T.parse_json(T.JSON.json((;before_ref="prev",command_id="c",action,
        task_arbitration=(;choice=(;action,pulse_probe=probe)))))
    scene=copy(frame)
    scene[:,1:45].=0
    scene[8,53]=8
    view(frames,level)=T.PublicObservation("example","same",frames,"NOT_FINISHED",level,2,action,[6],false)
    prior=view([source],0)
    restore(f,decision=d)=T.guide_template(event,prior,view(f,1),decision)
    t=restore([visible,scene])
    @test (t.keep,t.fill,t.marked)==(3,1,6)
    @test isnothing(restore([scene]))
    @test isnothing(restore([source,scene]))
    @test isnothing(restore([visible,scene],Dict()))
    @test_throws ErrorException restore([visible,scene],merge(d,Dict("before_ref"=>"other")))
    function propose(templates,screen=scene)
        offers=NamedTuple[(;candidate=(;point=T.pulse_center(b)),reason="probe_visible_object",goal=nothing)
            for b in peers]
        T.transfer_guides!(offers,templates,screen,T.response_rectangles(screen))
        return [o for o in offers if hasproperty(o,:pulse_probe)]
    end
    recovered=propose([t])
    @test [p.candidate.point for p in recovered]==[(48,7),(48,11),(56,7)]
    @test all(p->p.pulse_probe.same_command,recovered)
    @test all(p->p.pulse_probe.desired==8 && only(p.pulse_probe.transfer).advance=="next",recovered)
    @test isempty(propose(NamedTuple[]))
    @test isempty(propose([t,merge(t,(;advance="other",keep=1,fill=3))]))
    bad=copy(scene)
    bad[8,53]=7
    @test isempty(propose([t],bad))
    # Symmetric references can admit competing orientations on the query.
    @test isnothing(project(board(("13133313","31311313","13133313","31133313"))))
    @test isnothing(project(board(("13313131","13313131","13313131","31133313"))))
    conflict=copy(frame)
    conflict[7,7]=3
    @test isnothing(project(conflict))
    frame[:,1:32].=0
    @test isnothing(project(frame))
end

@testset "多处同形实收生成定向改色，逆例与条带独立验证" begin
    T=TddESCat
    start=zeros(UInt8,13,17)
    for x in (2,6,10,14)
        start[3:5,x:x+2].=7
    end
    start[end,:].=9
    function issued(history,x,c;extra=false,tick=1)
        f=isempty(history) ? start : last(history).sample.after
        g=copy(f)
        g[3:5,x:x+2].=c
        n=findlast(==(9),g[end,:])
        g[end,n-tick+1:n].=3
        extra && (g[7,7]=6)
        i=length(history)
        sample=(;event_id="r$(i+1)",before_id="r$i",action=6,before=f,after=g)
        return NamedTuple[history...,(;sample,action=T.click_action((x,3)),effects=nothing)]
    end
    function predict(history,x;kwargs...)
        last=history[end].sample
        return T.freeze_response_operator(history,last.event_id,last.after,T.click_action((x,3));kwargs...)
    end
    colored(p)=any(part->part.kind=="recolor",p.parts)
    a=issued([],2,4)
    unused=IdDict()
    @test isnothing(T.repaint_response!(NamedTuple[],[],start,(6,10,3),unused))
    @test isnothing(T.repaint_response!(NamedTuple[],a,start,(6,10,3),unused))
    @test isempty(unused)
    @test !colored(predict(a,10))
    b=issued(a,6,4)
    got=predict(b,10)
    @test got.status=="forecast" && got.scope==["r1","r2"]
    @test [p.kind for p in got.parts]==["recolor","strip"]
    @test got.parts[1].writes==[(x,y,7,4) for x in 9:11 for y in 2:4]
    @test got.parts[2].writes==[(14,12,9,3)]
    @test !colored(predict(b,10;repaint=false))
    @test !colored(predict(b,6))
    c=issued(b,2,7)
    backward=predict(c,6)
    @test backward.parts[1].sources==["r3"] && backward.scope==["r1","r2","r3"]
    @test backward.parts[1].writes==[(x,y,4,7) for x in 5:7 for y in 2:4]
    @test predict(c,2).parts[1].sources==["r1","r2"]
    @test !colored(predict(issued(a,2,7),10))
    for bad in (issued(a,6,4;tick=2),issued(a,6,4;extra=true),issued(a,6,5),issued(a,6,7;tick=0))
        @test !colored(predict(bad,10))
    end
    @test !colored(predict(b[2:end],10))
    @test !colored(predict(b,11))
    multiple=issued(b,2,5)
    again=predict(multiple,6)
    @test again.status=="forecast" && first(again.parts).color==5
    @test first(again.parts).sources==["r3"] && again.scope==["r1","r2","r3"]
    @test !colored(predict(multiple,2)) # no outgoing edge from 5
    @test !colored(predict(issued(multiple,6,7),10)) # contradictory 4→5 and 4→7
    open_path=issued(issued(multiple,2,6),6,5)
    @test first(predict(open_path,6).parts).color==6
    @test !colored(predict(open_path,2))
    @test first(predict(issued(open_path,2,7),10).parts).color==4
    @test !colored(predict(issued(b,2,5;extra=true),6))
    alternating=issued(issued(a,6,4;tick=0),10,4)
    moving=predict(alternating,14)
    @test [p.kind for p in moving.parts]==["recolor","clock"]
    @test moving.parts[2].loss==[1,0,1]
    @test moving.parts[1].sources==moving.scope==["r1","r2","r3"]
    @test !colored(predict(issued(issued(a,6,4;tick=0,extra=true),10,4),14))
    rows=T.response_timeline(alternating,1:3,IdDict())
    for patch in ((color=12,),(start="r2",),(loss=[1,1,1],),(edge=1,))
        changed=NamedTuple[merge(moving.parts[2],patch)]
        @test isnothing(T.repaint_response!(changed,rows,last(rows).after,(6,14,3),IdDict()))
    end
end

@testset "重叠区域共同决定补色，只有新位置和实测前驱能重新参加比较" begin
    T=TddESCat
    t=(;advance="prior",tile=(3,3),shape=(3,3),pitch=(4,4),hole=(1,1),
        seed=7,keep=3,fill=1,symmetries=[(0,0,0)])
    frame=zeros(UInt8,13,21)
    for x in 1:4:17,y in 1:4:9
        frame[y+1:y+3,x+1:x+3].=(x,y)==(9,5) ? 6 : 8
    end
    for (x,ink) in ((5,8),(13,6))
        frame[6:8,x+1:x+3].=3
        frame[7,x+2]=ink
    end
    frame[6,8]=frame[7,14]=frame[8,14]=1
    function candidates(f=frame,template=t;attempt=false)
        boxes=T.response_rectangles(f)
        options=NamedTuple[(;candidate=(;point=T.pulse_center(b)),reason="probe_visible_object",goal=nothing)
            for b in boxes if b[3:4]==(3,3)]
        history()=attempt ? T.response_timeline([(;sample=(;before=frame,after=f,event_id="paid"),
            action=T.click_action((2,2)),effects=nothing)],1:1,IdDict()) : ()
        T.transfer_guides!(options,[template],f,boxes;history)
        return Dict(o.candidate.point=>o.pulse_probe for o in options if hasproperty(o,:pulse_probe))
    end
    offers=candidates()
    @test offers[(2,2)].desired==6
    wide=hcat(frame,zeros(UInt8,13,6))
    for (i,ink) in enumerate((8,6,7))
        wide[2i:2i+1,23:24].=ink
    end
    palette=candidates(wide)
    @test isnothing(palette[(2,2)].desired)
    @test only(palette[(2,2)].transfer).palette.allowed==[6,7]
    @test palette[(10,10)].desired==6
    @test length(palette[(10,10)].transfer)==2
    @test !haskey(palette,(10,2))
    @test isnothing(palette[(2,2)].joint_slot.previous)
    # Two exclusions on the same tile force the third colour.
    excluded=copy(wide)
    excluded[7,14]=3
    @test candidates(excluded)[(10,6)].desired==7
    conflict=copy(wide)
    conflict[6,14]=1
    @test isempty(candidates(conflict))
    duplicate=copy(wide)
    duplicate[:,26:27]=wide[:,23:24]
    @test isempty(candidates(duplicate))
    unknown=copy(wide)
    unknown[2:4,2:4].=7
    @test !haskey(candidates(unknown),(2,2))
    @test isempty(candidates(wide,merge(t,(;symmetries=[(0,0,0),(0,1,0)]))))
    @test only(offers[(2,2)].transfer).contrast==(;slot=(9,5),other=(13,5),base=6)
    @test length(offers[(10,10)].transfer)==2
    @test !haskey(offers,(10,2))
    @test isnothing(offers[(10,10)].joint_slot.previous)
    bad=copy(frame)
    bad[6,14]=1
    @test isempty(candidates(bad))
    @test isempty(candidates(frame,merge(t,(;symmetries=[(0,0,0),(0,1,0)]))))
    @test !hasproperty(candidates(;attempt=true)[(2,2)],:joint_slot)
    painted=copy(frame)
    painted[2:4,2:4].=6
    paid=candidates(painted;attempt=true)[(10,10)]
    @test paid.joint_slot.previous==(;event_id="paid",box=(1,1,3,3,6),ink=8)
    ordinary=(;question="a",control=false,source=:intervention,reason="probe_visible_object")
    candidate=merge(ordinary,(;question="b"))
    contrast=(;question="a",control=false,source=:endpoint,reason="test_endpoint_transform",unit=:controlled_contrast)
    resume(a,p)=T.slot_reopen(NamedTuple[a,merge(candidate,(;pulse_probe=p))],Set(["a"]);repaint=true)
    @test resume(ordinary,offers[(10,10)])==["b"]
    @test isempty(resume(contrast,offers[(10,10)]))
    @test resume(contrast,paid)==["b"]
    @test isempty(resume(merge(contrast,(;endpoint_repetition=true)),paid))
    @test isempty(resume(merge(contrast,(;control=true)),paid))
    painted[1,1]=5
    @test isnothing(candidates(painted;attempt=true)[(10,10)].joint_slot.previous)
end
