# Exhaustive independent reference on the finite languages of sections
# 39-43 and 46-47. No puzzle name or solution table enters the learner.
module ReadRoutingAudit
using Test
import TddESCat as T

function oracle(keys,labels)
    result=0
    for i in eachindex(keys)
        for j in eachindex(keys)
            if keys[i]==keys[j] && labels[i]!=labels[j]
                result+=1
                break
            end
        end
    end
    return result
end

function enumerate_max(known,labels,domain)
    keys=[first.(known);zeros(Int,length(labels))]
    ys=[last.(known);labels]
    best=0
    for code in 0:length(domain)^length(labels)-1
        value=code
        for i in length(known)+1:length(keys)
            value,j=divrem(value,length(domain))
            keys[i]=domain[j+1]
        end
        best=max(best,oracle(keys,ys))
    end
    witness=T.reread_maximum(known,labels,domain)
    witness.maximum==best && all(in(domain),witness.completion) &&
        oracle([first.(known);witness.completion],ys)==best || error("Incorrect certificate $known $labels")
    return best
end

function original()
    ring=[1,10,15,2,1,1,9,9,10,15,2,10,9,15,2,11,15,9,10,2]
    domain=unique(ring)
    n=length(ring)
    table=[[ring[mod1(i+j*d,n)] for j in 0:n-1] for d in (1,-1) for i in 1:n]
    calls=NamedTuple[]
    heldout=NamedTuple[]
    total=hidden=accessed=swaps=tightened=changes=0
    for left in 1:n,right in left+1:n
        bins=Dict{Tuple{Int,Int},Vector{Vector{Int}}}()
        for r in table
            push!(get!(Vector{Vector{Int}},bins,(r[left],r[right])),r)
        end
        for rows in values(bins)
            length(rows)>=3 || continue
            for target in 1:n
                target in (left,right) && continue
                conflicts=[(a,b) for (i,a) in enumerate(rows) for b in @view(rows[i+1:end]) if a[target]!=b[target]]
                isempty(conflicts) && continue
                other=setdiff(1:n,[left,right,target])
                any(i->all(p->p[1][i]!=p[2][i],conflicts),other) && continue
                for (index,i) in enumerate(other),j in @view(other[index+1:end])
                    all(p->p[1][i]!=p[2][i] || p[1][j]!=p[2][j],conflicts) || continue
                    call=T.observe_reads([a[i] for a in rows],[a[target] for a in rows],k->rows[k][j])
                    push!(left<=5 ? calls : heldout,call)
                    paid=count(call.paid)
                    @assert paid==oracle(call.first,call.targets)
                    known=Tuple{Int,Int}[(k,t) for (k,t) in zip(call.secondaries,call.targets) if !isnothing(k)]
                    labels=call.targets[.!call.paid]
                    best=enumerate_max(known,labels,domain)
                    plan=T.reread_plan(known,length(labels),paid)
                    decision=T.reread_decision(i->labels[i],plan)
                    @assert decision.swap==(best<paid)
                    total+=length(domain)^length(labels)
                    hidden+=length(labels)
                    accessed+=length(decision.accessed)
                    swaps+=decision.swap
                    tightened+=plan.upper>best
                    changes+=(plan.upper<paid)!=decision.swap
                end
            end
        end
    end
    @test (length(calls),length(heldout),total,hidden,accessed,swaps,tightened,changes)==
        (1990,1990,7336080,11320,300,620,20,0)
    @test isempty(T.learn_read_relation(calls;peers=false).minimal)
    model=T.learn_read_relation(calls)
    @test T.certified_collision(model)
    @test model.continued==10271
    # Score actual decisions, including explicit stops.
    rule=only(model.minimal)
    function predicts(c,i)
        any(j->i!=j && (T.comparison_bits((c.first[i],c.targets[i],c.first[j],c.targets[j])) &
            rule.mask) in rule.allowed,eachindex(c.first))
    end
    @test all(c->all(i->predicts(c,i)==c.paid[i],eachindex(c.first)),heldout)
    @test sum(c->length(c.first),heldout)==15920
    @test T.learn_read_relation([(;first=reverse(c.first).+11,targets=reverse(c.targets).+11,paid=reverse(c.paid))
        for c in reverse(calls)]).minimal==model.minimal
    println((;total,hidden,accessed,swaps,tightened,changes,model))
