using Test, Random
include(joinpath(@__DIR__,"../../julia/TddESCat/src/AdjacentEffects.jl"))
const Effects=AdjacentEffects
include(joinpath(@__DIR__,"../bench/v22_test_kernel.jl"))
const A=Effects

numbers(file)=parse.(Int,split(readline(file)))
readgrid(file,h,w)=permutedims(reshape(UInt8.(numbers(file)),w,h))

function read_observation!(worker,file)
    n,m,h,w=numbers(file)
    sites=A.Address[Tuple(row) for row in Iterators.partition(numbers(file),2)]
    @test length(sites)==n
    grid=readgrid(file,h,w)
    history=A.ResponseIndex()
    for j in 1:m
        x,y,size=numbers(file)
        frames=[readgrid(file,h,w) for _ in 1:size]
        change=A.concrete("event-$j","prefix",(6,x,y),grid,frames)
        A.register_response!(worker,history,change,grid;menu=[6])
        @test change.event==history.records[j].change.event
        # Compare the online refinement with the complete masked relation
        # at every historical prefix. Keep never-affected members outside
        # the incremental active set until an actual change is observed.
        for purpose in A.ResponsePurposes
            p=history.ports[purpose]
            graph=A.response_scope(worker,history,sites,collect(1:j),purpose)
            @test graph.left==A.quotient_codes([get(p.owner,s,0) for s in sites])
            @test all(A.response_at(graph,i,k)==A.response_value(history.records[k],site,purpose)
                for (i,site) in pairs(sites), k in 1:j)
        end
    end
    view=A.response_scope(worker,history,sites,collect(1:m),:endpoint)
    for k in 1:m
        masked=A.response_scope(worker,history,sites,collect(1:m),:endpoint;
            mask=Dict((i,k)=>0 for i in 1:n))
        @test masked.untested==n && all(iszero(A.response_at(masked,i,k)) for i in 1:n)
        @test A.response_scope(worker,history,sites,collect(1:m),:endpoint)==view
    end
    @test history.roots["prefix"]==collect(1:m)
    @test all(length(ids)==1 for (root,ids) in history.roots if root!="prefix")
    (;view,history,sites,grid)
end

