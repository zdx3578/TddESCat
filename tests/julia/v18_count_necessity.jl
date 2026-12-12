using Test
using TddESCat

@testset "计数摘要覆盖稳定划分中的全部区别" begin
    # Each digit is an absent row or a symbolic witness. Deletions and proof
    # replacements separate all different states in these finite domains.
    for width in 1:3
        certificate=TddESCat.count_support_certificate(width)
        proof=certificate.necessity
        states=sort(vec(collect(Iterators.product(ntuple(_->0:2,width)...))))
        function summaries(state)
            live=filter(!iszero,state)
            return (!isempty(live),length(live),Set(live),state)
        end
        obligations=NamedTuple[]
        for i in eachindex(states), j in i+1:length(states)
            a,b=states[i],states[j]
            left,right=summaries(a),summaries(b)
            columns=findall(k->left[k]!=right[k],1:4)
            push!(obligations,(source=(a,b),columns=columns))
        end
        @test proof.status==:covered
        @test proof.requirements==length(obligations)==binomial(3^width,2)
        @test proof.digest==TddESCat.semantic_hash(obligations)
        @test all(r->!isdisjoint(proof.selected,r.columns),obligations)
        @test proof.selected==[width==1 ? 3 : 4]
        @test certificate.selected==certificate.candidates[only(proof.selected)].candidate
        for evidence in proof.deletion
            obligation=only(r for r in obligations if r.source==evidence.source)
            @test intersect(obligation.columns,proof.selected)==[evidence.column]
        end
    end
end

@testset "批量更新保留先前见证并与全量支持一致" begin
    groups=(0,)
    distinct=(1,)
    domain=(rows=Dict((0,)=>"g"),)
    rows(s)=(rows=Dict{Tuple,String}((0,0,i)=>string(x) for (i,x) in pairs(s) if x!=0),)
    rebuild(s)=(rows=rows(s).rows,grouped=TddESCat.complete_count_support(rows(s),domain,groups,distinct))
    states=vec(collect(Iterators.product(0:2,0:2)))
    for a in states,b in states
        old=rebuild(a)
        old_digest=TddESCat.count_support_digest(old)
        private=(rows=copy(old.rows),grouped=copy(old.grouped))
        previous=(rows=private.rows,contains=row->haskey(private.rows,row))
        edits=TddESCat.count_input_edits(previous,rows(b))
        change=TddESCat.apply_count_support_edits!(private,edits,domain,groups,distinct)
        @test TddESCat.count_support_digest(private)==TddESCat.count_support_digest(rebuild(b))
        @test TddESCat.count_support_digest(old)==old_digest
        @test change.appeared-change.disappeared==Int(any(!iszero,b))-Int(any(!iszero,a))
    end
end

@testset "交替查询的有限工作区按实例匹配" begin
    # Symbolic keys exercise the bounded lookup only. No operations are run.
    function advance(last,key,rows=1)
        history=TddESCat.count_instance_history(last,key,:scope)
        return (instance=key,row_count=rows,operation=key,capture=:scope,history=history)
    end
    a=advance(nothing,:a)
    b=advance(a,:b)
    @test TddESCat.count_predecessor(b,:a).operation==:a
    @test isnothing(TddESCat.count_predecessor(b,:c))
    @test isempty(TddESCat.count_instance_history(b,:c,:another_scope))
    @test isempty(advance(advance(nothing,:big,4097),:small).history)
    recent=foldl(advance,(:c,:d,:e,:f);init=b)
    @test [r.instance for r in recent.history]==[:e,:d,:c]
    @test all(r->isempty(r.history),recent.history)
    @test isnothing(TddESCat.count_predecessor(recent,:b))
end
