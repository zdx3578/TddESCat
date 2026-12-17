using Test, TddESCat

@testset "仅验证源策略的实验必须独立声明范围" begin
    T=TddESCat
    base=normpath(joinpath(@__DIR__,"../../config/v14_public25.toml"))
    data=T.TOML.parsefile(base)
    delete!(data,"planning") # A frozen prior cannot use the autonomous cold-start planner.
    options=data["learning"]
    options["policy_file"]=joinpath(dirname(base),options["policy_file"])
    options["association"]=true
    options["background_search"]=options["sequences"]=false
    options["prior_relation_policies_only"]=true
    options["prior_evidence"]="source"
    data["execution"]["frozen_evaluation"]=true
    mktempdir() do dir
        function parse_config()
            file=joinpath(dir,"agent.toml")
            open(io->T.TOML.print(io,data),file,"w")
            T.load_run_config(file)
        end
        @test parse_config().learning["prior_relation_policies_only"]
        for (table,key,bad) in ((data["execution"],"frozen_evaluation",false),
                (options,"association",false),(options,"sequences",true),
                (options,"background_search",true),(options,"prior_relation_policies_only",1))
            previous=table[key]
            table[key]=bad
            @test_throws ArgumentError parse_config()
            table[key]=previous
        end
        delete!(options,"prior_evidence")
        @test_throws ArgumentError parse_config()
    end
end

