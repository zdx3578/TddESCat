module SharedBindingTests
using TddESCat, Test, JSON

const T=TddESCat
const A=T.AdjacentEffects
const C=T.CommonControl

function fixture(scale,palette;swap=false,offset=0)
    n=length(palette)
    width=12+offset+n*(scale+2)
    row(i)=4+offset+(i-1)*(scale+5)
    cell(x,y)=swap ? (y,x) : (x,y)
    function key(i,part)
        dx,dy=part==:center ? (1,1) : part==:gap ? (0,0) : part==:edge ? (0,1) : (1,2)
        (6,cell(1+offset+dx,row(i)+dy)...)
    end
    function image(first,second=0)
        frame=zeros(UInt8,row(2)+scale+3,width)
        for (i,phase) in pairs((first,second))
            y=row(i)
            for (a,b) in ((1,0),(1,1),(1,2),(0,1),(2,1))
                frame[y+b+1,2+offset+a]=13
            end
            for j in 1:n
                x=7+offset+(j-1)*(scale+2)
                frame[y+1:y+scale,x+1:x+scale].=palette[mod1(j-phase,n)]
                i==1 && j==n && (frame[y,x]=palette[1])
            end
        end
        swap ? permutedims(frame) : frame
    end
    (;key,image)
end

function observe!(history,old,key,next;menu=[6])
    t=length(history.events)
    change=A.concrete(string(t+1),string(t),key,old,[next])
    A.index_change!(history,change,old;menu)
end

scene(image)=T.intervention_scene(image,T.public_components(image))
function model(history,frame;coordinates=false,menu=[6],options...)
    bindings=C.legal_bindings(menu,scene(frame))
    exact=A.common_model(history,frame,menu;bindings=keys(bindings),include_ties=true,delayed=true)
    other=coordinates ? C.observed_coordinates(history,bindings) : Dict{A.Command,A.Command}()
    A.shared_binding_model(history,frame,menu,keys(bindings),exact;coordinates=other,options...)
end

function certificate(move,left,right)
    links=[(i,j) for i in eachindex(left) for j in eachindex(right) if left[i]==right[j]]
    (;left=first.(links),right=last.(links),
        agreement=reverse(findall(==(true),left.==right[move])),classes=maximum(left).+1 .- left)
end

@testset "共同签名拉回与等化子按集合核实，商允许重命名" begin
    move=[2,3,1]
    s=(;left=[1,1,2],right=[2,1,1])
    proof=certificate(move,s.left,s.right)
    @test A.binding_commutes(proof,s)
    @test !A.binding_commutes(nothing,s)
    @test !A.binding_commutes(merge(proof,(;classes=[1,2,2])),s)
    @test !A.binding_commutes(merge(proof,(;agreement=[1,1,2])),s)
    @test !A.binding_commutes(merge(proof,(;right=[2,2,2,3,1])),s)
    @test !A.binding_commutes(merge(proof,(;left=[1,2])),s)
end

@testset "不同位置、尺度、内容和未显色成员均需全量实证" begin
    for (scale,palette,swap,offset) in ((2,[2,4,3,7,8],false,1),(3,[6,6,6,6,2,4,1],true,3))
        (;key,image)=fixture(scale,palette;swap,offset)
        h=A.CommonHistory()
        observe!(h,image(0),key(1,:gap),image(1))
        @test isempty(model(h,image(1);coordinates=true).certified)
        observe!(h,image(1),key(1,:center),image(2))
        @test isempty(h.rules)
        m=model(h,image(2);binding_proof=certificate)
        accepted=only(m.certified)
        @test accepted.command==key(1,:center)
        @test accepted.aliases==sort([key(1,:gap),key(1,:center)])
        @test accepted.sources==["1","2"] && accepted.mode==:representative
        @test m.work.queries==1 && accepted.proof.method==:callback
        @test length(m.sites)==length(palette)
        @test only(m.maps).alternatives==last(only(m.rules).counts)
        if !allunique(palette)
            @test length(accepted.basis.move)<length(m.sites)
            @test only(m.maps).preference==:subdivision
            @test only(m.maps).alternatives>1
        end
        @test isempty(h.rules) && length(h.events)==2
        @test isempty(model(h,image(2);menu=[7]).certified)
        @test isempty(model(h,image(1)).certified)
        @test isempty(model(h,image(2);invalid=Set(["0"])).certified)
        @test only(model(h,image(2);invalid=Set(["1"])).rejected).reason==:withdrawn
        @test only(model(h,image(2);binding_proof=certificate,proof_work=0).rejected).reason==:proof_budget
        @test only(model(h,image(2);binding_proof=(args...)->nothing).rejected).reason==:proof_conflict
        observe!(h,image(2),key(1,:center),image(3))
        original=A.common_model(h,image(3),[6];include_ties=true)
        observe!(h,image(3),key(1,:other),image(3))
        failed=model(h,image(3))
        @test isempty(failed.certified) && only(failed.rejected).reason==:incompatible_click
        @test getproperty.(failed.rules,:command)==getproperty.(original.rules,:command)
    end
end