with_test_kernel(ARGS[1]) do worker
    @testset "held versus recovered, unknown, masked and disputed" begin
        initial=UInt8[0 0 1 2; 2 2 1 1]
        middle=UInt8[1 1 2 3; 2 2 1 1]
        final=UInt8[0 0 2 3; 2 2 1 1]
        history=A.ResponseIndex()
        c=A.concrete("one","zero",(1,-1,-1),initial,[middle,final])
        row=A.register_response!(worker,history,c,initial;menu=[1,2])
        @test row.restored==Set([(0,0),(1,0)])
        @test A.response_value(row,(0,0),:endpoint)==1
        @test A.response_value(row,(0,0),:process)>1
        @test A.response_value(row,(0,1),:process)==1
        @test A.response_value(row,(2,0),:endpoint)!=A.response_value(row,(3,0),:endpoint)
        @test history.ports[:participation].owner[(2,0)]==history.ports[:participation].owner[(3,0)]
        @test history.ports[:endpoint].owner[(2,0)]!=history.ports[:endpoint].owner[(3,0)]
        @test_throws ErrorException A.register_response!(worker,history,c,initial)
        @test_throws ErrorException A.register_response!(worker,history,
            A.concrete("undo","one",(7,-1,-1),final,[initial]),final)
        @test_throws ErrorException A.register_response!(worker,history,
            A.concrete("bad","one",(2,-1,-1),final,[initial]),final;menu=[1])
        repeat=A.concrete("two","other",(1,-1,-1),initial,[initial])
        A.register_response!(worker,history,repeat,initial;menu=[1,2])
        scope=[(i,0) for i in 0:3]
        net=A.response_scope(worker,history,scope,[1,2],:endpoint)
        @test sort!(first.(net.conflicts))==[3,4]
        changed=A.response_scope(worker,history,scope,[1,2],:process)
        @test length(changed.conflicts)==4
        hidden=A.response_scope(worker,history,scope,[1,2],:endpoint;
            mask=Dict((3,1)=>-1,(4,2)=>0,(1,1)=>-2))
        @test (hidden.known,hidden.hidden,hidden.mixed,hidden.untested)==(5,1,1,1)
        @test isempty(hidden.conflicts)
        @test_throws ArgumentError A.response_scope(worker,history,scope,[1,2],:endpoint;mask=Dict((1,1)=>1))
        @test_throws ArgumentError A.response_diagram(worker,1,1,[(1,1,2),(1,1,3)])
        unknown=A.response_diagram(worker,3,2,[(1,1,1),(2,1,1),(2,2,1),(3,2,1)];base=0)
        @test unknown.left==[1,2,3]
        @test A.response_at(unknown,1,2)==0
        @test A.response_diagram(worker,3,2,A.ResponseCell[];base=-1).left==[1,2,3]
        # A directed path propagates splits between the two endpoint sorts.
        path=vcat([(i,-i,1) for i in 1:7],[(-i,i+1,2) for i in 1:6])
        chained=A.response_diagram(worker,7,7,A.ResponseCell[];edges=path)
        @test chained.rounds>2 && chained.left==chained.right==collect(1:7)
    end
    @testset "same receipt order, incremental growth and withdrawal" begin
        memory=A.Memory(quotient=worker)
        frame=zeros(UInt8,2,3)
        for j in 1:4
            next=copy(frame)
            next[1,1:min(3,5-j)].+=1
            c=A.concrete(string(j),string(j-1),(j,-1,-1),frame,[next])
            A.observe!(memory,c,frame;menu=collect(1:6))
            frame=next
        end
        p=memory.quotient.responses.ports[:participation]
        @test length(p.groups)==3 && length(p.witnesses)==2
        @test length(memory.quotient.responses.records)==4
        A.boundary!(memory)
        @test isempty(memory.quotient.responses.records)
    end
    @testset "withdrawal and remerge of affected profiles" begin
        rng=MersenneTwister(220122)
        index=A.ResponseIndex()
        before=zeros(UInt8,4,5)
        points=[(x,y) for x in 0:4 for y in 0:3]
        for k in 1:15
            image=copy(before)
            for j in 1:5
                image[rand(rng,1:4),rand(rng,1:5)]=rand(rng,1:3)
            end
            # An adjacent phase can be completely undone.
            endframe=k%3==0 ? before : image
            c=A.concrete("e$k","p$k",(3,-1,-1),before,[image,endframe])
            A.register_response!(worker,index,c,before;dependencies=["raw$k"])
        end
        for drop in ([[i] for i in 1:15]...,collect(1:2:15),collect(2:15),Int[])
            trimmed=A.withdraw_response_roots(worker,index,["raw$i" for i in drop])
            @test length(trimmed.records)==15-length(drop)
            @test all(!haskey(trimmed.by_event,"e$i") for i in drop)
            for purpose in A.ResponsePurposes
                proof=A.response_scope(worker,trimmed,points,collect(eachindex(trimmed.records)),purpose)
                p=trimmed.ports[purpose]
                @test proof.left==A.quotient_codes([get(p.owner,s,0) for s in points])
                @test all(!isempty(group) && all(p.owner[s]==i for s in group)
                    for (i,group) in pairs(p.groups))
            end
        end
        @test length(index.records)==15
        @test isempty(A.withdraw_response_roots(worker,index,keys(index.roots)).records)
    end
    @testset "raw interventions and exhaustive mask recovery" begin
        open(ARGS[2]) do file
            train=read_observation!(worker,file)
            test=read_observation!(worker,file)
            @test eof(file)
            @test length(train.history.records)==22 && length(test.history.records)==11
            @test train.view.left==[1,1,1,2,2,2] && maximum(train.view.right)==3
            @test test.view.left==[1,1,1] && maximum(test.view.right)==2
        end
    end
end
