using Test, TddESCat
const T = TddESCat

@testset "Confirmed ordered screen relations retain independent observation windows" begin
    function entry(n,action,frames;prior=nothing,reset=false)
        event=Dict("sequence"=>n,"event_id"=>"event-$n","before_ref"=>prior,"response_blob"=>"blob-$n")
        observation=T.PublicObservation("game","session",frames,"NOT_FINISHED",0,1,Dict("id"=>action),[1],reset)
        return (;event,observation)
    end
    first_frame=zeros(UInt8,3,4)
    middle=copy(first_frame)
    middle[2,3]=0x02
    before=entry(2,0,[first_frame])
    after=entry(3,1,[middle,first_frame];prior="event-2")
    pattern=T.receipt_pattern(before,after)
    change=T.receipt_relation_material(pattern,0,before,after,[(2,1),(0,0)];from_before=true)
    @test T.relation_member(change.transition,(2,1,0,2))==T.proven
    @test T.relation_member(change.transition,(0,0,0,0))==T.proven
    @test change.sources==["event-2","event-3"]
    compact(e)=merge(e,(event=filter(pair->first(pair)!="sequence",e.event),))
    small=T.receipt_relation_material(pattern,0,compact(before),compact(after),[(2,1),(0,0)];from_before=true)
    @test keys(small.transition.rows)==keys(change.transition.rows) && small.sources==change.sources
    @test_throws ErrorException T.receipt_relation_material(pattern,0,compact(before),after,[(2,1)])
    reordered=merge(before,(event=merge(before.event,Dict("sequence"=>3)),))
    @test_throws ErrorException T.receipt_relation_material(pattern,0,reordered,after,[(2,1)])
    signature=T.typed_motion_signature([])
    bound=T.receipt_relation_material(pattern,0,before,after,[(2,1),(0,0)];from_before=true,signature)
    typed=T.evaluate_relation(bound.expression.term,bound.evaluation,signature;slots=["ReceiptTransition"])
    @test typed.rows==bound.transition.rows && !isnothing(typed.completion_ref)
    @test_throws ErrorException T.evaluate_relation(bound.expression.term,bound.evaluation,signature;slots=["SceneBefore"])
    back=T.receipt_relation_material(pattern,1,before,after,[(2,1)])
    net=T.receipt_relation_material(pattern,1,before,after,[(2,1)];from_before=true)
    @test only(keys(back.transition.rows))==(2,1,2,0)
    @test back.sources==["event-3"]
    @test only(keys(net.transition.rows))==(2,1,0,0)
    result=T.observed_effects(before,after)
    @test isempty(result.effects)
    corpus=T.relation_corpus([(before,after)];observations=Dict(result.event_id=>result))
    problem=only(corpus.indexed_questions[result.event_id])
    @test (problem.phase,problem.window,problem.points,problem.old,problem.new)==(0,"indexed",[(2,1)],0,2)
    @test !corpus.complete
    mktempdir() do dir
        store=T.RunStore(dir)
        job=joinpath(dir,"learning","job-000001")
        T.atomic_json(joinpath(job,"batch.json"),Dict("inputs"=>[["A",result.event_id,"B"]]))
        for indexed in (Dict(),corpus.indexed_questions)
            T.atomic_json(joinpath(job,"observations.json"),Dict("dispositions"=>Dict(result.event_id=>"compiled"),
                "indexed_questions"=>indexed))
            @test T.learning_dispositions(store)[result.event_id]["needs_reinterpretation"]==!isempty(indexed)
        end
    end
    held=entry(4,1,[first_frame,first_frame];prior="event-3")
    @test isempty(T.transient_residual_queries(after,held,T.observed_effects(after,held)))

    orphan=entry(9,1,[middle,first_frame];prior="event-8")
    raw=T.receipt_pattern(nothing,orphan)
    @test T.consume_receipt_pattern(raw,nothing,orphan).boundary==:missing_predecessor
    missing=T.receipt_relation_material(raw,0,nothing,orphan,[(2,1)])
    @test T.relation_member(missing.transition,(2,1,0,2))==T.unknown_truth
    @test isnothing(missing.transition.completion_ref)
    @test only(keys(missing.observed.rows))==(2,1,2)
    @test only(keys(T.receipt_relation_material(raw,1,nothing,orphan,[(2,1)]).transition.rows))==(2,1,2,0)
    full=entry(10,1,[middle];reset=true)
    @test T.consume_receipt_pattern(T.receipt_pattern(nothing,full),nothing,full).boundary==:reset
    resized=entry(3,1,[zeros(UInt8,1,1),first_frame];prior="event-2")
    broken=T.receipt_relation_material(T.receipt_pattern(before,resized),1,before,resized,[(0,0)];from_before=true)
    @test broken.reason==:changed_global_extent && isnothing(broken.transition.completion_ref)
    @test_throws ErrorException T.receipt_relation_material(pattern,0,before,resized,[(0,0)])
    @test_throws BoundsError T.receipt_relation_material(pattern,0,before,after,[(4,1)])
