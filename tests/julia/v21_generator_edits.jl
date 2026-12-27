using Test,TddESCat

function cheapest_independent(q)
    n=length(q.costs)
    best=nothing
    for mask in 0:(1<<n)-1
        selected=[i for i in 1:n if !iszero(mask & (1<<(i-1)))]
        all(row->!isdisjoint(row,selected),q.rows) || continue
        paid=unique(collect(Iterators.flatten(q.resources[selected])))
        key=(sum(q.costs[selected])+sum(q.prices[paid]),length(selected),Tuple(selected))
        if isnothing(best) || key<best
            best=key
        end
    end
    return Int[last(best)...]
end

function edit_training(parent;offset=0,tag="d")
    T=TddESCat
    matrices=([[1,2,3],[1,4]],[[1,2,3],[1,2,3,4]],[[1,2,3],[1,2,4]])
    return [T.generation_example(parent,T.generation_question(c,ones(Int,4)),"$tag-$i",offset+i)
        for (i,c) in pairs(matrices)]
end

@testset "由替换见证生成不同形状的选择图，删除不得使读者悬空" begin
    T=TddESCat
    base=T.build_generator()
    @test isempty(T.generation_rules(base))
    rule=T.generator_rule(6,[1,-3,4,9,10])
    next=T.splice_generator(base,rule)
    @test T.generation_rules(next.child)==[rule]
    @test length(next.patch.inserted)==7
    @test T.apply_generator_patch(base,next.patch)==next.child
    @test_throws ErrorException T.apply_generator_patch(next.child,next.patch)
    @test_throws ErrorException T.splice_generator(next.child,rule)
    @test_throws ArgumentError T.generator_rule(true,[])
    @test_throws ArgumentError T.generator_rule(1,[-1,1])
    @test_throws ArgumentError T.generator_rule(1,[3,1])
    @test_throws ArgumentError T.generator_rule(1,[0])
    @test_throws ArgumentError T.generation_question([[1]],[true])
    @test_throws ArgumentError T.generation_question([[1,2]],[1])
    @test_throws ArgumentError T.generation_question([Int[]],[1])
    @test_throws ArgumentError T.generation_question([[1,1]],[1])
    for mutate in (p->pop!(p.inserted),p->push!(p.inserted[1].args,3),p->(p.inserted[1].args[1]=2),
                   p->(p.inserted[2]=merge(p.inserted[2],(;op="publish"))),
                   p->(p.inserted[end].args[1]=1),p->push!(p.exit.args,1))
        patch=deepcopy(next.patch)
        mutate(patch)
        @test_throws ErrorException T.apply_generator_patch(base,patch)
    end
    @test_throws ErrorException T.generation_rules(merge(base,(;definition="unverified")))
    @test_throws ErrorException T.generation_rules(T.build_generator([rule,rule]))
end

@testset "完整枚举三端口覆盖和共享费用，任意提议仍须证明" begin
    T=TddESCat
    bindings=[[(;inputs=Tuple(a)) for a in atoms] for atoms in
        (([],[],[]),([("a",2)],[("b",1)],[("b",1)]),([("a",3)],[("a",3),("b",2)],[("b",2)]))]
    programs=[T.build_generator(),T.build_generator([T.generator_rule(1,Int[])]),
        T.build_generator([T.generator_rule(i,Int[]) for i in eachindex(T.GENERATOR_SELECTORS)])]
    choices=[[i for i in 1:3 if !iszero(k & (1<<(i-1)))] for k in 1:7]
    tests=refused=removed=0
    for mask in 1:127
        cuts=[choices[i] for i in 1:7 if !iszero(mask & (1<<(i-1)))]
        for costs in ([0,0,0],[1,2,3],[2,2,1],[3,0,1]), reads in bindings
            q=T.generation_question(cuts,costs;reads)
            oracle=cheapest_independent(q)
            for p in programs
                result=T.execute_generator(p,q)
                @test result.status=="solved" && result.selected==oracle
                @test all(f->!isempty(f.remaining) && issubset(f.remaining,f.pivot),result.forks)
                tests+=1
                refused+=result.refused
                removed+=result.removed
            end
        end
    end
    @test tests==4572 && refused>0 && removed>0
    method=last(programs)
    # The affordable branch under current prices may be more expensive
    # when a later mandatory read shares the original branch's cost.
    q=T.generation_question([[1,2],[3]],[0,1,0];reads=bindings[3])
    @test T.execute_generator(method,q).selected==cheapest_independent(q)
    @test T.execute_generator(method,q;limit=1).status=="work_limit"
    @test T.execute_generator(method,T.generation_question([],Int[])).selected==Int[]
end