@testset "源关系策略按公开会话独立重建，目标反例只撤销本地资格" begin
    T=TddESCat
    function step(guid,ref,previous,id,color;menu=[1,2],x=4)
        frame=zeros(UInt8,10,10)
        frame[4:5,x:x+1].=UInt8(color)
        action=Dict("id"=>id)
        obs=T.PublicObservation("relations",guid,[frame],"NOT_FINISHED",0,1,action,menu,false)
        event=Dict{String,Any}("event_id"=>ref,"before_ref"=>previous,"completion"=>"confirmed","action"=>action)
        return (;event,observation=obs)
    end
    function source(guid,n)
        pairs=Tuple[]
        observations=Dict{String,T.PublicEffects}()
        previous=nothing
        for i in 1:n
            a=step(guid,"$guid-reset-$i",previous,0,4)
            b=step(guid,"$guid-first-$i",a.event["event_id"],1,7)
            c=step(guid,"$guid-second-$i",b.event["event_id"],2,8)
            for (left,right) in ((a,b),(b,c))
                push!(pairs,(left,right))
                observations[right.event["event_id"]]=T.observed_effects(left,right)
            end
            previous=c.event["event_id"]
        end
        return (;pairs,observations)
    end
    left,right=source("left",1),source("right",1)
    separate=(;pairs=[left.pairs;right.pairs],observations=merge(left.observations,right.observations))
    @test length(T.prior_relation_sources(separate))==2
    empty_knowledge=T.OnlineKnowledge()
    @test isempty(T.policy_read_conflicts(empty_knowledge,T.RelationAgenda()))
    attempts=T.train_prior_relation_policies!(empty_knowledge,nothing,nothing,nothing,separate)
    @test all(r->r.result=="no_replicated_policy",attempts) && length(attempts)==2
    @test isempty(empty_knowledge.policies) && empty_knowledge.learning_jobs==0
    mismatched=copy(separate.observations)
    mismatched["left-first-1"]=mismatched["right-first-1"]
    @test_throws ErrorException T.prior_relation_sources((;separate.pairs,observations=mismatched))
    @test_throws ErrorException T.prior_relation_sources((;pairs=[left.pairs;left.pairs],left.observations))

    prior=source("confirmed",4)
    pairs=only(T.prior_relation_sources(prior))
    (;agenda,entries)=T.prior_relation_inputs(pairs,prior.observations)
    @test [s.preceding for s in agenda.samples]==[0,1,0,3,0,5,0,7]
    @test all(isnothing,values(agenda.confirmation_groups))
    original=T.observed_policy_sources(agenda)
    @test length(original)==8
    primary=original[1]
    r=primary.rule
    alternative=T.JointMechanism("derived",r.action_id,r.effects,r.references,r.training_event,
        r.anchors,r.spacing,r.entry_colors,r.id,nothing)
    competing=T.RelationProducer(alternative,["other-domain"],copy(primary.support),Int[])
    agenda.producers["competing"]=competing
    trace=T.witnessed_relation_steps(agenda,entries)
    @test trace.source_producer==original
    @test T.observed_policy_sources(agenda)==original
    @test agenda.producers["competing"].support==primary.support
    @test all(e->T.verify_relation_episode(e.body,e,agenda,entries),T.policy_corpus(agenda,entries).episodes)
    agenda.producers["ambiguous"]=T.RelationProducer(r,["conflict"],[1],Int[])
    @test !haskey(T.observed_policy_sources(agenda),1)
    @test T.observed_policy_sources(agenda)[3]===primary
    delete!(agenda.producers,"ambiguous")
    knowledge=T.OnlineKnowledge()
    root=normpath(joinpath(@__DIR__,"..",".."))
    worker=joinpath(root,"target","release","tddesc-stitch")
    policy=joinpath(root,"config","stitch.toml")
    mktempdir() do dir
        T.with_knowledge_run(dir) do store
            T.atomic_json(T.store_path(store,"learning","session.json"),
                Dict("knowledge_release_version"=>1,"frozen_relation_version"=>1,"frozen"=>true))
            engine=T.parse_json(read(`$worker --identity`,String))
            digest=T.content_hash(read(policy))
            T.atomic_json(joinpath(dir,"supervision.json"),Dict("engine_identity"=>engine,"policy_sha256"=>digest))
            cfg=(learning=Dict("policy_file"=>policy),)
            job=T.prepare_policy_learning!(knowledge,cfg,store,root,agenda;entries)
            @test !isnothing(job)
            @test length(job.corpus.episodes)==4
            manifest=joinpath(job.job,"input","manifest.json")
            output=mkdir(joinpath(job.job,"output"))
            code=run(ignorestatus(`$worker --manifest $manifest --output $output`)).exitcode
            @test code==0
            status=Dict("code"=>code,"binary_sha256"=>engine["binary_sha256"],"policy_sha256"=>digest)
            result=T.collect_policy_learning!(knowledge,store,job,status;
                available_after=last(entries).event["event_id"],live_agenda=agenda)
            @test result["result"]=="published"
            relations=T.RelationAgenda()
            local_index=relations.transitions.dependencies
            T.register_consumer!(local_index,"local",(kind=:target_revalidation,);reads=["target-event"])
            withdrawn=Set(["previous","earlier"])
            state=(;knowledge,relations,transfer_version=1,target_withdrawals=withdrawn)
            @test local_index!==knowledge.dependencies && local_index.generation!=knowledge.dependencies.generation
            @test_throws ErrorException T.release_descriptor(merge(state,(transfer_version=0,)),Dict())
            @test_throws ErrorException T.release_descriptor(merge(state,(target_withdrawals=["previous"],)),Dict())
            relations.transitions.dependencies=knowledge.dependencies
            @test_throws ErrorException T.release_descriptor(state,Dict())
            @test !hasproperty(T.release_descriptor(merge(state,(transfer_version=0,)),Dict()),:target_generation)
            relations.transitions.dependencies=local_index
            event=Dict("event_id"=>"target-event","sequence"=>1,"before_ref"=>nothing,
                "action"=>Dict("id"=>0),"response_blob"=>T.write_blob(store,codeunits("[[[0]]]")))
            T.atomic_json(T.store_path(store,"events","target-event.json"),event)
            build=(;fixture="frozen-release")
            epoch=T.CognitiveEpoch()
            commit(s,e)=T.checkpoint_cognition!(store,event,(run=(state=s,ticket=nothing),),build;epoch=e)
            head=commit(state,epoch)
            recovered=T.recover_cognition(store,[(;event)];build,reuse_epoch=true)
            release=recovered.manifest["knowledge_release"]
            @test head==recovered.digest
            @test release["generation"]==knowledge.dependencies.generation
            @test release["target_generation"]==local_index.generation
            @test release["target_withdrawals"]==["earlier","previous"]
            saved=recovered.owners["run"].state
            @test saved.target_withdrawals==withdrawn
            @test saved.relations.transitions.dependencies!==saved.knowledge.dependencies
            @test T.frozen_knowledge_digest(saved.knowledge)==T.frozen_knowledge_digest(knowledge)
            push!(saved.target_withdrawals,"additional")
            commit(saved,recovered.epoch)
            updated=T.recover_cognition(store,[(;event)];build)
            @test updated.manifest["knowledge_release"]["target_withdrawals"]==["additional","earlier","previous"]
            @test T.frozen_knowledge_digest(updated.owners["run"].state.knowledge)==T.frozen_knowledge_digest(knowledge)
        end
    end
    policy=only(knowledge.policies)
    scope=policy.body["scope"]
    @test Set(policy.training) ⊆ Set(e.event["event_id"] for e in entries)
    frozen=T.frozen_knowledge_digest(knowledge)
    target=T.RelationAgenda()
    a=step("target","test-start",nothing,0,4)
    b=step("target","test-first","test-start",1,7)
    c=step("target","test-second","test-first",2,8)
    function choose(local_agenda,entry,cursor=nothing;withdrawn=Set{String}(),attempted=Set(),revalidate=true)
        obs=entry.observation
        decision=(;ranked=[(;action=Dict("id"=>i)) for i in obs.available_actions],
            groups=T.public_components(last(obs.frames)))
        T.relation_policy_choice(knowledge.policies,cursor,attempted,local_agenda,obs,decision;revalidate,withdrawn)
    end
    # No imported producer can bind a local interpretation.
    @test isnothing(choose(target,a))
    @test isnothing(choose(agenda,a))
    function observe(agenda,before,after;proposal=nothing)
        T.observe_relations!(agenda,before,after,T.observed_effects(before,after),nothing,NamedTuple[],proposal)
    end
    observe(target,a,b)
    observe(target,b,c)
    T.begin_relation_attempt!(target,nothing)
    a=step("target","local-start","test-second",0,4)
    b=step("target","local-first","local-start",1,7)
    @test isnothing(choose(target,a;revalidate=false))
    selected=choose(target,a)
    @test !isnothing(selected)
    purpose=selected.cursor.purpose
    @test purpose.kind==:target_revalidation && purpose.scope==:hypothesis && purpose.policy_scope==scope
    @test purpose.action==Dict("id"=>1) && length(purpose.producers)==1
    @test isdisjoint(policy.training,purpose.reads) && "test-first" in purpose.reads
    @test issubset(policy.training,selected.proposal.reads)
    @test isnothing(choose(target,a;withdrawn=Set([scope])))
    @test isnothing(choose(target,a;attempted=Set([(scope,T.relation_context(a.observation))])))
    current=observe(target,a,b;proposal=selected.proposal)
    result=T.confirm_relation_policy!(selected,target,current,b)
    @test result.result==:continue
    @test isempty(T.policy_read_conflicts(knowledge,target))
    next=choose(target,b,result.cursor)
    @test next.proposal.action==Dict("id"=>2)
    @test next.cursor.purpose.action==next.proposal.action && "local-first" in next.cursor.purpose.reads
    @test isnothing(choose(target,b,result.cursor;withdrawn=Set([scope])))
    restarted=deepcopy(target)
    T.begin_relation_attempt!(restarted,nothing)
    @test isnothing(choose(restarted,b,result.cursor))
    different=step("target","different","local-first",2,7)
    withheld=observe(target,b,different;proposal=next.proposal)
    @test T.confirm_relation_policy!(next,target,withheld,different).result==:withdrawn
    conflicts=T.policy_read_conflicts(knowledge,target)
    @test !isempty(conflicts) && all(r->r.scope==scope && r.event=="different",conflicts)
    @test T.frozen_knowledge_digest(knowledge)==frozen
    @test T.policy_read_conflicts(knowledge,target)==conflicts
    @test T.invalidate_policy_reads!(knowledge,target)==conflicts && isempty(knowledge.policies)
