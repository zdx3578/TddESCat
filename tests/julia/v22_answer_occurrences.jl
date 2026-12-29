using Test,TddESCat

@testset "独立历史按对象身份排除外部与重复引用，值相同仍可分写" begin
    T=TddESCat
    function verify(groups,external;pad=false)
        tables=[T.ScalarClaimTable((T.ScalarProgram(i),())=>(;answers=h) for (i,h) in pairs(group)) for group in groups]
        pending=[(i,t,Any[]) for (i,t) in pairs(tables)]
        epoch=T.CognitiveEpoch()
        for h in external
            push!(epoch.by_slot,h)
            epoch.objects[h]=length(epoch.by_slot)
        end
        rows=[c.answers for table in tables for c in values(table)]
        pad && append!(epoch.by_slot,fill(nothing,2length(rows)+1))
        truth=IdDict{T.ScalarAnswerMap,Bool}()
        for h in rows
            length(h)>=2 && !haskey(epoch.objects,h) && (truth[h]=!haskey(truth,h))
        end
        for width in (UInt32,Int)
            q=T.answer_occurrences(pending,epoch,width,length(rows))
            @test isempty(q)==isempty(truth)
            @test length(q.values)==length(rows)
            @test all(q.values[i]===h && T.private_answer(q,i)==get(truth,h,false)
                      for (i,h) in pairs(rows))
            @test all(haskey(q,h)==haskey(truth,h) for h in rows)
            @test all(!haskey(q,h) for h in external)
            @test !haskey(q,Dict("a"=>:positive,"b"=>:outside))
        end
    end
    make()=Dict("a"=>:positive,"b"=>:outside)
    verify([],[])
    short=Dict("a"=>:positive)
    first,second=make(),make()
    image=T.NumericHistory(make(),false)
    derived=copy(image)
    for pad in (false,true)
        verify([[short,first,first,second],[short,first,second]],[first,second];pad)
        verify([[image,derived,first],[image,second,short],[first]], [second];pad)
        verify([[image,derived,make()]], [image];pad)
        # Include repeated maps, singletons and open-address collisions.
        maps=T.ScalarAnswerMap[isodd(i) ? make() : T.NumericHistory(make(),false) for i in 1:1000]
        verify([maps,maps[31:91],maps[1:13:end],maps[310:487]],maps[3:5:end];pad)
    end
end

@testset "跨表别名与封存后新增的外部读取共享对象，撤回不会误写同值读者" begin
    T=TddESCat
    key(i)=(T.ScalarProgram(i),())
    seed=T.NumericHistory(Dict("e$i"=>:positive for i in 1:35),false)
    table()=T.ScalarClaimTable(key(i)=>(;answers=copy(seed)) for i in 1:40)
    a,b=table(),table()
    epoch=T.CognitiveEpoch()
    function save(root;stable_owners=nothing)
        packed=T.pack_cognition(root;epoch,stable_owners)
        raw=T.parse_json(T.JSON.json((;schema_version=1,packed.root,epoch.nodes,epoch.types)))
        T.unpack_cognition(raw)
    end
    owner=(;a,)
    old=save(owner)
    shared=a[key(7)].answers
    b[key(13)]=(;answers=shared)
    locked=Base.IdSet()
    push!(locked,owner)
    both=save((;owner,b);stable_owners=locked)
    @test both.b[key(13)].answers===both.owner.a[key(7)].answers
    @test both.b[key(13)].answers!==both.owner.a[key(8)].answers
    shared["e3"]=:outside
    current=save((;a,b,shared))
    @test current.shared===current.a[key(7)].answers===current.b[key(13)].answers
    @test current.shared["e3"]===:outside && current.a[key(8)].answers["e3"]===:positive
    @test old.a[key(7)].answers["e3"]===:positive
    b[key(13)]=(;answers=copy(seed))
    separate=save((;a,b))
    @test separate.a[key(7)].answers!==separate.b[key(13)].answers
    @test separate.b[key(13)].answers["e3"]===:positive
    separate.b[key(13)].answers["e1"]=:counterexample
    @test separate.a[key(7)].answers["e1"]===:positive
end
