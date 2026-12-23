using Test,TddESCat

function pull_fixture()
    T=TddESCat
    signature=Dict{String,Any}("schema_version"=>3,"signature_id"=>"demand",
        "sorts"=>Dict{String,Any}[],"operators"=>Dict{String,Any}[])
    scope=T.RelationScope("ep","pre","ordinary","bound","before")
    instance()=T.RelationEvaluation(scope,Dict("e"=>1,"other"=>2),3)
    cols(n)=fill(("Integer","before"),n)
    atom(s,n)=T.relation_atom!(signature,s,cols(n))
    install(e,s,rows;closed=true,source="e",n=length(first(rows)))=T.observe_relation!(e,s,cols(n),rows;
        event_reads=[source],domain_complete=closed)
    compile(q)=T.prepare_relation_query(q.term,signature;slots=["SceneBefore"])
    exists=T.handler_condition()
    one=T.handler_condition(1,1)
    numeric=T.handler_condition(0;numeric=true)
    generated=T.synthesize_row_handler([T.handler_snapshot([T.handler_proof((0,),"p")])],(exists,one,numeric))
    handler=T.VerifiedRowHandler(generated.program)
    function drive(job,n=typemax(Int))
        previous=0
        waits=0
        r=T.advance_relation_demand!(job,job.evaluation,n)
        while r.status==:waiting
            @assert r.work.probes-previous==n
            @assert r.ticket.gap=="row-credit"
            previous=r.work.probes
            waits+=1
            r=T.advance_relation_demand!(job,job.evaluation,n;ticket=r.ticket)
        end
        @assert r.status==:completed && r.work.waits==waits && r.work.deliveries==1
        return r
    end
    return (;signature,instance,atom,install,compile,handler,exists,one,numeric,drive)
end

@testset "未启动的分支、冷表、已有索引和第一次无关行" begin
    T=TddESCat
    (;signature,instance,atom,install,compile,handler,exists,one,numeric,drive)=pull_fixture()
    e=instance()
    raw=atom("rows",2)
    table=install(e,"rows",[(i,i) for i in 1:10000])
    query=T.relation_project!(signature,raw,[1])
    operand=compile(query)
    first_three=collect(Iterators.take(keys(table.rows),3))
    target=last(first_three)[2]
    cold=drive(T.relation_demand(operand,e,handler;pattern=(target,)),1)
    @test cold.result.reply=="yes" && !cold.result.exhausted && isnothing(cold.result.completion)
    @test cold.work.examined==cold.work.probes==3 && cold.work.waits==2 && cold.work.produced==1
    @test cold.work.first==(;name="rows",pattern=(nothing,target))
    @test !haskey(e.postings,table) && isempty(e.reads)
    @test T.relation_support(e,last(only(cold.result.proofs))).valid
    point=drive(T.relation_demand(compile(raw),e,handler;pattern=(target,target)))
    @test point.work.lookups==point.work.examined==1 && !haskey(e.postings,table)
    @test length(collect(T.relation_matching_rows(e,table,(nothing,target))))==1
    hot=drive(T.relation_demand(operand,e,handler;pattern=(target,)))
    @test hot.result==cold.result && hot.work.postings==hot.work.examined==1
    @test isempty(e.postings[table].ranges)
    missing=drive(T.relation_demand(operand,e,handler;pattern=(-1,),consumer="no-hit"))
    @test missing.result.reply=="no" && !isnothing(missing.result.completion) && missing.work.examined==0
    @test !("no-hit" in e.dependencies.invalid)
    T.withdraw_relation_premises!(e,[table.rows[last(first_three)]])
    @test "no-hit" in e.dependencies.invalid
    # The first row decides the left branch, no right position is opened.
    e=instance()
    useful,unused=atom("useful",1),atom("unused",1)
    head=T.relation_operator!(signature,"Union",[useful.sort,unused.sort],useful.sort)
    unionq=compile((;term=T.Call(head,useful.term,unused.term)))
    install(e,"useful",[(7,)])
    right=install(e,"unused",[(77,)])
    r=drive(T.relation_demand(unionq,e,handler;pattern=(7,)))
    @test r.result.reply=="yes" && r.work.positions==2 && r.work.lookups==1
    @test !haskey(e.postings,right)
    unique=drive(T.relation_demand(unionq,e,handler;condition=one))
    @test unique.result.reply=="no" && unique.work.positions==3 && !unique.result.exhausted
    absent=instance()
    gap=drive(T.relation_demand(unionq,absent,handler;pattern=(7,),consumer="gap"))
    @test gap.result.reply=="unknown" && isnothing(gap.result.completion)
    install(absent,"unused",[(7,)])
    @test "gap" in absent.dependencies.invalid
    @test drive(T.relation_demand(unionq,absent,handler;pattern=(7,))).result.reply=="yes"
    @test drive(T.relation_demand(unionq,absent,handler;condition=one)).result.reply=="unknown"
    @test drive(T.relation_demand(unionq,absent,handler;condition=numeric)).result.reply=="unknown"
