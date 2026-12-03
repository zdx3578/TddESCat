using TddESCat
using Test

const TS = TddESCat

function picture_entry(ref, parent, action, frame;coordinates=Dict{String,Int}(),state="NOT_FINISHED")
    observation = TS.PublicObservation("abstract-trial","test-session",[frame],state,
        0,2,merge(Dict("id"=>action),coordinates),[1,2,3,4,6],false)
    return (event=Dict("event_id"=>ref,"before_ref"=>parent),observation=observation)
end

@testset "A survey keeps the route and its ordered evidence" begin
    frame = fill(0x00,64,64)
    frame[1,1:2] .= 0x04
    spatial = TS.SpatialLearning()
    spatial.role = [(0,0,0x04),(1,0,0x04)]
    spatial.role_reads = ["role"]
    spatial.floors[0x00] = 1
    for (id,offset) in enumerate(((1,0),(0,1),(-1,0),(0,-1)))
        spatial.offsets[id] = Dict(offset=>["offset-$id"])
    end
    control = TS.VisualControl()
    control.scene.occlusion_ref = "occlusion"
    push!(control.scene.viewpoints,(0,0))
    obs = picture_entry("survey",nothing,0,frame).observation
    decision = (ranked=[(;action=Dict("id"=>id)) for id in 1:4],)
    selected = TS.scene_survey(control,spatial,obs,decision)
    @test selected.role == (0,0)
    @test selected.id == 1 && selected.destination == (1,0)
    @test selected.frontier == (62,63)
    @test selected.reads == ["role","occlusion","offset-1","offset-2"]
    @test !selected.survey.witnessed_first
    @test isnothing(TS.spatial_probe_contract(spatial,selected,obs,"survey"))
    shifted = fill(0x00,64,64)
    shifted[1,2:3] .= 0x04
    start = picture_entry("survey",nothing,0,frame)
    step = picture_entry("known-step","survey",1,shifted)
    TS.observe_spatial!(spatial,start,step,TS.observed_effects(start,step))
    informed = TS.scene_survey(control,spatial,obs,decision)
    @test informed.survey.witnessed_first
    @test informed.survey.step == (1,0) && informed.survey.viewpoint == (62,63)
    @test "known-step" in informed.reads
    learned=TS.SpatialLearning()
    TS.observe_spatial!(learned,start,step,TS.observed_effects(start,step))
    @test learned.role==spatial.role && learned.role_reads==["survey","known-step"]
    spatial.role_reads=copy(learned.role_reads)
    offer = TS.scene_survey(control,spatial,step.observation,decision)
    query = TS.spatial_probe_contract(spatial,offer,step.observation,"known-step")
    service = TS.ServiceRound()
    item = (;action=query.action,reason="ordinary_public_option")
    arb = TS.task_arbitration(item,offer,nothing,nothing,nothing;
        program=false,continuing_contact=false,conditional=false,object_probes=false,service)
    contracts = TS.freeze_question_contracts(arb,item,"known-step",(),nothing;spatial_probe=query)
    @test_throws ErrorException TS.freeze_question_contracts(arb,item,"known-step",(),nothing)
    contract = only(c for c in contracts if c.source==:spatial)
    @test contract.subject==(offer.reason,offer.frontier)
    @test contract.spatial_probe.survey==(viewpoint=offer.frontier,step=offer.destination,window=:final,scene="occlusion")
    @test contract.spatial_probe.reads==offer.reads
    control.scene.occlusion_ref="next-scene"
    next_scene=TS.scene_survey(control,spatial,step.observation,decision)
    @test next_scene.frontier==offer.frontier && next_scene.survey_domain!=offer.survey_domain
    change=TS.task_arbitration(item,next_scene,nothing,nothing,nothing;
        program=false,continuing_contact=false,conditional=false,object_probes=false,service)
    @test only(c.question for c in change.candidates if c.source==:spatial)!=contract.question
    function answer(points)
        frames=map(points) do point
            picture=zero(frame)
            if !isnothing(point)
                x,y=point
                picture[y+1,x+1:x+2].=0x04
            end
            picture
        end
        pre=step.observation
        post=TS.PublicObservation(pre.game_id,pre.guid,frames,pre.state,0,2,query.action,pre.available_actions,false)
        return TS.spatial_probe_answer(query,pre,post),last(frames)
    end
    progress,_=answer([offer.destination])
    @test progress.status==:pending && progress.reason==:survey_viewpoint_pending
    @test progress.observed.forecast_agreement==:supported && isnothing(progress.observed.viewpoint_frame)
    missed,_=answer([offer.role])
    @test missed.reason==:survey_viewpoint_pending && missed.observed.forecast_agreement==:refuted
    reached,target_frame=answer([offer.destination,offer.frontier])
    @test reached.status==:resolved && reached.reason==:survey_viewpoint_observed
    @test reached.observed.viewpoint_frame==(point=offer.frontier,phase=1,shape=size(frame),digest=TS.frame_key(target_frame))
    unresolved,_=answer([nothing,offer.frontier])
    @test unresolved.status==:pending && unresolved.reason==:spatial_window_unresolved
    @test isnothing(unresolved.observed.first_landing)
    for (ref,result) in (("first",progress),("later",reached))
        event=Dict("event_id"=>ref,"before_ref"=>"known-step","action"=>query.action,"completion"=>"confirmed")
        outcome=TS.settle_service!(service,merge(arb,(;contracts)),event;
            observations=(;spatial_probes=Dict(contract.question=>result)))
        row=only(r for r in outcome.questions if r.question==contract.question)
        @test row.status==result.status && row.observed==result.observed
        @test haskey(service.pending,contract.question)==(result.status==:pending)
    end
