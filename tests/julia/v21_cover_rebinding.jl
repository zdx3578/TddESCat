using Test,TddESCat,Random

@testset "数值、角色与布尔读者只共享同序冲突的求解方法" begin
    T=TddESCat
    memory=T.RoleCoverMemory()
    receipt=[(0,0,1,2),(1,0,1,2),(0,1,1,2)]
    typed=[(false,"x","a",1),(false,"x","b",2),(false,"y","b",1),(true,"x","c",1)]
    samples=[(;features=Bool[x,y],expected=xor(x,y)) for (x,y) in
        [(false,false),(false,false),(false,false),(true,false),(false,true)]]
    definitions=[:size,:phase]
    events=["source-$i" for i in eachindex(samples)]
    original=T.policy_projection(samples,definitions,events;limit=100)
    Base.ScopedValues.with(T.ROLE_COVER_MEMORY=>memory) do
        raw=T.sparse_count_cover(receipt,(;op=:different),memory)
        @test raw.proof.selected==[1,2]
        code=(0x01,0x02,0x00)
        template=memory.templates[code]
        # Two unlike physical sorts, reversed logical ports, a new fixed
        # context, and a target which is not either candidate column.
        key=T.count_key_cover(typed,(3,),(1,0),(2,))
        @test key.selected==(1,0) && memory.rebound==2
        @test memory.templates[code]===template
        @test getproperty.(key.proof.deletion,:source)==[(1,3),(1,4)]
        @test getproperty.(raw.proof.deletion,:source)==[(1,2),(1,3)]
        projection=T.policy_projection(samples,definitions,events;limit=100)
        @test projection==original && memory.rebound==4
        @test getproperty.(projection.cover.deletion,:source)==[(1,4),(1,5)]
        @test T.policy_projection(samples,definitions,reverse(events)).input!=projection.input
        empty!(key.proof.selected)
        empty!(key.proof.requirements[1].columns)
        @test T.policy_projection(samples,definitions,events;limit=100)==original
        # Removing context exposes the indistinguishable first two rows.
        @test isnothing(T.count_key_cover(typed,(),(1,0),(2,)))
        conflict=[samples;[(;features=Bool[0,0],expected=true)]]
        refusal=T.policy_projection(conflict,definitions,[events;"new"];limit=100)
        @test refusal.status==:unseparated && refusal.cover.unresolved==[(1,6)]
        @test T.policy_projection(samples,definitions,events;limit=1).status==:work_limit
        @test T.policy_projection([(;features=Any[nothing],expected=true)],[:x],["unread"]).status==:unreadable
        # No witnessed equivalence of numeric and Boolean ports.
        before=memory.rebound
        @test !isnothing(T.count_key_cover(Tuple[(1,"x"),(false,"y")],(),(0,),(1,)))
        @test memory.rebound==before
        child=fetch(@async T.with_policy_covers() do
            T.policy_projection(samples,definitions,events;limit=100)
            T.role_memory()
        end)
        @test child!==memory && isnothing(child.last) && isnothing(child.directory)
        @test child.rebound==0 && memory.rebound==before
    end
end

@testset "移用前逐行求冲突，重复要求、删项、未解与工作预算可回放" begin
    T=TddESCat
    rng=MersenneTwister(731)
    memory=T.RoleCoverMemory()
    for width in (1,2,3,6,8,12,16,17), n in (3,7,13,25)
        samples=[(;features=rand(rng,Bool,width),expected=rand(rng,Bool)) for _ in 1:n]
        events=["read-$k" for k in 1:n]
        definitions=collect(1:width)
        rows=[(i%2,Tuple(r.features)...,string(r.expected)) for (i,r) in pairs(samples)]
        actual(limit)=T.policy_projection(samples,definitions,events;limit)
        columns=Tuple(randperm(rng,width))
        countkey()=T.count_key_cover(rows,(0,),columns,(width+1,))
        expected=countkey()
        for limit in (0,1,n+width,10000)
            reference=actual(limit)
            Base.ScopedValues.with(T.ROLE_COVER_MEMORY=>memory) do
                @test actual(limit)==reference
                @test countkey()==expected
            end
        end
    end
    solve(rows,sources)=T.bind_role_template(T.solve_distinction_cover(memory,rows,sources),sources)
    for n in 1:90
        rows=[[1,2],[3],[1,2],[4,(n%12)+5]]
        sources=[(n+i,n+i+1) for i in 1:length(rows)]
        result=solve(rows,sources)
        @test result==T.minimal_distinction_cover(rows;sources)
        @test getproperty.(result.requirements,:source)==sources
        @test solve(reverse(rows),sources)==
            T.minimal_distinction_cover(reverse(rows);sources)
    end
    for rows in ([Int[]],[[17]],[[1] for _ in 1:9],[[16,16,1]])
        sources=fill((1,2),length(rows))
        @test solve(rows,sources)==T.minimal_distinction_cover(rows;sources)
    end
    @test memory.rebound>0 && length(memory.covers)<=64
end

