using Test,TddESCat

@testset "稀疏行封存、恢复与再次撤回" begin
    T=TddESCat
    mktempdir() do directory
        store=T.RunStore(directory)
        event=Dict("event_id"=>"original","sequence"=>1,"response_blob"=>"raw")
        T.atomic_json(T.store_path(store,"events","original.json"),event)
        build=(;kind="content-bound-cognitive-pages")
        epoch=T.CognitiveEpoch()
        save(rows,writer=epoch)=T.parse_json(String(T.read_blob(store,
            T.checkpoint_cognition!(store,event,(;rows),build;epoch=writer))))
        restore(m)=T.unpack_epoch_graph(store,m["graph"])["rows"]
        width=epoch.page_nodes
        rows=[[i,-i] for i in 1:3width]
        initial=save(rows)
        pages=initial["graph"]["pages"]
        @test length(unique(only(p["chunks"]) for p in pages))<length(pages)
        @test initial["changes"]["storage"]["encoded_rows"]==initial["graph"]["nodes"]
        @test all(p->p["codec"]==T.COGNITIVE_PACK,pages)
        reverse!(rows[20])
        next=save(rows)
        storage=next["changes"]["storage"]
        @test storage["encoded_rows"]==1
        @test storage["retained_rows"]==width-1
        @test next["changes"]["unchanged_vectors"]==3width-1
        @test restore(next)==rows
        @test restore(initial)[20]==[20,-20]
        loaded=T.recover_cognition(store,[(;event)];build,reuse_epoch=true)
        restored=loaded.owners["rows"]
        push!(restored[21],55)
        revised=save(restored,loaded.epoch)
        @test restore(revised)==restored
        @test restore(next)[21]==[21,-21]
        @test revised["changes"]["storage"]["encoded_rows"]==2
        patch=first(revised["graph"]["pages"])
        @test patch["base"]==first(pages)
        @test !haskey(patch["base"],"base")
        for invalid in (merge(patch,Dict("base"=>pages[2])),merge(patch,Dict("base"=>patch)),
                merge(patch,Dict("offset"=>true)),merge(patch,Dict("offset"=>typemax(Int))),
                merge(patch,Dict("bytes"=>patch["bytes"]-1)))
            @test_throws ErrorException T.read_cognitive_page(store,invalid)
        end
        for row in restored
            empty!(row)
        end
        dense=save(restored,loaded.epoch)
        @test !haskey(first(dense["graph"]["pages"]),"base")
        @test restore(dense)==restored
        @test restore(revised)[21]==[21,-21,55]
        @test restore(initial)[20]==[20,-20]
    end
end

@testset "共享状态按首次遍历计时，各自保留可变读者" begin
    T=TddESCat
    reads=["event","source"]
    state=(;a=reads,b=reads)
    epoch=T.CognitiveEpoch()
    owners=(;run=(;state,ticket=nothing))
    first=T.pack_cognition(owners;epoch)
    @test first.first_visits["a"].examined==1
    @test first.first_visits["b"].examined==0
    empty!(epoch.dirty)
    reverse!(reads)
    next=T.pack_cognition(owners;epoch)
    @test !isempty(epoch.dirty)
    wire=T.parse_json(T.JSON.json((;schema_version=1,epoch.types,epoch.nodes,next.root)))
    restored=T.unpack_cognition(wire)
    @test restored.run.state.a===restored.run.state.b
    @test restored.run.state.a==["source","event"]
end

@testset "压缩前复查同一运行的可逆凭证，损坏不能视为命中" begin
    T=TddESCat
    mktempdir() do dir
        T.with_compression_run(T.RunStore(dir)) do store
            trace=T.ExecutionTrace(store)
            Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
                source=fill(UInt8(10),131072)
                save()=T.write_cognitive_chunks(store,source,true)
                a=save()
                key=only(a.chunks)
                @test length(T.COMPRESSION_RUN[].certified_zlib)==1
                b=save()
                @test b==a
                @test trace.counters["chunk_encodes_skipped"]==1
                source[1]=0
                @test only(save().chunks)!=key
                @test trace.counters["chunk_encodes_skipped"]==1
                source[1]=10
                rm(T.blob_path(store,key))
                @test save()==a
                @test trace.counters["chunk_encodes_skipped"]==1
                write(T.blob_path(store,key),"changed")
                @test_throws ErrorException save()
            end
        end
    end
end

