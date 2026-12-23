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
    counts=drive(T.relation_demand(compile(count),e,handler;condition=numeric),7)
    @test counts.result.number==n && counts.work.counts.distinct==n
    @test all(last(key)==1 for (key,_) in counts.result.proofs)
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

@testset "去重集合在按需分片内生长，闭合域、超限和零计数" begin
    T=TddESCat
    (;signature,instance,atom,install,compile,handler,numeric,drive)=pull_fixture()
    data,scope=atom("input",3),atom("domain",2)
    domain=T.relation_project!(signature,scope,[0])
    count=T.relation_count_distinct!(signature,data,domain;groups=[0],distinct=[1])
    q=compile(count)
    function setup(;a=true,b=true)
        e=instance()
        install(e,"input",[(1,3,100),(1,3,101),(1,6,200),(3,0,5)];closed=a)
        install(e,"domain",[(1,6),(1,5),(2,2),(3,2)];closed=b)
        return e
    end
    for closed in (true,false), complete in (true,false)
        e=setup(;a=closed,b=complete)
        direct=T.evaluate_prepared_relation(q,deepcopy(e),:observation)
        for group in (nothing,1,2,3,4), requested in (nothing,0,1,2,3)
            pattern=(group,requested)
            job=T.relation_demand(q,e,handler;condition=numeric,pattern)
            result=drive(job,2)
            expected=Set(k for k in keys(direct.rows) if T.pull_matches(pattern,k))
            @test Set(first.(result.result.proofs))==expected
            @test result.result.exhausted
            @test isnothing(result.result.completion)==!(closed && complete)
            @test all(T.relation_support(e,last(p)).valid for p in result.result.proofs)
            @test result.work.counts.open==Int(!(closed && complete))
            @test (closed && complete) || result.work.positions==1
        end
    end
    e=setup()
    full=drive(T.relation_demand(q,e,handler;condition=numeric),1)
    @test Set(first.(full.result.proofs))==Set([(1,2),(2,0),(3,1)])
    @test full.work.counts.duplicates==1 && full.work.counts.distinct==3 && full.work.counts.inputs==4
    @test full.work.counts.outputs==3
    @test isempty(e.expressions) && isempty(e.postings)
    # A query on group 1 must still reject an escaping row in group 4.
    bad=instance()
    install(bad,"input",[(1,3,100),(4,4,400)])
    install(bad,"domain",[(1,6)])
    @test_throws ErrorException T.evaluate_prepared_relation(q,deepcopy(bad),:observation)
    @test_throws ErrorException drive(T.relation_demand(q,bad,handler;pattern=(1,0)),1)
    keep=T.relation_operator!(signature,"SelectEqual",[data.sort],data.sort;layout=Dict("left"=>2,"value"=>100))
    filtered=(;term=T.Call(keep,data.term),sort=data.sort)
    once=T.relation_count_distinct!(signature,filtered,domain;groups=[0],distinct=[1])
    legal=drive(T.relation_demand(compile(once),bad,handler;pattern=(1,1)),1)
    @test legal.result.reply=="yes" && legal.work.counts.rechecks==1
    # The current group alone is enough to disprove equality with zero.
    no=drive(T.relation_demand(q,e,handler;pattern=(1,0)),1)
    @test no.work.counts.inputs==1 && no.work.counts.exceeded==1 && no.result.reply=="no"
    @test T.relation_support(e,no.result.completion).valid
    @test T.relation_support(e,no.result.completion).events==Set(["e"])
    absent=drive(T.relation_demand(q,e,handler;pattern=(4,1)),1)
    @test absent.result.reply=="no" && absent.work.counts.inputs==0 && absent.work.positions==4
    @test absent.work.counts.domain_rows==4 && absent.work.counts.key_rows==4
    @test absent.work.counts.domains==0 && no.work.positions==5
    @test drive(T.relation_demand(q,e,handler;pattern=(2,0)),1).result.reply=="yes"
    @test !isnothing(T.member_family(q))
    # Control should see a single truth only after closure is certified.
    test=T.relation_operator!(signature,"SelectEqual",[count.sort],count.sort;layout=Dict("left"=>1,"value"=>2))
    guard=compile(T.relation_project!(signature,(;term=T.Call(test,count.term),sort=count.sort),[0]))
    yes=T.member_proposition(T.relation_demand(guard,e,handler;pattern=(1,)),e)
    @test yes.answer.verdict==T.proven && T.relation_support(e,yes.answer.witness).valid
    @test yes.work.counts.inputs==3 && yes.work.counts.distinct==2
    # Revoking a contribution makes the aggregate unclosed, never zero.
    blocked=T.relation_demand(guard,e,handler;pattern=(1,),consumer="aggregate")
    step=T.advance_relation_demand!(blocked,e,1)
    @test step.status==:waiting
    cut=e.atoms["input"].rows[(1,3,100)]
    T.withdraw_relation_premises!(e,[cut])
    @test "aggregate" in e.dependencies.invalid
    @test T.advance_relation_demand!(blocked,e,5;ticket=step.ticket).status==:invalidated
    @test drive(T.relation_demand(guard,e,handler;pattern=(1,)),1).result.reply=="unknown"
    T.restore_relation_premises!(e,[cut])
    @test drive(T.relation_demand(guard,e,handler;pattern=(1,)),2).result.reply=="yes"
end

