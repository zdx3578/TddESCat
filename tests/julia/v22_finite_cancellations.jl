function recursive_transfer(;refine=true)
    h=D.MethodHistory(;refine)
    # Prescribed public outcomes, independent of the evaluated solver.
    entries=[([2,1,1,2,1],1),([1,2,1,1],2),([1,1,2,1,1,1],2),([2,1,1,1,2],1)]
    for (i,(values,amount)) in pairs(entries)
        p=D.freeze!(h,data(values);parent=string(i),epoch=i,
            roots=[string(i,"/",j) for j in eachindex(values)])
        receipt=D.receive!(h,p,last(data([sum(values),amount])),string(i,"/receipt");independent=true)
        @test receipt.first && receipt.outcome.correct
    end
    @test length(h.methods)==2
    first,second=h.methods
    if !refine
        @test second.program.passes==2 && isnothing(D.without_upgrade(second))
        return second
    end
    @test D.without_upgrade(second)==recursive_transfer(;refine=false)
    values=[1,1,2,1,1,2,1,1,1]
    args=(;parent="fresh",epoch=6,roots=string.("new/",eachindex(values)))
    base=D.propose(data(values);args...,method=first)
    packet=D.freeze!(h,data(values);args...)
    @test packet.used==second.seal && packet.usage.projection.minimum>2
    @test packet.usage.projection.examined==length(values)-1
    @test packet.usage.projection.faces>packet.usage.projection.layers
    @test packet.answer.state==base.answer.state=="solved"
    @test packet.answer.certificate.terms==base.answer.certificate.terms
    @test packet.answer.certificate.charged<base.answer.certificate.charged
    @test D.propose(data(values);args...,method=second,screened=true)==packet
    budget=packet.answer.certificate.charged
    for limit in (0,1,budget-1,budget,budget+1)
        attempt(screened)=D.propose(data(values);args...,method=second,budget=limit,screened)
        @test attempt(false)==attempt(true)
    end
    # A two-block witness shows that a nonzero projection count alone
    # does not justify running the extra arithmetic. Order by the total
    # count at the shortest admitted prefix, with both axes fixed.
    empty_gain=Tuple{Int,Int}[]
    for n in 3:7, a in 0:n
        blocks=data([a,n-a])
        scope=(;parent="case",epoch=7,roots=["x","y"])
        old=D.propose(blocks;scope...,method=first)
        plain=D.propose(blocks;scope...,method=second)
        @test D.propose(blocks;scope...,method=second,screened=true)==plain
        u=plain.usage.projection
        if u.combined>0 && u.layers==0 && old.answer==plain.answer
            push!(empty_gain,(a,n-a))
        end
    end
    @test (5,2) in empty_gain && all(c->sum(c)==7,empty_gain)
    trial(m,b)=D.propose(data(values);args...,method=m,budget=b).answer
    @test trial(first,budget).state=="pending"
    @test trial(second,budget).state=="solved"
    @test trial(second,budget-1).state=="pending"
    actual=last(data([sum(values),2]))
    @test D.propose(data(values);args...,method=second,invalid=[args.parent]).state=="withdrawn"
    for key in (packet.parent,packet.seal,packet.roots[1],second.record.baseline,first.seal)
        denied=D.settle(packet,actual,"last";invalid=[key])
        @test !denied.fresh && isnothing(denied.lesson)
    end
    @test D.receive!(h,packet,actual,"last";independent=true).outcome.correct
    push!(h.withdrawn,second.record.baseline)
    @test D.latest(h)==first
    push!(h.withdrawn,first.seal)
    @test isnothing(D.latest(h))
end

function verify_cancellations()
    @test D.radius_bound(D.constant(-1),[1])==typemax(Int)
    corner=(Int128(2),Int128(1),Int128(0))
    @test D.corner_value(D.slot(typemax(Int128),1),corner)===nothing
    @test D.corner_test(D.slot(typemax(Int128),1),D.constant(0),3,corner)===:expand
    plus(x,y)=D.constant(x).+D.slot(y,3)
    @test D.corner_test(plus(-1,4),plus(1,-3),3,corner)===:ordered
    @test D.corner_test(plus(-1,3),plus(2,-4),3,corner)===:scalar
    @test D.corner_test(plus(-2,3),plus(2,-4),3,corner)===:expand
    @test D.corner_test(plus(-1,3),plus(typemax(Int128),-4),3,corner)===:expand
    @test D.radius_bound((typemin(Int128),Int128(1),Int128(0),Int128(0)),[1])==typemax(Int)
    for n in 1:3, tags in Iterators.product(ntuple(_->D.OPERATORS,n)...)
        ops=collect(tags)
        code=D.recipes(ops)
        isnothing(code) && continue
        ids=Int[only(findall(==(op),D.OPERATORS)) for op in ops]
        for args in Iterators.product(ntuple(i->(ids[i]==1 ? 1 : 2):4,n)...)
            input=[0,1,2,4,5]
            ys=[Int(D.application(x,ids,args)) for x in input]
            rows=[D.region(code,x,y) for (x,y) in zip(input,ys)]
            for slot in eachindex(ids), left in 1:2, right in 1:2
                rule=(;slot,left,right)
                b=D.derived_bound(rule,rows,ids)
                screened=D.screened_bound(rule,rows,ids)
                @test all(k->screened[k]==b[k],keys(b))
                @test screened.expanded+screened.ordered+screened.scalar==b.combined
                @test b.minimum<=maximum(args)
                @test b.examined==length(input)-1 && b.combined<=b.examined
            end
            for radius in 1:4
                count=length(unique(findfirst(==(radius),candidate)
                    for candidate in Iterators.product(ntuple(i->(ids[i]==1 ? 1 : 2):radius,n)...)
                    if maximum(candidate)==radius))
                @test count==D.face_count(ids,radius)
            end
        end
    end
