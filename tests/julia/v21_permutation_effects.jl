using TddESCat, Test

@testset "共享位置上的动作置换按命令分开，拒绝缺证、歧义和冲突" begin
    T=TddESCat
    line=[(x,5) for x in 1:2:11]
    ring=[(3,3),(5,3),(7,3),(7,5),(7,7),(5,7),(3,7),(3,5)]
    sites=union(line,ring)
    @test T.slot_contour(sites,ring)==ring
    @test T.slot_contour(sites,line)==line
    @test isempty(T.slot_contour(sites,[ring;[(5,5)]]))
    @test T.slot_shifts([3,4,3,4],[4,3,4,3])==[1,3]
    @test T.slot_shifts([3,4,5,4],[4,3,4,5])==[1]
    @test isempty(T.slot_shifts([3,4,5,4],[4,3,2,5]))
    screen=zeros(UInt8,11,14)
    for (i,(x,y)) in enumerate(sites)
        screen[y+1,x+1]=mod1(i,9)
    end
    function rotate(frame,sites,k)
        after=copy(frame)
        for (i,(x,y)) in pairs(sites)
            a,b=sites[mod1(i-k,length(sites))]
            after[y+1,x+1]=frame[b+1,a+1]
        end
        return after
    end
    left=(6,0,5)
    around=(6,3,1)
    r=rotate(screen,ring,1)
    s=rotate(r,line,-1)
    index=IdDict()
    function pushrow!(rows,before,after,key)
        push!(rows,(;command=key,before,after,event_id=string(length(rows)+1),
            left=T.response_index!(index,before),right=T.response_index!(index,after),
            edits=T.response_edits(before,after),inferred=Dict{Symbol,Any}()))
    end
    rows=NamedTuple[]
    pushrow!(rows,screen,r,around)
    pushrow!(rows,r,s,left)
    for (key,loop,step) in ((left,line,-1),(around,ring,1))
        parts=NamedTuple[]
        @test !isnothing(T.permutation_response!(parts,rows,s,key,index))
        @test only(parts).ring==loop
        @test sort!(copy(only(parts).writes))==T.response_edits(s,rotate(s,loop,step))
    end
    pushrow!(rows,s,s,left)
    @test isnothing(T.propose_permutation(rows,s,left,index))
    changed=copy(r)
    changed[1,1]=7
    empty!(rows)
    pushrow!(rows,screen,changed,around)
    @test isnothing(T.fit_permutation(only(rows)))
end

@testset "轴向与对角方向共享边界，同值交换和保持证据独立" begin
    T=TddESCat
    ring=[(4,2),(6,2),(8,4),(8,6),(6,8),(4,8),(2,6),(2,4)]
    sites=[ring;[(0,6),(10,4),(4,4),(2,2)]]
    @test isempty(T.slot_contour(sites,ring))
    @test T.lattice_contour(sites,ring)==ring
    @test isempty(T.lattice_contour(sites,[ring;(4,4)]))
    @test isempty(T.lattice_contour(sites,[(4,2),(6,2)]))
    @test isempty(T.lattice_contour([(k,k) for k in 1:4],[(k,k) for k in 1:4]))
    @test isempty(T.lattice_contour([ring;(5,2)],ring))
    long=[(4,2),(6,2),(8,2),(10,4),(12,6),(12,8),(12,10),(10,12),
        (8,14),(6,14),(4,14),(2,12),(0,10),(0,8),(0,6),(2,4)]
    for i in (2,4,6,8,10,12,14,16)
        @test T.lattice_contour(long,deleteat!(copy(long),i))==long
    end
    idx=IdDict()
    function scene(k,t)
        f=zeros(UInt8,18,16)
        for (i,(x,y)) in pairs(long)
            f[y+1,x+1]=mod1(mod1(i-k,length(long)),7)
        end
        f[18,1:t].=10
        return f
    end
    frames=[scene(0,14),scene(1,13),scene(2,13),scene(3,12)]
    rows=NamedTuple[]
    for i in 1:3
        before,after=frames[i:i+1]
        push!(rows,(;before,after,event_id=string(i),command=(6,0,0),
            left=T.response_index!(idx,before),right=T.response_index!(idx,after),
            edits=T.response_edits(before,after),inferred=Dict{Symbol,Any}()))
    end
    law=T.permutation_law(rows,last(rows).right)
    @test !isnothing(law) && law.ring==long && law.shift==1 && !isnothing(law.tick)
    clock=T.permutation_clock(rows,last(frames),last(rows).right,law.tick)
    @test clock.exposure.loss==[1,0,1]
    @test isnothing(T.permutation_law(rows[2:2],last(rows).right).tick)
    prefix=[scene(0,14),scene(1,14),scene(2,13),scene(3,13)]
    samples=NamedTuple[]
    for i in 1:3
        before,after=prefix[i:i+1]
        push!(samples,(;before,after,event_id=string(i),command=(6,i,0),
            left=T.response_index!(idx,before),right=T.response_index!(idx,after),
            edits=T.response_edits(before,after),inferred=Dict{Symbol,Any}()))
    end
    function prediction(input;kwargs...)
        parts=NamedTuple[]
        T.permutation_response!(parts,input,last(input).after,last(input).command,idx;kwargs...)
        return parts
    end
    @test length(prediction(samples;shared_clock=false))==1
    @test length(prediction(samples[2:3]))==1
    clock=last(prediction(samples))
    @test clock.writes==[(12,17,10,0)]
    @test clock.exposure.loss==[0,1,0] && clock.exposure.sources==["1","2","3"]
    @test clock.exposure.shared==(;period=2,prior=0,next=1,complete=false)
    @test length(prediction([samples[1],merge(samples[2],(command=(1,-1,-1),)),samples[3]]))==1
    @test isnothing(T.tick_period([0,1,0])) && T.tick_period([0,1,0];complete=false)==2
    @test isnothing(T.tick_period([0,1,2];complete=false))
    for n in 1:8, v in 0:(2^n-1)
        bits=digits(v;base=2,pad=n)
        candidates=[k for k in 1:n-1 if bits[1:end-k]==bits[k+1:end]]
        @test T.tick_period(bits;complete=false)==(isempty(candidates) ? nothing : first(candidates))
    end