end

function small()
    tables=completions=0
    for n in 1:6,code in 0:6^n-1
        known=Tuple{Int,Int}[]
        labels=Int[]
        for digit in digits(code;base=6,pad=n)
            digit<4 ? push!(known,divrem(digit,2)) : push!(labels,digit%2)
        end
        enumerate_max(known,labels,0:1)
        completions+=2^length(labels)
        tables+=1
    end
    @test (tables,completions)==(55986,299592)
    println((;tables,completions))
end

function masked()
    known=Tuple{Int,Int}[]
    contexts=cases=completions=yes=no=split=0
    function recurse(start)
        for holes in 0:7-length(known)
            length(unique(last.(known)))>=2 || continue
            contexts+=1
            maxima=[enumerate_max(known,digits(bits;base=2,pad=holes),0:2) for bits in 0:2^holes-1]
            cases+=length(maxima)
            completions+=length(maxima)*3^holes
            for paid in 1:length(known)+holes
                plan=T.reread_plan(known,holes,paid)
                for n in 0:holes,prefix in 0:2^n-1
                    values=unique((@view maxima[prefix+1:2^n:end]).<paid)
                    v=T.reread_verdict(plan,digits(prefix;base=2,pad=n))
                    @assert isequal(v,length(values)==1 ? only(values) : nothing)
                    yes+=v===true
                    no+=v===false
                    split+=isnothing(v)
                end
            end
        end
        length(known)==7 && return
        for i in start:5
            push!(known,divrem(i,2))
            recurse(i)
            pop!(known)
        end
    end
    recurse(0)
    @test (contexts,cases,completions,yes,no,split)==(2780,6531,177415,8952,54117,3510)
    println((;contexts,cases,completions,yes,no,split))
end

function method_contrast()
    rows=NTuple{6,Int}[]
    function expand(prefix)
        length(prefix)==6 && return push!(rows,Tuple(prefix))
        for i in 0:maximum(prefix;init=-1)+1
            expand([prefix;i])
        end
    end
    expand(Int[])
    for mode in 1:3
        yes,no=Int[],Int[]
        for row in rows
            a,b,c=(row[i]==row[i+3] for i in 1:3)
            mode==3 && a!=b && continue
            push!((mode!=1 || a) && b && !c ? yes : no,T.comparison_bits(row))
        end
        exact=Int[]
        for mask in 0:2^15-1
            blocked=Set(n & mask for n in no)
            any(p->(p & mask) in blocked,yes) && continue
            any(i->(i & mask)==i,exact) || push!(exact,mask)
        end
        groups=[[p] for p in yes]
        old=T.minimal_witness_relations(groups,no;reuse=false)
        result=T.minimal_witness_relations(groups,no)
        restored=T.minimal_witness_relations(groups,no;reuse=false)
        @test old==restored && result.minimal==old.minimal && result.proof.branches==old.proof.branches
        @test result.inspected+result.proof.probes<old.inspected && result.proof.reused>0
        for branch in result.proof.branches
            @test all(n->n in no,branch.against)
            @test reduce(|,xor.(groups[branch.group],branch.against);init=0)==branch.split
            @test branch.split & branch.mask==0
        end
        @test [p.mask for p in result.minimal]==exact
        @test result.checks <= 4
        @test length(exact)==(mode==3 ? 2 : 1)
        println((;mode,exact,result.checks,result.inspected,result.proof.reused,result.proof.second,result.proof.probes,prior=old.inspected))
    end
end

@testset "无先验关系、达界补全与停止前缀" begin
    original()
    small()
    masked()
    method_contrast()
end
end
