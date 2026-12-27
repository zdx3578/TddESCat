using Test, Random
include(joinpath(@__DIR__,"../bench/v22_gain_receipt.jl"))
@testset "按协议恢复增益和全部原定义，独立核对实际回复" begin
    q=(;groups=[1,1,2],answers=[1,2,1],columns=[[1,2,1],[1,1,2]],origins=[1,2,1])
    head=[1,0,2,0,9,0]
    legacy=[head;1;1;3]
    paid=[head;2;0;0;1;1]
    @test capture_gain_revision(q,0,legacy)==[2,6,1,1,3]
    @test capture_gain_revision(q,4,paid)==[2,6,1,1,3]
    @test capture_gain_revision(q,12,[paid[1:9];1;paid[10:end]])==[2,6,1,1,3]
    @test capture_gain_transport(q,1,[1,3])==[2,6,1,1,3]
    @test_throws ErrorException capture_gain_revision(q,12,[paid[1:9];3;paid[10:end]])
    @test_throws ErrorException capture_gain_transport(q,2,[1,3])
    @test_throws ErrorException capture_gain_transport(q,1,[1])
    @test capture_gain_revision(merge(q,(;origins=[2,1,1])),7,paid)==[2,6,1,2,3]
    for (flags,row) in ((4,legacy),(0,paid),(4,paid[1:end-1]),(4,[paid;1]),
                        (4,[paid[1:10];2]),(4,[paid[1:9];2;1]),(0,legacy[1:end-1]))
        @test_throws ErrorException capture_gain_revision(q,flags,row)
    end
