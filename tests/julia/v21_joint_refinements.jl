using Test,TddESCat

@testset "允许结果集合的联合冲突与受限搜索" begin
    T=TddESCat
    choices=[Set([1,2]),Set([2,3]),Set([1,3])]
    @test all(!isempty(T.common_choices(choices,filter(!=(i),1:3))) for i in 1:3)
    @test T.joint_obstruction(choices,[1,2,3])==[1,2,3]
    @test isnothing(T.joint_obstruction(choices,[1,3]))
    columns=[[1,1,2],[2,2,2],[1,2,2]]
    mixed=T.joint_refinements(columns,choices)
    @test mixed.first_conflict==[1,2,3] && mixed.minimal==[[1],[3]] && mixed.checked==3
    @test T.joint_refinements(columns,choices;limit=2).status=="limited"
    @test T.joint_refinements([columns[2]],choices).status=="inseparable"
    @test T.joint_refinements([],choices[1:2]).minimal==[Int[]]
    @test_throws ArgumentError T.joint_refinements([], [Set{Int}()])
    @test_throws DimensionMismatch T.joint_refinements([[1,2]],choices)

    # Exhaust all nonempty subsets of {1,2,3} for the four observations.
    # Independent test of *all* minimal projections, including alternatives.
    options=[Set(x for x in 1:3 if mask & (1<<(x-1))!=0) for mask in 1:7]
    cols=[[0,0,1,1],[0,1,0,1],[0,1,1,0]]
    for four in Iterators.product(ntuple(_->options,4)...)
        valid=Int[]
        for bits in 0:7
            any(x->bits & x==x,valid) && continue
            groups=Dict{Int,Set{Int}}()
            for (i,c) in pairs(four)
                k=bits & sum(cols[j][i]<<(j-1) for j in 1:3)
                groups[k]=intersect(get(groups,k,c),c)
            end
            all(!isempty,values(groups)) && push!(valid,bits)
        end
        ground=sort!([findall(k->bits & (1<<(k-1))!=0,1:3) for bits in valid])
        @test T.joint_refinements(cols,collect(four)).minimal==ground
    end
end

@testset "六端口等价类上的成员、相位、目标和替代投影" begin
    T=TddESCat
    samples=Vector{Int}[]
    function visit(a)
        length(a)==6 && return push!(samples,a)
        for k in 0:(maximum(a;init=-1)+1)
            visit([a;k])
        end
    end
    visit(Int[])
    @test length(samples)==203
    for mode in 1:3
        rows=filter(a->mode!=3 || (a[1]==a[4])==(a[2]==a[5]),samples)
        ports=[(i,j) for i in 1:6 for j in i+1:6]
        columns=[[Int(a[i]==a[j]) for a in rows] for (i,j) in ports]
        choices=[Set([(mode!=1 || a[1]==a[4]) && a[2]==a[5] && a[3]!=a[6]]) for a in rows]
        result=T.joint_refinements(columns,choices)
        found=[ports[cols] for cols in result.minimal]
        @test result.status=="complete"
        @test found==([[(1,4),(2,5),(3,6)]],[[(2,5),(3,6)]],[[(1,4),(3,6)],[(2,5),(3,6)]])[mode]
        @test result.checked<32768
    end
end

@testset "联合证据逐删见证、缺读与源绑定的分批续算" begin
    T=TddESCat
    options=[Set([1,2]),Set([2,3]),Set([1,3])]
    ids=["u","v","w"]
    columns=[[1,1,2],[2,2,2],[1,2,2]]
    search(cols=columns;kw...)=T.witnessed_joint_refinements(cols,options;bindings=ids,kw...)
    full=search()
    @test full.minimal==[[1],[3]] && full.status=="complete"
    @test full.first.core==[1,2,3] && [r.answers for r in full.first.restored]==[[3],[1],[2]]
    @test all(p->only(p.remove).core==[1,2,3],full.deletions)
    cut=search(;limit=1)
    @test cut.status=="limited" && cut.checked==1
    cursor=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(cut.cursor))))
    next=search(;resume=cursor,limit=1)
    @test next.status=="limited" && next.checked==2
    @test search(;resume=next.cursor,limit=1)==full
    @test_throws ErrorException search(reverse(columns);resume=cursor)
    bad=merge(cursor,(body=merge(cursor.body,(at=3,)),))
    @test_throws ErrorException search(;resume=bad)
    @test search([[1,nothing,1]]).status=="missing_read"
    @test search([[1,1,1]]).status=="inseparable"
    @test search([[1,nothing,2]]).minimal==[[1]]
    @test search([[1,nothing,2]]).status=="missing_read"
    @test T.witnessed_joint_refinements([],[[1],nothing];bindings=ids[1:2]).status=="missing_output"
    @test T.witnessed_joint_refinements([],[Set{Int}()];bindings=["x"]).status=="inconsistent_row"
    @test_throws ArgumentError T.witnessed_joint_refinements([],options;bindings=["x","x","y"])
    ground=[Set([0]),Set([1]),Set([0,1])]
    for answers in Iterators.product(ground,ground,ground)
        for values in Iterators.product((1,2,nothing),(1,2,nothing),(1,2,nothing))
            cols=[collect(values)]
            a=collect(answers)
            result=T.witnessed_joint_refinements(cols,a;bindings=ids)
            legal=Vector{Int}[]
            for subset in (Int[],[1])
                all(assign->begin
                    actual=[isnothing(values[i]) ? assign[i] : values[i] for i=1:3]
                    blocks=isempty(subset) ? [[1,2,3]] : [findall(==(v),actual) for v in unique(actual)]
                    all(block->!isempty(reduce(intersect,a[block])),blocks)
                end,Iterators.product(1:3,1:3,1:3)) || continue
                push!(legal,subset)
                break
            end
            @test result.minimal==legal
        end
    end
end
