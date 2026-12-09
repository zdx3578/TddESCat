using Test, TddESCat
const T=TddESCat
const BUILD=Dict("fixture"=>"knowledge-release")

function schema()
    sig=Dict{String,Any}("schema_version"=>3,"signature_id"=>"release",
        "sorts"=>Dict{String,Any}[Dict("id"=>"Integer")],"operators"=>Dict{String,Any}[])
    T.semantic_operator!(sig,String[],"Integer",Dict("kind"=>"literal","value"=>2))
    add=T.pure_scalar_operator!(sig,"add",["Integer","Integer"])
    registry,_=T.registry_from(sig,[])
    def=T.constructed_definition(T.Call(add,T.Parameter(0),T.Parameter(0)),["Integer"],"Integer",registry)
    slot=raw"$0"
    text="("*add*" "*slot*" "*slot*")"
    return sig,(ref=def["stable_id"],entry=def,sources=["first","second"],inputs=[text,text],
        substitutions=[[slot],[slot]],slot_sorts=[["Integer"],["Integer"]],ports=[1,1])
end

function context(store)
    frames=map((1,2,3)) do color
        frame=zeros(UInt8,6,6)
        frame[3,2:3].=color
        frame
    end
    receipts=(("before-first",1,0),("first",2,1),("before-second",1,0),("second",3,1))
    events=map(enumerate(receipts)) do (i,(id,frame,action))
        bytes=codeunits(T.JSON.json([[collect(r) for r in eachrow(frames[frame])]]))
        row=Dict("event_id"=>id,"sequence"=>i,"before_ref"=>i==1 ? nothing : receipts[i-1][1],
            "action"=>Dict("id"=>action),"response_blob"=>T.write_blob(store,bytes))
        T.atomic_json(T.store_path(store,"events",id*".json"),row)
        (;event=row)
    end
    return collect(events),frames
end

function release_step(store,stage)
    T.atomic_json(T.store_path(store,"learning","session.json"),Dict("knowledge_release_version"=>1))
    events,frames=context(store)
    saved=T.recover_cognition(store,events;build=BUILD,reuse_epoch=true)
    epoch=isnothing(saved) ? T.CognitiveEpoch() : saved.epoch
    state=if isnothing(saved)
        knowledge=T.OnlineKnowledge()
        relations=T.RelationAgenda()
        memory=relations.transitions
        memory.dependencies=knowledge.dependencies
        for (i,name) in enumerate(("first","second"))
            # Both sources contain the same before-role and a different final pigment.
            before=T.EndpointView(frames[1],T.public_components(frames[1]))
            after=T.EndpointView(frames[i+1],T.public_components(frames[i+1]))
            T.queue_supports!(memory,before,after,(0,1,"scope"),0,(0,0),name,"before-"*name,"context")
        end
        sig,def=schema()
        add=def.entry["definition"]["body"]["operator"]
        n=T.wire_const("Integer",only(op["symbol"] for op in sig["operators"] if isempty(op["inputs"])))
        for (key,site) in (("same",T.wire_call(add,[n,n])),("other",n))
            sites=Dict("Integer"=>[site])
            T.register_relation_interest!(knowledge,key,(;ids=String[],sites))
            knowledge.relation_publications[key]=(active=nothing,attempts=Dict{String,NamedTuple}(),checked=(;sites))
        end
        (;knowledge,relations)
    else
        saved.owners["run"].state
    end
    memory=state.relations.transitions
    directory=T.store_path(store,"publication")
    if stage in ("staged","committed")
        sig,row=schema()
        head=T.publish_constructed_definitions!(directory,[row],sig)
        @assert only(head.snapshot.entries)["stable_id"]==row.ref
        shape=[(0,0,0x01),(1,0,0x01)]
        state.knowledge.role_language["role"]=(parent=row.ref,port=1,template=shape,
            observed_at="second",reads=["first","second"])
    elseif stage in ("partial","finish")
        target=stage=="partial" ? 1 : 0
        seen=String[]
        while length(memory.role_reopen)>target
            applied=NamedTuple[]
            T.expand_support_transitions!(memory,1;reinterpretations=applied)
            append!(seen,[r.work for r in applied if r.kind=="support_role_interpretation"])
        end
        T.atomic_json(T.store_path(store,stage*"-work.json"),seen)
    end
    stage=="staged" || T.checkpoint_cognition!(store,last(events).event,(run=(;state,ticket=nothing),),
        BUILD;epoch)
    stage in ("staged","committed","partial") && ccall(:kill,Cint,(Cint,Cint),getpid(),9)
