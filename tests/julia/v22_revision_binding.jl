module RevisionBindingTests
using TddESCat, Test
const T=TddESCat

function demonstration(n)
    rows=[Int[0,5,0,5],Int[0,7,4,7]]
    if n==3
        rows[2][2:3].=Int[5,0]
    end
    (;rows,target=[0,1],ports=[n],query=[0,7,0,7],actual=1,failure=nothing)
end

@testset "用独立见证推断搜索条件，只给新冲突的可见行和异答约束" begin
    a,b=demonstration(1),demonstration(3)
    rule=T.induce_port_search(a,b)
    @test rule==T.induce_port_search(b,a)
    r=[Int[0,0,4,7,1],Int[0,3,5,7,2]]
    request=T.port_problem(r,[1,2],Int[])
    @test Set(keys(request))==Set([:old,:width,:rows,:conflicts,:retained])
    @test request==T.port_problem(r,[66,-3],Int[])
    @test T.bind_revision_ports(rule,request).ports==[2]
    @test isnothing(T.bind_revision_ports(rule,T.port_problem([[0,1],[0,1]],[0,1],Int[])))
    @test isnothing(T.bind_revision_ports(rule,T.port_problem([[0,-1],[0,1]],[0,1],Int[])))
    same=T.induce_port_search(b,b)
    @test T.bind_revision_ports(same,T.port_problem(b.rows,b.target,Int[])).probes==1
    @test T.bind_revision_ports(same,T.port_problem([[0,3,1,0],[0,3,2,0]],[1,2],Int[])).ports==[2]
end

@testset "两个投影联合解决反例，已知端口不作答案" begin
    rows=[Int[0,1,2],Int[0,1,3],Int[0,2,2]]
    r=(;rows,target=[0,1,1],ports=[1,2],query=rows[2],actual=1,failure=nothing)
    rule=T.induce_port_search(r,r)
    input=T.port_problem(rows,r.target,Int[])
    @test T.bind_revision_ports(rule,input).ports==[1,2]
    old=merge(r,(;failure=(;ports=[1])))
    revised=T.induce_port_search(old,old)
    @test revised!=rule
    @test isnothing(T.bind_revision_ports(revised,input))
    @test T.bind_revision_ports(revised,T.port_problem(rows,r.target,[1])).ports==[1,2]
end
end

@testset "学习的生成器只接受冲突的原始证据，自寻参数并随根撤销" begin
    k=T.OnlineKnowledge()
    example(tag,start,op)=merge(episode(tag,start;op),(;failure=nothing,learn_bindings=true))
    a,b=example("first",1,1),example("second",20,2)
    p=T.publish_revision!(k,a,b)
    @test p.status===:published && haskey(p,:discovery)
    events=["e1","e2"]
    groups=["g1","g2"]
    roots=[events;groups]
    rows=[Int[0,1,7,0],Int[0,1,7,3]]
    old=T.Slot(0)
    q=(;at=80,events,groups,dependencies=String[],rows,target=[4,8],members=[8],
        purpose=:terminal,ports=Int[],parent=nothing,failure=nothing)
    emit(request=q;reads=roots,id=p.id,key=old)=T.use_revision!(k,id,key,nothing,nothing,nothing,80,reads;request)
    @test T.use_revision!(k,p.id,old,[3],4,"chosen",80,roots).status===:unbound
    @test emit(;key=T.Slot(1)).status===:unbound
    @test emit(merge(q,(;ports=[3]))).status===:unbound
    @test emit(merge(q,(;at=79))).status===:unbound
    @test emit(;reads=events).status===:missing_source
    @test emit(;reads=[roots;a.test]).status===:overlap
    @test emit(merge(q,(;rows=[rows[1],rows[1]]))).status===:underdetermined
    c=emit()
    @test c.status===:generated && c.binding.search.ports==[3]
    @test c.binding.search.question==T.response_digest(c.binding.query)
    @test T.revision_prediction(c.term,rows,q.target,[0,9,2,3])==8
    @test T.verify_revision_tasks(k)
    T.invalidate_dependents!(k.dependencies,[a.test])
    @test p.id in k.dependencies.invalid && c.receipt.id in k.dependencies.invalid
    @test emit().status===:withdrawn
    news=T.publish_revision!(k,example("third",31,1),example("fourth",50,2))
    @test news.status===:published && news.id!=p.id && news.definition==p.definition
    @test emit(;id=news.id).status===:generated && emit().status===:withdrawn
    @test T.verify_revision_tasks(k)
end

@testset "局部读数足够时不读取旧画面，缺答才投影未读前像" begin
    a=RevisionBindingTests.demonstration(3)
    rule=T.induce_port_search(a,a)
    localquery=T.port_problem(a.rows,a.target,Int[])
    @test T.bind_revision_ports(rule,localquery;views=()->error("eager image")).site==0
    hidden=T.port_problem([a.rows[1],a.rows[1]],a.target,Int[])
    images=[Int[2 3 4],Int[2 7 8]]
    @test T.bind_revision_ports(rule,hidden;views=images).site==2
    @test T.bind_revision_ports(rule,hidden;views=images,skip=[2]).site==3
    @test isnothing(T.bind_revision_ports(rule,hidden;views=images,skip=[2,3]))
end

@testset "缺答不阻止新冲突，直接程序和派生程序都能修订" begin
    function collect_trial(version)
        k=T.OnlineKnowledge()
        frame=fill(UInt8(0),1,3)
        rows=[]
        for (i,(command,values)) in enumerate([(1,[0,0,0]),(2,[1,0,0]),(1,[0,0,0]),
                (3,[0,0,0]),(4,[1,0,0]),(1,[0,1,0]),(2,[0,1,0])])
            plan=T.freeze_generated_methods(k,frame,"e$(i-1)",(command,-1,-1),i;version)
            after=permutedims(UInt8.(values))
            paid=T.settle_generated_methods!(k,plan,frame,after,"e$i","g$i")
            push!(rows,(;plan,paid))
            frame=after
        end
        restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(k))))
        @test T.verify_revision_tasks(restored)
        rows
    end
    prior=collect_trial(3)
    all=collect_trial(4)
    @test length(all[5].paid.conflicts)>length(prior[5].paid.conflicts)
    @test any(r->!isnothing(r.failure) && isnothing(r.failure.parent),all[7].paid.repairs)
    @test only(c for c in all[7].plan.calls if 1 in c.members).expected==1
end
