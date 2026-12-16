using Test, TddESCat
const TC = TddESCat

@testset "共享标量回执逐定义恢复和撤证" begin
    action=Dict("id"=>1)
    row(i)=(;definition="d$i",qualification="q$i",query_ref="r$i",definition_version="v",
        semantic_digest="digest",before_ref="previous",action,window=:final,phase=-1,context="same",
        channel="count-X",guard="proven",predicate="g",holds=true,value=1,semantics=:sufficient,
        reads=["prior"],definition_reads=["source"],relation_reads=(),port=1,independent_port=true,operand_digest="key")
    raw=NamedTuple[row(i) for i in 1:100]
    raw[3]=merge(raw[3],(guard="disproven",holds=nothing,))
    raw[4]=merge(raw[4],(guard="disproven",holds=false,semantics=:total,))
    raw[5]=merge(raw[5],(reads=["other"],))
    raw[7]=merge(raw[7],(definition_reads=["unrelated"],))
    shared=TC.freeze_receipt_claims(raw)
    @test shared isa TC.SharedReceiptClaims
    @test length(shared.templates)==5
    @test collect(shared)==raw
    @test TC.freeze_receipt_claims([merge(q,(value=i,)) for (i,q) in enumerate(raw)]) isa TC.FrozenReceiptClaims
    @test TC.freeze_receipt_claims([merge(q,(open_owner="typed",)) for q in raw]) isa TC.FrozenReceiptClaims
    old=TC.pack_cognition(TC.FrozenReceiptClaims(raw))
    saved=TC.pack_cognition(shared)
    @test length(saved.nodes)<length(old.nodes)÷2
    restored=TC.unpack_cognition(TC.parse_json(TC.JSON.json(saved)))
    @test restored isa TC.SharedReceiptClaims && collect(restored)==raw
    @test_throws ErrorException TC.SharedReceiptClaims(shared.templates,[0],["d"],["q"],["r"])

    before=zeros(UInt8,8,8)
    before[4:5,3:4].=3
    motion=only(s for s in TC.public_components(before) if first(s)[3]==3)
    effect=TC.EffectModel(:translation,TC.shape_template(motion),nothing,[1,0],TC.ColorCell[],false)
    model=TC.JointMechanism("test",1,[effect],String[],"e0",[TC.anchor(motion)],[(0,0)],UInt8[0],nothing,nothing)
    selected=TC.evaluate_joint_rule(model,before,[motion],[],action)
    choice=(;model,selected.fragments)
    effects=TC.PublicEffects("e1","e0",action,1,1,TC.LocalEffect[],TC.Pixel[],
        String[],Dict{String,Any}(),true,1,TC.MeterBinding[],String[])
    function settle(claims,outputs)
        knowledge=TC.OnlineKnowledge()
        checks=TC.settle_effect_queries!(knowledge,[(;choice,claims)],before,effects,[motion];
            original_program_outputs=outputs)
        return checks,knowledge.query_feedback
    end
    for outputs in (Dict(),Dict("r1"=>(value=1,),"r2"=>(value=0,)))
        checks,feedback=settle(restored,outputs)
        @test (checks,feedback)==settle(raw,outputs)
        @test [r.query_ref for r in checks]==[q.query_ref for q in raw]
        @test checks[3].status==:inapplicable
        if !isempty(outputs)
            @test checks[1].status==:supported && checks[2].status==:refuted
            @test feedback[("d1","q1")].status!=feedback[("d2","q2")].status
        end
    end
end