end

@testset "Click movement does not establish a controlled spatial role" begin
    function scene(clicked_x, mover_x)
        frame = fill(0x00,24,24)
        frame[11:13,clicked_x+1:clicked_x+5] .= 0x09
        frame[4:5,mover_x+1:mover_x+2] .= 0x08
        return frame
    end
    first = picture_entry("initial",nothing,0,scene(6,3))
    clicked = picture_entry("clicked","initial",6,scene(11,3);coordinates=Dict("x"=>8,"y"=>11))
    moved = picture_entry("moved","clicked",2,scene(11,5))
    state = TS.SpatialLearning()
    click_effects = TS.observed_effects(first,clicked)
    @test any(effect->effect.family == :translation && length(effect.before) == 15,click_effects.effects)
    @test isnothing(TS.observe_spatial!(state,first,clicked,click_effects))
    @test isempty(state.role) && isempty(state.role_reads)
    move = TS.observe_spatial!(state,clicked,moved,TS.observed_effects(clicked,moved))
    @test move.after == (5,3)
    @test state.role_reads == ["clicked","moved"]
    @test length(state.role) == 4 && all(cell->cell[3] == 0x08,state.role)
end

@testset "Public contact evidence chooses between candidate relations" begin
    frame = fill(0x00,4,5)
    frame[1,:] = [0x07,0x0c,0x02,0x00,0x00]
    frame[3,4] = 0x02
    state = TS.SpatialLearning()
    state.role = [(0,0,0x0c)]
    state.role_reads = ["motion"]
    state.offsets[2] = Dict((1,0)=>["right"])
    state.offsets[3] = Dict((-1,0)=>["left"])
    state.floors[0x00] = 1
    control = TS.VisualControl()
    field = TS.VisualField(Window(3,2,1,1),0x00,1)
    control.field = field
    same = TS.VisualValue(1,1,UInt64(1),0x02)
    different = TS.VisualValue(1,1,UInt64(1),0x07)
    left = TS.VisualSite(TS.VisualField(Window(0,0,1,1),0x00,1),different,"visible")
    right = TS.VisualSite(TS.VisualField(Window(2,0,1,1),0x00,1),same,"visible")
    control.targets[(0,0)] = left
    control.targets[(2,0)] = right
    observation = picture_entry("fresh",nothing,0,frame).observation
    domain = (ranked=[(action=Dict("id"=>id),) for id in (2,3)],)
    cold = TS.visual_plan(control,state,observation,domain,"fresh")
    @test cold.reason == "experiment_on_contact_relation"
    @test cold.id == 2
    @test cold.contact.conditions.judgment == :unknown
    facts = TS.contact_facts(control,0)
    denied = TS.ContactSample(0,(2,0),same,right,field,(1,0),2,:blocked,
        "before-block","blocked",state.role,"right",facts,"NOT_FINISHED")
    permitted = TS.ContactSample(0,(0,0),same,left,field,(1,0),3,:entered,
        "before-entry","entered",state.role,"left",facts,"NOT_FINISHED")
    append!(control.contact_samples,[denied,permitted])
    command = TS.visual_plan(control,state,observation,domain,"fresh")
    @test command.reason == "learned_visual_contact"
    @test command.id == 3
    @test command.executes_contact
    @test all(ref->ref in command.reads,["entered","blocked"])
    contradiction = TS.ContactSample(0,(0,0),same,left,field,(1,0),3,:blocked,
        "before-counterexample","later-blocked",state.role,"left",facts,"NOT_FINISHED")
    push!(control.contact_samples,contradiction)
    @test isempty(TS.fit_contact_guards(control.contact_samples).rules)
    @test TS.contact_judgment(TS.fit_contact_guards(control.contact_samples),
        TS.contact_signature(same,different)) == :unknown
