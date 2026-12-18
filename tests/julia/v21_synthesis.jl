# Only original, confirmed public receipts enter the prediction / settlement test.
using Test
include("v14_recorded_click_programs.jl")

function record_synthesis(path)
    catalog=T.read_json(joinpath(@__DIR__,"../../config/official-public25-sources.json"))
    game,records=confirmed_prefix(path,10,catalog)
    agenda=T.RelationAgenda()
    memory=agenda.transitions
    public_view(e)=T.EndpointView(last(e.observation.frames),T.public_components(last(e.observation.frames)))
    generated=Dict{String,NamedTuple}()
    checks=NamedTuple[]
    for (a,b) in zip(records,Iterators.drop(records,1))
        before=public_view(a)
        event=b.event["event_id"]
        prior=a.event["event_id"]
        action=b.event["action"]
        @test b.event["before_ref"]==prior
        proposal=T.bind_transition_trials(agenda,nothing,a.observation,action,before.groups;before_ref=prior)
        frozen=isnothing(proposal) ? () : filter(t->haskey(generated,t.key),proposal.transitions)
        if !isempty(frozen)
            prediction=T.relation_prediction((;before_ref=prior),(;action),nothing,T.relation_task_record(proposal))
            for trial in frozen
                @test event ∉ trial.reads
                @test prediction.payload["predicted_values"]["endpoint-"*trial.key]==trial.expected
                @test all(q->q.before_ref==prior,trial.query_refs)
                @test all(r->r in prediction.payload["event_reads"],trial.reads)
            end
        end
        after=public_view(b)
        report=T.observe_transitions!(memory,a.observation,b.observation,event,prior,proposal,before.groups,after.groups)
        for trial in frozen
            row=only(r for r in report.checks if r.key==trial.key)
            rule=memory.candidates[trial.key].rule
            term=only(rule.selectors)
            @test rule.operation==("copy",-term.dx,-term.dy)
            @test !isempty(trial.expected.cells)
            phase=get(trial.expected,:frame_index,-1)
            frame=phase<0 ? last(b.observation.frames) : b.observation.frames[phase+1]
            for (x,y,_,value) in trial.expected.cells
                @test before.frame[y+1-term.dy,x+1-term.dx]==value
            end
            agrees=all(frame[y+1,x+1]==value for (x,y,_,value) in trial.expected.cells)
            @test row.status==(agrees ? :established : :refuted)
            if !agrees
                @test hasproperty(row,:revision)
                @test row.revision.withdrawn==trial.domain_ref
                @test all(t->t.key!=trial.key,T.transition_trials(memory,a.observation,action,before,T.relation_context(a.observation)))
            end
            push!(checks,(;event,prior,trial.key,row.status,trial.signature,claim=T.semantic_hash(trial.expected.cells)))
        end
        layer=T.synthesize_effect_programs(before,after)
        changes=Set((i[2]-1,i[1]-1) for i in CartesianIndices(before.frame) if before.frame[i]!=after.frame[i])
        for rule in layer.rules
            input=T.endpoint_input(rule,before,(0,0))
            @test !isnothing(input)
            setdiff!(changes,((x,y) for (x,y,_,_) in input))
        end
        for rule in layer.compositions, input in T.endpoint_input(rule,before,(0,0))
            @test !isnothing(input)
            setdiff!(changes,((x,y) for (x,y,_,_) in input))
        end
        @test changes==layer.uncovered
        T.expand_support_transitions!(memory,6)
        for (key,candidate) in memory.candidates
            rule=candidate.rule
            rule isa T.SupportTransform && first(rule.selectors).kind=="relative_image" || continue
            haskey(generated,key) && continue
            @test !candidate.supported
            source=candidate.witnesses[2]
            trigger=only(t for (t,ids) in memory.triggers if key in ids)
            generated[key]=(;source,candidate.phase,trigger,syntax=T.support_syntax(rule))
        end
    end
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(memory))))
    @test !isempty(generated)
    for key in keys(generated)
        c=restored.candidates[key]
        @test T.support_syntax(c.rule)==T.support_syntax(memory.candidates[key].rule)
        @test c.contradicted_contexts==memory.candidates[key].contradicted_contexts
    end
    @test !isempty(checks)
    @test allunique((r.key,r.event) for r in checks)
    @test any(r->r.status==:established,checks)
    heldout=NamedTuple[]
    if length(ARGS)>2
        # Rebind only the frozen definitions in a separate real session.
        # No source permission, mutable state, or result is transferred.
        other,examples=confirmed_prefix(abspath(ARGS[3]),12,catalog)
        @test game==other
        @test isdisjoint(Set(e.observation.guid for e in records),Set(e.observation.guid for e in examples))
        for (a,b) in zip(examples,Iterators.drop(examples,1))
            prior,event=a.event["event_id"],b.event["event_id"]
            before=public_view(a)
            action=b.event["action"]
            binding=T.transition_binding(action,before.groups)
            isnothing(binding) && continue
            trigger=(a.observation.levels_completed,action["id"],binding.profile)
            for key in sort!(collect(keys(generated)))
                definition=generated[key]
                definition.trigger==trigger || continue
                rule=restored.candidates[key].rule
                input=T.endpoint_input(rule,before,binding.origin)
                isnothing(input) && continue
                claim=T.endpoint_expectation(rule,input,before,binding.origin)
                phase=definition.phase
                boundary=T.receipt_query_boundary(a.observation,b.observation)
                @test boundary.reason==:continuous
                frame=b.observation.frames[phase==0 ? length(b.observation.frames) : phase]
                @test size(frame)==size(before.frame)
                target=T.EndpointView(frame,T.public_components(frame))
                outcome=T.endpoint_agreement(rule,claim,before,target)
                @test outcome.status in (:established,:refuted)
                push!(heldout,(;event,prior,key,outcome.status,signature=T.semantic_hash(input),claim=T.semantic_hash(claim.cells)))
            end
        end
        @test !isempty(heldout)
        @test allunique((r.key,r.event) for r in heldout)
    end
    if length(ARGS)>1
        T.atomic_json(abspath(ARGS[2]),(;scope="offline_forward_reconstruction",game,generated,checks,heldout))
    end
    @info "Offline forward checks on original public inputs" game programs=length(generated) trials=length(checks) inputs=length(unique(r.signature for r in checks)) events=length(unique(r.event for r in checks)) supported=count(r->r.status==:established,checks) refuted=count(r->r.status==:refuted,checks)
