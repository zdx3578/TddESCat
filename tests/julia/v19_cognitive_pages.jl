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
