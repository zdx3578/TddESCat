using Test,TddESCat

function timing_fixture(steps;output=nothing)
    T=TddESCat
    entries=NamedTuple[]
    trials=NamedTuple[]
    answers=NamedTuple[]
    groups=Dict{String,String}()
    for (i,(id,frames,group)) in enumerate(steps)
        ref="r$i"
        action=Dict("id"=>id)
        obs=T.PublicObservation("g","s",frames,"NOT_FINISHED",0,2,action,[1,2,3,7],false)
        event=Dict("event_id"=>ref,"sequence"=>i,"before_ref"=>i==1 ? nothing : "r$(i-1)",
            "action"=>action,"completion"=>"confirmed")
        entry=(;event,observation=obs)
        groups[ref]=group
        if !isempty(entries)
            previous=last(entries)
            before=previous.event["event_id"]
            frame=last(previous.observation.frames)
            timing=Ref{Any}()
            p=T.freeze_response_operator(trials,before,frame,action;timing)
            @test p==T.freeze_response_operator(trials,before,frame,action)
            pattern=T.receipt_pattern(previous,entry)
            judgment=T.settle_timing_effects(timing[],previous,entry,pattern,groups)
            @test !judgment.control
            @test_throws ErrorException T.settle_timing_effects(merge(timing[],(;before=ref)),
                previous,entry,pattern,groups)
            push!(answers,(;p,contract=timing[],judgment))
            sample=(;event_id=ref,before_id=before,action=id,before=frame,after=last(frames))
            push!(trials,(;sample,action,effects=(;pattern)))
        end
        push!(entries,entry)
    end
    if !isnothing(output)
        wire=[(;event=e.event,group=groups[e.event["event_id"]],
            frames=[collect(eachrow(f)) for f in e.observation.frames]) for e in entries]
        println(output,T.JSON.json((;wire,answers)))
    end
    return answers
end

function exercise_timing(output=nothing)
    T=TddESCat
    scene=zeros(UInt8,5,9)
    scene[1,1:8].=2
    frames=[copy(scene) for i in 1:6]
    for i in 1:5
        frames[i+1][1,9-i:8].=4
    end
    # Identical visible ticks are compatible with all three explanations.
    repeated=timing_fixture([(i==1 ? 0 : 1,[f],"g$i") for (i,f) in enumerate(frames)];output)
    x=last(repeated)
    @test only(x.p.parts).kind=="clock"
    @test length(x.contract.pool)==1
    @test x.contract.lag.endpoint==x.contract.direct.endpoint==x.contract.cadence.endpoint==1
    @test x.judgment.origins==("separate","separate","separate")
    @test all(r->r.shared==r.confirmed==1 && iszero(r.different),x.judgment.endpoint.pairs)
    @test x.judgment.endpoint.unexplained==0
    @test first(repeated).contract.previous===nothing && isempty(first(repeated).contract.pool)
    @test isnothing(repeated[2].contract.lag.endpoint)

    flash=copy(scene)
    flash[2,3]=3
    other=copy(scene)
    other[4,2]=4
    a=(0,[scene],"a")
    b=(1,[flash,scene],"b")
    c=(2,[other,scene],"c")
    d=(1,[flash,scene],"d")
    e=(1,[flash,scene],"b")
    r=timing_fixture([a,b,c,d,e,(1,[other,scene],"f"),(7,[other],"i")];output)
    y=r[4]
    @test y.contract.direct.kind==y.contract.lag.kind=="exact"
    @test y.judgment.origins==("unknown","overlap","overlap")
    @test y.judgment.endpoint.pairs[3].different==0
    @test all(p->p.pairs[3].different==2 && p.scores[2].matched==1 &&
        p.scores[3].matched==0 && p.unexplained==0,y.judgment.phases)
    @test r[5].contract.lag.kind=="conflict"
    @test isempty(last(r).contract.pool)
    @test isempty(timing_fixture([a,b,(7,[scene],"x"),e];output)[3].contract.pool)
    changed=timing_fixture([a,b,c,d,(1,[scene],"d")];output)[4]
    @test all(isnothing,only(changed.judgment.phases).scores)
    @test changed.judgment.endpoint.observed==0
    boundary=timing_fixture([a,b,(1,[scene[:,1:5]],"c")];output)[2].judgment
    @test boundary.status=="boundary" && isnothing(boundary.phases)
    @test_throws ErrorException T.timing_set("00")
end

@testset "按实收相位分别保留节律、当步和前一命令延迟解释" begin
    exercise_timing()
end
if haskey(ENV,"TDDE_TIMING_OUT")
    open(exercise_timing,ENV["TDDE_TIMING_OUT"],"w")
end
