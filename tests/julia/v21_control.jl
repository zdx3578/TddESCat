using Test, TddESCat

@testset "V21 共同依赖、局部撤证与负读数重验" begin
    T=TddESCat
    graph=T.DependencyIndex()
    # Each path is individually sufficient. A version may also be a
    # mandatory direct read even if only one path mentions it by name.
    proof=(;kind=:verification,proof_paths=[["left","version"],["right"]])
    register!(g)=T.register_consumer!(g,"permission",proof;reads=["version"])
    register!(graph)
    T.track_reads!(graph,"ready",["permission"])
    common=deepcopy(graph)
    one=T.revalidate_consumers!(graph;withdrawn=["left"])
    @test one.isolated==["left"] && one.preserved==["permission"]
    @test T.dependency_proof_status(graph,"permission",graph.owners["permission"],x->true)==:preserved
    @test T.dependency_proof_status(graph,"permission",graph.owners["permission"],x->x=="right" ? nothing : true)==:recheck
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(graph))))
    @test T.invalidate_dependents!(restored,["right"])==["permission","ready","right"]
    register!(restored)
    @test "permission" in restored.invalid
    @test T.invalidate_dependents!(common,["version"])==["permission","ready","version"]
    @test T.dependency_proof_status(graph,"permission",graph.owners["permission"],x->x!="version")==:withdrawn
    @test_throws ArgumentError T.register_consumer!(restored,"new",proof;reads=["version"])
    T.register_consumer!(graph,"absence",(;kind=:negative);
        watches=[(;kind=:range,space="producer",pattern=(1,nothing))])
    T.register_consumer!(graph,"opportunity",(;kind=:schedule);
        watches=[(;kind=:interest,space="producer",pattern=(1,nothing))])
    T.track_reads!(graph,"future",["absence"])
    wake(x)=T.revalidate_consumers!(graph;updates=[(;kind,space="producer",values=(x,4))
        for kind in (:range,:interest)])
    @test isempty(wake(2).isolated)
    @test wake(1)==(;isolated=["absence","future"],preserved=String[],recheck=["absence"])
    @test "opportunity" ∉ graph.invalid
end

@testset "V21 来源证明不能用局部读数拼出独立性" begin
    T=TddESCat
    groups=Dict("test"=>"g","alias"=>"g","a"=>"a","b"=>"b","c"=>"c")
    paths(training,pairs,starts)=T.control_source_paths(groups,"test",training,pairs,starts)
    ordinary=paths([["a"],["b"]],[nothing,nothing],[nothing,nothing])
    @test only(ordinary).mode==:ordinary
    @test isempty(paths([["a"],["alias"]],[nothing,nothing],[nothing,nothing]))
    complete=[["a","b","start"],["b","c","start"]]
    pairs=[["a","b"],["b","c"]]
    boundaries=["start","start"]
    @test only(paths(complete,pairs,boundaries)).mode==:replication
    both=T.control_source_paths(groups,"test",[["a"],["b"]],pairs,boundaries,complete)
    @test getproperty.(both,:mode)==[:ordinary,:replication]
    @test isempty(paths(complete,[pairs[1],nothing],boundaries))
    @test isempty(paths(complete,[pairs[1],["b"]],boundaries))
    @test isempty(paths([complete[1],["alias","b","start"]],[pairs[1],["alias","b"]],boundaries))
    @test isempty(paths([complete[1],["b","missing","start"]],[pairs[1],["b","missing"]],boundaries))
    @test_throws ArgumentError paths(complete,pairs,["start"])
end

