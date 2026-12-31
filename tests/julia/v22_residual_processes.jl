module ResidualProcessTests
using TddESCat, Test
const T=TddESCat
const D=T.GeneratedReads
const R=T.ResidualProcesses
const colors=[7,8]

function history(positions;old=0)
    frame=zeros(UInt8,2,8)
    frame[2,1:2]=colors
    old>0 && (frame[1,old]=5)
    d=D.begin!(D.History(),"a",frame)
    for (i,row) in pairs(positions)
        after=copy(d.frame)
        after[2,1:2]=reverse(after[2,1:2])
        for p in row
            after[1,abs(p)]=p>0 ? 3 : 4
        end
        D.advance!(d,T.AdjacentEffects.action_frame_diff("e$i",d.before,(1,-1,-1),d.frame,[after]))
    end
    d
end
call(d;start=1,invalid=(),kwargs...)=R.propose(d,colors,start,invalid;kwargs...)

@testset "先冻结失败和全部解释，再保护和结算" begin
    d=history([[1],[2]])
    p=call(d)
    @test p.status=="defined" && p.writes==[(3,3)] && !p.authority
    @test p.trigger==(;slot=1,x=0,y=0,old=0,new=3)
    @test p.sources==["e1","e2"] && p.proof.clock.disagreement
    @test [a.count for a in p.alternatives]==[0,1,2]
    @test R.verify(p,d,reverse(colors),1,())==p
    @test call(d;mode="period").writes==p.writes
    @test call(d;mode="consensus").status=="disagreement"
    @test R.protect(p,[9,10];frame=d.frame) && !R.protect(p,[3,10])
    correct=copy(d.frame)
    correct[1,3]=3
    correct[2,1:2]=[8,7]
    @test R.measure(p,colors,d.frame,correct).correct
    @test !R.protect(p,();frame=correct)
    @test isnothing(R.measure(p,colors,d.frame,correct;claimed=[3]).correct)
    wrong=copy(correct)
    wrong[1,3:4]=[6,3]
    @test R.measure(p,colors,d.frame,wrong)==(;status="defined",correct=false,missed=[4],wrong=[3],extra=Int[])
    @test R.measure(p,colors,d.frame,d.frame).extra==[3]
    @test_throws ErrorException R.measure(p,colors,wrong,correct)
    @test_throws ErrorException R.measure(p,[8],d.frame,correct)
    fake=merge(p,(;writes=[(4,3)]))
    @test !R.protect(fake,())
    @test_throws ErrorException R.verify(fake,d,colors,1,())
    for cause in [p.method,p.binding,p.ref,p.sources...]
        @test !R.protect(p,();invalid=[cause])
        @test call(d;invalid=[cause]).status=="withdrawn"
        @test R.measure(p,colors,d.frame,correct;invalid=[cause]).status=="withdrawn"
    end
    restore(x)=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(x))))
    @test R.verify(restore(p),d,colors,1,())==p
end

@testset "保留零步，禁止跨失效补时" begin
    d=history([[],[1],[],[2]])
    p=call(d)
    @test p.status=="defined" && isempty(p.writes) && p.trigger.slot==2
    @test p.proof.lengths==[0,1,0,1] && p.proof.clock.shortest==2
    @test R.protect(p,[1,2,3]) && R.measure(p,colors,d.frame,d.frame).correct
    @test call(d;invalid=["e3"]).status=="withdrawn"
    @test call(history([[1],[2],[3]]);start=2,invalid=["e1"]).writes==[(4,3)]
    @test call(history([[1],[2],[3]]);start=3).status=="insufficient_path"
    @test call(history([])).status=="empty"
    @test call(history([[],[]])).status=="no_failure"
    @test call(history([[3],[2]])).writes==[(1,3)]
    @test call(history([[3,4]])).status=="direction_disagreement"
    @test call(history([[1],[2]];old=3)).status=="source_changed"
    @test call(history([[1],[3],[4]])).status=="irregular_path"
    @test call(history([[1],[3],[2]])).status=="interleaved_path"
    @test call(history([[1],[-2]])).status=="mixed_transform"
    @test call(history([[7],[8]])).status=="outside"
    @test call(history([[1,2],[3],[]])).status=="unresolved_time"
    @test_throws ArgumentError call(d;mode="unknown")
    @test_throws ArgumentError call(d;start=0)
    d.before="forged"
    @test_throws ErrorException call(d)
end

@testset "删除和重新构造必须分开，不能借用专用路径剪枝" begin
    d=history([[1],[],[-3]])
    function trial(blocks;extent,frame)
        @test blocks==[[(0,0,0,3)],R.Edit[],[(2,0,0,4)]]
        @test extent==size(frame)==(2,8)
        (;authority=false,state="solved",edits=[(3,0,0,4)],certificate=(;operator="example"))
    end
    @test call(d;mode="removed",rebuild=trial).status=="removed"
    @test call(d;mode="rebuilt").status=="missing_generator"
    @test call(d;mode="rebuilt",rebuild=trial).writes==[(4,4)]
    for state in ("pending","unknown","conflict")
        result=call(d;mode="rebuilt",rebuild=(a;kwargs...)->(;authority=false,state,certificate=nothing))
        @test result.status==state && isempty(result.writes)
    end
    for edits in ([(9,0,0,3)],[(1,0,0,7)],[(1,0,0,3),(1,0,0,4)],[(0,0,0,2)])
        f=(a;kwargs...)->(;authority=false,state="solved",edits,certificate=nothing)
        @test call(d;mode="rebuilt",rebuild=f).status=="invalid_reconstruction"
    end
end

@testset "分母、速率和相位穷举核对" begin
    for n in 1:5, counts in Iterators.product(ntuple(_->0:2,n)...)
        result=R.clocks(collect(counts),"rate")
        expected=Dict{Int,Vector{NTuple{3,Int}}}()
        for d in 1:2n,r in 0:3d,phase in 0:d-1
            all(i->fld(i*r+phase,d)-fld((i-1)*r+phase,d)==counts[i],1:n) || continue
            k=fld((n+1)*r+phase,d)-sum(counts)
            push!(get!(Vector{NTuple{3,Int}},expected,k),(d,r,phase))
        end
        @test Dict(a.count=>a.rate for a in result.alternatives if !isnothing(a.rate))==
            Dict(k=>(length(v),first(v)...) for (k,v) in expected)
    end
end
end
