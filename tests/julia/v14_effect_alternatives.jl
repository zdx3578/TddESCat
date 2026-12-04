using Test, TddESCat
const T = TddESCat

@testset "Independent complete effect proofs survive only as a whole" begin
    knowledge=T.OnlineKnowledge()
    action=Dict("id"=>1)
    frames=zeros(UInt8,5,7)
    frames[2,2]=0x01
    frames[2,4]=0x03
    frames[2,6]=0x01
    frames[4,2]=0x06
    result=copy(frames)
    result[2,2]=0x05
    result[2,4]=0x07
    result[2,6]=0x05
    result[4,2]=0x08
    groups=Dict{String,String}()
    rows=NamedTuple[]

    function query(version,port;kind="both",joint=true,heading=nothing,wrong_binding=false,
                   dependency=version*"-parent")
        x,y,color=port==1 ? (1,1,1) : (3,1,3)
        target=port==1 ? 5 : 7
        if !isnothing(heading)
            x,y,color,target=1,3,6,9
        end
        wrong_binding && (x=5)
        key=version*"-"*string(port)*"-"*kind
        head=isnothing(heading) ? (definition=key*"-output",scope=key*"-input") : heading
        ancestor=(definition=dependency,scope="scene-role")
        reads=isnothing(heading) ? [head,ancestor] : [head]
        expression=(kind="typed_before_rows",joint_output=joint ? (widths=[1,1],) : nothing)
        return (definition=key,definition_version=version,semantic_digest=key,predicate="visible-role",
            qualification=key*"-scope",action,context="scene",
            channel="port-"*string(port),operand=[(x,y,color)],port,window=:final,phase=-1,
            value=target,holds=true,semantics=:sufficient,guard="proven",expression,output_reads=reads,
            open_owner=version,output_revalidation=(),reads=["training"],qualification_origin=(read_count=1,))
    end

    offered(version;kwargs...)=[query(version,port;kwargs...) for port in 1:2]
    base,other=offered("base"),offered("other")
    clone=offered("clone";dependency="base-parent")
    split,partial=offered("split"),offered("partial")
    wrong=[query("wrong",1;wrong_binding=true),query("wrong",2)]

    function step(event_id, proposed;used=nothing, observe=result)
        before="before-"*event_id
        sequence=length(rows)+2
        event=Dict("event_id"=>event_id,"before_ref"=>before,"sequence"=>sequence,"action"=>action)
        declarations=[merge(q,(;before_ref=before,query_ref=event_id*"-"*q.definition)) for q in proposed]
        use=[(kind=:effect,q.query_ref,question="base-use",consumer=:base)
            for q in declarations if q.definition_version==used]
        frozen_bases=T.frozen_effect_alternatives(use,declarations,knowledge.query_feedback,groups)
        decision=(;effect_declarations=declarations,adopted_proofs=use,question_contracts=(),
            effect_control_alternatives=frozen_bases)
        checks=map(declarations) do q
            x,y,_=only(q.operand)
            raw_value=Int(observe[y+1,x+1])
            raw_effect=raw_value==q.value
            status=raw_effect ? :supported : :refuted
            head=first(q.output_reads)
            typed_observation=(interface=head.definition,q.operand,value=raw_value,model=q.open_owner,
                q.port,query=q.query_ref,status)
            return (;q.query_ref,q.definition,q.qualification,q.channel,q.context,q.phase,q.window,status,
                event=event_id,observable=true,raw_value,raw_effect,typed_observation,independent=!T.joint_effect_proof(q),
                joint_status=:established)
        end
        updates=Set{Pair{Tuple{String,String},Tuple{String}}}()
        for (q,c) in zip(declarations,checks)
            head=first(q.output_reads)
            c.status==:refuted && T.record_typed_output_refutation!(
                knowledge.query_feedback,head,event_id,q.query_ref,sequence;
                dependencies=knowledge.dependencies,updates)
            key=(q.definition,q.qualification)
            previous=get(knowledge.query_feedback,key,nothing)
            validation=c.status==:supported ? (event=event_id,query=q.query_ref,sequence,group=event_id) : nothing
            feedback=(;c.status,event=event_id,sequence,control_validation=validation,joint=T.joint_effect_proof(q))
            T.effect_feedback_changed!(updates,knowledge.dependencies,key,previous,feedback)
            knowledge.query_feedback[key]=feedback
        end
        choice=(;action,source=:base,question="base-use",control=!isempty(use))
        digest=T.content_hash(T.JSON.json(Vector{UInt8},decision))
        readback=T.receipt_dispatch_inputs(Dict("effect_control_alternatives"=>frozen_bases,
            "adopted_proofs"=>use),digest,before,nothing,choice)
        forecasts=[(;choice=nothing,qualification="fixture",claims=declarations)]
        compact=T.receipt_action_item((;action,chosen=nothing,reason="published_joint_effects",forecasts))
        receipt_claims=only(compact.forecasts).claims
        reads=T.receipt_effect_reads(receipt_claims,checks,use,(),event;
            alternatives=readback.decision_record["effect_control_alternatives"])
        impacts=T.apply_effect_read_impacts!(knowledge,updates,event;receipt_reads=reads)
        wire(f)=[collect(row) for row in eachrow(f)]
        check=(effect_query_checks=checks,effect_read_impacts=impacts)
        push!(rows,(;event,decision,check,reads,before=wire(frames),following=wire(observe)))
        groups[event_id]=event_id
        return (;decision,reads,impacts)
    end

    step("base-witness",base)
    step("clone-witness",clone)
    step("other-witness",other)
    step("split-left",[first(split),query("split",2;kind="another-input")])
    step("split-right",[query("split",1;kind="another-input"),last(split)])
    step("partial-witness",[first(partial),query("partial",2;kind="another-input")])
    step("different-binding",wrong)
    reused=offered("reused")
    step("reused-witness",reused)
    now_training=[merge(q,(reads=["reused-witness"],)) for q in reused]
    original=step("original",[base;clone;other;split;partial;wrong;now_training];used="base")
    alternatives=original.decision.effect_control_alternatives
    @test [a.version for a in alternatives]==["clone","other"]
    @test all(a->a.joint && length(a.ports)==2,alternatives)
    @test length(original.reads)==2
    @test all(r->length(r.origin.control_bases)==3,original.reads)
    @test Set(r.origin.control_lane for r in original.reads)==Set([1,2])
    @test all(r->any(w->w.space==("effect-qualification","other-parent"),r.watches),original.reads)
    @test isempty(original.impacts)

    parent_probe(version)=query("validation-"*version,1;joint=false,
        heading=(definition=version*"-parent",scope="scene-role"))
    first_change=step("reject-base-parent",[parent_probe("base")])
    @test length(first_change.impacts)==2
    @test all(r->r.status==:preserved && r.survivor.basis.version=="other",first_change.impacts)
    @test Set(r.survivor.query for r in first_change.impacts)==Set(only.(last(alternatives).ports))
    @test all(r->length(r.survivor.basis.queries)==2,first_change.impacts)
    @test isempty(knowledge.dependencies.invalid)

    knowledge=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(knowledge))))
    replacement=step("use-other",other;used="other")
    @test length(replacement.reads)==2 && isempty(replacement.impacts)
    second_change=step("reject-other-parent",[parent_probe("other")])
    @test length(second_change.impacts)==4
    @test all(r->r.status==:recheck && isnothing(r.survivor),second_change.impacts)
    @test knowledge.dependencies.invalid==Set(r.id for r in [original.reads;replacement.reads])

    path=get(ENV,"TD_TEST_EFFECT_ALTERNATIVES",nothing)
    isnothing(path) || T.atomic_json(path,(;rows,groups))
end
