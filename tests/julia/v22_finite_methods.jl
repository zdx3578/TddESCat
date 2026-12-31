module FiniteMethodTests
using Test,TddESCat
const T=TddESCat
const D=T.FactorUses.FiniteDiscovery

function data(sizes;start=(0,0),values=(1,3),step=(1,0))
    n=0
    blocks=Vector{D.Edit}[]
    for size in sizes
        push!(blocks,[(start[1]+i*step[1],start[2]+i*step[2],values...) for i in n:n+size-1])
        n+=size
    end
    blocks
end

include("v22_finite_cancellations.jl")

function fixtures()
    samples=NamedTuple[]
    frame=ones(UInt8,1,70)
    function ask(counts,ordinal;method=nothing,invalid=String[],budget=65536)
        parent=string("parent/",ordinal)
        roots=[string(parent,"/",i) for i in eachindex(counts)]
        blocks=data(counts)
        epoch=ordinal
        trial=D.propose(blocks;parent,roots,epoch,method,invalid,budget,frame)
        ordinary=D.rebuild(blocks;frame,budget)
        receipt=D.settle(trial,ordinary.edits,string(parent,"/settled");invalid)
        push!(samples,(;counts,ordinal,method,invalid,budget,trial,ordinary,receipt))
        @test ordinary.state==trial.answer.state
        @test ordinary.edits==trial.answer.edits
        @test merge(trial.answer.certificate,(;charged=ordinary.certificate.charged,
            checks=ordinary.certificate.checks))==ordinary.certificate
        @test trial.answer.certificate.charged<=ordinary.certificate.charged
        @test !trial.authority && !receipt.authority
        last(samples)
    end
    a=ask([2,1,1,2,1],1)
    b=ask([1,2,1,1],2)
    first=a.receipt.lesson
    second=b.receipt.lesson
    @test D.induce(first,first)===nothing && D.induce(second,first)===nothing
    @test D.induce(first,second;invalid=[first.roots[1]])===nothing
    @test D.induce(first,second;invalid=[first.issue])===nothing
    @test D.induce(first,second;invalid=[second.parent])===nothing
    @test D.induce(first,ask(a.counts,3).receipt.lesson)===nothing
    @test D.settle(a.trial,D.Edit[],"wrong").lesson===nothing
    @test D.settle(a.trial,a.trial.answer.edits,first.roots[1]).lesson===nothing
    @test_throws ErrorException D.settle(merge(a.trial,(;epoch=5)),a.trial.answer.edits,"after")
    method=D.induce(first,second)
    @test method.program.word==["times","plus","quotient"]
    @test !hasproperty(method.program,:args) && !hasproperty(method.program,:colors)
    @test all(!iszero,first.drops) && all(!iszero,second.drops)
    c=ask([1,1,2,1,1,1],4;method)
    d=ask([2,1,1,1,2],5;method)
    @test c.trial.usage.contracted>0 && d.trial.usage.contracted>0
    @test c.trial.answer.certificate.charged<c.ordinary.certificate.charged
    @test c.receipt.lesson.args==[5,1,4] && d.receipt.lesson.args==[5,3,4]
    blocks=data(c.counts)
    budget=c.trial.answer.certificate.charged
    @test D.rebuild(blocks;frame,budget).state=="pending"
    @test D.propose(blocks;parent=c.trial.parent,roots=c.trial.roots,
        epoch=4,method,budget,frame).answer.state=="solved"
    @test D.propose(blocks;parent=c.trial.parent,roots=c.trial.roots,
        epoch=4,method,budget=budget-1,frame).answer.state=="pending"
    @test D.propose(blocks;parent=c.trial.parent,roots=c.trial.roots,
        epoch=2,method,frame).state=="order"
    @test D.propose(blocks;parent=first.parent,roots=c.trial.roots,
        epoch=4,method,frame).state=="overlap"
    alien=copy(c.trial.roots)
    alien[1]=first.roots[1]
    @test D.propose(blocks;parent=c.trial.parent,roots=alien,epoch=4,method,frame).state=="overlap"
    @test D.propose(blocks;parent=c.trial.parent,roots=Int[],epoch=4,method,frame).state=="missing"
    @test D.propose(blocks;parent=c.trial.parent,roots=c.trial.roots,method,frame).state=="missing"
    @test_throws ErrorException D.induce(merge(first,(;parent="substitution")),second)
    revoked=ask(c.counts,6;method,invalid=[method.roots[1]])
    @test revoked.trial.state=="withdrawn" && revoked.trial.answer==revoked.ordinary
    child=D.induce(c.receipt.lesson,d.receipt.lesson;ancestor=method)
    @test child.program.passes==2 && method.seal in child.lineage
    @test D.induce(c.receipt.lesson,d.receipt.lesson)===nothing
    @test D.induce(c.receipt.lesson,d.receipt.lesson;ancestor=method,invalid=[method.seal])===nothing
    @test ask([1,2,1,1,1,2,1],7;method=child,invalid=[first.roots[1]]).trial.state=="withdrawn"
    @test ask([1,2,1,1,1,2,1],8;method=child,invalid=[method.seal]).trial.state=="withdrawn"
    @test ask([1,2,1,1,1,2,1],9;method=child).trial.state=="bound"
    enhanced=D.upgrade(child,c.receipt.lesson,d.receipt.lesson,c.counts,d.counts)
    @test enhanced.program.eliminate==(;slot=3,left=2,right=1)
    @test D.without_upgrade(enhanced)==child && child.seal in enhanced.lineage
    @test_throws ErrorException D.upgrade(child,c.receipt.lesson,d.receipt.lesson,reverse(c.counts),d.counts)
    @test_throws ArgumentError D.upgrade(child,first,d.receipt.lesson,c.counts,d.counts)
    for token in (child.seal,first.issue,method.seal)
        @test ask([1,1,2,1,1,2,1,1,1],length(samples)+1;method=enhanced,
            invalid=[token]).trial.state=="withdrawn"
    end
    for n in 3:6, a in 1:4, b in 1:4, phase in 0:b-1
        counts=diff([(a*i+phase)÷b for i in 0:n])
        ask(counts,length(samples)+1;method=iseven(length(samples)) ? method : child)
        ask(counts,length(samples)+1;method=enhanced)
    end
    samples
