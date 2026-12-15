using TddESCat,Test

@testset "三端口二值环、读数成本和删约束证明穷举" begin
    T=TddESCat
    tuples=vec(collect(Iterators.product(0:1,0:1)))
    allowed(k)=[v for (j,v) in enumerate(tuples) if !iszero(k & 1<<(j-1))]
    reads=[(;values=[0,0,1],cost=1),(;values=[0,1,1],cost=1),(;values=[0,1,0],cost=3)]
    cost(selected)=sum(j->reads[j].cost,selected;init=0)
    supports(x,t)=Tuple(x[i] for i in t.ports) in t.allowed
    # Independent exhaustive oracle over all 15 nonempty binary relations
    # at each edge, every set of reads and every assignment. No solver calls.
    function valid(x,k,tables)
        return all(t->supports(x,t),tables) &&
            all(x[i]==x[j] || any(h->h.values[i]!=h.values[j],reads[k]) for i=1:3,j=1:3)
    end
    for a in 1:15,b in 1:15,c in 1:15
        tables=[(;ports=(1,2),allowed=allowed(a)),(;ports=(2,3),allowed=allowed(b)),(;ports=(3,1),allowed=allowed(c))]
        best=nothing
        for selected in 0:7
            k=[j for j=1:3 if !iszero(selected & 1<<(j-1))]
            if any(x->valid(x,k,tables),Iterators.product(0:1,0:1,0:1))
                best=isnothing(best) ? cost(k) : min(best,cost(k))
            end
        end
        r=T.discover_section(fill([0,1],3),tables;summaries=[1,1,1],reads)
        @test isnothing(best) ? r.status==:fixed_conflict :
            r.status==:solved && valid(r.assignment,r.selected,tables) && cost(r.selected)==best
        for round in r.rounds,d in round.deletion
            @test all((k==d.omitted)!=supports(d.assignment,t) for (k,t) in pairs(round.core))
        end
    end
end