end

@testset "Learned input binding and exploration" begin
    function image(x,y,palette)
        frame = fill(palette[1],24,24)
        frame[y+1:y+1,x+1:x+4] .= palette[2]
        frame[y+2:y+3,x+1:x+4] .= palette[3]
        return frame
    end
    for (palette, horizontal, vertical) in [((0x06,0x02,0x0f),2,4),((0x08,0x0c,0x04),3,1)]
        p = picture_entry("initial",nothing,0,image(5,4,palette))
        q = picture_entry("horizontal","initial",horizontal,image(9,4,palette))
        r = picture_entry("vertical","horizontal",vertical,image(9,7,palette))
        state = TS.SpatialLearning()
        TS.observe_spatial!(state,p,q,TS.observed_effects(p,q))
        TS.observe_spatial!(state,q,r,TS.observed_effects(q,r))
        @test length(state.role) == 12
        @test first(TS.measured_offset(state,horizontal)) == (4,0)
        @test first(TS.measured_offset(state,vertical)) == (0,3)
        @test TS.locate_role(last(r.observation.frames),state.role) == (9,7)
        ranked = [(action=Dict("id"=>id),) for id in (horizontal,vertical)]
        proposal = TS.spatial_experiment(state,r.observation,(;ranked))
        @test proposal.destination != (9,7)
        @test "horizontal" in proposal.reads
    end
end

@testset "An unlocalized landing updates experiment selection" begin
    frame = fill(0x00,16,16)
    frame[6:7,5:6] .= 0x04
    prior = picture_entry("probe-start",nothing,0,frame)
    role = only(filter(shape->first(shape)[3]==0x04,TS.public_components(frame)))
    model = TS.SpatialLearning()
    model.role = TS.shape_template(role)
    model.role_reads = ["bound-role"]
    origin = TS.anchor(role)
    domain = (ranked=[(;action=Dict("id"=>id)) for id in (2,3)],)
    @test TS.spatial_experiment(model,prior.observation,domain).id == 2
    changed = copy(frame)
    changed[6:7,5:6] .= 0x07
    reply = picture_entry("unlocalized-landing","probe-start",2,changed)
    @test isnothing(TS.observe_spatial!(model,prior,reply,TS.observed_effects(prior,reply)))
    @test TS.motion_evidence(model,origin,2,frame,0;current=true).status == :untested
    @test TS.spatial_experiment(model,prior.observation,domain).id == 3
    @test isnothing(TS.spatial_unbound(model,origin,[2],prior.observation))

    altered = copy(frame)
    altered[13,13] = 0x09
    fresh = picture_entry("new-context",nothing,0,altered).observation
    @test TS.spatial_experiment(model,fresh,domain).id == 3
    reconsidered = TS.spatial_unbound(model,origin,[2],fresh)
    @test reconsidered.id == 2 && reconsidered.unlocated_before == 1
    base = (;action=Dict("id"=>1),reason="ordinary_public_option")
    experiment = (;action=Dict("id"=>3),round=1)
    service = TS.ServiceRound()
    offered = TS.task_arbitration(base,reconsidered,nothing,nothing,experiment;
        program=false,continuing_contact=false,conditional=false,object_probes=false)
    push!(service.remaining,only(p.question for p in offered.candidates if p.source==:experiment))
    service.number=1
    selected = TS.task_arbitration(base,reconsidered,nothing,nothing,experiment;
        program=false,continuing_contact=false,conditional=false,object_probes=false,service)
    @test selected.choice.source == :experiment && selected.choice.action == experiment.action
end