end

@testset "后置不同值、原子撤证、变更版本和一次唤醒" begin
    T=TddESCat
    (;signature,instance,atom,install,compile,handler,exists,one,numeric,drive)=pull_fixture()
    left,other=atom("duplicate",2),atom("different",1)
    proj=T.relation_project!(signature,left,[0])
    head=T.relation_operator!(signature,"Union",[proj.sort,other.sort],proj.sort)
    q=compile((;term=T.Call(head,proj.term,other.term)))
    function setup()
        e=instance()
        a=install(e,"duplicate",[(6,2),(6,4)])
        b=install(e,"different",[(10,)])
        c=install(e,"foreign",[(2,)];source="other")
        return e,a,b,c
    end
    e,a,b,c=setup()
    single=drive(T.relation_demand(compile(proj),e,handler;condition=one))
    @test single.result.reply=="yes" && single.result.exhausted && single.work.produced==2
    combined=last(only(single.result.proofs))
    @test length(e.witnesses[combined]["parents"])==2
    job=T.relation_demand(q,e,handler;condition=one)
    r=T.advance_relation_demand!(job,e,1)
    @test r.status==:waiting && r.work.produced==1 && r.work.positions==3
    @test_throws ArgumentError T.advance_relation_demand!(job,e,1)
    otherjob=T.relation_demand(q,e,handler;condition=one)
    impostor=T.advance_relation_demand!(otherjob,e,1)
    @test_throws ArgumentError T.advance_relation_demand!(job,e,1;ticket=impostor.ticket)
    T.withdraw_relation_premises!(e,[c.rows[(2,)]])
    next=T.advance_relation_demand!(job,e,1;ticket=r.ticket)
    @test next.status==:waiting && next.work.produced==2
    replay=T.advance_relation_demand!(job,e,1;ticket=r.ticket)
    @test replay.status==:already_delivered && replay.work==next.work
    final=T.advance_relation_demand!(job,e,6;ticket=next.ticket)
    @test final.status==:completed && final.result.reply=="no" && final.work.produced==3
    @test T.advance_relation_demand!(job,e,1).status==:already_delivered
    T.withdraw_relation_premises!(e,[a.rows[(6,2)]])
    @test T.advance_relation_demand!(job,e,1).status==:invalidated
    @test T.relation_support(e,combined).valid
    @test drive(T.relation_demand(compile(proj),e,handler;pattern=(6,)),1).result.reply=="yes"
    @test drive(T.relation_demand(compile(proj),e,handler;condition=one),1).result.reply=="unknown"
    T.withdraw_relation_premises!(e,[a.rows[(6,4)]])
    @test !T.relation_support(e,combined).valid
    gone=drive(T.relation_demand(compile(proj),e,handler;pattern=(6,)),1)
    @test gone.result.reply=="unknown" && gone.work.closure_rows>0
    empty!(e.withdrawn)
    @test drive(T.relation_demand(compile(proj),e,handler;pattern=(6,)),1).result.reply=="yes"
    for reason in (:version,:definition,:replacement,:retracted,:other_scene,:epoch)
        e,a,b,c=setup()
        job=T.relation_demand(q,e,handler;condition=numeric)
        blocked=T.advance_relation_demand!(job,e,1)
        reason===:replacement && (a.rows[(6,2)]=a.rows[(6,4)])
        if reason in (:retracted,:epoch)
            T.withdraw_relation_premises!(e,[a.rows[(6,2)]])
            reason===:epoch && empty!(e.withdrawn)
        end
        owner=reason===:other_scene ? first(setup()) : e
        v=reason===:version ? 2 : 1
        definition=reason===:definition ? "changed" : handler.program.definition
        expired=T.advance_relation_demand!(job,owner,2;ticket=blocked.ticket,version=v,definition)
        @test expired.status==:invalidated && expired.work.probes==1
        @test T.advance_relation_demand!(job,e,5;ticket=blocked.ticket).status==:invalidated
    end
end