end

if !isempty(ARGS)
    @testset "原生公开记录逐前缀合成与独立重读" begin
        record_synthesis(abspath(first(ARGS)))
    end
end

@testset "有限关系的生成、竞争预测和反例" begin
    # Pure algebra over symbols from the hand calculation in chapter 03.
    # No command, receipt, environment or progress observation is created.
    layout=[(0,0),(1,0),(2,0),(2,1),(2,2),(1,2),(0,2),(0,1)]
    boxes=[(x,y,x,y) for (x,y) in layout]
    labels=[i in (1,5) for i in eachindex(boxes)]
    result=circshift(labels,2)
    batch=T.synthesize_slot_programs(boxes,labels,result)
    @test batch.status==:layer_complete
    @test length(batch.rules)==4
    @test allunique(r.target for r in batch.rules)
    @test all(labels[r.target]==result for r in batch.rules)
    @test all(r->T.refine_endpoint(r,labels,result)===r,batch.rules)
    @test all(r->isnothing(T.refine_endpoint(r,labels,labels)),batch.rules)
    moved=[T.offset_box(box,(9,1)) for box in boxes]
    graph=T.slot_neighbors(moved)
    @test all(T.landmark_sources(graph,r.program)==r.target for r in batch.rules)
    probe=[i==2 for i in eachindex(boxes)]
    function columns(input)
        map(batch.rules) do rule
            claim=T.endpoint_expectation(rule,input,nothing,(0,0))
            (;key=T.semantic_hash(rule.program),version=T.endpoint_version(rule,"expression"),expected=claim)
        end
    end
    @test T.transition_separation(columns(labels))==0
    readings=columns(probe)
    @test Set(findfirst(==(1),t.expected.colors) for t in readings)==Set((2,4,6,8))
    @test T.transition_separation(readings)==1
    @test count(r->!isnothing(T.refine_endpoint(r,probe,circshift(probe,2))),batch.rules)==1
    @test T.synthesize_slot_programs(boxes,labels,result;max_work=1).status==:work_limit
    @test T.synthesize_slot_programs(boxes,fill(nothing,8),result).status==:unbound
    @test T.synthesize_slot_programs([boxes[1:3];moved[4:8]],labels,result).status==:unresolved_coordinate
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(batch.rules))))
    @test [r.program for r in restored]==[r.program for r in batch.rules]
    for r in restored
        claim=T.endpoint_expectation(r,labels,nothing,(0,0))
        @test !T.endpoint_port_qualified((;slot_program=r.program,supported_here=true),first(T.endpoint_ports(r,claim)))
    end
end