@testset "A frozen spatial probe measures the original ordered windows" begin
    function scene(points...)
        frame=fill(0x00,9,12)
        for (x,y) in points
            frame[y+1:y+2,x+1:x+2].=0x04
        end
        return frame
    end
    source=picture_entry("source",nothing,0,scene((2,2)))
    before=picture_entry("translated","source",1,scene((4,2)))
    model=TS.SpatialLearning()
    TS.observe_spatial!(model,source,before,TS.observed_effects(source,before))
    service=TS.ServiceRound()
    function ticket(id)
        proposal=TS.spatial_unbound(model,(4,2),[id],before.observation)
        query=TS.spatial_probe_contract(model,proposal,before.observation,"translated")
        item=(;action=Dict("id"=>id),reason="ordinary_public_option")
        arb=TS.task_arbitration(item,proposal,nothing,nothing,nothing;
            program=false,continuing_contact=false,conditional=false,object_probes=false,service)
        contracts=TS.freeze_question_contracts(arb,item,"translated",(),nothing;spatial_probe=query)
        contract=only(c for c in contracts if c.source==:spatial)
        return merge(arb,(;contracts)),contract
    end
    function settle(arb,contract,ref,frames)
        pre=before.observation
        after=TS.PublicObservation(pre.game_id,pre.guid,frames,pre.state,0,2,contract.action,pre.available_actions,false)
        answer=TS.spatial_probe_answer(contract.spatial_probe,pre,after)
        event=Dict("event_id"=>ref,"before_ref"=>"translated","action"=>contract.action,"completion"=>"confirmed")
        result=TS.settle_service!(service,arb,event;observations=(;spatial_probes=Dict(contract.question=>answer)))
        return only(r for r in result.questions if r.question==contract.question)
    end
    arb,first_question=ticket(2)
    unseen=settle(arb,first_question,"ambiguous",[scene((2,2),(7,2)),scene((4,2))])
    @test unseen.status==:pending && unseen.reason==:spatial_window_unresolved
    @test unseen.observed.phases[1].status==:ambiguous && isnothing(unseen.observed.first_landing)
    @test unseen.observed.final.point==(4,2)
    arb,other_question=ticket(3)
    @test other_question.question!=first_question.question
    result=settle(arb,other_question,"rebound",[scene((7,2)),scene((4,2))])
    @test result.status==:resolved && result.reason==:spatial_transport_observed
    @test result.observed.first_landing==(7,2) && result.observed.final.point==(4,2)
    @test result.spatial_probe.reads==["source","translated"]
    @test haskey(service.pending,first_question.question) && !haskey(service.pending,other_question.question)

    action=Dict("id"=>1)
    item=(;action,reason="ordinary_public_option")
    proposal=TS.spatial_experiment(model,before.observation,(;ranked=[item]))
    @test proposal.reason=="experiment_at_learned_spatial_frontier" && hasproperty(proposal,:probe_scope)
    arb=TS.task_arbitration(item,proposal,nothing,nothing,nothing;
        program=false,continuing_contact=false,conditional=false,object_probes=false)
    query=TS.spatial_probe_contract(model,proposal,before.observation,"translated")
    contracts=TS.freeze_question_contracts(arb,item,"translated",(),nothing;spatial_probe=query)
    contract=only(c for c in contracts if c.source==:spatial)
    @test contract.subject[2]==query.forecast.frontier && query.forecast.role_reads==model.role_reads
    for (point,agreement) in ((query.forecast.destination,:supported),((4,2),:refuted))
        next=picture_entry("result","translated",1,scene(point)).observation
        outcome=TS.spatial_probe_answer(query,before.observation,next)
        @test outcome.status==:resolved && outcome.observed.forecast_agreement==agreement
    end
end