end
include(joinpath(@__DIR__,"../../julia/TddESCat/src/AdjacentEffects.jl"))
const Effects=AdjacentEffects
include(joinpath(@__DIR__,"../bench/v22_test_kernel.jl"))
with_test_kernel(only(ARGS)) do worker
    @testset "消费已核验的生成方法" begin
        rng=MersenneTwister(222)
        learning=Effects.QuotientLearning(worker)
        for n in 2:32, trial in 1:6
            group=rand(rng,1:5,n)
            group[2]=group[1]
            answer=rand(rng,1:4,n)
            answer[1:2]=[1,2]
            cols=[rand(rng,0:5,n) for i in 1:trial]
            for col in cols
                col[1:2]=[0,3]
            end
            push!(cols,7 .-first(cols))
            expected=[count(group[i]==group[j] && answer[i]!=answer[j] && col[i]!=col[j]
                            for i in 1:n for j in 1:i-1) for col in cols]
            top=findall(==(maximum(expected)),expected)
            @test Effects.separating_reads(learning,group,cols,answer)==top
            @test Effects.separating_reads(nothing,group,cols,answer)==top
        end
        @test Effects.separating_reads(learning,fill(1,12),[1:12,mod.(1:12,2),12:-1:1],1:12)==[1,3]
        @test learning.counts[:gain_requests]==learning.counts[:gain_schedule_requests]>0
        @test learning.counts[:gain_restricted_uses]>0
        @test learning.counts[:gain_restricted_histograms]>0
        @test learning.counts[:gain_reused_columns]>0
        @test learning.counts[:gain_guard_visits]>0
        @test learning.counts[:gain_nodes_built]<learning.counts[:gain_nodes_planned]
        @test learning.counts[:gain_nodes_built]+learning.counts[:gain_restricted_histograms]==
            learning.counts[:gain_histograms]
        @test learning.counts[:gain_pair_uses]>0
        @test learning.counts[:gain_pair_fallbacks]>0
        @test learning.counts[:gain_pair_uses]+learning.counts[:gain_pair_fallbacks]+
            learning.counts[:gain_restricted_uses]==learning.counts[:gain_requests]
        @test learning.counts[:gain_pair_rows]>learning.counts[:gain_requests]
        @test learning.counts[:gain_pair_tests]>=learning.counts[:gain_pair_uses]
        @test learning.counts[:gain_pair_comparisons]>0
        @test learning.counts[:gain_row_visits]>0
        @test learning.counts[:gain_definitions]>learning.counts[:gain_partitions]
        @test learning.counts[:gain_histograms]<4*learning.counts[:gain_definitions]
        @test_throws ArgumentError Effects.separating_reads(learning,[1],[[1,2]],[1])
        @test_throws ArgumentError Effects.separating_reads(learning,[1],[[1]],Int[])
        println(learning.counts)
    end
    @testset "反例增益按真实来源增删、拆分别名和重绑" begin
        k=Effects.QuotientLearning(worker)
        scope=(UInt(914),:screen,:absolute,1)
        function rank(rows;zone=scope)
            g=[r.g for r in rows];a=[r.a for r in rows]
            columns=[[r.v[i] for r in rows] for i in eachindex(first(rows).v)]
            reference=[sum(g[j]==g[i] && a[i]!=a[j] && col[i]!=col[j] for i in eachindex(a) for j in 1:i-1) for col in columns]
            expected=findall(==(maximum(reference)),reference)
            @test Effects.separating_reads(k,g,columns,a;scope=zone,samples=rows)==expected
            @test Effects.separating_reads(nothing,g,columns,a)==expected
        end
        row(i,g,a,v)=(;before="b$i",event="e$i",g,a,v)
        data=[row(1,1,2,(1,3,7)),row(2,1,4,(2,4,8)),row(3,1,2,(1,3,6))]
        rank(data)
        rank(data)
        @test k.counts[:gain_revision_reused_columns]==2
        push!(data,row(4,1,4,(2,3,9)))
        rank(data)
        @test k.counts[:gain_revision_reused_columns]==4 # two previous columns, one new
        push!(data,row(5,2,2,(1,3,7)))
        rank(data)
        rank(data[1:end-1])
        @test k.counts[:gain_revision_removed]==0
        @test k.counts[:gain_revision_carried]==1
        @test length(worker.gain_windows[scope].events)==4
        rank(data)
        rank(data[[1,2,4,5]])
        rank(data)
        corrected=copy(data);corrected[3]=row(3,1,4,(1,3,6))
        rank(corrected)
        rank(data)
        reordered=[merge(x,(;v=(x.v[3],x.v[1],x.v[2],x.v[2]))) for x in data]
        rank(reordered)
        rank([merge(x,(;v=(x.v...,i))) for (i,x) in enumerate(reordered)])
        rank(data)
        # Same observation, another witness. Rebuild the affected suffix.
        rev=k.counts[:gain_revision_removed]
        replaced=copy(data); replaced[3]=merge(replaced[3],(;before="s"))
        rank(replaced)
        @test k.counts[:gain_revision_removed]>rev
        rank(data;zone=(UInt(914),:click,:absolute,1))
        @test_throws ArgumentError Effects.separating_reads(k,[1,1,1],[[1,2,2],[1,2,3]],[2,3,4];
            scope,samples=[data[1],data[1],data[2]])
        # The active process can discard every index while retaining its
        # evidence. A full overwrite must not inherit an old column.
        empty!(worker.gain_windows)
        rank(data)
        rng=MersenneTwister(44147)
        for j in 6:41
            push!(data,row(j,rand(rng,1:4),rand(rng,2:5),Tuple(rand(rng,1:6,3))))
            rank(data)
            x=rand(rng,3:length(data))
            rank(data[setdiff(eachindex(data),x:x)])
            rank(data)
        end
        @test k.counts[:gain_revision_prefixes]>100
        @test k.counts[:gain_revision_full]>k.counts[:gain_revision_added]
        @test k.counts[:gain_revision_removed]>0
        k2=Effects.QuotientLearning(worker)
        probe=(UInt(914),:demand,:absolute,1)
        run(rows)=Effects.separating_reads(k2,[s.g for s in rows],[[s.v[i] for s in rows] for i in 1:3],
            [s.a for s in rows];scope=probe,samples=rows)
        stable=[row(1,1,1,(1,1,1)),row(2,1,2,(2,1,2)),row(3,2,1,(1,2,1)),row(4,2,1,(2,2,2))]
        @test run(stable)==[1,3]
        @test k2.counts[:gain_revision_deferred]==4
        @test k2.counts[:gain_revision_positions]==1 && k2.counts[:gain_ties]==2
        push!(stable,row(5,2,1,(3,1,3)))
        @test run(stable)==[1,3]
        @test k2.counts[:gain_revision_deferred]==4
        @test k2.counts[:gain_revision_carried]==1 && k2.counts[:gain_extension_suffix]==1
        @test length(worker.gain_windows[probe].events)==4
        @test run([stable;row(6,2,2,(3,1,3))])==[1,3]
        @test k2.counts[:gain_revision_restored]==4
        @test length(worker.gain_windows[probe].events)==6
        @test run([stable[1:3];row(7,3,1,(1,1,1))])==[1,3]
        @test run([stable[1:3];row(8,2,2,(2,1,2))])==[1,3]
        @test k2.counts[:gain_revision_unmaterialized]==2
        @test k2.counts[:gain_row_visits]==2*(k2.counts[:gain_revision_added]+
            k2.counts[:gain_revision_removed]-k2.counts[:gain_revision_deferred]+
            k2.counts[:gain_revision_restored]-k2.counts[:gain_revision_unmaterialized])
        # Exercise the old protocol too. Only rows actually present in
        # that native slot may be charged on retraction and reactivation.
        k3=Effects.QuotientLearning(worker)
        function force(rows,tag)
            cols=[Effects.quotient_codes([x.v[i] for x in rows]) for i in eachindex(first(rows).v)]
            distinct=unique(cols)
            origins=Int[findfirst(==(v),distinct) for v in cols]
            Effects.gain_revision!(k3,(UInt(915),tag,:absolute,1),rows,Effects.quotient_codes([x.g for x in rows]),
                Effects.quotient_codes([x.a for x in rows]),distinct,origins;transport=false)
        end
        force(data[1:5],:deletion)
        force(data[1:4],:deletion)
        @test k3.counts[:gain_revision_removed]==4
        k3=Effects.QuotientLearning(worker)
        @test force(stable[1:4],:baseline)==[1,3]
        @test force(stable,:baseline)==[1,3]
        @test k3.counts[:gain_revision_deferred]==6
        @test force([stable;row(6,2,2,(3,1,3))],:baseline)==[1,3]
        @test k3.counts[:gain_revision_restored]==6
        # A newly split alias is not a permutation. An identical extension
        # can be discharged again after a previously unpaid row is revoked.
        fresh=(UInt(916),:extension,:absolute,1)
        function probe_rank(rows)
            paid=worker.traffic[Effects.action_number("gain_select")][1]
            rank(rows;zone=fresh)
            worker.traffic[Effects.action_number("gain_select")][1]-paid
        end
        @test probe_rank(stable[1:4])==1
        held=worker.gain_windows[fresh]
        @test held.extension==1
        @test probe_rank(stable)==0
        renamed=[merge(x,(;v=(x.v[2],x.v[1],x.v[1]))) for x in stable]
        @test probe_rank(renamed)==0
        @test worker.gain_windows[fresh]===held && held.seen==[ -1,1,0,0]
        @test probe_rank([stable;row(6,2,2,(3,1,3))])==1
        @test length(worker.gain_windows[fresh].events)==6
        @test probe_rank(stable[1:4])==1
        @test probe_rank([stable[1:4];row(7,3,1,(1,1,1));row(8,3,2,(2,1,2))])==1
        @test probe_rank(stable[1:4])==1
        @test probe_rank([stable[1:4];row(5,2,1,(3,1,1))])==1
        @test probe_rank(stable[1:4])==1
        @test probe_rank([stable[1:4];row(5,1,1,(3,1,3))])==1
        # A surviving subset may carry the previous maximum only when a
        # current definition still realises it.
        prior_state=(;chosen=BitSet([2]))
        @test isnothing(Effects.gain_transport(k,prior_state,2,[1,3],ones(Int,3),[1,2]))
        @test Effects.gain_transport(k,prior_state,2,[2,1],ones(Int,3),[1,2,1])==[1,3]
        # A tall sparse domain bypasses resident counters, not the query.
        prior=k.counts[:gain_revision_requests]
        rank([row(i,1,i,(i,i%2,i%3)) for i in 1:160])
        @test k.counts[:gain_revision_requests]==prior
        rank(data)
        @test k.counts[:gain_revision_requests]==prior+1
        println(k.counts)
    end
end