end

if length(ARGS)==2
    directory,stage=ARGS
    T.with_knowledge_run(store->release_step(store,stage),directory)
else
    @testset "Indexed knowledge changes return the original owner and preserve alternative proofs" begin
        sig=Dict{String,Any}("schema_version"=>3,"signature_id"=>"impact",
            "sorts"=>Dict{String,Any}[Dict("id"=>"Integer")],"operators"=>Dict{String,Any}[])
        scope=T.RelationScope("game","before","exact","visible","before")
        ev=T.RelationEvaluation(scope,Dict("a"=>1,"b"=>2),3)
        columns=[("Integer","before")]
        left=T.relation_atom!(sig,"left",columns).term
        right=T.relation_atom!(sig,"right",columns).term
        typ=T.query_sort!(sig,columns)
        op=T.relation_operator!(sig,"Union",[typ,typ],typ)
        slots=["SceneBefore"]
        @test !T.evaluate_relation(left,ev,sig;slots,consumer="empty").domain_complete
        T.observe_relation!(ev,"right",columns,[(1,)];event_reads=["b"],domain_complete=true)
        @test isempty(ev.dependencies.invalid)
        T.observe_relation!(ev,"left",columns,[(1,)];event_reads=["a"],domain_complete=true)
        @test "empty" in ev.dependencies.invalid
        query=T.Call(op,left,right)
        tbl=T.evaluate_relation(query,ev,sig;slots,consumer="union")
        proof=tbl.rows[(1,)]
        @test T.relation_member(tbl,(2,))==T.disproven
        T.withdraw_relation_premises!(ev,["a"])
        @test T.relation_support(ev,proof)==(valid=true,events=Set(["b"]))
        @test "union" in ev.dependencies.invalid
        current=T.evaluate_relation(query,ev,sig;slots,consumer="union")
        @test isnothing(current.completion_ref)
        @test T.relation_member(current,(1,))==T.proven
        @test T.relation_member(current,(2,))==T.unknown_truth
        T.withdraw_relation_premises!(ev,["b"])
        @test !T.relation_support(ev,proof).valid && "union" in ev.dependencies.invalid
        @test T.relation_member(T.evaluate_relation(query,ev,sig;slots),(1,))==T.unknown_truth
        index=ev.dependencies
        space=("input","before")
        T.register_consumer!(index,"cursor",(owner="Q",);watches=[(kind=:range,space,pattern=(7,nothing))])
        hits(values)=T.affected_by(index;updates=[(;kind=:range,space,values)])
        @test isempty(hits((8,9))) && only(hits((7,9))).origin.owner=="Q"
        T.forget_consumer!(index,"cursor")
        @test isempty(hits((7,9)))
    end

    @testset "A single cognitive root survives native termination on both sides of publication" begin
        mktempdir() do directory
            store=T.RunStore(directory)
            T.with_knowledge_run(s->release_step(s,"initial"),directory)
            current()=T.read_json(T.store_path(store,"learning","cognitive-current.json"))["manifest"]
            manifest()=T.parse_json(String(T.read_blob(store,current())))
            library=T.store_path(store,"publication")
            baseline=current()
            project=dirname(Base.active_project())
            for stage in ("staged","committed","partial")
                proc=run(ignorestatus(`$(Base.julia_cmd()) --project=$project --startup-file=no $(@__FILE__) $directory $stage`))
                @test proc.termsignal==9
                release=manifest()["knowledge_release"]
                pending=release["pending"]["role_interpretations"]
                if stage=="staged"
                    @test current()==baseline && isempty(T.learning_head(library)) && isempty(pending)
                    @test any(f->startswith(f,"construction-"),readdir(library))
                elseif stage=="committed"
                    @test current()!=baseline && length(T.current_learning_library(library).snapshot.entries)==1
                    @test length(unique(pending))==2
                    @test release["pending"]["relation_work"]==["same"]
                    T.atomic_json(T.store_path(store,"issued.json"),pending)
                else
                    @test length(pending)==1 && length(T.read_json(T.store_path(store,"partial-work.json")))==1
                end
                @test !isfile(joinpath(library,"current.json"))
            end
            T.with_knowledge_run(s->release_step(s,"finish"),directory)
            done=vcat(T.read_json(T.store_path(store,"partial-work.json")),T.read_json(T.store_path(store,"finish-work.json")))
            @test allunique(done) && sort(done)==sort(T.read_json(T.store_path(store,"issued.json")))
            @test isempty(manifest()["knowledge_release"]["pending"]["role_interpretations"])
        end
    end
end
