using Test,TddESCat

@testset "摘要对检查点保留每条键、可变来源身份和历史版本" begin
    T=TddESCat
    mktempdir() do dir
        store=T.RunStore(dir)
        epoch=T.CognitiveEpoch()
        key(i)=(string(i%3;base=16,pad=64),string(i;base=16,pad=64))
        a=[1]
        b=[1]
        table=T.DigestPairTable(key(i)=>(;status=:refuted,reads=iseven(i) ? a : b) for i in 1:80)
        function save()
            root=T.pack_cognition((;table,a);epoch,store).root
            T.parse_json(T.JSON.json((;schema_version=1,types=epoch.types,nodes=epoch.nodes,root)))
        end
        row(w)=w["nodes"][epoch.objects[table]]
        w=save()
        @test row(w)[1]=="digest_pairs"
        @test length(row(w)[5])==2
        @test length(epoch.objects)<10
        u=T.unpack_cognition(w;store)
        @test u.table==table
        @test u.a===u.table[key(2)].reads
        @test u.a!==u.table[key(3)].reads
        push!(a,2)
        table[key(3)]=(;status=:supported,reads=b)
        w2=save()
        @test row(w)[3]==row(w2)[3]
        @test T.unpack_cognition(w2;store).table==table
        @test T.unpack_cognition(w;store).table==u.table
        for bad in (0,true,2,4)
            broken=deepcopy(w)
            row(broken)[4][1]=bad
            @test_throws ErrorException T.unpack_cognition(broken;store)
        end
        blob=T.read_blob(store,row(w)[3])
        blob[1:64]=blob[65:128]
        broken=deepcopy(w)
        row(broken)[3]=T.write_blob(store,blob)
        @test_throws ErrorException T.unpack_cognition(broken;store)
        delete!(table,key(5))
        @test T.unpack_cognition(save();store).table==table
        table[("short","key")]=(;status=:unknown)
        @test row(save())[1]=="dict"
        @test T.unpack_cognition(save();store).table==table
        empty!(table)
        for i in 1:80
            table[key(i)]=(;i)
        end
        @test row(save())[1]=="dict"
    end
end

@testset "增长的键列按原顺序恢复，撤回后不继承旧键" begin
    T=TddESCat
    mktempdir() do dir
        store=T.RunStore(dir)
        epoch=T.CognitiveEpoch()
        key(i)=(string(i%3;base=16,pad=64),string(i;base=16,pad=64))
        table=T.DigestPairTable(key(i)=>(;status=:refuted) for i in 1:120)
        function save()
            root=T.pack_cognition(table;epoch,store).root
            T.parse_json(T.JSON.json((;schema_version=1,types=epoch.types,nodes=epoch.nodes,root)))
        end
        owner(w)=w["nodes"][epoch.objects[table]][3]
        first=save()
        table[key(130)]=(;status=:supported)
        second=save()
        @test owner(second)["blocks"][1]==owner(first)
        @test T.unpack_cognition(second;store)==table
        @test length(T.unpack_cognition(first;store))==120
        third=save()
        @test owner(third)==owner(second)
        for mutation in (:order,:repeat,:drop,:sha)
            w=deepcopy(second)
            o=owner(w)
            if mutation==:order
                v=T.read_blob(store,last(o["blocks"]))
                v[end-3:end]=v[end-7:end-4]
                o["blocks"][end]=T.write_blob(store,v)
            elseif mutation==:repeat
                push!(o["blocks"],o["blocks"][1])
            elseif mutation==:drop
                pop!(o["blocks"])
            else
                o["sha256"]=owner(first)
            end
            @test_throws ErrorException T.unpack_cognition(w;store)
        end
        delete!(table,key(7))
        table[key(150)]=(;status=:pending)
        final=save()
        @test owner(final) isa String
        @test T.unpack_cognition(final;store)==table
        @test T.unpack_cognition(second;store)[key(7)].status==:refuted
    end
end