@testset "有限目录溢出时直接重算，删项来源逐次恢复" begin
    T=TddESCat
    memory=T.RoleCoverMemory()
    lookup(cuts,refs)=T.bind_role_template(T.solve_distinction_cover(memory,cuts,refs),refs)
    for mask in 1:80
        cuts=[[i+2 for i in 1:7 if !iszero(mask & (1<<(i-1)))]]
        refs=[(mask,mask+1)]
        @test lookup(cuts,refs)==T.minimal_distinction_cover(cuts;sources=refs)
    end
    @test length(memory.covers)==64 && memory.rebound==0
    @test only(lookup([[3]],[(10,70)]).deletion)==(;column=3,source=(10,70))
    @test memory.rebound==1
    @test_throws DimensionMismatch lookup([[3]],Tuple{Int,Int}[])
end

@testset "计数键和原生策略读者重绑后仍验证新材料" begin
    T=TddESCat
    memory=T.RoleCoverMemory()
    rows=[(g,x,z,g+7) for g in 0:1 for x in 0:3 for z in 0:1]
    typed=[(isodd(g),UInt8(x),string(z),string(y)) for (g,x,z,y) in rows]
    solve(data)=T.derive_ordered_count_keys(data,4,[0],[1],(2,3))
    baseline=solve(typed)
    @test solve(rows)==baseline
    Base.ScopedValues.with(T.ROLE_COVER_MEMORY=>memory) do
        @test solve(rows)==baseline
        before=memory.rebound
        @test solve(typed)==baseline && memory.rebound>before
        changed=[typed;(false,UInt8(0),"0","altered")]
        @test solve(changed).status==:all_columns
    end
    scene(id,colors)=(;event=id,bindings=(),atoms=Dict(T.semantic_hash((kind="color_present",value=c))=>
        (kind="color_present",value=c) for c in colors))
    function events(prefix)
        return [scene(prefix*"a",[1,2,3]),scene(prefix*"b",[1,2,3])],
            [scene(prefix*"c",[4,5]),scene(prefix*"d",[4,5])]
    end
    worker=T.ComputeWorker(T.native_compute_worker_command())
    try
        Base.ScopedValues.with(T.ROLE_COVER_MEMORY=>memory) do
            a=T.typed_policy_guard(worker,events("x")...,"before")
            before=memory.rebound
            b=T.typed_policy_guard(worker,events("y")...,"before")
            @test memory.rebound>before
            firstproof=a["determinacy"]["projection"]
            nextproof=b["determinacy"]["projection"]
            @test firstproof["cover"]==nextproof["cover"]
            @test firstproof["input"]!=nextproof["input"]
            @test [row["event"] for row in b["incidence"]["operands"]]==["ya","yc"]
            pos,neg=events("z")
            @test isnothing(T.typed_policy_guard(worker,pos,[first(neg),scene("ze",[1,2,3])],"before"))
        end
    finally
        close(worker)
    end
end

@testset "布尔读者保留字长边界两侧及末列的精确区别" begin
    T=TddESCat
    memory=T.RoleCoverMemory()
    for n in (1,63,64,65)
        # A redundant first column puts the last selected feature past 64.
        rows=[(;features=Bool[i>0 && j==i+1 for j in 1:n+1],expected=i>0) for i in 0:n]
        sources=["f-$i" for i in eachindex(rows)]
        witness=Base.ScopedValues.with(T.ROLE_COVER_MEMORY=>memory) do
            T.policy_projection(rows,collect(1:n+1),sources;limit=10^6)
        end
        @test witness.status==:projected && witness.selected==collect(2:n+1)
        @test getproperty.(witness.cover.deletion,:source)==[(1,j) for j in 2:n+1]
        @test witness.pending===nothing
    end
end

@testset "双列稀疏读者按当前列序重算，跨类型、上下文和重复行均与通用读法一致" begin
    T=TddESCat
    rng=MersenneTwister(6301)
    memory=T.RoleCoverMemory()
    function observe(rows,fixed,ports,memo)
        traces=Dict{Symbol,NamedTuple}()
        local result=Base.ScopedValues.with(T.ROLE_COVER_MEMORY=>memo,T.DISCOVERY_TRACES=>traces) do
            T.count_key_cover(rows,fixed,ports,ports)
        end
        return (;result,traces)
    end
    for n in (0,1,2,8,16,64), _ in 1:6
        rows=[(rand(rng,Bool),UInt8(rand(rng,1:3)),rand(rng,-1:1),string(rand(rng,0:2))) for _ in 1:n]
        for (fixed,ports) in (((),(1,0)),((2,),(3,0)),((2,3),(0,1)),
                ((1,3),(2,0)),((0,2),(3,1)),((3,0),(1,2)),((3,2),(1,0)),
                ((2,1,3),(1,0)),((2,),(3,3)))
            @test observe(rows,fixed,ports,memory)==observe(rows,fixed,ports,nothing)
        end
    end
    # The first clause names both alternatives. Subsequent collisions
    # independently eliminate each singleton and force the joint key.
    rows=[("a",false),("b",true),("a",true)]
    result=observe(rows,(),(0,1),memory)
    @test result==observe(rows,(),(0,1),nothing)
    @test result.result.selected==(0,1)
    @test getproperty.(result.result.proof.requirements,:columns)==[[1,2],[2],[1]]
    @test result.traces[:count_decoder].pairs[2]==[("a","a"),(false,true)]
    @test observe(rows[1:2],(),(0,1),memory).result.selected==(0,)
    @test observe(rows,(),(0,1),memory)==result
end
