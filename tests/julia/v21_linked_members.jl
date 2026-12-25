module RebindEffectTests
using Test, TddESCat
const A=TddESCat.AdjacentEffects
const Writes=Vector{NTuple{5,Int}}

function public_change(before,after)
    sort!(Writes([(0,x-1,y-1,Int(before[y,x]),Int(after[y,x]))
        for y in axes(before,1) for x in axes(before,2) if before[y,x]!=after[y,x]]))
end

function issue(memory,frame,command)
    original=copy(frame)
    trace=NamedTuple[]
    held=Writes()
    writes=A.rebind_predict(memory,frame,command;trace,held)
    @test frame==original
    @test all(row->issubset(row.support,row.reads) && issubset(row.counterexamples,row.reads),trace)
    @test all(row->issubset(row.reads,[r.event for r in memory.records]),trace)
    @test writes==sort!(unique!(Writes([e for row in trace if row.status==:issued for e in row.edits])))
    @test held==sort!(unique!(Writes([e for row in trace if row.status==:issued for e in row.held])))
    @test all(e->e[4]==e[5]==frame[e[3]+1,e[2]+1],held)
    @test isempty(intersect([p[2:3] for p in held],[p[2:3] for p in writes]))
    (;writes,held,trace)
end

@testset "对象平移、局部复原与反例撤回" begin
    function tile(x,y)
        image=fill(UInt8(9),14,24)
        image[y:y+2,x:x+2].=7
        image[y+1,x+1]=2
        image
    end
    c=(4,-1,-1)
    mem=A.RebindMemory()
    p,q=tile(2,3),tile(6,3)
    @test isempty(issue(mem,p,c).writes)
    A.rebind_learn!(mem,p,c,[p,q];event="p")
    u,v=tile(10,8),tile(14,8)
    @test issue(mem,u,c).writes==public_change(u,v)
    @test isempty(issue(mem,tile(20,3),c).writes)
    @test isempty(issue(mem,u,(6,-1,100)).writes)
    @test isempty(issue(mem,u,(7,-1,-1)).writes)
    @test_throws ArgumentError A.rebind_learn!(mem,p,c,[q];event="p")
    A.rebind_learn!(mem,u,c,[u];event="counter")
    denied=issue(mem,u,c)
    @test isempty(denied.writes)
    @test any(row->"counter" in row.counterexamples,denied.trace)
    @test A.rebind_withdraw!(mem,"counter")
    @test !A.rebind_withdraw!(mem,"counter")
    @test issue(mem,u,c).writes==public_change(u,v)
    @test A.rebind_withdraw!(mem,"p")
    @test isempty(issue(mem,u,c).writes)
end

@testset "不规则成员的四分之一转动与不同原点" begin
    c=(5,-1,-1)
    function fixture(piece,u,v)
        frame=fill(UInt8(8),19,26)
        h,w=size(piece)
        frame[v:v+h-1,u:u+w-1].=piece
        frame
    end
    shape=UInt8[3 3 3 3; 3 5 3 5]
    memory=A.RebindMemory()
    A.rebind_learn!(memory,fixture(shape,3,5),c,[fixture(rotr90(shape),3,5)];event="rot")
    first=fixture(shape,11,10)
    next=fixture(rotr90(shape),11,10)
    @test issue(memory,first,c).writes==public_change(first,next)
    @test A.rebind_withdraw!(memory,"rot")
    @test isempty(issue(memory,first,c).writes)
end

@testset "联动边缘在两个方向复用" begin
    function bands(r)
        f=zeros(UInt8,14,32)
        f[2:5,3:7+r].=9
        f[9:12,3:27-r].=9
        f
    end
    c=(6,0,1)
    for transposed in (false,true)
        image(r)=transposed ? permutedims(bands(r)) : bands(r)
        mem=A.RebindMemory()
        A.rebind_learn!(mem,image(0),c,[image(3)];event="pair")
        proposed=issue(mem,image(-1),c)
        @test proposed.writes==public_change(image(-1),image(2))
        @test any(t->t.kind==:boundary && t.status==:issued,proposed.trace)
        A.rebind_learn!(mem,image(-1),c,[image(-1)];event="stop")
        refused=issue(mem,image(-1),c)
        @test !any(t->t.kind==:boundary && t.status==:issued,refused.trace)
        @test A.rebind_withdraw!(mem,"stop")
        @test issue(mem,image(-1),c).writes==proposed.writes
    end
end

# Public fixtures are independent of the production interpolation code.
# Place equally spaced solids on a coloured row. The forecast must recover
# how many move, how far and what static colour the vacated points reveal.
function rowimage(left;right=84,y=13,radius=1,count=4,line=true,swap=false,offset=0)
    image=fill(UInt8(12+offset),32,106)
    line && (image[y+1,left+1:right+1].=3+offset)
    @assert iszero((right-left)%(count-1))
    for (i,x) in enumerate(left:(right-left)÷(count-1):right)
        color=i==1 ? (swap ? 9 : 4) : i==count ? (swap ? 4 : 9) : i+8
        image[y+1-radius:y+1+radius,x+1-radius:x+1+radius].=color+offset
    end
    image