@testset "闭合只检查本次到达的子图，未启动的分支保留未知" begin
    T=TddESCat
    (;signature,instance,atom,install,compile,handler,drive)=pull_fixture()
    data,domain=atom("links",2),atom("roles",1)
    counted=T.relation_count_distinct!(signature,data,domain;groups=[0],distinct=[1])
    main=T.relation_project!(signature,counted,[0])
    other=atom("other",1)
    head=T.relation_operator!(signature,"Union",[main.sort,other.sort],main.sort;layout=Dict())
    union_of(a,b)=compile((;term=T.Call(head,a.term,b.term),sort=a.sort))
    e=instance()
    install(e,"links",[(1,2),(1,3)])
    install(e,"roles",[(1,)])
    install(e,"other",[(3,)];closed=false)
    actual=drive(T.relation_demand(union_of(main,other),e,handler;pattern=(1,)),1)
    @test actual.result.reply=="yes" && actual.work.counts.outputs==1
    early=drive(T.relation_demand(union_of(other,main),e,handler;pattern=(3,)),1)
    @test early.result.reply=="yes" && !hasproperty(early.work,:counts)
    unknown=drive(T.relation_demand(union_of(main,other),e,handler;pattern=(4,)),1)
    @test unknown.result.reply=="unknown"
end

@testset "配对试读只借用当前作用域的表并按需取得证明" begin
    T=TddESCat
    (;signature,instance,atom,install,compile,handler)=pull_fixture()
    raw,right=atom("edge",2),atom("tail",2)
    e=instance()
    edge=install(e,"edge",[(i,i+1) for i in 1:40])
    other=install(e,"unused",[(i,) for i in 1:512];source="other")
    q=compile(T.relation_project!(signature,raw,[0]))
    req=T.checked_relation_request(q,e,:filter;target=1)
    host=T.open_member_trial(e,req)
    @test collect(keys(host.target.atoms))==["edge"] && host.target.atoms["edge"]===edge
    @test host.loaded==Set([edge.completion_ref])
    @test_throws TaskFailedException fetch(@async T.materialize_member_premise!(host,edge.rows[(1,2)]))
    @test !haskey(host.target.witnesses,edge.rows[(1,2)])
    T.close_member_trial!(host)
    @test isnothing(host.source) && isempty(host.target.atoms) && isempty(host.target.witnesses)
    @test_throws ErrorException T.materialize_member_premise!(host,edge.completion_ref)
    @test_throws ErrorException T.close_member_trial!(host)
    @test_throws ErrorException T.open_member_trial(e,merge(req,(;context=merge(req.context,(;cutoff=2)))))
    @test_throws ErrorException T.open_member_trial(e,merge(req,(;definition="another-interface")))
    @test_throws ErrorException T.member_pair_trial(q,e,req,2,handler,"g",3,:effect_condition,true)
    function check(compiled,target,first)
        request=T.checked_relation_request(compiled,e,:filter;target)
        origin=(keys=Set(keys(e.witnesses)),expressions=length(e.expressions),postings=length(e.postings),
            entries=sum((length(i.columns) for i in values(e.postings));init=0),reads=copy(e.reads))
        a,b=T.member_reference_clone(e),T.member_reference_clone(e)
        @test all(t.rows!==a.atoms[k].rows && collect(t.rows)==collect(a.atoms[k].rows)==collect(b.atoms[k].rows)
            for (k,t) in e.atoms)
        old=T.compare_member_methods(compiled,a,b,target,handler;group="g",order=3,demand_first=first)
        (;measurement,costs)=T.member_pair_trial(compiled,e,request,target,handler,"g",3,:effect_condition,first)
        @test old.status==measurement.status
        @test Set(keys(e.witnesses))==origin.keys && length(e.expressions)==origin.expressions &&
            length(e.postings)==origin.postings && origin.reads==e.reads
        @test origin.entries==sum((length(i.columns) for i in values(e.postings));init=0)
        @test costs.loaded<costs.available && costs.reachable<costs.atoms
        @test costs.full_ns>0 && costs.view_ns>0 && costs.full_bytes>0 && costs.view_bytes>0
        measurement.status===:unsupported && return measurement.status
        @test measurement.direct.result==old.direct.result && measurement.row.features==old.row.features
        @test measurement.pull.result==old.pull.result && measurement.pull.work==old.pull.work
        return measurement.pull.result.verdict
    end
    # A deliberately sparse table will be rehashed by a generic deepcopy.
    sizehint!(edge.rows,2048)
    @test collect(edge.rows)!=collect(deepcopy(edge.rows))
    @test check(q,first(first(keys(edge.rows))),true)=="proven"
    @test check(q,1,false)=="proven"
    @test check(q,0,true)=="disproven"
    collect(T.relation_matching_rows(e,edge,(1,nothing)))
    @test check(q,1,true)=="proven"
    join=T.relation_join!(signature,raw,right;shared=[(1,0)],output=[0,3])
    linked=compile(T.relation_project!(signature,join,[1]))
    @test check(linked,3,false)=="unknown_truth"
    install(e,"tail",[(2,3),(3,4)])
    @test check(linked,3,true)=="proven"
    T.requested_relation_truth(linked,e,3)
    @test check(linked,0,false)=="disproven"
    domain=T.relation_project!(signature,raw,[0])
    count=T.relation_count_distinct!(signature,raw,domain;groups=[0],distinct=[1])
    counted=compile(T.relation_project!(signature,count,[0]))
    @test check(counted,1,false)=="proven"
    T.withdraw_relation_premises!(e,[other.rows[(1,)]])
    @test check(q,0,true)=="disproven"
    T.withdraw_relation_premises!(e,[edge.rows[(1,2)]])
    @test check(q,1,true)=="unknown_truth"
    @test check(linked,3,false)=="unknown_truth"
    T.restore_relation_premises!(e,[edge.rows[(1,2)]])
    @test check(linked,3,false)=="proven"
    x=T.relation_witness!(e,"derived",[edge.rows[(1,2)]])
    T.withdraw_relation_premises!(e,[x])
    @test check(q,1,true)===:unsupported
end
