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
end
