module DiscriminationTests
using TddESCat, Test
const X=TddESCat.ExperimentSearch
const D=TddESCat.GeneratedReads
const A=TddESCat.AdjacentEffects
const C=(1,-1,-1)
const OTHER=(2,-1,-1)

@testset "可区分的结果类、缺测和来源别名" begin
    @test X.interpretations([2,2,2],[2],true)==(;guaranteed=0,possible=0)
    @test X.interpretations([2,2,5],[2],true)==(;guaranteed=0,possible=1)
    @test X.interpretations([2,3,5,5],[2,3],true)==(;guaranteed=1,possible=3)
    @test X.interpretations([2,3,5],[2,3],false)==(;guaranteed=0,possible=3)
    for n in 1:8, k in 0:n
        # Independent elimination by complete responses, including a
        # uniform answer outside the support and mixed target members.
        answers=collect(1:n)
        pairs=[(u,v) for u in answers for v in answers if u<v]
        scores=[count(q->last(q)<=k && !all(x->all(==(x),out),q),pairs)
                for out in ([a,b] for a in 0:n for b in 0:n)]
        @test X.interpretations(answers,collect(1:k),true)==
            (;guaranteed=minimum(scores),possible=length(pairs))
    end
    d=D.begin!(D.History(),"e0",UInt8[5 3 3])
    p=X.projection_input(d,BitSet([0,1,2,3]),(6,1,0),3)
    @test p.values==[3,5] && p.ports==[3,1] && p.cold==3
    @test p.emissions==Dict(3=>[0,2,3],5=>[1])
    @test p.work==(;reads=4,clicks=1)
end

metric(g,a,r,c=0)=(;guaranteed=g,affected=a,work=isnothing(r) ? nothing : (;reads=r,clicks=c))

function trial(problem,command,sources,observed;work=(;reads=2,clicks=0))
    vote=(;problem,command,sources,values=[3,4],ports=[2,3],reference=2,guard=(;observed),test=nothing)
    (;vote,work,inputs=BitSet([2,3]))
end

@testset "只在有据可比的坐标淘汰，保留单票及同令附带" begin
    groups=Dict("x"=>"a","y"=>"b","z"=>"c")
    a=trial("p",C,["x"],[2])
    b=trial("q",OTHER,["y","z"],[2,3])
    score=X.discriminate([C,OTHER],[a,b],[],groups)
    @test score.winner==2 && score.defeated==[2,0] && score.rows[1].exploratory
    @test score.scores[2].guaranteed==1 && !score.rows[2].exploratory
    missing=X.discriminate([C,OTHER],[a,b],[],Dict())
    @test missing.winner==1 && length(missing.scores)==1 && only(missing.scores).affected==0
    @test X.discriminate([OTHER,C],[a,b],[],Dict()).winner==2
    free=trial("w",C,["x"],[2];work=nothing)
    @test X.discriminate([C,OTHER],[free,b],[],groups).defeated==[0,0]
    passive=[(;problem="r",command=C,sources=["y"],masked=false,constant=1,outside=[4])]
    # A changes two existing consumers. B guarantees more distinctions.
    trade=X.discriminate([C,OTHER],[a,b],passive,groups)
    @test trade.defeated==[0,0] && trade.scores[1].affected==2 && trade.winner==1
    @test length(trade.companions)==1 && !isnothing(only(trade.companions).origins)
    empty=X.discriminate([C],[],passive,groups)
    @test isnothing(empty.winner) && isempty(empty.scores) && !isempty(empty.companions)
end

function dominates(x,y)
    if isnothing(x.work) || isnothing(y.work) || x.work.clicks!=y.work.clicks
        return false
    end
    x!=y && x.guaranteed>=y.guaranteed && x.affected>=y.affected && x.work.reads<=y.work.reads
end

@testset "工作量只在实测可比时使用，非支配前沿不由手写优先级决定" begin
    @test isempty(X.dominated_by(NamedTuple[]))
    scores=[metric(0,1,3),metric(0,2,3),metric(1,1,3),metric(1,1,nothing),metric(0,1,3,1)]
    @test findall(iszero,X.dominated_by(scores))==[2,3,4,5]
    scores=[metric(g,a,r,c) for g in 0:5 for a in 1:4 for r in (nothing,2,3,6) for c in 0:1]
    ids=X.dominated_by(scores)
    for (i,j) in pairs(ids)
        @test iszero(j) ? !any(x->dominates(x,scores[i]),scores) :
            iszero(ids[j]) && dominates(scores[j],scores[i])
    end
end

@testset "同令不同判断、同源合并和中途破坏" begin
    t(id,refs;command=C,masked=false)=(;problem=id,sources=refs,command,masked,
                                      constant=1,outside=[2],authority=false)
    tests=[t("p",["a"]),t("q",["b"]),t("r",["c"]),t("s",["d"]),
           t("u",["e"];masked=true),t("v",["e"];command=OTHER)]
    roots=Dict("a"=>"1","b"=>"1","c"=>"2","e"=>"3")
    effects=X.passive_impacts(tests,roots)
    @test length(effects[C])==2 && length(effects[OTHER])==1
    partial=Dict("a"=>Set(["1","2"]),"b"=>Set(["2","3"]),"c"=>Set(["3"]),"d"=>Set(["4"]))
    @test X.components(keys(partial),partial).affected==2
    d=D.begin!(D.History(),"e0",UInt8[5 3])
    plan=(;protected=[(0,0,5)],holds=[(0,0,5)],wanted=[(1,0,3)],universal=[C])
    p=(;kind="continue",command=C,plan)
    @test X.held_inputs(2,p)==Set([1])
    @test X.protection(d,C,nothing,[])=="clear"
    @test X.protection(d,OTHER,p,[])=="reserved"
    @test X.protection(d,C,p,[])=="unknown"
    D.advance!(d,A.action_frame_diff("e1",d.before,C,d.frame,[UInt8[1 3],UInt8[5 3]]))
    @test X.protection(d,C,p,[])=="damage"
    @test X.protection(d,C,(;kind="prepare",command=C,plan),[])=="damage"
end

end
