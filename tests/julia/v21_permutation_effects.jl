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
