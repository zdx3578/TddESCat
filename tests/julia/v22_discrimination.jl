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

const T=TddESCat
const G=T.GeneratedRoutes

@testset "旧准备失败只在完整同令、同程序的并列项中重开" begin
    source=UInt8[2 2 2 1]
    after=UInt8[2 2 2 3]
    roots=Dict("e1"=>"a","e2"=>"b","e3"=>"c")
    purpose=T.semantic_hash(("e0",1,[2,3],2,0))
    observed=Dict("proof"=>"e3")
    book=G.Memory()
    merge!(book.failed,observed)
    item=(;caller=OTHER,wanted=[(1,0,4),(2,0,4)],holds=Tuple[],sources=["e1","e2"])
    p=(;kind="prepare",scope="scope",proof="proof",command=C,plan=item,
        effect=(;prior=4,members=[(1,0),(2,0)],phase=0))
    route=(;before="e2",selected=C,served=true,question="q",offer=p)
    result=(;before="e2",selected=C,served=true,question="q",event="e3",withdrawn="proof",
             handoff=(;status="refuted"))
    active=(;basis=[(;problem=purpose)],scores=[(;guaranteed=1)],
        rows=[(;basis=1,command=D.code(C),score=1)])
    order=(;before="e2",selected=C,reads=["e0","e1","e2"],mode="full",anchor="e0",
            frontier=(;discrimination=active))
    function capture(;o=order,gen=result,obs=roots,decision=route,invalid=Set{String}(),screen=after)
        X.preparation_failure(book,o,decision,gen,obs,source,screen,"e3",invalid)
    end
    failed=capture()
    @test !isnothing(failed) && failed.problem==purpose && failed.goal==4 && failed.observed==2
    @test isnothing(capture(obs=merge(roots,Dict("e3"=>"a"))))
    @test isnothing(capture(obs=Dict("e1"=>"a","e3"=>"c")))
    @test isnothing(capture(decision=merge(route,(;served=false))))
    @test isnothing(capture(gen=merge(result,(;withdrawn="other"))))
    @test isnothing(capture(screen=UInt8[2 2 4 3]))
    @test isnothing(capture(invalid=Set(["proof"])))
    for change in ((;holds=[(0,0,2)]),(;wanted=[(1,0,4)]),(;wanted=[(1,0,4),(2,0,3)]))
        updated=merge(route,(;offer=merge(p,(;plan=merge(item,change)))))
        @test isnothing(capture(decision=updated))
    end
    for mode in ("no_retention","no_discovery","no_failure","shadow")
        @test isnothing(capture(o=merge(order,(;mode))))
    end
    base=T.semantic_hash(("e0",1,[1],2,0))
    function proposal(id,sites)
        vote=(;problem=id,sites,command=C,prior=2,sources=["e1","e2","e3"],answers=[2,4,2],
                phase=0,reference=2,ports=[1,4],values=[2,4],trigger="failure",path="new",
                guard=(;observed=[2,4]),test=nothing)
        (;vote,inputs=BitSet([1,4]),indices=[1,2,3],work=(;reads=2,clicks=0))
    end
    a=proposal(base,[1])
    b=proposal(purpose,[2,3])
    samples=[(;command=C,event="e$i") for i in 1:3]
    d=(;anchor="e0",samples,frame=after,before="e3")
    cursor=(;event="e3",before="e2",slot=3,seal="old",preparation=failed)
    input=(;d,book,groups=roots,previous=Dict(D.code(C)=>[cursor]))
    function solve(;left=a,right=b,index=input,active=[C,OTHER],offer=nothing,invalid=Set{String}())
        pairs=[left,right]
        stamp=X.discriminate([C],pairs,[],roots)
        X.revisit_preparation(stamp,pairs,index,active,offer,invalid)
    end
    @test solve().winner==1
    prior=(;event="e3",status="supported",retired=nothing,program=(;operation="at"),port=1,
           checked=2,support=T.semantic_hash((["e1","e2"],[2,4])),binding="reader")
    key=X.prediction_key(base,C)
    book.stats[key]=prior
    best=solve()
    @test solve(invalid=Set(["reader"])).winner==1
    for change in ((;retired="x"),(;port=4),(;checked=1),(;event="e1"),(;support="y"))
        book.stats[key]=merge(prior,change)
        @test solve().winner==1
    end
    book.stats[key]=prior
    book.stats[X.prediction_key(purpose,C)]=prior
    @test solve().winner==1
    delete!(book.stats,X.prediction_key(purpose,C))
    @test best.winner==2 && best.revisit.original==1 && best.revisit.event=="e3"
    @test best.scores==X.discriminate([C],[a,b],[],roots).scores
    @test solve(active=[C]).winner==1
    @test solve(offer=p).winner==1
    @test solve(invalid=Set(["proof"])).winner==1
    @test solve(invalid=Set(["e3"])).winner==1
    @test solve(index=merge(input,(;previous=Dict()))).winner==1
    @test solve(index=merge(input,(;groups=merge(roots,Dict("e3"=>"z"))))).winner==1
    for change in ((;sites=[2]),(;ports=[1,3]),(;reference=1),(;path="reuse"),(;answers=[2,4,3]),
                   (;values=[2,3]),(;guard=(;observed=[2,3,4])))
        @test solve(right=merge(b,(;vote=merge(b.vote,change)))).winner==1
    end
    @test solve(right=merge(b,(;inputs=BitSet([1,4,5])))).winner==1
    @test solve(right=merge(b,(;work=(;reads=3,clicks=0)))).winner==1
    @test solve(right=merge(b,(;work=nothing))).winner==1
    for vote in (a.vote,b.vote)
        claimed=merge(cursor,(;reserved=X.offer("e2",merge(vote,(;binding="b"))).search_probe.question))
        @test solve(index=merge(input,(;previous=Dict(D.code(C)=>[claimed])))).winner==1
    end
    book.stats[X.REACH*"e3"]=cursor
    issued=(;frontier=(;discrimination=best),selected=C)
    @test X.revisit_live(issued,book,Set{String}())
    for revoked in ("proof","scope","old","reader")
        @test !X.revisit_live(issued,book,Set([revoked]))
    end
    delete!(book.failed,"proof")
    @test !X.revisit_live(issued,book,Set{String}())
    @test solve().winner==1
end


end
