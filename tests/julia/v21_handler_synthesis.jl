using TddESCat,Test

@testset "区分新表达、共享整表和重复调用抽象" begin
    T=TddESCat
    base=("before",0,("role",))
    condition=T.handler_condition
    obligation(c,values;complete=true)=T.handler_obligation(base,c,values;complete)
    yes,unique_row,twice=condition(),condition(1,1),condition(1,2)
    calls=[obligation(yes,("yes",)),obligation(unique_row,("no",))]
    result=T.discover_request_signature(calls)
    @test result.status==:solved && result.old.status==:insufficient_reads
    @test result.category==:expressive && result.extra==(:past,) && result.readable
    @test result.new.assignment==["yes","no"]
    @test only(result.deletions).name==:past && !isempty(only(result.deletions).rounds)
    @test !isempty(only(result.derivations).pattern)
    @test result.operation.answer==:truth && result.operation.arguments==(:name,:range,:natural)
    site=T.bind_handler_request(result.operation,"test",("roles",),unique_row)
    @test site.args==("test",("roles",),2)
    @test_throws ErrorException T.bind_handler_request(result.operation,"test",(),condition(2,3))
    ready=T.discover_request_signature(calls;exposed=(:past,))
    @test ready.category==:shared_reply && isempty(ready.extra)
    alternative=[obligation(yes,("yes","table")),obligation(unique_row,("no","table"))]
    shared=T.discover_request_signature(alternative)
    @test shared.category==:shared_reply && !shared.readable
    @test shared.new.assignment==["table","table"]
    @test_throws ErrorException T.bind_handler_request(shared.operation,"test",(),unique_row)
    three=[alternative;obligation(twice,("yes","no"))]
    @test all(!isempty(intersect(three[i].allowed,three[j].allowed)) for i in 1:3 for j in i+1:3)
    triple=T.discover_request_signature(three)
    @test triple.category==:expressive && triple.extra==(:past,)
    @test isempty(intersect(getproperty.(three,:allowed)...))
    # A cross-consumer relation can force unequal replies even though each
    # individual reply domain contains the same two values.
    loose=[obligation(c,("yes","no")) for c in (yes,unique_row)]
    tables=[(;ports=(1,2),allowed=[("no","yes"),("yes","no")])]
    @test T.discover_request_signature(loose).category==:shared_reply
    @test T.discover_request_signature(loose;tables).category==:expressive
    @test T.discover_request_signature([loose[1],loose[1]];tables).status==:fixed_conflict
    @test T.discover_request_signature([calls[1],obligation(yes,("no",))]).status==:fixed_conflict
    @test T.discover_request_signature([obligation(yes,();complete=false)]).status==:incomplete
    @test T.discover_request_signature(calls;max_work=1).status==:work_limit
    @test_throws ArgumentError T.discover_request_signature(calls;exposed=(:event_id,))
    @test_throws ArgumentError obligation(yes,("wait",))
    @test_throws ArgumentError condition(1,0)
    @test_throws ArgumentError condition(1;numeric=true)
    @test_throws ArgumentError condition(0,typemax(Int))
    # When two fields separate the same pair, use actual declared cost.
    priced=T.discover_request_signature([calls[1],obligation(condition(0,1),("no",))];
        prices=(;past=10,lower=1))
    @test priced.extra==(:lower,) && !priced.readable
end

@testset "用后续撤证细分计数相同的前缀" begin
    T=TddESCat
    proof=T.handler_proof
    a,b,c=proof((1,),"a"),proof((1,),"b"),proof((1,),"c")
    snap(ps...)=T.handler_snapshot([ps...])
    simple=T.discover_handler_state([snap(a),snap(a,b)],["a"])
    @test simple.fields==(:multiplicity,) && simple.status==:solved
    @test any(s->s.round==1 && s.formula.label=="a",simple.classes.splits)
    @test isempty(T.discover_handler_state([snap(a),snap(a,b)],["unknown"]).fields)
    same_count=T.discover_handler_state([snap(a),snap(b)],["a"])
    @test same_count.fields==(:premises,)
    # Both states have three proofs, two keys and the same source set.
    # Only the incidence of proof and output determines what survives.
    mapped=T.discover_handler_state([snap(a,b,proof((2,),"c")),snap(a,proof((2,),"b"),proof((2,),"c"))],["a"])
    @test mapped.fields==(:supports,)
    @test !isempty(mapped.learned.witnesses)
    @test T.discover_handler_state([snap(a),snap(c)],["a","b"];max_work=2).status==:work_limit
    @test_throws ArgumentError T.handler_snapshot([a,proof((2,),"a")])
    @test_throws ArgumentError proof((1,),"empty",())
end