end

@testset "Weighted input partitions share one frozen empirical carrier" begin
    row(event,fine,old,refined,action,output,weight)=(;event,fine,old,refined,action,output,weight)
    click1=(6,1,2)
    click2=(6,1,3)
    rows=[row("a",1,0,0,click1,0,1),row("b",2,0,1,click1,1,3),row("c",3,0,1,click2,0,2)]
    info=T.input_partition_information(rows)
    @test info.complete && info.total_weight==6 && info.after==0
    @test info.before≈(log(4)+3*log(4/3))/6 && info.recovered==info.before
    @test T.input_partition_information(reverse(rows)).before≈info.before
    # A different click coordinate already identifies the outcome for that action.
    independent=[row("a",1,0,0,click1,0,1),row("b",2,0,1,click2,1,3)]
    @test T.input_partition_information(independent).before==0
    unknown=[rows[1:2];merge(rows[3],(output=nothing,))]
    gaps=T.input_partition_information(unknown)
    @test !gaps.complete && gaps.gaps==[(event="c",field=:output)] && !hasproperty(gaps,:after)
    @test_throws ArgumentError T.input_partition_information([rows;rows[1]])
    @test_throws ArgumentError T.input_partition_information([rows[1];merge(rows[2],(fine=1,))])
    @test_throws ArgumentError T.input_partition_information([rows[1];merge(rows[2],(old=1,refined=0))])
    @test_throws ArgumentError T.input_partition_information([merge(rows[1],(weight=NaN,))])
end

@testset "Historical refinement uses the fixed local carrier in the next ordinary state query" begin
    agenda=T.RelationAgenda()
    search=T.PublicFrontier()
    function receipt(n,id,pigment;previous=nothing)
        frame=fill(UInt8(pigment),2,3)
        action=Dict("id"=>id)
        obs=T.PublicObservation("game","history-carrier",[frame],"NOT_FINISHED",0,2,action,[1,2,4,5],false)
        event=Dict("event_id"=>"e$n","sequence"=>n,"before_ref"=>previous,"response_blob"=>"blob$n")
        return (;event,observation=obs)
    end
    refinements=[]
    for (start,first_action,final_color) in ((1,1,3),(5,4,4))
        T.begin_relation_attempt!(agenda,nothing)
        previous=receipt(start,0,0)
        for (i,action,color) in ((1,first_action,1),(2,5,2),(3,2,final_color))
            next=receipt(start+i,action,color;previous=previous.event["event_id"])
            T.observe_relations!(agenda,previous,next,T.observed_effects(previous,next),nothing,NamedTuple[],nothing)
            refinement=T.frontier_observe!(search,agenda)
            isnothing(refinement) || push!(refinements,refinement)
            previous=next
        end
    end
    revised=only(refinements)
    @test revised.status=="refined"
    info=revised.input_information_loss
    @test info.reads==["e4","e8"] && info.cutoff=="e8" && info.before≈log(2) && info.after==0
    @test info.fine_domain=="common_refinement_of_observed_history_scopes" && info.total_weight==2
    @test T.history_scope(agenda,revised.context)==info.after_scope
    gain=T.history_input_gain((history_refinement=revised,),Dict("event_id"=>"e8"))
    @test gain.carrier_sha256==info.carrier_sha256 && gain.cutoff==info.cutoff && gain.fine_domain==info.fine_domain
    @test length(revised.response_matrix.rows)==2
end
