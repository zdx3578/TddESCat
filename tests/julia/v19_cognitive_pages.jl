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

@testset "构造游标的完整封存、撤证归属与跨步复用" begin
    T=TddESCat
    raw(value)=T.parse_json(T.JSON.json(value))
    cursor(release)=release["pending"]["open_construction"]["cursors"]
    mktempdir() do directory
        store=T.RunStore(directory)
        T.atomic_json(T.store_path(store,"learning","session.json"),Dict("knowledge_release_version"=>1))
        build=(;fixture="ordered-construction-cursors")
        function record(i)
            event=Dict("event_id"=>"e$i","sequence"=>i,"before_ref"=>(i==1 ? nothing : "e$(i-1)"),
                "action"=>Dict("id"=>0),"response_blob"=>T.write_blob(store,codeunits("[[[$i]]]")))
            T.atomic_json(T.store_path(store,"events","e$i.json"),event)
            return (;event)
        end
        events=record.(1:3)
        knowledge,relations=T.OnlineKnowledge(),T.RelationAgenda()
        T.register_consumer!(relations.transitions.dependencies,"target",(kind=:target_revalidation,);reads=["e1"])
        state=(;knowledge,relations,transfer_version=1,target_withdrawals=Set(["e1"]))
        bank=knowledge.constructions
        front=(;question="q",catalog="c",size=1,operator=1,partition=[1,2],arguments=[2,1],
            seed_next=true,terms=String[],tested=String[])
        accepted=Set(["initial"])
        for i in 1:160
            id=T.content_hash(string(i))
            bank.tasks[id]=(;front,root=id,seeds=[i],accepted)
            push!(bank.queue,id)
        end
        bank.evaluations[first(bank.queue)]=(;image=(program="active",),source="source",run=nothing)
        original=raw(T.release_descriptor(state,Dict()))
        function checkpoint(s,i,epoch)
            ref=T.with_knowledge_run(directory) do owner
                T.checkpoint_cognition!(owner,events[i].event,(run=(state=s,ticket=nothing),),build;epoch)
            end
            journal=T.read_json(T.store_path(store,"learning","cognitive-journal","e$i-settled.json"))
            timer=journal["timing"]
            @test journal["manifest"]==ref
            @test merge(timer,Dict("manifest"=>ref,"publish_and_sync_ns"=>epoch.metrics["publish_and_sync_ns"]))==
                raw(T.parent_checkpoint_timing(epoch,ref))
            stages=timer["stages_ns"]
            @test all(>=(0),values(stages)) && sum(values(stages))<=timer["total_before_publication_ns"]
            # A verified reuse must not claim a fresh compression or hash.
            @test haskey(stages,"construction_cursor_codec_ns")==(i!=2)
            @test haskey(stages,"construction_cursor_raw_hash_ns")==(i!=2)
            return ref
        end
        reopen()=T.recover_cognition(T.RunStore(directory),events;build,reuse_epoch=true)
        first_ref=checkpoint(state,1,T.CognitiveEpoch())
        first_read=reopen()
        original_marker=cursor(first_read.manifest["knowledge_release"])
        @test original_marker["format"]=="construction-cursors/v1"
        @test original_marker["count"]==length(bank.queue)
        @test first_ref==first_read.digest && first_read.remaining==events[2:3]
        logical=T.read_construction_cursors(store,first_read.manifest["knowledge_release"])
        @test logical==original
        @test cursor(logical)[1]["execution"]["program"]=="active"
        @test cursor(first_read.manifest["knowledge_release"])===original_marker
        @test T.read_construction_cursors(store,original)===original
        legacy=Dict("pending"=>Dict{String,Any}())
        @test T.read_construction_cursors(store,legacy)===legacy
        for key in ("count","source","format","unknown")
            bad=deepcopy(first_read.manifest["knowledge_release"])
            cursor(bad)[key]=false
            @test_throws ErrorException T.read_construction_cursors(store,bad)
        end
        for (key,value) in (("bytes",true),("sha256","0"^64),("raw_chunks",[false]),("chunks",String[]))
            bad=deepcopy(first_read.manifest["knowledge_release"])
            cursor(bad)["source"][key]=value
            @test_throws ErrorException T.read_construction_cursors(store,bad)
        end
        restored=first_read.owners["run"].state
        @test restored.knowledge.dependencies!==restored.relations.transitions.dependencies
        restored_bank=restored.knowledge.constructions
        @test restored_bank.tasks[bank.queue[1]].accepted===restored_bank.tasks[bank.queue[2]].accepted
        @test restored_bank.tasks[bank.queue[1]].front.partition===restored_bank.tasks[bank.queue[2]].front.partition
        push!(restored.target_withdrawals,"e2")
        trace=T.ExecutionTrace(store)
        second_ref=Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
            checkpoint(restored,2,first_read.epoch)
        end
        second=reopen()
        @test get(trace.counters,"construction_cursor_owner_reuses",0)==1
        @test second.digest==second_ref && second.manifest["parent"]==first_ref
        @test cursor(second.manifest["knowledge_release"])==original_marker
        @test second.manifest["knowledge_release"]["target_withdrawals"]==["e1","e2"]
        @test second.owners["run"].state.target_withdrawals==Set(["e1","e2"])
        @test logical["target_withdrawals"]==["e1"]
        # Damage a previously certified owner before the next publication.
        # Its successful read in the earlier process cannot license reuse.
        path=T.blob_path(store,first(original_marker["source"]["chunks"]))
        bytes=read(path)
        write(path,bytes[1:end-1])
        @test_throws ErrorException reopen()
        @test_throws ErrorException checkpoint(second.owners["run"].state,3,second.epoch)
        write(path,bytes)
        restart=reopen()
        @test restart.digest==second_ref && restart.remaining==events[3:3]
        saved=restart.owners["run"].state
        tasks=saved.knowledge.constructions
        reverse!(tasks.queue)
        pop!(tasks.queue)
        push!(tasks.tasks[first(tasks.queue)].accepted,"revised")
        checkpoint(saved,3,restart.epoch)
        last_read=reopen()
        @test isempty(last_read.remaining)
        latest=T.read_construction_cursors(store,last_read.manifest["knowledge_release"])
        @test latest==raw(T.release_descriptor(saved,Dict()))
        @test last_read.manifest["parent"]==second_ref
        @test cursor(last_read.manifest["knowledge_release"])["source"]["sha256"]!=original_marker["source"]["sha256"]
        @test cursor(latest)[1]["accepted"]==["initial","revised"]
        @test T.read_construction_cursors(store,first_read.manifest["knowledge_release"])==original
        # Numeric equality in Julia accepts the integer 1 as true. A cursor
        # whose serialized type changed must still be refused after rehashing.
        forged=deepcopy(last_read.manifest)
        marker=cursor(forged["knowledge_release"])
        bytes=T.read_cognitive_owner(store,marker["source"])
        altered=replace(String(bytes),"\"seed_next\":true"=>"\"seed_next\":1";count=1)
        @test T.parse_json(altered)==cursor(latest)
        marker["source"]=raw(T.write_cognitive_owner(store,codeunits(altered)))
        changed=T.write_blob(store,codeunits(T.JSON.json(forged)))
        T.atomic_json(T.store_path(store,"learning","cognitive-current.json"),(;manifest=changed))
        @test_throws ErrorException reopen()
        # A well-formed but stale owner with a freshly hashed manifest must
        # still disagree with the recovered task graph.
        wrong=deepcopy(last_read.manifest)
        wrong["knowledge_release"]["pending"]["open_construction"]["cursors"]=original_marker
        changed=T.write_blob(store,codeunits(T.JSON.json(wrong)))
        T.atomic_json(T.store_path(store,"learning","cognitive-current.json"),(;manifest=changed))
        @test_throws ErrorException reopen()
    end
end

@testset "同一检查点的页面和游标分别计费，拒绝负余量和重复计费" begin
    T=TddESCat
    stages=Dict("codec_ns"=>5,"raw_hash_ns"=>3)
    children=Dict("codec_ns"=>11,"raw_hash_ns"=>7,"compression_verification_and_receipts_ns"=>23)
    T.record_release_cost!(stages,children,53)
    @test stages["knowledge_release_ns"]==12
    @test (stages["codec_ns"],stages["raw_hash_ns"])==(5,3)
    @test all(stages["construction_cursor_"*k]==v for (k,v) in children)
    @test sum(values(stages))==5+3+53
    @test_throws ErrorException T.record_release_cost!(stages,children,53)
    @test_throws ErrorException T.record_release_cost!(Dict{String,Int}(),children,40)
    @test_throws ErrorException T.record_release_cost!(Dict{String,Int}(),Dict("codec_ns"=>-1),200)
end