@testset "A verified rotation keeps the role bound without borrowing motion evidence" begin
    sprite = UInt8[4 4 4; 9 9 9; 9 9 9]
    turned = rotl90(sprite)
    function scene(sprite,x,y;duplicate=false)
        frame = fill(0x01,20,20)
        h,w = size(sprite)
        frame[y+1:y+h,x+1:x+w] .= sprite
        duplicate && (frame[12:11+h,12:11+w] .= sprite)
        return frame
    end
    p = picture_entry("initial",nothing,0,scene(sprite,2,3))
    q = picture_entry("translated","initial",1,scene(sprite,4,3))
    r = picture_entry("turned","translated",2,scene(turned,4,5))
    s = picture_entry("after-turn","turned",3,scene(turned,6,5))
    state = TS.SpatialLearning()
    TS.observe_spatial!(state,p,q,TS.observed_effects(p,q))
    @test isempty(state.orientations)
    scope = deepcopy(state)
    duplicate = picture_entry("ambiguous","translated",2,scene(turned,4,5;duplicate=true))
    @test isnothing(TS.observe_spatial!(scope,q,duplicate,TS.observed_effects(q,duplicate)))
    @test isempty(scope.orientations)
    move = TS.observe_spatial!(state,q,r,TS.observed_effects(q,r))
    @test move.after == (4,5) && move.orientation_before == 1 && move.orientation_after == 2
    @test state.role_reads == ["initial","translated","turned"]
    @test TS.locate_role(last(r.observation.frames),state) == (4,5)
    @test isnothing(TS.locate_role(last(duplicate.observation.frames),state))
    @test first(TS.measured_offset(state,2)) == (0,2)
    rotated_at_prior = scene(turned,4,3)
    @test TS.motion_evidence(state,(4,3),2,last(q.observation.frames),1;current=true).status == :witnessed
    @test TS.motion_evidence(state,(4,3),2,rotated_at_prior,1;current=true).status == :untested
    @test TS.motion_evidence(state,(4,3),2,rotated_at_prior,1;current=false).status == :conflict
    ranked = [(action=Dict("id"=>id),) for id in 1:3]
    next = TS.spatial_experiment(state,r.observation,(;ranked))
    @test next.id == 3 && next.role == (4,5) && "turned" in next.reads
    continued = TS.observe_spatial!(state,r,s,TS.observed_effects(r,s))
    @test continued.after == (6,5) && continued.orientation_before == continued.orientation_after == 2
    @test length(state.orientations) == 1
    start = last(r.observation.frames)
    recovered = TS.rebind_spatial(state,start,"public-reset";retain_motion=true)
    @test TS.locate_role(start,recovered) == (4,5)
    @test recovered.orientations == state.orientations && last(recovered.role_reads) == "public-reset"
    @test TS.measured_offset(recovered,2) == TS.measured_offset(state,2)
    @test recovered.offsets !== state.offsets
    @test isempty(recovered.visits) && isempty(recovered.layouts)
    @test TS.motion_evidence(recovered,(4,5),3,start,2;current=true).status == :untested
    other = TS.rebind_spatial(state,start,"advanced")
    @test !isempty(other.role) && isempty(other.offsets)
    ambiguous = TS.rebind_spatial(state,last(duplicate.observation.frames),"ambiguous-reset";retain_motion=true)
    @test isempty(ambiguous.role) && isempty(ambiguous.offsets)

    @testset "A same-position preparation reaches another spatial experiment" begin
        blocked = picture_entry("blocked","translated",2,scene(sprite,4,3))
        turned_in_place = picture_entry("prepared","blocked",3,scene(turned,4,3))
        checked_turn = picture_entry("checked-turn","prepared",3,scene(turned,4,3))
        moved = picture_entry("prepared-effect","checked-turn",2,scene(turned,4,6))
        model = TS.SpatialLearning()
        for (before,after) in ((p,q),(q,blocked),(blocked,turned_in_place),
                (turned_in_place,checked_turn),(checked_turn,moved))
            TS.observe_spatial!(model,before,after,TS.observed_effects(before,after))
        end
        ranked = [(action=Dict("id"=>id),) for id in (2,3)]
        proposal = TS.spatial_experiment(model,q.observation,(;ranked))
        @test proposal.id == 3 && proposal.destination == (4,3) && proposal.frontier == (4,9)
        @test proposal.pose == (before=1,after=2)
        @test all(in(proposal.reads),["prepared","prepared-effect"])
        baseline = (;action=Dict("id"=>2),reason="ordinary_public_option")
        experiment = (;action=Dict("id"=>2),round=1)
        service=TS.ServiceRound()
        offered=TS.task_arbitration(baseline,proposal,nothing,nothing,experiment;
            program=false,continuing_contact=false,conditional=false,object_probes=false)
        push!(service.remaining,only(p.question for p in offered.candidates if p.source==:spatial))
        service.number=1
        selection = TS.task_arbitration(baseline,proposal,nothing,nothing,experiment;
            program=false,continuing_contact=false,conditional=false,object_probes=false,service)
        @test selection.choice.source == :spatial && selection.choice.action == Dict("id"=>3)
        continued = TS.spatial_experiment(model,turned_in_place.observation,(;ranked))
        @test continued.id == 2 && continued.destination == (4,6)

        failed = picture_entry("terminal","blocked",3,scene(turned,4,3);state="GAME_OVER")
        movement = TS.observe_spatial!(model,blocked,failed,TS.observed_effects(blocked,failed))
        @test !movement.continuable && movement.orientation_after == 2
        @test isnothing(TS.spatial_experiment(model,q.observation,(;ranked)))
    end
