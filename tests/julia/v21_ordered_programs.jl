module OrderedProgramTests
using Test,TddESCat
const A=TddESCat.AdjacentEffects

function learn!(bank,initial,cmd,frames,label)
    diff=A.action_frame_diff(string(label),string(label-1),cmd,initial,frames)
    A.ordered_learn!(bank,initial,A.change_view(diff))
    diff
end

function play(order,initial)
    state=copy(initial)
    [copy(A.write_edits!(state,w)) for w in order.windows]
end

@testset "有序动作学习、静默窗口与首次恢复" begin
    for n in 3:7, step in (1,2), col in 2:4
        bank=A.OrderedBank()
        frame=fill(UInt8(8),n,12)
        command=(6,col,1)
        prior=copy(frame)
        function observed(x)
            a=copy(prior)
            a[1,x]=2
            b=copy(a)
            b[2,x+1]=4
            c=copy(prior)
            c[2,x+1]=4
            [prior,a,a,b,c,c]
        end
        unchanged=copy(frame)
        first=observed(col)
        later=observed(col+step)
        net=A.edits(frame,last(later))
        query=(6,col+step,1)
        @test A.ordered_predict(bank,frame,query,net,false,[]).unknown==:duration_and_content
        learn!(bank,frame,command,first,1)
        issued=A.ordered_predict(bank,frame,query,net,false,[])
        @test issued.sources==["1"] && issued.count==6
        @test play(issued,frame)==later
        @test isempty(issued.windows[1]) && isempty(issued.windows[3]) && isempty(issued.windows[6])
        @test frame==unchanged
        function grade(frames)
            pattern=A.action_frame_diff("2","1",query,frame,frames)
            A.settle_ordered(issued,frame,frames,pattern)
        end
        scored=grade(later)
        @test scored.exact && scored.matched==scored.transitions==6
        @test scored.returned==1 && scored.returns==1
        @test isnothing(scored.first_error) && isnothing(scored.site)
        permuted=grade(later[[1,2,3,4,4,6]])
        @test permuted.endpoint && !permuted.exact && permuted.first_error==5
        @test permuted.missed_returns==1 && permuted.false_returns==1
        @test grade(later[1:5]).extra==1 && grade(later[1:5]).first_error==6
        @test grade([later;[last(later)]]).missing==1
        @test A.settle_ordered(issued,frame,later,(;boundary=:level_boundary)).status==:boundary
        blocked=copy(frame)
        blocked[1,col+step]=7
        blocked[1,col]=7
        @test isempty(A.ordered_predict(bank,blocked,query,net,false,[]).windows)
    end
end

@testset "相同终点的路径冲突与独立保持证据" begin
    b=A.OrderedBank()
    f=zeros(UInt8,4,10)
    c=(3,-1,-1)
    other=(1,-1,-1)
    a=copy(f); a[1,2]=1
    learn!(b,f,c,[f],1)
    A.ordered_break!(b)
    @test b.previous==0
    q=A.ordered_predict(b,f,c,A.Edit[],false,[])
    @test q.status==:repeat && q.sources==["1"]
    @test A.ordered_predict(b,f,other,A.Edit[],false,[]).unknown!=:none
    @test A.ordered_predict(b,f,(7,-1,-1),A.Edit[],true,[]).status==:isolated
    learn!(b,f,c,[a,f],2)
    lost=A.ordered_predict(b,f,c,A.Edit[],false,[])
    @test lost.status==:ambiguous && lost.counterexamples==["1"]
    @test isnothing(lost.count) && isempty(lost.windows)
    pattern=A.action_frame_diff("3","2",c,f,[a,f])
    @test A.settle_ordered(lost,f,[a,f],pattern).status==:unknown
    issued=A.ordered_predict(b,f,c,A.edits(f,a),false,[])
    @test f==zeros(UInt8,4,10)
    @test isempty(issued.windows) || last(play(issued,f))==a
end

@testset "外部相位和远端整体独立迁移" begin
    b=A.OrderedBank()
    a=zeros(UInt8,5,7)
    c=(4,-1,-1)
    f=copy(a);f[5,1]=1
    transient=copy(f);transient[1,1]=4
    e=copy(f);e[3,1]=5
    learn!(b,a,c,[f,transient,e],1)
    g=copy(f);g[5,2]=1
    t=copy(g);t[1,3]=4
    h=copy(g);h[3,3]=5
    defs=[(;axis=(0,4,1,0,7,0,1))]
    q=A.ordered_predict(b,f,c,A.edits(f,h),false,defs)
    @test q.status==:separated
    @test play(q,f)==[g,t,h]
    @test length(b.projected)==1 && length(only(b.projected).endpoint)==1
    A.ordered_predict(b,f,c,A.edits(f,h),false,[(;axis=(0,1,1,0,7,0,1))])
    @test length(only(b.projected).endpoint)==2
    @test length(b.cases)==1 && length(only(b.cases).endpoint)==2
end
end