@testset "同图不同控件共用有限问句，每个控件独立撤证" begin
    (;key,image)=fixture(2,[3,6,1,2,5])
    h=A.CommonHistory()
    observe!(h,image(0),key(1,:center),image(1))
    observe!(h,image(1),key(1,:edge),image(2))
    observe!(h,image(2),key(2,:center),image(2,1))
    observe!(h,image(2,1),key(2,:edge),image(2,2))
    calls=Ref(0)
    function submit(args...)
        calls[]+=1
        certificate(args...)
    end
    joint=model(h,image(2,2);binding_proof=submit)
    @test length(joint.certified)==2 && length(joint.sites)==10
    @test calls[]==joint.work.queries==joint.work.cache_hits==1
    @test model(h,image(2,2)).work.scope_hits==2
    observe!(h,image(2,2),key(2,:gap),image(2,2))
    retained=model(h,image(2,2))
    @test only(retained.certified).command==key(1,:center)
    @test only(retained.rejected).reason==:incompatible_click
    @test retained.work.scope_hits==1
    observe!(h,image(2,2),key(1,:center),image(3,2))
    @test isempty(h.shared_scopes)
    @test model(h,image(3,2)).work.scope_hits==0
end

@testset "两个相容控件都声称同一组点击时撤回归并" begin
    (;key,image)=fixture(2,[3,6,1,2,5,4])
    h=A.CommonHistory()
    observe!(h,image(0),key(1,:gap),image(1))
    observe!(h,image(1),key(1,:edge),image(2))
    disputed=model(h,image(2);coordinates=true)
    @test length(disputed.rejected)==2 && all(x->x.reason==:aliased_twice,disputed.rejected)
    @test isempty(disputed.certified) && isempty(disputed.rules)
end

@testset "已测成员点独立签发，不能借中心资格或旧前缀续令" begin
    (;key,image)=fixture(2,[3,6,1,2,5,4])
    h=A.CommonHistory()
    observe!(h,image(0),key(1,:other),image(1))
    observe!(h,image(1),key(1,:edge),image(2))
    @test isempty(model(h,image(2)).certified)
    m=model(h,image(2);coordinates=true)
    @test only(m.certified).mode==:coordinate && only(m.certified).command==key(1,:edge)
    @test key(1,:center) ∉ only(m.certified).aliases
    worker=T.ComputeWorker(Cmd([joinpath(@__DIR__,"../../target/release/factor-kernel")]))
    try
        T.declare_compute_backend!(worker,"factor_kernel","atddc",["common_experiment"])
        book=C.Memory()
        options=NamedTuple[]
        obs=(;levels_completed=0,frames=[image(2)],available_actions=[6])
        for mode in (:exact,:representative)
            proposal=C.attach!(options,book,h,obs,scene(image(2)),"2",worker,Set{String}();binding_mode=mode)
            @test proposal.status==:no_question && isempty(options)
        end
        p=C.attach!(options,book,h,obs,scene(image(2)),"2",worker,Set{String}();binding_proof=certificate)
        @test p.status==:offered && p.purpose==:reach && p.command==key(1,:edge)
        @test p.plan.path==[1,1,1] && p.plan.answer.status==:yes
        @test only(p.plan.shared_bindings).sources==only(m.certified).sources
        item=only(options)
        @test item.reason=="retest_observed_coordinate" && item.probe==:coordinate && isnothing(item.goal)
        @test C.measured_coordinate(item,p.command)
        @test !C.measured_coordinate(item,key(1,:gap))
        @test !C.measured_coordinate(merge(item,(;probe=:representative)),p.command)
        @test !C.measured_coordinate(merge(item,(;candidate=nothing)),p.command)
        baseline=(;action=T.click_action(key(2,:center)[2:3]),reason="uncovered")
        arbitrate(row)=T.task_arbitration(baseline,nothing,[row],nothing,nothing;
            program=false,conditional=false,continuing_contact=false,object_probes=true)
        arb=arbitrate(item)
        option=only(x for x in arb.candidates if hasproperty(x,:common_probe))
        @test !option.control && option.source==:intervention && !isnothing(arb.common_route)
        @test_throws ErrorException arbitrate(merge(item,(;probe=:representative)))
        issued=C.commitment(p,item,p.command)
        @test issued.adopted && issued.binding_review.coordinates==1
        decoded=T.unpack_cognition(T.parse_json(JSON.json(T.pack_cognition(issued))))
        @test decoded.probe.binding==issued.probe.binding
        evidence=A.action_frame_diff("3","2",p.command,image(2),[image(3)])
        score=C.settle(issued,evidence,[image(3)])
        @test score.continuation && !score.advanced
        C.feedback!(book,issued,score)
        observe!(h,image(2),p.command,image(3))
        updated=merge(obs,(;frames=[image(3)]))
        next=C.attach!(NamedTuple[],book,h,updated,scene(image(3)),"3",worker,Set{String}())
        @test next.purpose==:continue && next.id==issued.id
        refuted=C.attach!(NamedTuple[],deepcopy(book),h,updated,scene(image(3)),"3",worker,
            Set{String}();binding_proof=(args...)->nothing)
        @test refuted.status!=:offered && !isnothing(refuted.interrupted)
        revoked=C.attach!(NamedTuple[],book,h,updated,scene(image(3)),"3",worker,Set(["1"]))
        @test revoked.status==:withdrawn && isnothing(book.live)
    finally
        close(worker)
    end
end
end
