using Test, SHA
include(joinpath(@__DIR__, "..", "bench", "v21_control_cap_export.jl"))
const Actor89=ControlCapExport

# Synthetic frame evidence only, no SDK. Different component sizes, colour
# alphabets and geometries exercise registration, rejection and withdrawal.
function picture89(points,colors,side,button,anchor)
    width=max(maximum(first,points)+side+5,first(button)+8)
    height=max(maximum(last,points)+side+5,last(button)+8)
    image=zeros(UInt8,height,width)
    x,y=button
    image[y+1:y+2,x+1:x+3].=200
    for ((u,v),c) in zip(points,colors)
        image[v+1:v+side,u+1:u+side].=c
    end
    if !isnothing(anchor)
        u,v=first(points)
        for a in (u-1,u+side),b in (v-1,v+side)
            image[b+1,a+1]=anchor
        end
    end
    image
end

function observations89(points,colors,side,button,anchor; twice=false)
    context=Actor89.Context()
    images=[picture89(points,circshift(colors,i),side,button,anchor) for i in 0:3]
    p=(6,button...)
    q=twice ? p : (6,button[1]+2,button[2]+1)
    @test Actor89.observe!(context,0,(0,-1,-1),false,images[1:1],[6]).exact.status==:boundary
    @test Actor89.observe!(context,1,p,true,images[2:2],[6]).pooled.status==:no_operator
    current=Actor89.observe!(context,2,q,true,images[3:3],[6])
    (;context,current,images,p,q)
end

@testset "independent observed controls" begin
    for side in (1,2,3,5), shift in (0,7)
        points=[(7+shift,7),(18+shift,19),(30+shift,11),(9+shift,30),(38+shift,30)]
        labels=[57,94,33,114,52].+shift
        w=observations89(points,labels,side,(3,45+shift),labels[1])
        view=w.current.pooled
        @test w.current.exact.status==:no_operator
        if side==1
            # No internal adjacency to justify a shared component in this policy.
            @test view.status==:no_operator
            @test_throws KeyError Actor89.predict!(w.context,"pooled",[1])
            continue
        end
        @test view.status==:model
        @test length(view.members)==length(points)
        @test all(q->length(q)==side^2,view.members)
        @test only(view.operations).aliases==[w.p,w.q]
        @test only(view.operations).sources==[1,2]
        @test only(view.operations).alternatives=="1"
        @test any(q->q.color==first(labels) && q.relation==:center && q.reason==:ready,view.goals)
        frozen=Actor89.predict!(w.context,"pooled",[1,1])
        @test first(frozen.forecasts).image==bytes2hex(sha256(vec(permutedims(last(w.images)))))
        @test length(w.context.history.events)==2
        @test w.context.screen==w.images[3]
        @test Actor89.predict!(w.context,"pooled",[1,1])==frozen
        @test Actor89.observe!(w.context,3,w.p,true,w.images[3:3],[6]).pooled.status==:no_operator
        @test_throws KeyError Actor89.predict!(w.context,"pooled",[1])
        @test Actor89.observe!(w.context,4,w.q,false,w.images[4:4],[6]).pooled.status==:boundary
        @test isempty(w.context.history.events)
    end
end

@testset "role completion and exact fallback" begin
    for n in (8,11)
        points=[(3+4k,9) for k in 1:n]
        colors=[fill(19,4);collect(90:89+n-4)]
        w=observations89(points,colors,2,(5,21),nothing;twice=true)
        @test w.current.exact.status==:model
        @test w.current.pooled.status==:model
        op=only(w.current.pooled.operations)
        @test length(op.bindings)==n
        @test length(w.current.exact.members)<n
        @test length(op.raw)<n
        @test parse(BigInt,op.alternatives)>1
        signed=Actor89.predict!(w.context,"pooled",[1])
        @test only(signed.forecasts).image==bytes2hex(sha256(vec(permutedims(last(w.images)))))
        restricted=Actor89.observe!(w.context,3,w.p,true,w.images[4:4],[1])
        @test restricted.exact.status==restricted.pooled.status==:no_operator
        @test_throws ErrorException Actor89.observe!(w.context,4,w.p,true,w.images[4:4],[1])
    end
end
