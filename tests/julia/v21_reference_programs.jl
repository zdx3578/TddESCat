module ReferenceProgramTests
using Test, TddESCat
const A=TddESCat.AdjacentEffects
const N=TddESCat.NativeActionCategory

function local_shift()
    frame=reshape(UInt8.(mod.(1:168,13)),14,12)
    frame[4:9,7:8].=51
    origin=(3,7)
    step=(3,0)
    form=[(x,y,Int(frame[8+y,4+x])) for x in (0,1) for y in (0,1)]
    pose=(;mode=:step,source="start",form,background=51,step,origin,output=form)
    predicted=copy(frame)
    predicted[8:9,4:5].=51
    predicted[8:9,7:8].=frame[8:9,4:5]
    frame,predicted,pose
end

function assembled(f,g,pose;section=nothing,count=3)
    rows=[(0,x...) for x in A.edits(f,g)]
    prediction=(;edits=rows,confirmed=NTuple{5,Int}[],reads=["start"],expects_empty=false)
    sweeps=[(;axis=(0,size(f,1)-1,1,0,size(f,2),11,12))]
    trace=(;programs=(;sweeps,heading=pose,section),ordered=(;count))
    (;trace,prediction)
end

@testset "从落点与前驱的局部差异提议共同参照，开放或多解时拒绝" begin
    f,g,h=local_shift()
    @test A.transverse_shift(f,h)==(0,4)
    flip(q)=[(y,x,c) for (x,y,c) in q]
    other=merge(h,(;step=reverse(h.step),origin=reverse(h.origin),form=flip(h.form),output=flip(h.output)))
    @test A.transverse_shift(permutedims(f),other)==(4,0)
    x=copy(f)
    x[1:3,7:8].=51
    @test isnothing(A.transverse_shift(x,h))
    x=copy(f)
    x[10:12,7:8].=51
    @test isnothing(A.transverse_shift(x,h))
    x=copy(f)
    x[7,4:5].=51
    @test isnothing(A.transverse_shift(x,h))
    @test isnothing(A.transverse_shift(f,merge(h,(;mode=:held))))
    @test isnothing(A.transverse_shift(f,merge(h,(;step=(0,0)))))
    pred=assembled(f,g,h)
    bank=A.OrderedBank()
    command=(1,-1,-1)
    @test isnothing(A.reference_candidate(bank,f,command,assembled(f,g,h;count=1),nothing))
    @test isnothing(A.reference_candidate(bank,f,(7,-1,-1),pred,nothing))
    out,proof=A.reference_candidate(bank,f,command,pred,nothing)
    @test proof.shift==(0,4) && proof.mode==:visible && isnothing(proof.source)
    @test only(proof.visibility).entered==only(proof.visibility).lost==48
    @test out.trace.ordered.status==:incomplete_view && isnothing(out.trace.ordered.count)
    final=A.write_edits!(copy(g),proof.changes)
    @test final[1:4,:]==f[1:4,:]
    @test final[end,:]==f[end,:]
    @test final[8:9,7:8]==g[8:9,7:8]
    @test final[12:13,4:5]==fill(51,2,2)
    @test A.edits(f,final)==[Base.tail(e) for e in out.prediction.edits]
    @test A.settle_reference(proof,[final],true).revised==length(proof.changes)
    @test A.settle_reference(proof,[g],true).original==length(proof.changes)
    @test A.settle_reference(proof,[],false)==(;status=:boundary)
    programs=pred.trace.programs
    forecast=out.prediction
    signed=A.bind_domain(f,proof,programs,forecast)
    @test signed.domain==(;version=1,overlap=120,independent=0,rebound=0,unknown=48)
    observed=copy(final)
    observed[1:3,:].=101
    account=A.settle_reference(signed,[observed],true;prior=f,programs,forecast).domain
    @test account.unknown==(;cells=48,changes=36)
    @test account.known==account.overlap && account.known.exact && !account.whole.exact
    @test account.whole.hits==account.known.hits==account.known.changes
    @test !account.rebound.exact && !account.independent.exact
    observed[5,3]=102
    @test !A.score_domain(f,observed,signed,programs,forecast).known.exact
    @test A.settle_reference(signed,[],false)==(;status=:boundary)
    bad=merge(forecast,(;edits=[(0,0,0,1,101)]))
    @test_throws ErrorException A.bind_domain(f,proof,programs,bad)
    changed=merge(signed,(;domain=merge(signed.domain,(;unknown=0))))
    @test_throws ErrorException A.score_domain(f,observed,changed,programs,forecast)
    for delta in [(0,-4),(-3,0),(3,0)]
        cells=(14-abs(delta[2]))*(12-abs(delta[1]))
        view=merge(proof,(;shift=delta,visibility=[(;common=cells,entered=168-cells)]))
        d=A.reference_domain(f,view,programs)
        @test count(d.overlap)==cells
        @test count(d.independent)==(delta[2]<0 ? 12 : 3)
        @test all(d.overlap .+ d.independent .+ d.rebound .+ d.unknown .== 1)
    end
    x=copy(g)
    x[5,3]=17
    @test isnothing(A.reference_candidate(bank,f,command,assembled(f,x,h),nothing))
    A.ordered_learn!(bank,f,A.concrete("exception","pre",command,f,[g]))
    @test isnothing(A.reference_candidate(bank,f,command,pred,nothing))