end

@testset "公开样本决定联动成员、尺度和颜色" begin
    for (count,radius,offset) in ((2,1,0),(4,1,0),(4,3,2))
        image(x;kwargs...)=rowimage(x;count,radius,offset,kwargs...)
        mem=A.RebindMemory()
        first,second=image(6),image(18)
        A.rebind_learn!(mem,first,(6,18,13),[second];event="source")
        @test !isnothing(mem.link)
        @test length(mem.link.nodes)==count
        @test length(mem.link.edges)==count-1
        before,after=image(15;y=21,right=93),image(27;y=21,right=93)
        command=(6,27,21)
        p=issue(mem,before,command)
        @test p.writes==public_change(before,after)
        @test !isempty(p.held)
        @test all(e->e[4]==after[e[3]+1,e[2]+1],p.held)
        @test all(e->abs(e[2]-93)<=radius && abs(e[3]-21)<=radius,p.held)
        @test all(row->row.status!=:issued || "source" in row.reads,p.trace)
        @test !any(row->row.kind==:linked && row.status==:issued,issue(mem,second,(6,84,13)).trace)
        A.rebind_learn!(mem,before,command,[before];event="counter")
        refused=issue(mem,before,command)
        @test isempty(refused.held)
        @test any(t->t.status==:counterexample && "counter" in t.counterexamples,refused.trace)
        @test A.rebind_withdraw!(mem,"counter")
        retry=issue(mem,before,command)
        @test (retry.writes,retry.held)==(p.writes,p.held)
        @test A.rebind_withdraw!(mem,"source")
        @test isnothing(mem.link)
        @test isempty(issue(mem,before,command).held)
        @test isempty(issue(mem,before,command).writes)
    end
end

@testset "连接关系缺证、角色切换与等化子组间冲突" begin
    empty=A.RebindMemory()
    A.rebind_learn!(empty,rowimage(6;line=false),(6,18,13),[rowimage(18;line=false)])
    @test isnothing(empty.link)
    mem=A.RebindMemory()
    A.rebind_learn!(mem,rowimage(6),(6,18,13),[rowimage(18)];event="source")
    swapped=rowimage(18;swap=true)
    A.rebind_learn!(mem,rowimage(18),(6,84,13),[swapped];event="swap")
    release=issue(mem,swapped,(6,18,13))
    @test release.writes==public_change(swapped,rowimage(18))
    @test any(t->t.kind==:linked && t.status==:issued && "swap" in t.support,release.trace)
    @test A.rebind_withdraw!(mem,"swap")
    @test isempty(issue(mem,rowimage(18),(6,84,13)).held)

    # A conflict on a confirmed unchanged member invalidates the entire group.
    pairs=Tuple{Int,Int}[]
    function check(values)
        append!(pairs,values)
        A.local_equalizer(values)
    end
    binding=(;writes=Dict((1,1)=>UInt8(1)),equalize=check)
    declared=Dict((1,1)=>UInt8(2),(2,2)=>UInt8(7))
    held=Writes()
    trace=NamedTuple[]
    A.rebind_commit!(binding,declared,trace,:linked,fill(UInt8(2),3,3),mem.records;held)
    @test pairs==[(1,2)]
    @test isempty(held)
    @test only(trace).status==:conflict
    @test binding.writes==Dict((1,1)=>UInt8(1))
end

@testset "独立外部残差使保持条件失效而保留联动" begin
    st=A.GeneratedEffects()
    mem=st.rebindings
    a,b,c=rowimage(6),rowimage(18),rowimage(27)
    A.rebind_learn!(mem,a,(6,18,13),[b];event="a")
    A.rebind_learn!(mem,b,(6,27,13),[c];event="b")
    prior=[(0,0,12,2)]
    cmd=(6,39,13)
    predicted,proof=A.generated_endpoint(st,c,cmd,prior)
    @test predicted==A.edits(c,rowimage(39))
    @test proof.exterior.sources==["a","b"]
    @test any(q->q.kind==:linked && !isempty(q.held),proof.bindings)
    after=rowimage(39)
    after[1,1]=2
    A.rebind_learn!(mem,c,cmd,[after];event="d")
    next,report=A.generated_endpoint(st,c,cmd,prior)
    @test isnothing(report.exterior)
    @test next==A.edits(c,after)
    @test A.rebind_withdraw!(mem,"d")
    @test A.generated_endpoint(st,c,cmd,prior)==(predicted,proof)
    _,r=A.apply_rebinding(a,prior,NTuple{5,Int}[],A.local_equalizer;held=[(0,0,0,12,12)])
    @test r.opposed==prior
end

end