end

# A later correction on the same parent can have a different typed
# program. Do not count that parent's earlier prefix as another teacher.
function learner_obstruction(;typed)
    h=D.MethodHistory(;typed)
    steps=[("a",[2,1,1,2,1],1),("b",[1,2,1,1],2),("c",[1,1,2,1,1,1],2),
        ("d",[1,1,2,1,1],2),("d",[1,1,2,1,1,2,1,1,1],2)]
    reports=NamedTuple[]
    for (epoch,(parent,counts,amount)) in pairs(steps)
        roots=[string(parent,"/",i) for i in eachindex(counts)]
        packet=D.freeze!(h,data(counts);parent,roots,epoch)
        outcome=D.receive!(h,packet,last(data([sum(counts),amount])),
            string(parent,"/",length(counts)+1);independent=true)
        @test outcome.first && outcome.outcome.correct && !isnothing(outcome.outcome.lesson)
        push!(reports,outcome)
    end
    early=reports[4].outcome.lesson
    later=reports[5].outcome.lesson
    @test early.shape!=later.shape && !isdisjoint(early.roots,later.roots)
    @test isnothing(D.induce(early,later;ancestor=first(h.methods)))
    @test isempty(setdiff(early.roots,later.roots))
    if !typed
        @test length(h.methods)==1 && isnothing(last(reports).learned)
        return
    end
    @test length(h.methods)==2 && last(reports).learned==last(h.methods)
    @test !D.covers_lesson(h,early,later)
    @test D.covers_lesson(h,later,later)
    inactive=merge(later,(;usage=merge(later.usage,(;contracted=0))))
    @test !D.covers_lesson(h,inactive,later) && D.covers_lesson(h,later,inactive)
    @test !D.covers_lesson(h,merge(later,(;used="new-build")),later)
    method=last(h.methods)
    # A new occurrence in a teaching segment is ineligible for the
    # descendant. A prior method may still have its own licence.
    earlier=first(h.methods)
    @test D.predecessor(h,method)==earlier && isnothing(D.predecessor(h,earlier))
    extended=data([1,1,2,1,1,2,1,1,1,2])
    support=string.("d/",eachindex(extended))
    function try_issue(parent,roots;reconsider=true,withdrawn=String[])
        branch=deepcopy(h)
        branch.reconsider=reconsider
        union!(branch.withdrawn,withdrawn)
        D.freeze!(branch,extended;parent,roots,epoch=6)
    end
    held=try_issue("d",support;reconsider=false)
    chosen=try_issue("d",support)
    @test held.state=="overlap" && isnothing(held.used)
    @test chosen.used==earlier.seal && chosen.state=="bound"
    @test !in(method.seal,chosen.dependencies) && chosen.answer.edits==held.answer.edits
    @test try_issue("new",support).used==earlier.seal
    @test try_issue("a",support).state=="overlap"
    @test try_issue("new",[earlier.roots[1];support[2:end]]).state=="overlap"
    @test try_issue("d",support[2:end]).state=="missing"
    @test try_issue("d",fill("same",length(support))).state=="missing"
    @test try_issue("d",support;withdrawn=["d"]).state=="withdrawn"
    @test isnothing(try_issue("d",support;withdrawn=[earlier.seal]).used)
    @test allunique(method.parents) && allunique(method.roots)
    @test !in(early.issue,method.lineage) && later.issue in method.lineage
    values=[2,1,1,1,2]
    args=(;parent="new",roots=string.("new/",eachindex(values)),epoch=6)
    original=D.propose(data(values);args...,method=first(h.methods))
    packet=D.freeze!(h,data(values);args...)
    @test packet.answer.certificate.charged<original.answer.certificate.charged
    @test original.answer.certificate.terms==packet.answer.certificate.terms
    @test D.receive!(h,packet,last(data([sum(values),1])),"test";independent=true).outcome.correct
    push!(h.withdrawn,early.issue)
    @test D.latest(h)==method
    push!(h.withdrawn,later.issue)
    @test !D.covers_lesson(h,later,later)
    @test D.latest(h)==first(h.methods)
end
