module MotionRevisionTests
using Test, TddESCat
const T=TddESCat
const M=T.MotionRevisions
const N=T.NativeActionCategory

@testset "按未断路径约束撤边，保留正连接和独立性" begin
    edges=[(1,2,1),(2,4,2),(1,3,3),(3,4,4)]
    split=M.repair_links(4,edges,[(1,4)],[(1,2)])
    @test split.status=="complete"
    @test split.first_path.path==[1,2]
    @test Set(split.solutions)==Set([[2,3],[2,4]])
    @test M.repair_links(4,edges,[(1,4)],[];limit=1).status=="limited"
    @test M.repair_links(4,edges,[(1,4)],[(1,2),(2,4)]).status=="incompatible"
    @test M.repair_links(4,[(1,2,0),(2,4,1),(1,3,0),(3,4,1)],[(1,4)],[]).solutions==[[1]]
    @test M.repair_joins(4,edges,[(1,4)],[(1,3)]).solutions==[[1,2]]
    @test M.repair_joins(4,edges,[(1,4)],[];limit=1).status=="limited"
    @test M.repair_joins(4,edges,[(1,4)],[(1,4)]).status=="incompatible"
    @test_throws ArgumentError M.repair_links(3,edges,[],[])
    @test_throws ArgumentError M.repair_joins(3,edges,[],[])

    # Independent oracle over every subset of a small cyclic graph,
    # including shared conditions, protected pairs and parallel edges.
    for labels in Iterators.product(ntuple(_->0:2,4)...)
        e=[(u,v,g) for ((u,v,_),g) in zip(edges,labels)]
        for add in (true,false)
            valid=Vector{Int}[]
            for mask in 0:3
                key=[i for i in 1:2 if !iszero(mask & (1<<(i-1)))]
                closure=Matrix{Bool}([i==j for i in 1:4,j in 1:4])
                for (u,v,g) in e
                    (g==0 || (g in key)==add) && (closure[u,v]=closure[v,u]=true)
                end
                for k in 1:4,i in 1:4,j in 1:4
                    closure[i,j] |= closure[i,k] && closure[k,j]
                end
                closure[1,4]==add && closure[1,2]!=add &&
                    !any(s->issubset(s,key),valid) && push!(valid,key)
            end
            f=add ? M.repair_joins : M.repair_links
            @test Set(f(4,e,[(1,4)],[(1,2)]).solutions)==Set(valid)
        end
    end
end

@testset "差分投影、越界和时相恢复" begin
    a=UInt8[0 2 3 0 0;0 2 3 0 0]
    b=UInt8[0 0 0 2 3;0 0 0 2 3]
    seeds=M.discover(a,b)
    @test length(seeds)==3
    u=only(filter(t->t.kind=="union",seeds))
    s=M.bind(u,a,M.layers(a))
    t=M.bind(u,b,M.layers(b))
    @test t.origin.-s.origin==(2,0)
    @test t.paint==s.paint
    overlap=M.transfer(a,s,(1,0))
    @test overlap.entering==[2,4] && overlap.leaving==[1,3]
    out=M.transfer(a,s,(-2,0))
    @test out.outside==[1,3] && out.entering==[2,4]
    damaged=copy(b)
    damaged[2,end]=0
    @test isnothing(M.bind(u,damaged,M.layers(damaged)))
    @test_throws ArgumentError M.transfer(damaged,t,(0,1))
    initial=UInt8[2 0 2;0 2 0;2 0 2]
    middle=fill(UInt8(2),3,3)
    rows=M.bridges(initial,[middle,initial])
    @test length(rows)==1 && only(rows).arity==4
    @test only(rows).fresh==[2,4,6,8]
    @test length(only(rows).groups)==5
    @test isempty(M.bridges(initial,[initial]))
    @test isempty(M.bridges(initial,[middle,middle]))
    @test only(M.bridges(initial,[zeros(UInt8,3,3),initial])).color==0
    @test isempty(M.bridges(initial,[fill(UInt8(7),3,3),initial]))
end

@testset "按同一座桥验证恢复，保留异色、断续及交窗见证" begin
    before=UInt8[2 0 2]
    mid=UInt8[2 2 2]
    @test all(b->b.restored && isempty(b.unrestored),M.bridges(before,[mid,before]))
    incomplete=M.bridges(before,[mid,UInt8[2 7 2]])
    @test length(incomplete)==2 && all(b->!b.restored && b.unrestored==[2],incomplete)
    others=M.bridges(UInt8[2 0 2 0 2],[UInt8[2 2 2 0 1],UInt8[2 7 2 0 2]])
    @test count(b->b.color==2 && b.unrestored==[2],others)==2
    source=UInt8[1 0 0 1]
    full=UInt8[1 1 1 1]
    frames=[UInt8[1 0 1 1],full,source,full,UInt8[1 5 0 1]]
    measured=M.measure((;version=M.VERSION,control=false,models=NamedTuple[]),(1,-1,-1),source,frames)
    @test length(measured.bridges)==4
    @test !measured.recovery.control && measured.recovery.version==2
    @test length(measured.recovery.episodes)==2
    for e in measured.recovery.episodes
        @test e.phases==e.common==[2,4] && e.original==[3]
        @test !e.complete && !e.restored && e.unrestored==[2]
        slots=Dict(i=>item for item in e.ports for i in item.sites)
        @test sort!(collect(keys(slots)))==[1,2,3,4]
        @test slots[2].present==[2,4] && slots[3].present==[1,2,4]
        @test slots[2].returned==[1,3]
    end
    @test_throws DimensionMismatch M.bridges(before,[mid,full])
    @test_throws ErrorException M.bridge_evidence(source,frames,reverse(measured.bridges))
