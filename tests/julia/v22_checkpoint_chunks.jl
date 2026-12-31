module WholeChunkChecks
using Test,Random,TddESCat
const T=TddESCat

@testset "同值特征表共享不可变编码，保留每个可变来源" begin
    a=Dict("x"=>1,"y"=>2,"φ"=>3,"zero"=>0)
    b=deepcopy(a)
    state=(;a,b,alias=a,blank=Dict{String,Int}())
    epoch=T.CognitiveEpoch()
    packed=T.pack_cognition(state;epoch)
    i,j=epoch.objects[a],epoch.objects[b]
    @test i!=j && a!==b
    @test epoch.nodes[i][3]===epoch.nodes[j][3]
    @test T.JSON.json(epoch.nodes[i][3])==T.JSON.json([[k,v] for (k,v) in a])
    @test isempty(epoch.edges[i]) && isempty(epoch.edges[j])
    wire=T.JSON.json((;schema_version=1,epoch.types,epoch.nodes,packed.root))
    recovered=T.CognitiveEpoch()
    restored=T.unpack_cognition(T.parse_json(wire);epoch=recovered)
    @test restored==state && restored.a!==restored.b && restored.alias===restored.a
    @test recovered.nodes[i][3]===recovered.nodes[j][3]
    @test T.JSON.json((;schema_version=1,recovered.types,recovered.nodes,packed.root))==wire
    for (e,s) in ((epoch,state),(recovered,restored))
        s.a["φ"]=-17
        old=e.nodes[j][3]
        T.pack_cognition(s;epoch=e)
        @test s.b["φ"]==3 && s.alias["φ"]==-17
        @test e.nodes[i][3]!==e.nodes[j][3]
        @test Dict(e.nodes[j][3])==s.b && Dict(old)==s.b
        @test Dict(e.nodes[i][3])==s.a
        @test s.blank==Dict{String,Int}()
        current=T.pack_cognition(s;epoch=e,full_walk=true)
        @test current.incremental.changed_slots==0
    end
    for n in (3,10,12,18,29,61,95,101,160)
        names=["p-"*string(i) for i in 1:n]
        original=Dict{String,Int}()
        for (i,k) in enumerate(names)
            original[k]=i
        end
        row=Any["dict",1,Any[Any[k,i] for (i,k) in enumerate(names)]]
        current=T.restore_integer_table!(T.IntegerImages(),row)
        @test collect(original)==collect(current)
    end
    # A hash hit with different contents is only a candidate for reuse.
    d=Dict("same"=>5)
    images=T.IntegerImages()
    T.integer_image!(images,d)
    images[only(keys(images))]=[("same",6)]
    @test T.integer_image!(images,d)==[("same",5)]
    rows=Any["dict",1,[["a",1],["b",2]]]
    backwards=Any["dict",1,[["b",2],["a",1]]]
    @test T.restore_integer_table!(images,rows)==T.restore_integer_table!(images,backwards)
    @test rows[3]!==backwards[3] && reverse(rows[3])==backwards[3]
    for broken in ([["x",1],["x",2]], [["x",true]], [["x",1,2]], [[3,4]], [["x",["ref",1]]])
        @test_throws ErrorException T.restore_integer_table!(images,Any["dict",1,broken])
    end
end

@testset "单块和滚动边界保留原始数据、证书及损坏检测" begin
    for observe in (false,true)
        mktempdir() do dir
            Base.ScopedValues.with(T.MEASURE_COMPRESSION=>observe) do
                T.with_compression_run(T.RunStore(dir)) do store
                    rng=Xoshiro(193)
                    for row in (UInt8[],UInt8[7],fill(UInt8(6),18_002),rand(rng,UInt8,131072),
                                rand(rng,UInt8,1_048_587)), single in (true,false)
                        data=copy(row)
                        metrics=Dict{String,Int}()
                        owner=T.write_cognitive_chunks(store,data,single;metrics)
                        @test owner.sha256==T.content_hash(row)
                        @test data==row && haskey(metrics,"raw_hash_ns")
                        single && @test length(owner.chunks)==Int(!isempty(row))
                        stored=T.parse_json(T.JSON.json(owner))
                        empty!(data)
                        @test T.read_cognitive_owner(store,stored)==row
                        stored["sha256"]=repeat("0",64)
                        @test_throws ErrorException T.read_cognitive_owner(store,stored)
                    end
                    data=fill(UInt8(2),2^15)
                    owner=T.write_cognitive_chunks(store,data,true)
                    key=only(owner.chunks)
                    write(T.blob_path(store,key),"altered")
                    @test_throws ErrorException T.write_cognitive_chunks(store,data,true)
                end
            end
        end
    end
end

@testset "可选大块编码沿用原有 zlib 格式、认证和重启读回" begin
    @test !T.cognitive_zlib_available("lib_no_tddescat_codec_missing.so")
    enabled=T.COGNITIVE_LIBDEFLATE()
    @test enabled==T.cognitive_zlib_available("libdeflate.so.0")
    mktempdir() do dir
        rng=Xoshiro(403)
        for data in (fill(UInt8(3),65535),fill(UInt8(4),65536),rand(rng,UInt8,1_048_576))
            fallback=transcode(T.CodecZlib.ZlibCompressor(;level=1),data)
            @test T.cognitive_zlib_encode(data,false)==fallback
            expected=enabled && length(data)>=65536 ? T.cognitive_zlib_encode(data,true) : fallback
            @test transcode(T.CodecZlib.ZlibDecompressor,expected)==data
            T.with_compression_run(T.RunStore(dir)) do store
                saved=T.write_cognitive_chunks(store,data,true)
                @test T.read_cognitive_owner(T.RunStore(dir),T.parse_json(T.JSON.json(saved)))==data
                @test T.read_blob(store,T.content_hash(expected))==expected
                T.write_cognitive_chunks(store,data,true)
                @test length(T.COMPRESSION_RUN[].certified_zlib)==1
            end
        end
    end
end

end