@testset "标量元组向量复用核对全部有序成员和引用" begin
    T=TddESCat
    for rows in ([(1,2,UInt8(5)),(3,4,UInt8(6)),(1,2,UInt8(5))],
                 [("甲",1,2),("乙",3,4),("甲",1,2)],[(0.0,),(-0.0,),(NaN,)])
        epoch=T.CognitiveEpoch()
        owners=(;rows,alias=rows)
        pack()=T.pack_cognition(owners;epoch)
        function compare()
            fast=pack()
            snap=deepcopy((epoch.nodes,epoch.edges,epoch.live))
            wire=Dict("schema_version"=>1,"nodes"=>epoch.nodes,"types"=>epoch.types,"root"=>fast.root)
            replica=T.unpack_cognition(wire)
            @test isequal(replica.rows,rows)
            @test replica.rows===replica.alias
            slow=T.pack_cognition(owners;epoch,full_walk=true)
            @test isequal((epoch.nodes,epoch.edges,epoch.live),snap)
            @test slow.root==fast.root && slow.reachable==fast.reachable
            @test slow.incremental.changed_slots==0
            fast
        end
        pack()
        @test compare().unchanged_vectors==1
        rows[1],rows[2]=rows[2],rows[1]
        @test compare().incremental.changed_slots==1
        push!(rows,first(rows))
        @test compare().incremental.changed_slots==1
        empty!(rows)
        @test compare().incremental.changed_slots==1
        @test compare().unchanged_vectors==1
    end
    epoch=T.CognitiveEpoch()
    unsafe=[([1],)]
    T.pack_cognition(unsafe;epoch)
    push!(first(first(unsafe)),2)
    @test T.pack_cognition(unsafe;epoch).incremental.changed_slots==1
end

@testset "检查点页的有序特征列、工作队列和物理边界" begin
    T=TddESCat
    cells=Tuple{String,Int}[("键"*string(i),i-40) for i in 1:64]
    reversed=reverse(cells)
    revised=[(k,-v) for (k,v) in cells]
    pair=(T.ScalarWireRef(7),T.ScalarWireRef(8))
    work=T.ScalarWirePair[pair,reverse(pair),pair]
    rows=Any[Any["dict",1,cells],Any["dict",1,revised],Any["dict",1,reversed],
             Any["scalar_work",work],nothing,Any["dict",2,revised]]
    before=T.JSON.json(rows)
    packed=T.cognitive_page_columns(rows)
    @test T.JSON.json(rows)==before
    @test packed[1][3]==first.(cells) && packed[2][3]==1
    @test packed[3][3]==first.(reversed) && packed[6][3]==first.(cells)
    @test packed[4][2]==[(7,8),(8,7),(7,8)]
    @test T.JSON.json(T.restore_page_columns!(T.parse_json(T.JSON.json(packed))))==before
    @test T.JSON.json(T.restore_page_columns!(T.parse_json(before)))==before
    for item in (["integer_columns_v1",1,1,[1]],["integer_columns_v1",1,true,[1]],
                 ["integer_columns_v1",1,["x","x"],[1,2]],["integer_columns_v1",1,["x"],[false]],
                 ["integer_columns_v1",1,["x"],Int[]],["scalar_work_slots_v1",[[1]]],
                 ["scalar_work_slots_v1",[[1,false]]],["scalar_work_slots_v1",[[0,1]]])
        @test_throws ErrorException T.restore_page_columns!(Any[item])
    end
    for invalid in (Any["integer_columns_v1",2,1,[1]],Any["integer_columns_v1",1,2,[1]])
        @test_throws ErrorException T.restore_page_columns!(Any[
            Any["integer_columns_v1",1,["x"],[1]],Any["integer_columns_v1",1,1,[2]],invalid])
    end
    mktempdir() do dir
        store=T.RunStore(dir)
        event=Dict("event_id"=>"columns","sequence"=>1,"response_blob"=>"raw")
        T.atomic_json(T.store_path(store,"events","columns.json"),event)
        build=(;kind="page-columns")
        epoch=T.CognitiveEpoch()
        save(tables,writer=epoch)=T.parse_json(String(T.read_blob(store,
            T.checkpoint_cognition!(store,event,(;tables),build;epoch=writer))))
        tables=[Dict(cells) for _ in 1:1100]
        initial=save(tables)
        @test T.unpack_epoch_graph(store,initial["graph"])["tables"]==tables
        tables[2]["键1"]=4
        tables[4]["键1"]=9
        delta=save(tables)
        @test haskey(first(delta["graph"]["pages"]),"base")
        loaded=T.recover_cognition(store,[(;event)];build,reuse_epoch=true)
        changed=loaded.owners["tables"]
        @test changed==tables && changed[2]!==changed[4]
        changed[4]["键1"]=11
        @test changed[2]["键1"]==4
        repeated=save(changed,loaded.epoch)
        @test T.unpack_epoch_graph(store,repeated["graph"])["tables"]==changed
        @test T.unpack_epoch_graph(store,delta["graph"])["tables"]==tables
        @test T.unpack_epoch_graph(store,initial["graph"])["tables"][2]==Dict(cells)
        changed[3][repeat("x",T.COGNITIVE_BLOCK_BYTES)]=1
        huge=save(changed,loaded.epoch)
        @test first(huge["graph"]["pages"])["codec"]!=T.COGNITIVE_PACK
        @test T.unpack_epoch_graph(store,huge["graph"])["tables"]==changed
    end
end