@testset "学习行证明更新、早停、等待和终止规则" begin
    T=TddESCat
    condition=T.handler_condition
    exists,one,exact=condition(),condition(1,1),condition(0;numeric=true)
    conditions=(exists,one,condition(0,0),condition(0,1),condition(2,4),condition(0),exact)
    a=T.handler_proof((4,),"a",("u","x"))
    b=T.handler_proof((4,),"b",("v","x"))
    c=T.handler_proof((7,),"c",("y",))
    samples=[T.handler_snapshot([a,b]),T.handler_snapshot([a,b,c];closed=true)]
    built=T.synthesize_row_handler(samples,conditions)
    @test built.status==:candidate && !isempty(built.rejected)
    p=built.program
    @test T.validate_row_handler(p)
    sig=T.discover_request_signature([T.handler_obligation(("bound",),exists,("yes",)),
        T.handler_obligation(("bound",),one,("no",))])
    bound=T.HandlerBinding(T.VerifiedRowHandler(p),sig.operation)
    site=T.bind_handler_request(sig.operation,"q",(),one)
    @test T.decode_handler_condition(bound,site)==one
    @test T.decode_handler_condition(bound,(;site...,args=("q",(),0)))==exists
    @test_throws ErrorException T.decode_handler_condition(bound,(;site...,args=("q",(),4)))
    @test_throws ErrorException T.decode_handler_condition(bound,(;site...,exit=:unit))
    @test_throws ErrorException T.HandlerBinding(T.VerifiedRowHandler(p),T.MEMBER_RELATION_INTERFACE.op)
    plain=T.parse_json(T.canonical_bytes(p))
    @test T.restore_row_handler(plain).program===p
    plain["capture"]="unsafe"
    @test_throws ErrorException T.restore_row_handler(plain)
    bulk=T.handler_snapshot([T.handler_proof((i,),"p-$i",("u-$i",)) for i in 1:500])
    @test length(T.handler_change_shapes(T.handler_from_snapshot(bulk,p.plan)))==1
    @test p.plan==(insert="union",remove="dependent",close="reopen",measure="distinct")
    @test count(f->f.phase=="prefix",built.updates.failures)>=3
    @test T.synthesize_row_handler(reverse(samples),reverse(conditions)).program==p
    @test T.synthesize_row_handler(samples,conditions;max_work=1).status==:work_limit
    @test T.synthesize_row_handler(samples,conditions;tests=("closed",)).status==:insufficient_reads
    @test_throws ErrorException T.validate_row_handler((;p...,version=0))
    for edit in ((;plan=(;p.plan...,insert="first")),(;plan=(;p.plan...,remove="ignore")),
                 (;plan=(;p.plan...,measure="proof_count")),(;code=((;test="no",left=0,right=0),)))
        body=merge(Base.structdiff(p,(;definition=nothing)),edit)
        @test_throws ErrorException T.validate_row_handler((;body...,definition=T.semantic_hash(body)))
    end
    state=T.HandlerAccumulator()
    step(c,phase)=T.handler_answer(p,state,c,phase)
    @test step(exists,"read").reply=="more"
    @test step(one,"wake").reply=="wait" && step(one,"gap").reply=="unknown"
    @test T.handler_answer(p,state,exists,"gap";feasible=false).reply=="conflict"
    @test_throws ArgumentError T.handler_answer(p,state,exists,"gap";feasible=nothing)
    @test_throws ErrorException step(exists,"end")
    @test_throws ErrorException step(condition(3,4),"read")
    T.add_handler_proof!(state,p.plan,a)
    @test step(exists,"read").reply=="yes"
    T.add_handler_proof!(state,p.plan,b)
    @test step(one,"read").reply=="more"
    T.add_handler_proof!(state,p.plan,c)
    @test step(one,"read").reply=="no"
    @test step(exact,"gap").reply=="unknown"
    state.closed=true
    @test step(exact,"end").number==2
    @test_throws ErrorException T.add_handler_proof!(state,p.plan,b)
    @test !T.withdraw_handler_source!(state,p.plan,"foreign") && state.closed
    @test T.withdraw_handler_source!(state,p.plan,"u") && !state.closed
    @test step(one,"read").reply=="no"
    @test T.withdraw_handler_source!(state,p.plan,"x")
    @test step(one,"read").reply=="more"
    @test T.withdraw_handler_source!(state,p.plan,"y")
    @test step(exists,"gap").reply=="unknown" && isempty(state.rows) && isempty(state.sources)

    # Independent exhaustive finite completions. The largest threshold is
    # four, so including cardinality nine covers the constant final tail.
    for n in 0:8
        if n>0
            T.add_handler_proof!(state,p.plan,T.handler_proof((n,),"proof-$n"))
        end
        for c in conditions,phase in ("end","read","wake","gap")
            state.closed=phase=="end"
            answer=step(c,phase)
            outcomes=unique([c.numeric ? ("number",m) :
                (c.lower<=m && (c.past==0 || m<c.past) ? "yes" : "no",nothing)
                for m in n:(state.closed ? n : 9)])
            expected=length(outcomes)==1 ? only(outcomes) :
                (phase=="read" ? "more" : phase=="wake" ? "wait" : "unknown",nothing)
            @test (answer.reply,answer.number)==expected
        end
    end
end