end

@testset "从已结算的共同可见域重绑新读数，保留残差、固定层与尾窗" begin
    f=reshape(UInt8.(1:99),11,9)
    a=circshift(f,(1,0))
    b=circshift(a,(1,0))
    b[7,2]=124
    # The fixed layer is independently committed at the first window.
    unbound=copy(a)
    a[end,:].=b[end,:]
    cmd=(2,-1,-1)
    bank=A.OrderedBank()
    frames=[a,b,copy(b)]
    A.ordered_learn!(bank,f,A.concrete("src","start",cmd,f,frames))
    current=copy(f)
    current[5,2:3].=129
    g=copy(b)
    g[end,:].=42
    p=assembled(current,g,nothing;section=(;mode=:replaced,source="src"))
    no_stop=merge(last(local_shift()),(;mode=:held))
    @test isnothing(A.reference_candidate(bank,current,cmd,
        assembled(current,g,no_stop;section=p.trace.programs.section),nothing))
    other=A.OrderedBank()
    A.ordered_learn!(other,f,A.concrete("src","start",cmd,f,[unbound,b,b]))
    @test isnothing(A.reference_candidate(other,current,cmd,p,nothing))
    native=N.contract()
    N.with_backend(native) do
        r,w=TddESCat.registered_commitment(bank,current,cmd,p)
        @test w.shift==(0,2) && w.mode==:rebound && w.source=="src"
        @test w.changes==[(2,6,b[7,3],129)]
        @test r.trace.ordered.status==:registered
        @test length(w.visibility)==r.trace.ordered.count==3
        @test isempty(last(r.trace.ordered.windows))
        @test first(w.visibility).entered==9 && last(w.visibility).residual==1
        @test isnothing(w.native)==isnothing(native)
        if !isnothing(native)
            @test 0<w.native.queries<=w.native.calls==sum(x->x.blocks,w.visibility)
        end
        @test A.settle_reference(w,frames,true).original==1
        @test A.settle_reference(w,frames,true).revised==0
        domain=A.bind_domain(current,w,p.trace.programs,r.prediction)
        @test domain.domain==(;version=1,overlap=81,independent=0,rebound=18,unknown=0)
        score=A.score_domain(current,b,domain,p.trace.programs,r.prediction)
        @test score.rebound.exact && score.whole==score.known && !score.known.exact
        @test score.unknown==(;cells=0,changes=0)
        if haskey(ENV,"TDDE_VIEW_CASE")
            encode(q)=bytes2hex(vec(permutedims(q)))
            ticket=(;version=49,forecast=r.prediction,generation=r.trace,registration=w,
                    category=N.certificate(),reads=r.prediction.reads,transport=nothing)
            TddESCat.atomic_json(ENV["TDDE_VIEW_CASE"],(;ticket,command=cmd,width=size(f,2),
                start=encode(f),previous=encode(current),images=encode.(frames),localnet=encode(g),
                settled=(;registration=A.settle_reference(w,frames,true))))
        end
        push!(p.prediction.confirmed,(0,2,6,current[7,3],b[7,3]))
        @test isnothing(A.reference_candidate(bank,current,cmd,p,nothing))
        @test isnothing(A.reference_candidate(bank,current,(3,-1,-1),p,nothing))
        @test isnothing(A.reference_candidate(A.OrderedBank(),current,cmd,p,nothing))
    end
end
end