end


function chronology()
    history=D.MethodHistory()
    first=data([2,1,1,2,1])
    next=data([1,2,1,1])
    left=D.freeze!(history,first;epoch=1,parent="a",roots=string.(1:5))
    @test_throws ErrorException D.freeze!(history,next;epoch=2,parent="b",roots=string.(6:9))
    @test D.receive!(history,left,left.answer.edits,"A";independent=true).first
    @test_throws ErrorException D.receive!(history,left,left.answer.edits,"A";independent=true)
    @test_throws ErrorException D.freeze!(history,next;epoch=1,parent="b",roots=string.(6:9))
    repeated=D.freeze!(history,next;epoch=2,parent="b",roots=string.(6:9))
    @test !D.receive!(history,repeated,repeated.answer.edits,"A";independent=true).first
    @test isnothing(D.latest(history))
    right=D.freeze!(history,next;epoch=3,parent="b",roots=string.(6:9))
    receipt=D.receive!(history,right,right.answer.edits,"B";independent=true)
    @test !isnothing(receipt.learned) && D.latest(history)==receipt.learned
    extra=data([1,1,2,1,1,1])
    third=D.freeze!(history,extra;epoch=4,parent="c",roots=string.(10:15))
    @test third.used==receipt.learned.seal && third.usage.calls>0
    push!(history.withdrawn,"A")
    @test isnothing(D.latest(history))
    @test !D.receive!(history,third,third.answer.edits,"C";independent=true).first
    @test length(history.lessons)==2
end

function verify_regions()
    checked=0
    for n in 1:3, ops in Iterators.product(ntuple(_->D.OPERATORS,n)...)
        code=D.recipes(collect(ops))
        isnothing(code) && continue
        ids=Int[only(findall(==(op),D.OPERATORS)) for op in ops]
        for x in 0:5, y in 0:9, args in Iterators.product(ntuple(_->1:4,n)...)
            region=D.region(code,x,y)
            lower=ones(Int,n)
            upper=fill(4,n)
            feasible=all(r->D.restrict!(lower,upper,r),region)
            value=D.application(x,ids,args)
            exact=all(r->r[1]+sum(r[i+1]*args[i] for i in 1:n)>=0,region)
            @test exact==(value==y)
            if exact
                @test feasible && all(i->lower[i]<=args[i]<=upper[i],1:n)
            end
            checked+=1
        end
    end
    @test checked>10000
end

@testset "从独立纠错记录生成验证条件，新父重绑与删法对照" begin
    samples=fixtures()
    chronology()
    verify_regions()
    verify_cancellations()
    recursive_transfer()
    learner_obstruction(;typed=false)
    learner_obstruction(;typed=true)
    if !isempty(ARGS)
        open(only(ARGS),"w") do io
            for row in samples
                println(io,T.JSON.json(row))
            end
        end
    end
end
end
