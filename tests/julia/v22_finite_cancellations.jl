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
    budget=packet.answer.certificate.charged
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