@testset "编辑从实付展开生成并且能重放前后决策" begin
    T=TddESCat
    g=T.build_generator()
    rows=edit_training(g)
    d=T.derive_generator_edit(g,rows)
    @test d.status===:candidate
    @test d.work.avoided>0 && d.work.probes>0
    @test !isempty(d.proposal.witnesses)
    @test T.apply_generator_patch(g,d.proposal.patch)==d.child
    @test d.comparison.safe && !isempty(d.comparison.support)
    @test any(c->!isnothing(c.delta.first),d.comparison.changes)
    @test T.derive_generator_edit(g,rows;limit=1).status===:work_limit
    @test T.derive_generator_edit(g,[]).status===:no_examples
    @test_throws ErrorException T.derive_generator_edit(g,[rows[1],rows[1]])
    @test_throws ErrorException T.derive_generator_edit(d.child,rows)
    tampered=deepcopy(rows)
    push!(tampered[1].q.rows[1],4)
    @test_throws ErrorException T.derive_generator_edit(g,tampered)
    @test_throws ErrorException T.compare_generation_decisions(first(rows).trace,
        merge(first(rows).trace,(;selected=[4])))
end

function residual_training(parent;offset=10,tag="s")
    T=TddESCat
    prices=([3,1,3,4],[4,3,1,3],[1,1,2,3],[4,1,1,2])
    return [T.generation_example(parent,T.generation_question([[1,2,3],[2,3,4]],c),"$tag$i",i+offset)
            for (i,c) in pairs(prices)]
end

@testset "独立验证后下一命令装入，子生成器亲自生成后继，撤证沿特定父本传播" begin
    T=TddESCat
    g=T.build_generator()
    book=T.VerifiedGenerationLineage()
    rows=edit_training(g)
    initial=T.derive_generator_edit(g,rows)
    proposal=initial.proposal
    holdout=edit_training(g;tag="a",offset=3)
    @test T.admit_generator_edit!(book,g,proposal,rows,[]).status===:no_validation
    @test T.admit_generator_edit!(book,g,proposal,rows,rows).status===:dependent_validation
    @test T.admit_generator_edit!(book,g,proposal,rows,edit_training(g;offset=4)).status===:dependent_validation
    @test T.admit_generator_edit!(book,g,proposal,rows,holdout[1:1]).status===:not_established
    @test isempty(book.grants)
    @test_throws ErrorException T.admit_generator_edit!(book,g,merge(proposal,(;through=1)),rows,holdout)
    @test_throws ErrorException T.admit_generator_edit!(book,g,proposal,rows,reverse(holdout))
    single=T.derive_generator_edit(g,rows[1:1])
    @test T.admit_generator_edit!(book,g,single.proposal,rows[1:1],holdout).status===:isolated
    release=T.admit_generator_edit!(book,g,proposal,rows,holdout)
    @test release.status===:verified
    prior=release.grant.definition
    @test T.admit_generator_edit!(book,g,proposal,rows,holdout).grant==release.grant && length(book.grants)==1
    @test T.eligible_generator(book,"u",6).epoch==0
    @test T.eligible_generator(book,"d-1",7).epoch==0
    @test T.eligible_generator(book,"a-1",7).epoch==0
    active=T.eligible_generator(book,"u",7)
    @test active.program==initial.child && active.proof==prior
    child=active.program
    work=residual_training(child)
    next=T.derive_generator_edit(child,work)
    @test next.status===:candidate && next.proposal.patch.parent==child.definition
    @test !isempty(next.proposal.edit.history)
    @test all(r->r.plan==child.definition,next.proposal.edit.history)
    @test length(next.proposal.edit.deletions)==length(next.proposal.edit.rule.tests)
    verification=residual_training(child;offset=15,tag="v")
    @test_throws ErrorException T.admit_generator_edit!(book,child,next.proposal,work,verification)
    @test T.admit_generator_edit!(book,child,next.proposal,residual_training(child;offset=0),verification;
        prior).status===:dependent_training
    result=T.admit_generator_edit!(book,child,next.proposal,work,verification;prior)
    @test result.status===:verified
    newest=T.eligible_generator(book,"u",20)
    @test newest.program==next.child && newest.epoch==2
    @test T.eligible_generator(book,"u",20;invalid=["unrelated"])==newest
    @test T.eligible_generator(book,"u",20;invalid=["v2"])==active
    for key in ("a-1","d-3",rows[1].id,prior,proposal.definition)
        @test T.eligible_generator(book,"u",20;invalid=[key]).epoch==0
    end
    @test T.eligible_generator(book,"u",20;masked=[child.definition]).epoch==0
    @test T.eligible_generator(book,"u",20)==newest
    replacement=edit_training(g;offset=21,tag="spare")
    independent=T.derive_generator_edit(g,replacement)
    @test independent.child==child
    @test T.admit_generator_edit!(book,g,independent.proposal,replacement,
        edit_training(g;offset=24,tag="again")).status===:verified
    @test T.eligible_generator(book,"u",28;invalid=["a-1"]).program==child
    @test T.eligible_generator(book,"u",28;invalid=["a-1","spare-1"]).epoch==0