end

@testset "事前同答与竞争试验只读已绑定的前缀" begin
    function imageAt(y,top)
        f=zeros(UInt8,16,16)
        f[y:y+3,7:10].=2
        f[y+(top ? 0 : 3),7:10].=1
        f
    end
    h=T.GeneratedReads.History()
    c=(1,-1,-1)
    T.GeneratedReads.begin!(h,"reset",imageAt(9,true))
    for (i,frame) in enumerate([imageAt(5,true),imageAt(9,false)])
        T.GeneratedReads.advance!(h,T.AdjacentEffects.action_frame_diff("e$i",h.before,(i,-1,-1),h.frame,[frame]))
    end
    groups=Dict("e1"=>"a","e2"=>"b")
    offer(origins=groups;opts...)=M.plan(h,[c],origins,Set{String}();opts...)
    issued=offer()
    @test !isnothing(issued.trial)
    @test isnothing(M.commitment(issued,c))
    profiles=[(;id="m$i",predictions=[(;command=c,composition=(;ref="r$i",status="defined",
        sources=["e$i"],forecast=NTuple{5,Int}[]))]) for i in 1:2]
    together=(;version=2,control=false,models=profiles)
    verdict=M.commitment(together,c)
    @test verdict.proof_paths==[["e1"],["e2"]]
    @test last(verdict.witnesses)==(;id="m2",ref="r2",sources=["e2"],refs=String[])
    push!(profiles[2].predictions[1].composition.forecast,(0,4,8,1,2))
    @test isnothing(M.commitment(together,c)) && isempty(verdict.forecast)
    if !isnothing(issued.trial)
        trial=issued.trial
        @test trial.guaranteed>0 && trial.command==c && trial.kind=="assignment"
        @test trial.sources==["e1","e2"] && trial.proof_paths==[trial.sources] && isempty(trial.forecast)
        @test M.reissue(issued,h,[c],groups,Set{String}())
    end
    @test all(isnothing,(offer(Dict()).trial,offer(Dict("e1"=>"a","e2"=>"a")).trial,
        offer(;remaining=1).trial,offer(;protected=true).trial,offer(;mode="shadow").trial))
end

function joint()
    events=["p","q","r","s"]
    x=[2,2,9,9]
    y=[1,4,1,4]
    actual=[1,2,2,1]
    proof=M.project([x,y,x],actual,[2,4,2],events)
    # A single perfect historic label and an independent two-read XOR.
    conflict=M.project([actual,x,y],actual,[1,2,4],events)
    @test conflict.status=="disagreement" && isnothing(conflict.answer)
    @test [r.key for r in conflict.alternatives]==[[1],[2,3]]
    @test [r.answer for r in conflict.alternatives]==[1,2]
    @test all(r->all(!isnothing,r.deletions),conflict.alternatives)
    limited=M.project([actual,x,y],actual,[1,2,4],events;limit=2)
    @test limited.status=="limited" && isnothing(limited.answer) && limited.checked==2
    @test M.project([actual,x,y],actual,[2,2,4],events).answer==2
    # Neither column can split rows 1 and 2, even at the root.
    stuck=M.project([x,x],actual,[2,2],events;limit=1)
    @test stuck.status=="inseparable" && stuck.conflict==[1,2]
    @test M.project([fill(1,4)],actual,[1],events).status=="inseparable"
    @test_throws ArgumentError M.project([actual],actual,[1],events;limit=0)
    constant=M.project([x,y],fill(2,length(x)),[33,42],events)
    @test constant.answer==2 && only(constant.alternatives).key==Int[]
    @test proof.status=="defined" && proof.answer==2 && proof.aliases==[[1,3],[2]]
    @test only(proof.alternatives).key==[1,2]
    @test only(proof.alternatives).support==[2]
    @test all(!isnothing,only(proof.alternatives).deletions)
    @test M.project([x,y],actual,[2,4],events;limit=1).status=="limited"
    @test M.project([x,y],actual,[0,4],events).status=="outside_image"
    @test M.project([x,x],x,[2,9],events).status=="disagreement"
    @test M.project([x],actual,[2],events).status=="inseparable"
    @test M.project([x,y],actual,[2,nothing],events).status=="missing_read"
    @test_throws ArgumentError M.project([x],actual,[2],["p","p","q","r"])
end
@testset "原生商上因子、竞争解与删项反例" begin
    joint()
    N.with_backend(joint,N.contract())
end
end