end

@testset "同色端点需要跨次区别串接和同步平移" begin
    T=TddESCat
    sites=[(x,y) for y in (2,7) for x in (2,4,8,10)]
    function frame(values)
        f=zeros(UInt8,11,13)
        for ((x,y),c) in zip(sites,values)
            f[y+1,x+1]=c
        end
        f[[3,4,8,9],1].=8
        return f
    end
    index=IdDict()
    function receipt(before,after,id)
        (;before,after,command=(6,0,2),event_id=id,left=T.response_index!(index,before),
            right=T.response_index!(index,after),edits=T.response_edits(before,after),inferred=Dict{Symbol,Any}())
    end
    values=[1,2,3,4,1,5,6,7]
    next=circshift(values,-1)
    a,b,c=frame(values),frame(next),frame(circshift(next,-1))
    together=frame([next[2:4];next[1];next[6:8];next[5]])
    r=receipt(a,b,"a")
    s=receipt(b,c,"b")
    t=receipt(b,together,"c")
    @test length(T.fit_permutation(r).motions)==2
    @test isnothing(T.permutation_law([r],r.right))
    @test T.permutation_law([r,s],s.right).shift==7
    @test T.permutation_law([r,t],t.right).shift==6
    @test isnothing(T.permutation_law([r,s,t],s.right))
    p=T.propose_permutation([r,s],c,(6,0,7),index)
    @test p.binding=="parallel_station" && p.ring==sites && p.sources==["a","b"]
    @test isnothing(T.propose_permutation([r,s],c,(6,0,8),index))
    @test isempty(T.parallel_slot_motions(r,sites[2:end],sites[2:end]))
    @test isempty(T.parallel_slot_motions(r,sites,sites[1:5]))
end

@testset "等距折线首尾相接，拒绝分叉、断裂和孤立回路" begin
    T=TddESCat
    path=[(1,1),(3,1),(5,1),(5,3),(5,5),(3,5),(1,5),(1,7),(1,9),(3,9),(5,9)]
    @test T.slot_chain(reverse(path),path[2:end])==path
    @test T.slot_chain(path[[3,4,6,7,2,5,8,11,10,9,1]],path)==path
    @test isempty(T.slot_chain([path;[(3,3)]],path))
    @test isempty(T.slot_chain(path[1:2:end],path[1:2:end]))
    @test isempty(T.slot_chain([path;[(11,1),(13,1),(11,3),(13,3)]],path))
    @test isempty(T.slot_chain(path,path[1:2]))
    @test isempty(T.slot_chain([(1,1),(1,3),(1,5)],path))
end
