module ReferenceCourseTests
using Test, TddESCat
const T=TddESCat
const A=T.AdjacentEffects
const N=T.NativeActionCategory

# Finite arrays with a different aperture, two distinct occurrence clocks
# and a fixed bottom row. The expected overlapping rectangles are direct
# slices of the original input, independent of the change language.
function sample(travel,u)
    h,w=20,16
    f=reshape(UInt8.(mod.(collect(1:h*w),199).+1),h,w)
    x,y=u,11
    f[y-travel+1:y+2,x+4:x+5].=0
    f[y+1:y+2,x+1:x+5].=0
    landmark=UInt8[201 202;203 204]
    now=copy(f)
    now[y+1:y+2,x+1:x+2]=landmark
    form=sort!([(a,b,Int(landmark[b+1,a+1])) for a=0:1 for b=0:1])
    pose=(;origin=(x,y),form,output=form,background=0,step=(3,0),mode=:step,source="seed")
    basis=copy(f)
    basis[end,2]=211
    function state(dx,dy)
        image=copy(basis)
        image[y+dy+1:y+dy+2,x+dx+1:x+dx+2]=landmark
        image
    end
    short=[state(1,0),state(3,0)]
    full=copy(short)
    for k in 2:2:travel
        push!(full,state(3,-k))
    end
    top=last(full)
    for k in 2:2:travel
        image=fill(UInt8(219),h,w)
        image[k+1:end,:]=top[1:end-k,:]
        image[end,:]=basis[end,:]
        push!(full,image)
    end
    push!(full,copy(last(full)))
    now,short,full,pose
end

function proposal(before,short,pose)
    g=last(short)
    rows=[(0,e...) for e in A.edits(before,g)]
    prediction=(;edits=rows,confirmed=NTuple{5,Int}[],reads=["seed"],expects_empty=false)
    windows=A.concrete("x","y",(3,-1,-1),before,short).windows
    sweeps=[(;axis=(0,size(g,1)-1,1,0,size(g,2),11,12))]
    trace=(;programs=(;sweeps,heading=pose,section=nothing),
        ordered=(;count=length(windows),windows,sources=["seed"]))
    (;prediction,trace)
end

@testset "相位读数来自已见步幅，在不同位置、长度和裁剪上停止" begin
    source,brief,full,role=sample(4,2)
    prior,short,actual,pose=sample(6,5)
    b=A.OrderedBank()
    cmd=(3,-1,-1)
    A.ordered_learn!(b,source,A.concrete("seed","s0",cmd,source,brief))
    p=proposal(prior,short,pose)
    @test A.transverse_shift(source,role)==(0,4)
    @test A.transverse_shift(prior,pose)==(0,6)
    @test isnothing(A.course_clock((0,2),[(0,2),(0,4)],(0,5)))
    @test isnothing(A.course_clock((0,2),[(0,2),(0,5)],(0,6)))
    @test isnothing(A.course_iterations((0,-6),(0,2)))
    @test isnothing(A.course_iterations((0,6),(0,0)))
    @test isnothing(A.course_iterations((2,6),(0,2)))
    prefix,w=A.reference_candidate(b,prior,cmd,p,nothing)
    @test isnothing(w.course.duration) && isnothing(prefix.trace.ordered.count)
    settle(proof,frames)=A.settle_reference(proof,frames,true;prior,programs=p.trace.programs)
    @test settle(w,actual).course.exact==length(short)
    @test isnothing(settle(w,actual).course.stopped)
    A.ordered_learn!(b,source,A.concrete("loop","s1",cmd,source,full))
    N.with_backend(N.contract()) do
        generated,proof=T.registered_commitment(b,prior,cmd,p)
        @test generated.trace.ordered.count==length(actual)==9
        @test isempty(generated.trace.ordered.windows)
        @test proof.course.loop.source=="loop"
        @test proof.course.loop.step==(0,2)
        @test proof.course.loop.net==(0,6)
        @test proof.course.loop.offsets==[(0,2),(0,4)]
        @test proof.course.loop.tail==1
        @test proof.visibility[2].common==8
        @test generated.trace.ordered.sources==["seed","loop"]
        @test generated.prediction.reads==["loop","seed"]
        @test settle(proof,actual).course.stopped
        a=settle(proof,actual).course
        @test a.complete==a.exact==5
        @test a.correct==a.known==9*length(prior)-(2+4+6+6)*size(prior,2)
        @test a.hits==a.writes>0
        @test isnothing(a.first_error)
        @test A.settle_reference(proof,actual,false)==(;status=:boundary)
        @test !settle(proof,actual[1:end-1]).course.stopped
        @test settle(proof,actual[1:end-1]).course.first_error==9
        hidden=deepcopy(actual)
        hidden[6][1,1]=73
        @test settle(proof,hidden).course==a
        hidden[6][7,1]=73
        @test settle(proof,hidden).course.first_error==6
        if haskey(ENV,"TDDE_COURSE_CASE")
            encode(f)=bytes2hex(vec(permutedims(f)))
            ticket=(;version=52,registration=proof,generation=generated.trace,forecast=generated.prediction,
                category=N.certificate(),reads=generated.prediction.reads,transport=nothing)
            T.atomic_json(ENV["TDDE_COURSE_CASE"],(;ticket,command=cmd,width=size(prior,2),before=encode(prior),
                source=encode(source),brief=encode.(brief),full=encode.(full),localnet=encode(last(short)),
                actual=encode.(actual),settled=(;registration=settle(proof,actual))))
        end
        A.ordered_learn!(b,prior,A.concrete("dispute","s2",cmd,prior,hidden))
        changed=A.reference_candidate(b,prior,cmd,p,nothing)
        @test isnothing(changed) || isnothing(last(changed).course)
    end
end
end