end

@testset "目标权限与进度复验重绑点击角色和准备回执" begin
    T=TddESCat
    image=zeros(UInt8,8,8)
    image[2:3,2:3].=0x04
    image[6:7,6:7].=0x04
    function entry(id,previous,action,menu)
        obs=T.PublicObservation("target","trial",[image],"NOT_FINISHED",0,1,action,menu,false)
        (;event=Dict("event_id"=>id,"before_ref"=>previous,"action"=>action),observation=obs)
    end
    root=entry("start",nothing,Dict("id"=>0),[6,7])
    left,right=T.click_action((1,1)),T.click_action((5,5))
    prepared=entry("prepared","start",right,[2,6,7])
    groups=T.public_components(image)
    profile=T.click_profile(T.point_component(groups,(1,1)),(1,1))
    command(id,role;kwargs...)=T.policy_expr("RelationTask";layout=Dict{String,Any}(
        "id"=>id,"role"=>role,"wait"=>false,"relations"=>String[],(String(k)=>v for (k,v) in kwargs)...))
    prep=command(6,profile;public_available=[2])
    advance=command(2,nothing;public_outcome="advancement")
    tree=T.policy_expr("RelationSequence",prep,advance;layout=Dict("shared"=>[]))
    function learned(tree)
        T.LearnedPolicy("source","program",1,"relation",Dict("tree"=>tree,"scope"=>T.semantic_hash(tree),
            "structure"=>"sequence"),["input","output"],"last")
    end
    source=learned(tree)
    agenda=T.RelationAgenda()
    function choose(row,actions;policy=source,cursor=nothing,withdrawn=Set{String}())
        decision=(;ranked=[(;action) for action in actions],groups)
        T.relation_policy_choice([policy],cursor,Set(),agenda,row.observation,decision;revalidate=true,withdrawn)
    end
    @test isnothing(choose(root,[left,right]))
    @test isnothing(choose(root,[T.click_action((6,6))]))
    @test isnothing(choose(root,[Dict("id"=>7)];policy=learned(command(7,nothing;public_available=[2]))))
    picked=choose(root,[right])
    @test picked.proposal.action==right && picked.proposal.obligation.scope==:hypothesis
    @test isempty(picked.cursor.purpose.reads) && picked.cursor.purpose.action==right
    result=T.observe_relations!(agenda,root,prepared,T.observed_effects(root,prepared),nothing,NamedTuple[],picked.proposal)
    cursor=T.confirm_relation_policy!(picked,agenda,result,prepared).cursor
    @test !isnothing(cursor)
    finish=Dict("id"=>2)
    @test isnothing(choose(prepared,[finish];policy=learned(advance)))
    next=choose(prepared,[finish];cursor)
    @test next.proposal.action==finish && next.proposal.obligation.preparation=="prepared"
    @test next.cursor.purpose.reads==["prepared"] && next.proposal.obligation.scope==:hypothesis
    agenda.policy_obligations[(source.definition,"prepared")]=(;reason=:recovered_original_query,cursor)
    @test isnothing(choose(prepared,[finish];withdrawn=Set([source.body["scope"]])))
end
