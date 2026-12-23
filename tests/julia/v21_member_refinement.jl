using TddESCat,Test

function member_refinement_example()
    T=TddESCat
    source=T.handler_snapshot([T.handler_proof((2,),"original")])
    handler=T.VerifiedRowHandler(T.synthesize_row_handler([source],(T.handler_condition(),)).program)
    function sample(i,n,saving;group="g$i",flags=(false,false,true,false,false))
        r=T.member_sample("query",handler.program.definition,"e$i",group,flags,1000+saving,990,10;order=i)
        return merge(r,(;input_size=n))
    end
    return (;handler,sample)
end

@testset "从同读数反向价格生成有界读数，只认新的双来源" begin
    T=TddESCat
    (;handler,sample)=member_refinement_example()
    training=[sample(1,2,-80),sample(2,3,-50)]
    check=[sample(3,6,60),sample(4,8,90)]
    parent=T.discover_member_observer(training).program
    @test isempty(parent.fields)
    cause=T.member_revision_cause(parent,check,NamedTuple[])
    @test cause.reason=="no_verified_saving" && isnothing(cause.accepted)
    step=T.member_revision_entry(parent,training,check,(),cause)
    joined=[training;check]
    r=T.revise_member_observer(parent,joined)
    @test r.status===:candidate && r.program.fields==("rows_at_most_3",)
    @test r.thresholds==(3,) && r.change.ns==38 && r.change.better==2
    @test r.program.parent==parent.definition && r.collision==(1,3)
    @test T.reconstruct_member_observer(joined,(step,)).program===r.program
    @test_throws ErrorException T.reconstruct_member_observer(joined,(merge(step,(;reason="measured_regression")),))
    @test_throws ErrorException T.reconstruct_member_observer(joined,(merge(step,(;discovery=3)),))
    @test_throws ErrorException T.reconstruct_member_observer([joined;sample(6,10,20)],(step,))
    @test T.revise_member_observer(parent,training).status===:no_distinction
    @test T.revise_member_observer(parent,joined;max_work=5).status===:work_limit
    @test T.revise_member_observer(parent,[Base.structdiff(row,(;input_size=nothing)) for row in joined]).status===:missing_measurement
    @test T.member_challenge(r.program,check).status===:overlap
    @test T.member_challenge(r.program,[sample(5,9,50)]).status===:no_verified_saving
    @test T.member_challenge(r.program,[sample(5,9,50),sample(6,10,5;group="g5")]).status===:no_verified_saving
    @test T.member_challenge(r.program,[sample(5,9,50),sample(6,10,-5)]).status===:no_verified_saving
    post=[sample(5,9,50),sample(6,10,5)]
    permit=T.MemberPermit(handler,joined,post;revisions=(step,))
    @test permit.program===r.program && only(permit.approval.approved).ns==28
    @test_throws ArgumentError T.MemberPermit(handler,joined,post;revisions=(step,),seeds=((;event="e0",group="g1"),))
    groups=Dict("e$i"=>"g$i" for i in 1:7)
    @test T.current_member_permit(permit,groups,"e7",7)
    @test !T.current_member_permit(permit,groups,"e7",7,Set(["e3"]))
    @test !T.current_member_permit(permit,groups,"e7",7,Set(["g1"]))
    @test_throws ArgumentError T.member_limit("rows_at_most_-2")
    @test_throws ArgumentError T.member_limit("rows_at_most_02")
    @test_throws ArgumentError T.member_limit("after")
    e=(;atoms=Dict("allowed"=>(;rows=[1,2,3]),"other"=>(;rows=[1,2,3,4])))
    request=(;context=(;rights=("allowed","open")))
    @test T.member_input_size(request,e)==3
    @test T.member_read_fields(request,e,nothing,("rows_at_most_2","rows_at_most_3"))==(false,true)
end

@testset "先验条件足够时不增加数值划分，误报和漏报分列" begin
    T=TddESCat
    (;handler,sample)=member_refinement_example()
    initial=[sample(1,12,60),sample(2,20,50)]
    validation=[sample(3,14,55),sample(4,10,75)]
    p=T.discover_member_observer(initial).program
    @test isnothing(T.member_revision_cause(p,validation,[sample(5,12,80)]))
    @test isnothing(T.member_revision_cause(p,validation,[sample(5,2,-20;group="g4")]))
    audit=[sample(5,3,-50),sample(6,5,-90)]
    reason=T.member_revision_cause(p,validation,audit)
    @test reason.reason=="measured_regression" && length(reason.accepted)==1
    row=T.member_revision_entry(p,initial,validation,audit,reason)
    train=[initial;validation;audit]
    second=T.reconstruct_member_observer(train,(row,))
    @test second.program.fields==("rows_at_most_5",)
    new=[sample(7,10,20),sample(7,2,-20),sample(8,5,-100),sample(8,9,45)]
    @test T.member_challenge(second.program,[new[1],new[4]]).status===:no_verified_saving
    permit=T.MemberPermit(handler,train,new;revisions=(row,))
    @test permit.fields==("rows_at_most_5",)
    @test only(permit.approval.approved).key==(false,)
    # An already observed binary condition suffices for the correction.
    hot=(true,false,true,false,false)
    other=T.revise_member_observer(p,[initial;validation;sample(6,12,-90;flags=hot)])
    @test other.program.fields==("retained_term",) && isempty(other.thresholds)
    hard=T.revise_member_observer(p,[initial;validation;sample(5,3,-50);sample(6,5,90);sample(7,8,-50)])
    @test hard.program.fields==("rows_at_most_3","rows_at_most_5","rows_at_most_8")
    @test T.member_price_key(sample(8,5,1),hard.program.fields)==(false,true,true)
end