@testset "Frozen receipt claims reuse checkpoint nodes and detach from live evidence" begin
    action = Dict("id"=>2)
    source_action = copy(action)
    source_reads = ["training","before"]
    source_binding = TC.ColorCell[(2,3,0x04)]
    source_relation = [(definition="guard",support=source_binding,method_reads=source_reads)]
    output_reads = [(definition="typed-output",scope="role-scope")]
    function claim(i)
        return (;definition="definition-$i",definition_version="definition-version",semantic_digest="version-digest",
            context="scene",qualification="qualification-$i",query_ref="query-$i",before_ref="before",
            action=source_action,window=:final,phase=-1,predicate="predicate",semantics=:sufficient,
            channel="translation-2-3",guard="proven",holds=true,value=(3,0),reads=source_reads,port=1,
            relation_reads=source_relation,open_owner="motion",operand=source_binding,output_interface="typed-output",
            output_reads,qualification_origin=(read_count=2,),output_revalidation=NamedTuple[])
    end
    choice = (model=(id="motion",),fragments=[(basis=source_binding,)])
    forecasts = [(;choice,qualification="published_joint_effects",claims=claim.(slots))
        for slots in (1:30,31:60)]
    item = (;action,chosen=nothing,reason="published_joint_effects",forecasts)
    compact = TC.receipt_action_item(item)
    groups = compact.forecasts
    first_claim,other_claim = first(first(groups).claims),first(last(groups).claims)
    @test first(groups).claims isa TC.FrozenReceiptClaims
    @test first_claim.reads === other_claim.reads
    @test first_claim.operand === other_claim.operand === only(first_claim.relation_reads).support
    @test first_claim.output_reads === other_claim.output_reads
    @test first_claim.action !== source_action && first_claim.reads !== source_reads
    @test first(groups).choice.fragments === choice.fragments

    legacy_item = merge(compact,(forecasts=[merge(g,(claims=collect(g.claims),)) for g in groups],))
    state = (;feedback=Dict("qualification-1"=>"supported"),source_reads,source_binding)
    function checkpoint(epoch,item,stage)
        ticket = (;kind=:action,decision_sha256="frozen-dispatch",item)
        run = stage==:dispatch ? (;state,ticket,intervention=nothing) :
            (;state,ticket=nothing,intervention=(;stage,ticket))
        packed = TC.pack_cognition((;run);epoch)
        wire = TC.parse_json(TC.JSON.json((;schema_version=1,epoch.types,epoch.nodes,packed.root)))
        return (;packed,wire)
    end
    epoch,legacy_epoch = TC.CognitiveEpoch(),TC.CognitiveEpoch()
    first_dispatch = checkpoint(epoch,compact,:dispatch)
    checkpoint(legacy_epoch,legacy_item,:dispatch)

    source_action["id"] = 3
    push!(source_reads,"after-dispatch")
    source_binding[1] = (5,3,0x07)
    state.feedback["qualification-1"] = "refuted"
    ingested = checkpoint(epoch,compact,:source_semantics)
    legacy_ingested = checkpoint(legacy_epoch,legacy_item,:source_semantics)
    @test ingested.packed.examined + 60 <= legacy_ingested.packed.examined

    restored = TC.unpack_cognition(ingested.wire).run
    restored_groups = restored.intervention.ticket.item.forecasts
    @test restored.state.feedback["qualification-1"] == "refuted"
    @test restored.state.source_reads == ["training","before","after-dispatch"]
    @test only(first(restored_groups).choice.fragments).basis === restored.state.source_binding
    @test restored.state.source_binding == TC.ColorCell[(5,3,0x07)]
    @test first(first(restored_groups).claims).action == Dict("id"=>2)
    @test first(first(restored_groups).claims).reads == ["training","before"]
    @test first(first(restored_groups).claims).operand == TC.ColorCell[(2,3,0x04)]
    @test first(first(restored_groups).claims).reads === first(last(restored_groups).claims).reads
    @test map(g->collect(g.claims),restored_groups) == map(g->collect(g.claims),groups)

    resumed = TC.CognitiveEpoch()
    resumed_dispatch = TC.unpack_cognition(first_dispatch.wire;epoch=resumed).run
    @test first(resumed_dispatch.ticket.item.forecasts).claims isa TC.FrozenReceiptClaims
    @test first(first(resumed_dispatch.ticket.item.forecasts).claims).query_ref == "query-1"
    fitted = checkpoint(epoch,compact,:event_fit)
    @test TC.unpack_cognition(fitted.wire).run.intervention.ticket.item.forecasts[1].claims == restored_groups[1].claims

    legacy_rows = first(legacy_item.forecasts).claims
    legacy_rows[1] = merge(first(legacy_rows),(reads=["updated-unsealed-read"],))
    legacy_fitted = TC.unpack_cognition(checkpoint(legacy_epoch,legacy_item,:event_fit).wire).run
    @test first(legacy_fitted.intervention.ticket.item.forecasts).claims isa Vector
    @test first(first(legacy_fitted.intervention.ticket.item.forecasts).claims).reads == ["updated-unsealed-read"]
end
