using Test,TddESCat

@testset "只能恢复同一结算前缀中已冻结的作用学习任务" begin
    T=TddESCat
    ev(i)=Dict{String,Any}("event_id"=>"r$i","sequence"=>i,"response_blob"=>"raw-$i",
        "before_ref"=>"r$(i-1)","completion"=>"confirmed","action"=>Dict("id"=>i==1 ? 0 : 2))
    entries=[(;event=ev(i)) for i in 1:4]
    knowledge=T.OnlineKnowledge()
    state=(;knowledge,pairs=collect(zip(entries,entries[2:end])))
    pairs=state.pairs[1:2]
    pending=T.learning_batch(pairs)
    @test T.checked_effect_batch(state,entries[3],pending,2)==pairs
    @test_throws ErrorException T.checked_effect_batch(state,entries[2],pending,2)
    @test_throws ErrorException T.checked_effect_batch(state,last(entries),pending,4)
    @test_throws ErrorException T.checked_effect_batch(state,last(entries),T.learning_batch(reverse(pairs)),2)
    @test_throws ErrorException T.checked_effect_batch(state,last(entries),T.learning_batch(state.pairs[2:3]),2)
    for r in ("r1","r3","raw-1","raw-3")
        push!(knowledge.dependencies.invalid,r)
        @test_throws ErrorException T.checked_effect_batch(state,last(entries),pending,2)
        empty!(knowledge.dependencies.invalid)
    end
    push!(knowledge.dependencies.invalid,"unrelated")
    @test T.checked_effect_batch(state,last(entries),pending,2)==pairs
    for (field,replacement) in (("before_ref","r1"),("completion","explicit_rejection"),
            ("response_blob","other"),("action",Dict("id"=>0)),("sequence",2))
        e=entries[3].event
        old=e[field]
        e[field]=replacement
        @test_throws ErrorException T.checked_effect_batch(state,entries[3],pending,2)
        e[field]=old
    end
    raw=[(;s.event,observation=T.PublicObservation("g","g",[fill(UInt8(i),2,2)],
        "NOT_FINISHED",0,1,s.event["action"],[1,2],false)) for (i,s) in enumerate(entries)]
    saved=deepcopy(collect(zip(raw,raw[2:end]))[1:2])
    validate()=T.check_effect_sources(saved,entries[3],pending,knowledge;sources=raw)
    @test validate()==saved
    saved[1][1].observation.frames[1][1,1]=5
    @test_throws ErrorException validate()
    saved[1][1].observation.frames[1][1,1]=1
    saved[1][2].event["action"]["id"]=1
    @test_throws ErrorException validate()
    saved[1][2].event["action"]["id"]=2
    @test validate()==saved
    mktempdir() do root
        store=T.RunStore(root)
        job=T.store_path(store,"learning","job-000001")
        mkpath(joinpath(job,"input"))
        jobs=(;inflight=nothing,publications=String[],last_job=:relation)
        config=(;learning=Dict{String,Any}("background_search"=>true,"batch_confirmed_events"=>2))
        abort=_ -> error("Should not commit an incomplete or invalid input")
        issue(j=jobs)=T.resume_effect_job!(abort,store,config,last(entries),state,j)
        @test isnothing(issue())
        @test_throws ErrorException issue(merge(jobs,(;inflight="job-000005")))
        T.atomic_json(joinpath(job,"batch.json"),pending)
        @test isnothing(issue())
        @test length(state.pairs)==3 && knowledge.learning_jobs==0
        engine=Dict("binary_sha256"=>"b","build_sha256"=>"d")
        manifest=Dict{String,Any}("job_id"=>basename(job),"engine_pin"=>merge(engine,Dict("rust_version"=>"1.90")),
            "config_file"=>Dict("sha256"=>"p"),"evidence_snapshot_id"=>pending["evidence_snapshot_id"])
        file=joinpath(job,"input","manifest.json")
        T.atomic_json(file,manifest)
        digest=T.content_hash(read(file))
        status=Dict{String,Any}("binary_sha256"=>"b","policy_sha256"=>"p","frozen_search"=>Dict("manifest"=>digest))
        verify(m,s)=T.check_effect_worker(job,pending,m,s,engine,"p")
        @test verify(manifest,status)==digest
        for (field,value) in (("job_id","job-000003"),("engine_pin",merge(engine,Dict("build_sha256"=>"d2"))),
                ("evidence_snapshot_id","stale"))
            @test_throws ErrorException verify(merge(manifest,Dict(field=>value)),status)
        end
        for (field,value) in (("policy_sha256","p2"),("binary_sha256","other"),
                ("frozen_search",Dict("manifest"=>"bad")))
            @test_throws ErrorException verify(manifest,merge(status,Dict(field=>value)))
        end
        T.learning_assessment!(job,pending,"published";complete=true,status)
        record=joinpath(job,"assessment.json")
        original=read(record)
        @test isnothing(T.learning_assessment!(job,pending,"published";complete=true,verify_only=true,status))
        @test_throws ErrorException T.learning_assessment!(job,pending,"published";complete=1,verify_only=true,status)
        @test_throws ErrorException T.learning_assessment!(job,pending,"other";complete=true,verify_only=true,status)
        @test_throws ErrorException issue() # archived assessment with no consumer
        @test read(record)==original
        late=joinpath(root,"late")
        mkpath(late)
        prepared=(;job=late,batch=pending,evidence=pending["evidence_snapshot_id"],
            input=nothing,manifest,corpus=nothing,pairs)
        push!(knowledge.dependencies.invalid,"raw-1")
        @test isnothing(T.collect_effect_learning!(knowledge,config,store,prepared,status))
        verdict=T.read_json(joinpath(late,"assessment.json"))
        @test verdict["result"]=="withdrawn_effect_source" && !verdict["complete"]
        @test !isdir(T.store_path(store,"publication")) && isempty(knowledge.active)
        @test_throws ErrorException T.collect_effect_learning!(knowledge,config,store,
            merge(prepared,(;pairs=reverse(pairs))),status)
        @test T.read_json(joinpath(late,"assessment.json"))==verdict
        @test isempty(jobs.publications) && length(state.pairs)==3 && knowledge.learning_jobs==0
    end
