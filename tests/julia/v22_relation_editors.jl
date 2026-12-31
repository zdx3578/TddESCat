module RelationEditorTests
using Test,TddESCat
const T=TddESCat
const N=T.NativeActionCategory

function example(bits,n,m;phase="receipt",role=1)
    input=BitVector(isodd(bits>>i) for i in 0:n*m-1)
    truth=Bool[!any(j->all(input[n*(j-1)+i] for i in 1:n),1:m)]
    view=(;domain=(n,m),phase,complete=true,headers=[3],roles=[role],inputs=[input])
    T.relation_example(view,0,truth)
end

function infer()
    cases=[example(k,n,m) for n in 1:3 for m in 1:3 for k in 0:min(31,2^(n*m)-1)]
    f=T.relation_search(cases;binary=false)
    answer=T.advance_relation!(f,cases;budget=3,binary=false)
    @test answer.state=="pending"
    @test_throws ArgumentError T.advance_relation!(f,reverse(cases);binary=false)
    while answer.state=="pending"
        answer=T.advance_relation!(f,cases;budget=50,binary=false)
    end
    @test answer.state=="complete" && !isempty(answer.witnesses)
    best=only(answer.programs)
    @test all(T.execute_relation(best,r.view,r.output)==r.truth for r in cases)
    @test_throws ArgumentError T.execute_relation(best,merge(first(cases).view,(;complete=false)),0)
    @test_throws ArgumentError T.execute_relation(best,merge(first(cases).view,(;phase="future")),0)
    @test_throws ArgumentError T.execute_relation(best,merge(first(cases).view,(;inputs=[Any[nothing]])),0)
    bad=deepcopy(best)
    push!(bad[end].args,1)
    @test_throws ArgumentError T.execute_relation(bad,first(cases).view,0)
    short=T.relation_search(cases[1:1];binary=false)
    earlier=first(T.advance_relation!(short,cases[1:1];binary=false).programs)
    earlier,best
end

function lesson(old,replacement,id;at=0)
    sample(i,r)=(;at=at+i,roots=["$id-$i"],sample=r)
    training=[sample(1,example(6,2,2;role=id)),sample(2,example(15,2,2;role=id))]
    holdout=sample(4,example(27,3,2;role=id))
    (;old,replacement,training,issued=at+3,settled=at+4,holdout,parent=string(id))
end

function test_edits(old,best)
    a,b=lesson(old,best,12),lesson(old,best,42)
    @test T.relation_witness(a)==:observed
    @test T.induce_relation_editor(a,a).status==:overlap
    @test T.induce_relation_editor(a,merge(b,(;issued=4))).status==:chronology
    @test T.induce_relation_editor(a,merge(b,(;holdout=merge(b.holdout,(;roots=a.holdout.roots))))).status==:overlap
    rule=T.induce_relation_editor(a,b)
    @test rule.status==:generated
    @test [r.index for r in first(rule.body.pattern.children).children if r isa T.Parameter]==[0]
    case=example(1226,4,3;role=91)
    transfer(;at=6,roots=["fresh"],parent="other",invalid=String[])=
        T.materialize_editor(rule,case.view,old;at,roots,parent,invalid)
    @test transfer().graph==best && transfer().value==case.truth
    @test transfer(parent="12").status==:overlap
    @test transfer(roots=["42-1"]).status==:overlap
    @test transfer(at=4).status==:chronology
    @test transfer(invalid=["12-4"]).status==:withdrawn
    @test T.materialize_editor(rule,merge(case.view,(;phase="before")),old;at=5,parent="new",
        roots=["new"]).status==:incompatible
    @test_throws ErrorException T.materialize_editor(merge(rule,(;depth=0)),case.view,old;
        at=9,parent="bad",roots=["bad"])
end

function test_recursive()
    # The prefix admits fast but inadequate programs. No operation names,
    # best expression, or choice of the later distinguishing table is given.
    cases=example.(0:15,2,2)
    function learn(xs)
        f=T.relation_search(xs;binary=false)
        first(T.advance_relation!(f,xs;binary=false).programs)
    end
    prefix=cases[[16,2]]
    initial=learn(prefix[1:1])
    partial=learn(prefix)
    final=learn(cases)
    function revision(at,id,xs,old,replacement)
        at_case(k,x)=(;at=at+k,roots=["$id/$k"],sample=x)
        training=[at_case(i,x) for (i,x) in pairs(xs)]
        issued=at+length(xs)+1
        settled=issued+1
        holdout=at_case(length(xs)+2,example(1,3,3))
        (;parent=id,old,replacement,training,issued,settled,holdout,predecessor=initial)
    end
    a,b=(revision(0,g,prefix,initial,partial) for g in ("a","b"))
    parent=T.induce_relation_editor(a,b)
    @test parent.status==:generated
    c,d=(revision(5,g,cases,partial,final) for g in ("c","d"))
    child=T.induce_relation_editor(c,d;ancestor=parent)
    @test child.status==:generated && child.depth==2
    @test T.induce_relation_editor(c,merge(d,(;predecessor=partial));ancestor=parent).status==:unproved_parent
    @test T.induce_relation_editor(c,b;ancestor=parent).status==:dependent
    unseen=[example(i,3,3;role=38) for i in 0:511]
    transfer(chain,x;invalid=String[])=T.reconstruct_editors(chain,x.view,initial;
        at=30,roots=["untouched"],parent="new",invalid)
    chain=[parent,child]
    result=transfer(chain,first(unseen))
    @test result.status==:generated && result.graph==final
    @test transfer([child],first(unseen)).status==:missing_ancestor
    @test transfer(chain,first(unseen);invalid=[parent.id]).status==:withdrawn
    @test transfer(chain,first(unseen);invalid=[child.id]).stages==result.stages[1:1]
    adapters=T.relation_adapters([3],0)
    missed(graph)=count(x->T.execute_relation(graph,x.view,0;adapters)!=x.truth,unseen)
    @test missed(first(result.stages).graph)>0 && missed(result.graph)==0
end

@testset "关系空位、反例重建、清除原值后的反统一与撤证" begin
    old,best=infer()
    test_edits(old,best)
    test_recursive()
    k=T.OnlineKnowledge()
    work=T.joint_workspace(k)
    a=lesson(old,best,1)
    snap=(;prefix="now",anchor="begin",phase=:after,build="v",catalog="c",permissions=["1-1","1-2"],
        generation=2,menu=(),protection=(),at=2)
    run(e)=T.advance_search!(work,snap,e)
    e=T.RelationEditUse("now","new",a.training;budget=4)
    q=run(e)
    @test q.state=="pending"
    frozen=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(work.constructions))))
    @test_throws ArgumentError run(T.RelationEditUse("now","new",reverse(a.training)))
    @test_throws ArgumentError run(T.RelationEditUse("now","foreign",a.training;resume=q.continuation))
    @test_throws ArgumentError run(T.RelationEditUse("now","future",[a.training;a.holdout]))
    next=T.resume_search(e,q;budget=10000)
    completed=run(next)
    @test completed.state=="complete"
    @test T.advance_search!(merge(work,(;constructions=frozen)),snap,next)==completed
    @test_throws ArgumentError run(next)
    push!(k.dependencies.invalid,"1-1")
    @test run(e).state=="withdrawn"
    N.with_backend(N.contract()) do
        test_edits(old,best)
        test_recursive()
    end
end
end
