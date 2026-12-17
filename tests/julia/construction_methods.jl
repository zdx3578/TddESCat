using Test,TddESCat
const T=TddESCat

@testset "Published scalar constructions generate and use typed methods" begin
    sig=Dict{String,Any}("schema_version"=>3,"signature_id"=>"method-test",
        "sorts"=>Dict{String,Any}[Dict("id"=>"Integer")],"operators"=>Dict{String,Any}[])
    output=[("Integer","after")]
    operand=T.relation_atom!(sig,"open-role-pair",[("Integer","before")])
    add=T.pure_scalar_operator!(sig,"add",["Integer","Integer"])
    subtract=T.pure_scalar_operator!(sig,"subtract",["Integer","Integer"])
    multiply=T.pure_scalar_operator!(sig,"multiply",["Integer","Integer"])
    truth=T.pure_scalar_operator!(sig,"true",String[])
    parameter=T.wire_parameter(0)
    nest(term)=foldl((inner,_)->T.wire_call(add,[inner,parameter]),1:22;init=term)
    program(op)=nest(T.wire_call(op,[parameter,parameter]))
    expected(op,x)=22x+(op==add ? 2x : op==multiply ? x*x : 0)
    function examples(label,answer)
        return NamedTuple[(;before=T.semantic_hash(["before",label,x]),event=T.semantic_hash(["event",label,x]),
            rows=[(x,)],expected=(answer(x),),readable=true,previous_action=nothing,interface_rows=nothing)
            for x in (3,4)]
    end
    function image_for(head;uses=())
        signature=deepcopy(sig)
        out=T.expected_rows_operator!(signature,[operand],output,[head],T.wire_call(truth,[]))
        return (;signature,program=T.render_term(out.term),library=Dict{String,Any}[],method_applications=uses)
    end
    function publish(dir,label,image,sources)
        @test T.judge_constructed_output(image,sources).supported==getproperty.(sources,:event)
        compiled=T.relation_definition(image.program,image.signature,image.library)
        structure=(;family="translation",signature=image.signature,library=image.library,row_program=image.program,
            definition=compiled,role_layout=nothing)
        samples=[(;r.before,r.event,r.rows,r.expected,r.previous_action,r.interface_rows) for r in sources]
        events=getproperty.(sources,:event)
        proof=(;version=1,question=label,catalog="method-test",structure,samples,evidence_ref=T.semantic_hash(samples))
        if !isempty(image.method_applications)
            proof=merge(proof,(method_applications=image.method_applications,))
        end
        schema=T.construction_source_schema(compiled,compiled["definition"]["body"],events,["SceneBefore"],1)
        return T.publish_constructed_definitions!(dir,[merge(schema,(typed_evidence=proof,))],image.signature)
    end
    mktempdir() do dir
        add_examples=examples("first",x->expected(add,x))
        old=publish(dir,"first",image_for(program(add)),add_examples)
        @test isempty(old.methods)
        learned=publish(dir,"second",image_for(program(subtract)),examples("second",x->expected(subtract,x)))
        method=only(learned.methods)
        @test method["parameters"]==[Dict("inputs"=>["Integer","Integer"],"output"=>"Integer")]
        @test only(T.current_learning_library(dir).methods)["id"]==method["id"]
        same=T.typed_relation_catalog("first",sig,[],["open-role-pair"],output,add_examples;
            methods=learned.methods,share_catalog=true)
        @test all(r->r.kind!=:method,same.rules)

        outside=examples("outside",x->expected(multiply,x))
        front=T.typed_relation_catalog("outside",sig,[],["open-role-pair"],output,outside;
            methods=learned.methods,share_catalog=true)
        peer_sources=examples("peer",x->expected(multiply,x))
        peer=T.typed_relation_catalog("peer",deepcopy(sig),[],["open-role-pair"],output,peer_sources;
            methods=learned.methods,share_catalog=true)
        ordinary=T.typed_relation_catalog("outside",sig,[],["open-role-pair"],output,outside;
            methods=learned.methods)
        @test front.rules === peer.rules && front.library === peer.library && front.signature === peer.signature
        @test front.rules !== same.rules && any(r->r.kind==:method,front.rules)
        @test front.catalog==ordinary.catalog && front.rules==ordinary.rules && front.catalog!=peer.catalog
        @test front.sources==outside && peer.sources==peer_sources
        judge(f,work)=T.advance_relation_construction!(T.judge_constructed_output,f,work)
        early=judge(front,25)
        @test isempty(peer.tested) && isempty(peer.terms) && !isempty(front.terms)
        bundle=T.parse_json(T.JSON.json(T.pack_cognition((;front,peer))))
        mirror=T.unpack_cognition(bundle)
        @test mirror.front.rules === mirror.peer.rules && mirror.front.signature === mirror.peer.signature
        @test mirror.front.tested !== mirror.peer.tested && mirror.front.sources==outside && mirror.peer.sources==peer_sources
        restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(front))))
        resumed=judge(restored,200)
        @test [(i.image.program,i.observation) for i in judge(front,200)]==
            [(i.image.program,i.observation) for i in resumed]
        images=[early;resumed]
        eligible=filter(i->hasproperty(i.image,:method_applications) && isempty(i.observation.refuted) &&
            length(i.observation.supported)==2,images)
        real=first(eligible).image
        @test only(real.method_applications).term==T.construction_method_call(method["id"],[multiply])
        retained=publish(dir,"outside",real,outside)
        @test !isempty(last(retained.evidence)["typed_evidence"]["method_applications"])
        refuted=T.construction_method_call(method["id"],[truth])
        catalog=Dict(method["id"]=>method)
        registry,_=T.registry_from(real.signature,real.library)
        @test_throws ErrorException T.expand_construction_calls(refuted,catalog,registry,method["header"])

        for (label,op) in (("third",multiply),("fourth",subtract))
            trace=nest(T.construction_method_call(method["id"],[op]))
            image=image_for(nest(program(op));uses=[(;root=1,term=trace)])
            retained=publish(dir,label,image,examples(label,x->expected(op,x)+22x))
        end
        second=only(m for m in retained.methods if method["id"] in T.construction_method_calls(m["body"]))
        registry,_=T.registry_from(retained.signature,retained.snapshot.entries)
        catalog=Dict(m["id"]=>m for m in retained.methods)
        next=T.construction_method_call(second["id"],[add])
        @test T.expand_construction_calls(next,catalog,registry,method["header"])==nest(program(add))
        forged=deepcopy(retained.evidence)
        last(forged)["typed_evidence"]["method_applications"][1]["term"]=nest(T.construction_method_call(method["id"],[add]))
        @test_throws ErrorException T.verify_constructed_sources(forged,retained.signature,retained.snapshot.entries;methods=retained.methods)

        later=examples("later",x->expected(add,x)+22x)
        repurposed=T.typed_relation_catalog("later",sig,[],["open-role-pair"],output,later;methods=retained.methods)
        candidates=judge(repurposed,260)
        actual=first(i.image for i in candidates if length(i.observation.supported)==2 &&
            any(use->use.term==next,get(i.image,:method_applications,())))
        retained=publish(dir,"later",actual,later)
        @test length(retained.methods)>=2
        proof=last(retained.evidence)["typed_evidence"]
        definition=last(retained.evidence)["stable_id"]
        knowledge=T.OnlineKnowledge()
        task=(base_question="later",family=:translation)
        action=Dict("id"=>1)
        sources=[merge(s,(;command=action,cutoff=i)) for (i,s) in enumerate(later)]
        T.bind_method_publication!(knowledge,task,sources,definition,proof["evidence_ref"],[second["id"]])
        reads=unique([second["reads"];getproperty.(later,:event);getproperty.(later,:before)])
        query=(query_ref="ordinary-query",before_ref="fresh-before",action=action,
            definition_version="active-definition",reads=reads,guard="proven",holds=true,
            output_reads=[(;definition)],qualification_origin=(question="later",evidence=proof["evidence_ref"]))
        lineage=T.freeze_construction_use_lineage(knowledge,[query])
        @test only(lineage).methods==[second["id"]]
        forecasts=[(claims=[query],)]
        checks=[(query_ref=query.query_ref,status=:supported)]
        event=Dict("before_ref"=>query.before_ref,"event_id"=>"fresh-receipt","action"=>action,
            "response_blob"=>"response","sequence"=>3)
        decision=Dict("construction_use_lineage"=>lineage,"adopted_proofs"=>[])
        uses=T.settle_construction_consumers!(knowledge,forecasts,checks,event,"fresh-receipt",decision,();groups=nothing)
        @test only(uses).methods==[second["id"]]
        @test only(uses).purpose==:prediction && only(uses).status==:supported
        T.invalidate_dependents!(knowledge.dependencies,[second["id"]])
        @test isempty(T.freeze_construction_use_lineage(knowledge,[query]))
        @test isempty(T.construction_settlement_lineage(knowledge.dependencies,query,nothing))
        @test T.construction_settlement_lineage(knowledge.dependencies,query,Dict(query.query_ref=>lineage))==lineage

        # A new pair recovers the same program on disjoint rows. Preserve
        # the original publication and its exact method dependencies.
        publish(dir,"repeat-left",image_for(program(add)),examples("repeat-left",x->expected(add,x)))
        updated=publish(dir,"repeat-right",image_for(program(subtract)),
            examples("repeat-right",x->expected(subtract,x)))
        @test isempty(updated.new_methods)
        @test only(updated.supported_methods)["id"]==method["id"]
        @test !haskey(method,"support_paths")
        recovered=T.current_learning_library(dir)
        @test length(recovered.methods)==length(retained.methods)
        available=Dict(m["id"]=>m for m in recovered.methods)
        secondary=only(available[method["id"]]["support_paths"])
        @test isdisjoint(secondary["reads"],method["reads"])
        @test !T.independent_construction_path(available[method["id"]],method)
        bind(dead)=T.bind_construction_supports(real.method_applications,available,"heldout",["fresh"],dead)
        nested(dead)=T.bind_construction_supports(actual.method_applications,available,"heldout",["fresh"],dead)
        @test method["id"] in nested(Set{String}()).dependencies
        @test isnothing(nested(Set([method["id"]])))
        @test bind(Set{String}()).reads==method["reads"]
        lost=first(method["reads"])
        rebound=bind(Set([lost]))
        @test rebound.reads==secondary["reads"]
        @test only(rebound.applications).supports[method["id"]]==T.construction_path_id(method["id"],secondary)
        @test isnothing(bind(Set([method["id"]])))
        @test isnothing(bind(Set([lost,first(secondary["reads"])])))
        @test isnothing(T.bind_construction_supports(real.method_applications,available,"heldout",[lost],Set([lost])))
        @test isnothing(T.bind_construction_supports(real.method_applications,available,"repeat-left",["fresh"],Set([lost])))
        @test isnothing(T.bind_construction_supports(real.method_applications,available,"heldout",secondary["reads"],Set{String}()))
        @test !T.construction_method_independent(available[method["id"]],"repeat-left",later)
        @test !haskey(only(real.method_applications),:supports)
        forged=deepcopy(recovered.methods)
        alternative=only(only(m for m in forged if m["id"]==method["id"])["support_paths"])
        alternative["reads"]=method["reads"]
        @test_throws ErrorException T.verify_constructed_sources(recovered.evidence,recovered.signature,
            recovered.snapshot.entries;methods=forged)
        heldout=examples("heldout",x->expected(multiply,x))
        learned=publish(dir,"heldout",merge(real,(method_applications=rebound.applications,)),heldout)
        @test T.current_learning_library(dir).methods==learned.methods
        # An application owns its selected proof. The previous proof may
        # expire without revoking it, including across checkpoint recovery.
        application=T.OnlineKnowledge()
        current=last(learned.evidence)
        typed=current["typed_evidence"]
        target=merge(task,(base_question=typed["question"],))
        cases=[merge(s,(;command=action,cutoff=i)) for (i,s) in enumerate(heldout)]
        T.bind_method_publication!(application,target,cases,current["stable_id"],typed["evidence_ref"],
            [method["id"]];method_dependencies=rebound.dependencies)
        owner=only(keys(application.dependencies.owners))
        T.invalidate_dependents!(application.dependencies,[lost])
        restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(application))))
        @test owner ∉ restored.dependencies.invalid
        @test bind(restored.dependencies.invalid)==rebound
        T.invalidate_dependents!(restored.dependencies,[first(secondary["reads"])])
        @test owner in restored.dependencies.invalid
        @test isnothing(bind(restored.dependencies.invalid))
        changed=deepcopy(learned.evidence)
        last(changed)["typed_evidence"]["method_applications"][1]["supports"][method["id"]]="unpublished"
        @test_throws ErrorException T.verify_constructed_sources(changed,learned.signature,
            learned.snapshot.entries;methods=learned.methods)
        retained=learned
        isempty(ARGS) || cp(joinpath(dir,"construction-"*retained.ref*".json"),only(ARGS))
    end
end