@testset "多层连接、投影、范围和有限证据缺失与完整解释一致" begin
    T=TddESCat
    (;signature,instance,atom,install,compile,handler,exists,one,numeric,drive)=pull_fixture()
    edge=atom("edge",2)
    path=T.relation_join!(signature,edge,edge;shared=[(1,0)],output=[0,3],distinct=[(0,3)])
    head=T.relation_operator!(signature,"SelectEqual",[path.sort],path.sort;layout=Dict("left"=>1,"value"=>3))
    selected=(;term=T.Call(head,path.term),path.sort)
    root=T.relation_project!(signature,selected,[0])
    compiled=compile(root)
    sparse=[(1,2),(2,3),(2,4),(4,3),(3,1)]
    for bits in 0:31, completed in (false,true)
        e=instance()
        install(e,"edge",[sparse[i] for i in eachindex(sparse) if !iszero(bits & (1<<(i-1)))];closed=completed,n=2)
        plain=T.evaluate_prepared_relation(compiled,e,:observation)
        for target in (1,2,3,4)
            answer=drive(T.relation_demand(compiled,e,handler;pattern=(target,)),3)
            expected=T.relation_member(plain,(target,))
            @test answer.result.reply==(expected==T.proven ? "yes" : expected==T.disproven ? "no" : "unknown")
            @test all(k== (target,) && T.relation_support(e,r).valid for (k,r) in answer.result.proofs)
        end
        n=length(plain.rows)
        @test drive(T.relation_demand(compiled,e,handler;condition=numeric)).result.number==(completed ? n : nothing)
        @test drive(T.relation_demand(compiled,e,handler;condition=one)).result.reply==
            (n>1 ? "no" : !completed ? "unknown" : n==1 ? "yes" : "no")
    end
end

@testset "重复键连接共享已付前缀，不建立冷全表索引" begin
    T=TddESCat
    (;signature,instance,atom,install,compile,handler,numeric,drive)=pull_fixture()
    left,right=atom("left",2),atom("right",2)
    q=compile(T.relation_join!(signature,left,right;shared=[(1,0)],output=[0,3]))
    e=instance()
    n=100
    a=install(e,"left",[(i,i) for i in 1:n])
    b=install(e,"right",[(i,n+i) for i in 1:n])
    cold=drive(T.relation_demand(q,e,handler;condition=numeric),7)
    @test cold.result.number==n && length(cold.result.proofs)==n
    @test cold.work.grouped==n && cold.work.examined==2n
    @test cold.work.pairs==n && cold.work.produced==n
    @test cold.work.reused>=n-1 && cold.work.probes<5n
    @test isempty(e.postings) && isempty(e.expressions)
    @test all(k[1]+n==k[2] && T.relation_support(e,ref).valid for (k,ref) in cold.result.proofs)
    domain=T.relation_project!(signature,left,[0])
    count=T.relation_count_distinct!(signature,left,domain;groups=[0],distinct=[1])
    @test isnothing(T.relation_demand(compile(count),e,handler;condition=numeric))
    T.withdraw_relation_premises!(e,[last(first(cold.result.proofs))])
    @test isnothing(T.relation_demand(q,e,handler))
    @test length(a.rows)==length(b.rows)==n
end

@testset "待续、未知和解除撤回都在原依赖图上触发复核" begin
    T=TddESCat
    (;signature,instance,atom,install,compile,handler,drive)=pull_fixture()
    e=instance()
    input=atom("input",2)
    table=install(e,"input",[(i,i) for i in 1:20])
    query=compile(T.relation_project!(signature,input,[0]))
    target=first(last(collect(keys(table.rows))))
    job=T.relation_demand(query,e,handler;pattern=(target,),consumer="resume")
    r=T.advance_relation_demand!(job,e,1)
    @test r.status==:waiting && r.work.produced==0
    @test e.dependencies.owners["resume"].origin.waiting
    cut=table.rows[(target,target)]
    T.withdraw_relation_premises!(e,[cut])
    @test "resume" in e.dependencies.invalid
    @test T.advance_relation_demand!(job,e,1;ticket=r.ticket).status==:invalidated
    miss=T.relation_demand(query,e,handler;pattern=(target,),consumer="gap")
    @test drive(miss,3).result.reply=="unknown"
    @test !e.dependencies.owners["gap"].origin.waiting
    T.register_consumer!(e.dependencies,"child",(;kind=:pending);reads=["gap"])
    T.restore_relation_premises!(e,[cut])
    @test all(in(e.dependencies.invalid),["gap","child","resume"])
    @test T.advance_relation_demand!(miss,e,1).status==:invalidated
    @test_throws ArgumentError T.restore_relation_premises!(e,[cut])
    @test drive(T.relation_demand(query,e,handler;pattern=(target,),consumer="fresh"),2).result.reply=="yes"
    @test !e.dependencies.owners["fresh"].origin.waiting
end