end

@testset "实际补读调用的费用、作用域与逐轮重建" begin
    T=TddESCat
    generator=T.build_generator([T.generator_rule(1,Int[])])
    ports=[(;cost=1,inputs=(("g",2),)),(;cost=1,inputs=(("g",2),)),(;cost=3,inputs=())]
    rows=[(;summary=1,public_key=i,values=(x,x,x),answer=i==1) for (i,x) in enumerate(0:4)]
    base=T.separate_readings(rows,ports)
    session=T.ReadGenerationPass(generator;trace=true)
    observed=T.separate_readings(rows,ports;generator=session)
    @test observed.selected==base.selected==[1] && observed.witnesses==base.witnesses
    @test observed.work<base.work && length(session.records)==2 && session.counters["removed"]==2
    @test session.counters["states"]==sum(r.result.states for r in session.records)
    @test all(r->r.result==T.execute_generator(generator,r.q;limit=r.limit),session.records)
    @test last(session.records).limit<first(session.records).limit-1
    example=T.captured_generation_example(session,"receipt",1)
    @test T.check_generation_example(generator,example)===nothing
    @test_throws ErrorException T.check_generation_example(T.build_generator(),example)
    quiet=T.ReadGenerationPass(generator)
    @test T.separate_readings(rows,ports;generator=quiet)==observed
    @test isempty(quiet.records) && quiet.counters==session.counters
    @test_throws ErrorException T.captured_generation_example(quiet,"receipt",1;record=last(session.records))
    @test_throws TaskFailedException fetch(@async T.separate_readings(rows,ports;generator=session))
    cap=T.DiscoveryWork(1)
    @test T.separate_readings(rows,ports;generator=session,work=cap).status==:work_limit
    @test cap.remaining==0 && cap.used==1
    f=UInt8[0 1 0; 0 0 0; 0 1 0]
    samples=[(;before=f,before_id="a$i",event_id="b$i",views=[(;from_before=[1,1,0,1])]) for i in 1:2]
    old=T.effect_invention_images(samples,(1,))
    current=T.ReadGenerationPass(generator;trace=true)
    new=T.effect_invention_images(samples,(1,);generator=current)
    @test current.questions>0 && !isempty(current.records)
    @test !isempty(old.images) && getproperty.(old.images,:program)==getproperty.(new.images,:program)
    @test all(r->r.result==T.execute_generator(generator,r.q;limit=r.limit),current.records)
end

