using Test,TddESCat

@testset "有限槽位搜索的未完成前缀不作结论，原输入可分片重放" begin
    T=TddESCat
    sig(x)=T.semantic_hash(T.parse_json(T.JSON.json(x)))
    restore(x)=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(x))))
    shape=[(0,0),(1,0),(2,0),(2,1),(2,2),(1,2),(0,2),(0,1)]
    boxes=[(x,y,x,y) for (x,y) in shape]
    labels=[i in (1,5) for i in eachindex(boxes)]
    result=circshift(labels,2)
    solve(budget,c=nothing)=T.synthesize_slot_programs(boxes,labels,result;max_work=budget,continuation=c)
    full=solve(1000)
    @test full.status==:layer_complete && length(full.rules)==4 && isnothing(full.continuation)
    @test T.slot_progress(full).matches==4
    @test_throws ArgumentError solve(-1)
    @test_throws ArgumentError solve(true)
    firstpart=solve(0)
    @test firstpart.status==:work_limit && isempty(firstpart.rules) && firstpart.spent==0
    batch=firstpart
    saved=nothing
    for tick in 1:full.work
        batch=solve(1,batch.continuation)
        @test batch.work==1 && batch.spent==tick
        if tick<full.work
            @test batch.status==:work_limit && isempty(batch.rules)
            @test isnothing(T.slot_progress(batch).matches)
            if tick in (1,40,64,67) || batch.provisional==1 && isnothing(saved)
                before=restore(batch.continuation)
                repeated=solve(1000,before)
                @test repeated.spent==full.spent && sig(repeated.rules)==sig(full.rules)
                @test sig(before)==sig(batch.continuation)
                batch.provisional==1 && (saved=before)
            end
        end
    end
    @test !isnothing(saved) && length(saved.rules)==1
    @test sig(batch.rules)==sig(full.rules)
    @test sig(solve(1000,saved).rules)==sig(full.rules)
    for (layout,x,y) in ((reverse(boxes),labels,result),(boxes,reverse(labels),result),
            (boxes,labels,reverse(result)),(boxes,Int.(labels),result))
        @test_throws ArgumentError T.synthesize_slot_programs(layout,x,y;continuation=saved)
    end
    flexible=T.synthesize_slot_programs(boxes,Any[labels...],result;max_work=2)
    @test_throws ArgumentError T.synthesize_slot_programs(boxes,Any[Int.(labels)...],result;
        continuation=flexible.continuation)
    absent=T.synthesize_slot_programs(boxes,labels,fill(true,8))
    @test absent.status==:layer_complete && T.slot_progress(absent).matches==0
    moved=[boxes[1:3];[T.offset_box(b,(9,1)) for b in boxes[4:end]]]
    partial=T.synthesize_slot_programs(moved,labels,result;max_work=65)
    missing=T.synthesize_slot_programs(moved,labels,result;continuation=partial.continuation)
    @test missing.status==:unresolved_coordinate && isnothing(T.slot_progress(missing).matches)
    # The graph itself can outgrow the ordinary first allocation.
    line=[(x,2,x,2) for x in 1:317]
    values=collect(1:length(line))
    pending=T.synthesize_slot_programs(line,values,reverse(values))
    @test pending.status==:work_limit && pending.work==T.SLOT_PROGRAM_WORK
    ready=T.synthesize_slot_programs(line,values,reverse(values);continuation=pending.continuation)
    @test ready.status==:layer_complete && only(ready.rules).target==reverse(values)
    @test ready.spent==317^2+2*317
end