@testset "V21 撤证后按事件恢复原授权和撤证，不重复入账" begin
    T=TddESCat
    action=Dict("id"=>2)
    function observation(x)
        frame=zeros(UInt8,3,6)
        frame[2,x+1]=1
        T.PublicObservation("g","s",[frame],"NOT_FINISHED",0,1,action,[1,2],false)
    end
    before,matched=observation(1),observation(2)
    role=T.ColorCell[(0,0,0x01)]
    binding=T.spatial_binding(last(before.frames),role,())
    target=(;role,orientations=(),binding,destination=(2,1),orientation=nothing,signal=nothing)
    definition=(;owner=:spatial,context=T.control_use_context(before),action,target,ports=())
    index=T.DependencyIndex()
    event(id,prefix,n)=Dict{String,Any}("event_id"=>id,"before_ref"=>prefix,"action"=>action,
        "completion"=>"confirmed","sequence"=>n,"response_blob"=>"blob-$n")
    valid=event("validation","prefix",5)
    counter=event("counterexample","revisit",8)
    function freeze(row,question,participation=:dispatch)
        use=T.proposed_control_use(index,definition,["training"])
        return (;use...,question,participation,before_ref=row["before_ref"],cutoff=row["sequence"]-1,ports=NamedTuple[])
    end
    changes=NamedTuple[]
    groups=Dict("training"=>"A","validation"=>"B","counterexample"=>"C")
    settle(uses,after,row)=T.settle_control_uses!(index,uses,before,after,row,row["sequence"]-1,groups;
        learning_changes=changes)
    validation=[freeze(valid,"main"),freeze(valid,"alias",:accompanying_validation)]
    issued=settle(validation,matched,valid)
    grant=issued["main"].admitted
    @test !isnothing(grant)
    use=freeze(counter,"later")
    @test use.grant==grant
    T.track_reads!(index,"pending",[grant.scope])
    revoked=settle([use],before,counter)
    @test revoked["later"].withdrawal.grant==grant.id
    @test length(changes)==2
    index=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(index))))
    generation=index.generation
    @test settle(reverse(validation),matched,valid)==issued
    @test settle([use],before,counter)==revoked
    @test_throws ErrorException settle(validation[1:1],matched,valid)
    @test_throws ErrorException settle(validation,before,valid)
    @test_throws ErrorException settle(validation,matched,merge(valid,Dict("response_blob"=>"altered")))
    @test_throws ErrorException settle([merge(use,(;question="main"))],before,counter)
    @test_throws ErrorException settle([merge(use,(;grant=merge(grant,(;proof="forged"))))],before,counter)
    @test_throws ErrorException settle([merge(use,(;grant=nothing))],before,counter)
    @test index.generation==generation && length(changes)==2
    @test issubset([grant.scope,grant.id,"pending"],index.invalid)
    @test isnothing(T.active_control_grant(index,grant.scope))
end

# Optional offline check. Read only archived public inputs. No new actions,
# independent votes or synthetic confirmations are produced by this test.
function archived_spatial_control(T,raw,prior)
    d=raw["definition"]
    t=d["target"]
    r=t["signal"]
    signal=if !isnothing(r)
        f=r["field"]
        b=f["box"]
        e=r["expected"]
        field=T.VisualField(T.Window(b["x"],b["y"],b["width"],b["height"]),f["background"],f["scale"])
        (;field,expected=(width=e["width"],height=e["height"],mask=e["mask"],pigment=e["pigment"]))
    end
    binding=(;point=Tuple(t["binding"]["point"]),orientation=t["binding"]["orientation"])
    target=(;binding,role=T.ColorCell[Tuple(cell) for cell in t["role"]],
        orientations=[T.ColorCell[Tuple(cell) for cell in role] for role in t["orientations"]],
        destination=Tuple(t["destination"]),orientation=t["orientation"],signal)
    definition=(;owner=:spatial,context=T.control_use_context(prior),action=d["action"],target,ports=())
    @test T.response_digest(definition)==raw["scope"]
    @test isnothing(raw["grant"])
    return (;definition,scope=raw["scope"],training=String[raw["training"]...],grant=nothing,
        question=raw["question"],before_ref=raw["before_ref"],cutoff=raw["cutoff"],ports=NamedTuple[],
        participation=Symbol(raw["participation"]))
end

# This is a new calculation over the recorded commands, not a historical
# proposal. Withhold the next frame until the offset and full proof scope
# have been frozen. Any registration exists only in this test's local index.
function offline_offset(T,store,model,before,id)
    offset=T.measured_offset(model,id)
    binding=T.spatial_binding(last(before.observation.frames),model)
    (isnothing(offset) || !(binding isa NamedTuple)) && return nothing
    proposal=(;id,role=binding.point,destination=binding.point .+ first(offset),reads=copy(last(offset)))
    base=T.spatial_control_use(T.DependencyIndex(),model,proposal,nothing,before.observation)
    isnothing(base) && return nothing
    q=merge(base,(question=base.scope,before_ref=before.event["event_id"],cutoff=before.event["sequence"],
        ports=NamedTuple[],participation=:accompanying_validation))
    uses=Dict{String,NamedTuple}(q.question=>q)
    T.freeze_spatial_replications!(uses,store)
    return uses[q.question]
end

