using Test,TddESCat

@testset "整组重绑包含重叠、朝向、孔洞、反例与撤证" begin
    T=TddESCat
    pose=UInt8[0 4 0; 4 6 4; 0 4 0]
    hollow=UInt8[2 2 2; 2 0 2; 2 2 2]
    arrow=UInt8[3 5 5;3 5 5;3 5 5]
    function frame(x,object=pose)
        b=zeros(UInt8,9,18)
        b[4:6,x:x+2].=object
        return b
    end
    function trial(i,b,a,id=2)
        sample=(;event_id="p$i",before_id="p$(i-1)",action=id,before=b,after=a)
        return (;sample,action=Dict("id"=>id),effects=nothing)
    end
    function predict(rows,frame;index=IdDict())
        return T.freeze_response_operator(rows,"p$(length(rows))",frame,Dict("id"=>2);index)
    end
    function mask(p)
        return only(filter(a->a.kind=="rigid",p.parts))
    end
    for object in (pose,hollow,arrow),shift in (1,2,4)
        a,b,c=frame.([2,2+shift,2+2shift],Ref(object))
        rows=[trial(1,a,b)]
        index=IdDict()
        p=predict(rows,b;index)
        @test p==predict(rows,b)
        @test mask(p).writes==T.response_edits(b,c)
        @test T.rigid_retained(c,mask(p))
        broken=copy(c)
        broken[4,3+2shift]=9
        @test !T.rigid_retained(broken,mask(p))
        @test p.status=="forecast"
        @test !any(x->x.kind=="translation",p.parts)
        @test isempty(predict(rows[1:0],b;index).parts)
        push!(rows,trial(2,b,b))
        @test mask(predict(rows,b;index)).mode=="unknown"
    end
    a,b=frame(2),frame(6)
    rows=[trial(1,a,b)]
    obstruction=copy(b)
    obstruction[5,11]=8
    push!(rows,trial(2,b,obstruction,3))
    @test mask(predict(rows,obstruction)).mode=="unknown"
    push!(rows,trial(3,obstruction,obstruction))
    @test mask(predict(rows,obstruction)).mode=="hold"
    duplicate=obstruction.+frame(14)
    push!(rows,trial(4,obstruction,duplicate,3))
    @test !any(p->p.kind=="rigid",predict(rows,duplicate).parts)
    next=rotl90(arrow)
    r=[trial(1,frame(2,arrow),frame(6,next))]
    @test mask(predict(r,frame(6,next))).writes==T.response_edits(frame(6,next),frame(10,next))
end