@testset "开放对应关系、延后发布、撤证和旧检查点" begin
    T=TddESCat
    restore(x)=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(x))))
    shape=[(1,1),(3,1),(5,1),(5,3),(5,5),(3,5),(1,5),(1,3)]
    colors=UInt8[i in (1,5) ? 2 : 3 for i in 1:8]
    function view(c)
        frame=zeros(UInt8,7,7)
        for ((x,y),v) in zip(shape,c)
            frame[y+1,x+1]=v
        end
        return T.EndpointView(frame,T.public_components(frame))
    end
    before,after=view(colors),view(circshift(colors,2))
    full=T.slot_examples(before,after,(0,0))
    @test length(full)==5 && first(full).layer.status==:layer_complete
    cut=first(w for w in 72:8:first(full).layer.spent if
        first(T.slot_examples(before,after,(0,0);slot_work=w)).layer.provisional==1)
    example=only(T.slot_examples(before,after,(0,0);slot_work=cut))
    @test T.open_correspondences(example.rule) && isnothing(example.rule.program)
    @test example.layer.status==:work_limit && example.layer.provisional==1 && isempty(example.layer.rules)
    memory=T.TransitionMemory()
    source=(;trigger=(0,1,"role"),phase=0,origin=(0,0),context="local",event="y",before_ref="x")
    archive=Dict{String,NamedTuple}("y"=>(;previous="x",source.context,source.origin,
        before=before.frame,after=after.frame,aligned=true))
    memory.support_observations[(source.trigger,0)]=archive
    report=T.record_slot_layer!(memory,example,source)
    @test isnothing(report.matches) && report.status==:work_limit
    @test T.record_slot_layer!(memory,example,source)==report && length(memory.slot_search.queue)==1
    # Two independent public phases must retain distinct witnesses, and a
    # long-running slot layer must not starve another pending layer.
    paired=deepcopy(memory)
    paired.support_observations[(source.trigger,1)]=deepcopy(archive)
    peer=T.record_slot_layer!(paired,example,merge(source,(;phase=1)))
    @test report.signature!=peer.signature
    for expected in (report,peer,report,peer)
        next=T.expand_transition_frontier!(paired,1;slot_work=1).slot_search
        @test next.signature==expected.signature && next.pending==2 && next.work==1
        paired=restore(paired)
    end
    @test all(c->c.continuation.spent==cut+2,paired.slot_search.queue)
    for how in (:before,:source,:context,:layout,:read)
        local other=deepcopy(memory)
        bank=other.support_observations[(source.trigger,0)]
        if how==:before
            T.invalidate_dependents!(other.dependencies,["x"])
        elseif how==:source
            delete!(bank,"y")
        elseif how==:context
            bank["y"]=merge(bank["y"],(;context="different"))
        elseif how==:layout
            bank["y"].before[2,2]=0
        else
            only(other.slot_search.queue).continuation.input[1]=7
        end
        rejected=T.expand_transition_frontier!(other,1).slot_search
        @test rejected.status==:withdrawn && isnothing(rejected.matches) && isempty(rejected.added)
        @test isempty(other.candidates) && isempty(other.slot_search.queue)
    end
    memory=restore(memory)
    while !isempty(memory.slot_search.queue)
        progress=T.expand_transition_frontier!(memory,1;slot_work=1).slot_search
        @test progress.source==source && progress.signature==report.signature && progress.work==1
        if progress.status==:work_limit
            @test isempty(progress.added) && isempty(memory.candidates) && isnothing(progress.matches)
        else
            @test progress.status==:layer_complete && progress.matches==4 && length(progress.added)==4
        end
    end
    @test Set(keys(memory.candidates))==Set(T.endpoint_example_key(source.trigger,0,e.identity) for e in full[2:end])
    @test all(c->!c.supported && c.witnesses==["x","y"] && only(values(c.observed))=="y",values(memory.candidates))
    @test all(k->k in memory.triggers[source.trigger],keys(memory.candidates))
    for dropped in 1:3
        wire=T.parse_json(T.JSON.json(T.pack_cognition(T.TransitionMemory())))
        fields=wire["nodes"][wire["root"][2]][3]
        resize!(fields,length(fields)-dropped)
        previous=T.unpack_cognition(wire)
        @test isempty(previous.slot_search.queue) && isempty(previous.dependencies.invalid)
    end
end