function check_offline_path(T,use,before,after,groups)
    isnothing(use) && return 0
    index=T.DependencyIndex()
    evaluate()=only(values(T.settle_control_uses!(index,[use],before.observation,after.observation,
        after.event,before.event["sequence"],groups)))
    answer=evaluate()
    @test answer==evaluate()
    isnothing(answer.admitted) && return 0
    @test T.active_control_grant(index,use.scope)==answer.admitted
    restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(index))))
    @test T.active_control_grant(restored,use.scope)==answer.admitted
    @test all(p->use.before_ref in p.reads && after.event["event_id"] in p.reads,answer.proof_paths)
    @test all(p->p.mode!=:replication || issubset(use.replication_basis,p.reads),answer.proof_paths)
    if all(p->p.mode==:replication,answer.proof_paths)
        for ref in setdiff(use.replication_basis,use.training)
            @test use.scope in T.invalidate_dependents!(deepcopy(restored),[ref])
        end
    end
    # Remove a reverse posting without changing the owner. A broken
    # checkpoint still cannot produce a live grant.
    delete!(index.readers[use.before_ref],use.scope)
    @test isnothing(T.active_control_grant(index,use.scope))
    T.track_reads!(restored,"pending",[use.scope])
    @test "pending" in T.invalidate_dependents!(restored,[use.before_ref])
    @test isnothing(T.active_control_grant(restored,use.scope))
    return any(p->p.mode==:replication,answer.proof_paths) && length(use.replication_basis)>length(use.training)
end

for directory in filter(path->isfile(joinpath(path,"events.jsonl")),ARGS)
    @testset "旧档空间承诺原件复核" begin
        T=TddESCat
        store=T.RunStore(directory)
        groups=Dict{String,Union{Nothing,String}}()
        checked=expanded=reproduced=0
        model=T.SpatialLearning()
        for line in eachline(joinpath(directory,"events.jsonl"))
            ref=T.parse_json(line)["event_id"]
            event=T.experiment_event(store,ref)
            id=event["action"]["id"]
            if id in (0,7)
                model=T.SpatialLearning()
                continue
            end
            before=T.experiment_entry(store,T.experiment_event(store,event["before_ref"]))
            probe=offline_offset(T,store,model,before,id)
            after=T.experiment_entry(store,event)
            name=event["command_ref"]*".json"
            # Avoid materializing unrelated count evidence in large archives.
            check=T.JSON.parsefile(joinpath(directory,"checks",name),
                NamedTuple{(:repeat_confirmation,:control_qualifications),Tuple{Any,Any}})
            groups[ref]=get(something(check.repeat_confirmation,Dict()),"origin",nothing)
            expanded+=check_offline_path(T,probe,before,after,groups)
            if T.receipt_query_boundary(before.observation,after.observation).history==:continuous
                T.observe_spatial!(model,before,after,T.observed_effects(before,after))
            else
                model=T.SpatialLearning()
            end
            isempty(something(check.control_qualifications,())) && continue
            path=joinpath(directory,"decisions",name)
            @test T.content_hash_file(path)==event["dispatch"]["decision_sha256"]
            decision=T.read_json(path)
            raw=[c["control_use"] for c in decision["question_contracts"] if haskey(c,"control_use")]
            all(u->u["definition"]["owner"]=="spatial" && isnothing(u["grant"]),raw) || continue
            uses=[archived_spatial_control(T,u,before.observation) for u in raw]
            answers=T.settle_control_uses!(T.DependencyIndex(),uses,before.observation,after.observation,event,
                before.event["sequence"],groups;learn=false)
            candidates=Dict{String,NamedTuple}(u.question=>u for u in uses)
            T.freeze_spatial_replications!(candidates,store)
            recovered=T.settle_control_uses!(T.DependencyIndex(),values(candidates),before.observation,after.observation,
                event,before.event["sequence"],groups;learn=false)
            for row in check.control_qualifications
                answer=answers[row["question"]]
                @test row["status"]==string(answer.status) && row["event"]==answer.event
                @test row["source_outside"]==answer.source_outside==!isempty(answer.proof_paths)
                @test isnothing(answer.admitted)
                candidate=candidates[row["question"]]
                measured=recovered[row["question"]]
                @test measured.status==answer.status
                if !isnothing(candidate.replication)
                    reproduced+=1
                    @test issubset(candidate.training,candidate.replication_basis)
                    if any(r->groups[r]==groups[ref],candidate.replication.reads)
                        @test all(p->p.mode!=:replication,measured.proof_paths)
                    end
                end
                checked+=1
            end
        end
        @test checked>0
        @test expanded>0
        @test reproduced>0
        @info "Archived control recheck" checked expanded reproduced
    end
end