end

@testset "A visible compact region can guide an experiment without a context field" begin
    frame = fill(0x01,24,24)
    frame[9:10,7:8] .= 0x04
    frame[9:10,19:20] .= 0x09
    model = TS.SpatialLearning()
    model.role = [(x,y,0x04) for x in 0:1 for y in 0:1]
    model.role_reads = ["bound-position"]
    model.floors[0x01] = 1
    model.offsets[1] = Dict((0,-2)=>["up-observation"])
    model.offsets[4] = Dict((2,0)=>["right-observation"])
    obs = picture_entry("visible-region",nothing,0,frame).observation
    ranked = [(action=Dict("id"=>id),) for id in (1,4)]
    decision = (;ranked)
    function grounded(frame)
        return TS.ReceiptRegions("visible-region",[TS.frame_regions(frame)],
            Union{Nothing,Int}[nothing],Union{Nothing,NamedTuple}[nothing])
    end
    @test TS.spatial_experiment(model,obs,decision).id == 1
    regions = grounded(frame)
    probe = TS.spatial_experiment(model,obs,decision;regions)
    @test probe.id == 4 && probe.destination == (8,8)
    @test probe.region_probe.point == (18,8) && probe.region_probe.status == :unresolved
    @test all(in(probe.reads),["visible-region","bound-position","right-observation"])
    @test last(regions.frames).groups[probe.region_probe.region] ==
        [(x,y,0x09) for x in 18:19 for y in 8:9]
    model.visits[(18,8)] = 1
    model.layouts[(18,8)] = fill(0x09,4)
    @test TS.spatial_experiment(model,obs,decision;regions).id == 1
    changed = copy(frame)
    changed[9:10,19:20] .= 0x07
    fresh = picture_entry("visible-region",nothing,0,changed).observation
    @test TS.spatial_experiment(model,fresh,decision;regions=grounded(changed)).id == 4
end

@testset "Observed motifs and temporal evidence" begin
    pixels = fill(0x0f,20,32)
    support = [(0,0),(1,0),(2,0),(0,1),(2,2)]
    for (x,y,s) in [(2,3,2),(23,12,1)]
        pixels[y:y+3s+1,x:x+3s+1] .= 0x02
        for (u,v) in support
            pixels[y+v*s+1:y+(v+1)*s,x+u*s+1:x+(u+1)*s] .= 0x0d
        end
    end
    motifs = TS.visual_motifs(pixels,10)
    pair = [m for m in motifs if m.field.background == 0x02 && m.value.width == m.value.height == 3]
    @test sort!([m.field.scale for m in pair]) == [1,2]
    @test allequal(m.value for m in pair)
    @test TS.motif_contrast_boundary(pixels,first(pair).field,3)
    clipped = fill(first(pair).field.background,size(pixels))
    bounds = first(pair).field.box
    ys = bounds.y+1:bounds.y+bounds.height
    xs = bounds.x+1:bounds.x+bounds.width
    clipped[ys,xs] = pixels[ys,xs]
    @test !TS.motif_contrast_boundary(clipped,first(pair).field,3)

    original = first(pair).value
    op = (true,true,false)
    after = TS.visual_transform(original,op)
    other = TS.VisualValue(3,3,UInt64(227),0x0d)
    updates = Dict((0x01,)=>[TS.VisualTransition(original,after,"first"),
        TS.VisualTransition(other,TS.visual_transform(other,op),"second")])
    fresh = TS.VisualValue(3,3,UInt64(373),0x0d)
    hypothesis = TS.visual_prediction(updates,(0x01,),fresh)
    @test hypothesis.value == TS.visual_transform(fresh,op)
    @test Set(hypothesis.reads) == Set(["first","second"])
    @test isnothing(TS.visual_prediction(updates,(0x00,),fresh))

    period = [(2,3),(6,3),(6,6),(2,6)]
    samples = Dict(i=>TS.LandmarkObservation(period[mod1(i+1,4)],"frame-$i") for i in 0:9 if i != 3)
    @test TS.infer_landmark_period(samples,(4,3)).positions == period
    samples[6] = TS.LandmarkObservation((10,10),"contradictory")
    @test isnothing(TS.infer_landmark_period(samples,(4,3)))
end