end

@testset "未收取的后验和历史任务沿原前缀保留，异题和篡改被拒绝" begin
    T=TddESCat
    agenda=T.RelationAgenda()
    for i in 1:4
        effects=T.PublicEffects("r$i","r$(i-1)",Dict("id"=>1),0,1,T.LocalEffect[],T.Pixel[],
            String[],Dict{String,Any}(),true,0,T.MeterBinding[],String[])
        push!(agenda.samples,T.RelationSample(effects,0,i,"start","end","post",i-1,i,
            "NOT_FINISHED",false,false,[1,2,6],nothing,nothing,nothing,NamedTuple[]))
    end
    mktempdir() do path
        store=T.RunStore(path)
        job=(;snapshot="r3",submitted=3,construction_events=["r1","r2","r3"])
        T.checkpoint_circuit_job!(store,job,Dict();state="continuation_required")
        id=T.response_digest(job)
        pointer=T.circuit_job_path(store,id)
        frozen=read(pointer)
        pending=(;id,job.snapshot)
        history=(;snapshot="r2",submitted=2)
        memory=T.ResponseLearning()
        push!(memory.unfinished,id)
        for _ in 1:2
            held=T.retain_response_work!(memory,store,agenda,pending,history)
            @test held==(;circuit=id,history="r2",unfinished=[id])
            @test memory.pending===pending && memory.history.pending===history
            @test read(pointer)==frozen
        end
        @test_throws ErrorException T.retain_response_work!(memory,store,agenda,pending,(;snapshot="r3",submitted=2))
        @test_throws ErrorException T.retain_response_work!(memory,store,agenda,(;id,snapshot="r4"),history)
        @test_throws ErrorException T.retain_response_work!(memory,store,agenda,nothing,(;snapshot="r9",submitted=9))
        reverse!(agenda.samples)
        @test_throws ErrorException T.retain_response_work!(memory,store,agenda,pending,nothing)
        @test_throws ErrorException T.retain_response_work!(memory,store,agenda,nothing,nothing)
        @test isnothing(memory.job) && isnothing(memory.history.job) && isnothing(memory.ensemble)
        @test read(pointer)==frozen
    end
end