@testset "从已解子答学习直接合成父答，逐个剩余条件证明下界" begin
    T=TddESCat
    parent=T.build_generator()
    close=T.conclusion_rule(4,Int[])
    alternative=T.conclusion_rule(6,Int[])
    inline=T.build_generator([close])
    @test T.apply_generator_patch(parent,T.splice_generator(parent,close).patch)==inline
    @test_throws ArgumentError T.conclusion_rule(0,[9])
    @test_throws ArgumentError T.conclusion_rule(4,[17])
    @test_throws ArgumentError T.conclusion_rule(4,[3,3])
    @test_throws ArgumentError T.generator_rule(4,[16])
    q=T.generation_question([[1,2],[1,3]],[1,1,2])
    @test T.execute_generator(parent,q;limit=1).status=="work_limit"
    a=T.execute_generator(inline,q;limit=1)
    @test a.selected==[1] && a.states==1 && a.removed==2
    @test only(a.forks).conclusion==(;rule=1,port=1,charge=1,covered=2,alternatives=2)
    @test only(a.forks).remaining==Int[]
    @test T.execute_generator(inline,q;limit=1,trace=false).selected==[1]
    # A one-step solution that covers everything can cost more than two
    # cheap children using a common table. Never accept it on degree alone.
    reads=[(;inputs=()),(;inputs=(("x",2),)),(;inputs=(("x",2),))]
    bad=T.generation_question([[1,2],[1,3]],[3,0,0];reads)
    r=T.execute_generator(T.build_generator([alternative]),bad)
    @test r.refused>0 && r.selected==[2,3] && r.selected==cheapest_independent(bad)
    # The cheapest remaining port alone might miss another obligation.
    @test T.execute_generator(inline,bad).selected==[2,3]
    @test T.execute_generator(inline,bad;limit=1).status=="work_limit"
    programs=[inline,T.build_generator([alternative,T.generator_rule(1,Int[]),close]),
              T.build_generator([T.generator_rule(2,Int[]),T.conclusion_rule(1,[15]),T.conclusion_rule(6,[9,16])])]
    choices=[[i for i in 1:3 if !iszero(mask & (1<<(i-1)))] for mask in 1:7]
    done=0
    for subset in 1:127
        rows=[choices[i] for i in 1:7 if !iszero(subset & (1<<(i-1)))]
        for costs in ([0,0,0],[1,1,2],[2,1,1],[3,1,0]), binding in ((),reads)
            task=T.generation_question(rows,costs;reads=binding)
            result=cheapest_independent(task)
            for p in programs
                trial=T.execute_generator(p,task)
                @test trial.selected==result && T.execute_generator(p,task;trace=false).selected==result
                @test all(f->isempty(f.remaining)==hasproperty(f,:conclusion),trial.forks)
                done+=1
            end
        end
    end
    @test done==3048
    # The approved first edit changes the actual binder search for its successor.
    train=edit_training(parent)
    learned=T.derive_generator_edit(parent,train)
    verified=edit_training(parent;offset=4,tag="v")
    book=T.VerifiedGenerationLineage()
    first=T.admit_generator_edit!(book,parent,learned.proposal,train,verified)
    @test first.status===:verified
    current=T.eligible_generator(book,"next",8)
    @test current.program==learned.child && current.epoch==1
    function observations(order,tag)
        cases=([[1]],[[1,2,3]],[[1],[2]],[[1,2],[1,2,3]])
        [T.generation_example(current.program,T.generation_question(r,ones(Int,3)),"$tag$i",order+i)
            for (i,r) in pairs(cases)]
    end
    fresh=observations(8,"n")
    held=observations(12,"h")
    @test T.derive_generator_edit(current.program,fresh).status===:no_improvement
    second=T.derive_generator_edit(current.program,fresh;language=:open)
    @test second.status===:candidate && last(second.child.nodes[1:end-1]).op=="close"
    @test second.proposal.selection.plan==current.program.definition
    @test second.proposal.selection.attempt.removed>0
    @test second.proposal.edit.history[1].plan==current.program.definition
    @test all(e->e.delta.complete,second.comparison.changes)
    grant=T.admit_generator_edit!(book,current.program,second.proposal,fresh,held;prior=current.proof)
    @test grant.status===:verified
    @test T.eligible_generator(book,"later",17).program==second.child
    @test T.eligible_generator(book,"later",17;masked=[current.program.definition]).epoch==0
    @test T.eligible_generator(book,"later",17;invalid=["h1"]).epoch==1
    @test T.derive_generator_edit(current.program,fresh;limit=1,language=:open).status===:work_limit
    @test_throws ErrorException T.derive_generator_edit(parent,train;language=:other)
    broken=deepcopy(second.proposal)
    empty!(broken.selection.obligations)
    @test_throws ErrorException T.validate_generation_edit(current.program,broken,fresh,held;previous=first.grant)
    if haskey(ENV,"TDDE_CONCLUSION")
        T.atomic_json(ENV["TDDE_CONCLUSION"],(;parent,train,verified,learned,first,fresh,held,second,grant))
    end
end

@testset "同一次搜索只复用临时列，兄弟分支逐项重新计价" begin
    T=TddESCat
    q=(;rows=[[1,2,4],[2,3],[1,3],[3,4]],costs=[2,0,1,1],
       resources=[[1,65],[2,125],[1,2],[65,125]],prices=mod.(collect(1:125),7))
    before=deepcopy(q)
    buffer=T.GenerationScratch(length(q.costs))
    for selected in (BitSet([1]),BitSet([2]),BitSet(),BitSet([3]),BitSet([1,4]),BitSet())
        missing=[BitSet(r) for r in q.rows if isdisjoint(r,selected)]
        isempty(missing) && continue
        pivot=argmin(length,missing)
        paid=Set(j for i in selected for j in q.resources[i])
        ctx=T.generation_context(q,selected,missing,pivot,buffer)
        @test ctx.paid===buffer.paid && ctx.degree===buffer.degree
        @test ctx.reuse===buffer.reuse && ctx.quote_cost===buffer.quote_cost
        @test ctx.paid==paid
        for i in eachindex(q.costs)
            @test ctx.degree[i]==count(r->i in r,missing)
            prices=i in pivot ? q.resources[i] : Int[]
            @test ctx.quote_cost[i]==q.costs[i]+sum(q.prices[setdiff(prices,paid)])
            @test ctx.reuse[i]==sum(q.prices[intersect(prices,paid)])
        end
    end
    @test q==before
    for selector in 1:7
        program=T.build_generator([T.generator_rule(selector,[7]),T.conclusion_rule(1,[-15,16])])
        traced=T.execute_generator(program,q)
        @test traced.selected==cheapest_independent(q)
        @test T.execute_generator(program,q;trace=false)==merge(traced,(;forks=NamedTuple[]))
        @test T.execute_generator(program,q)==traced
    end
end
