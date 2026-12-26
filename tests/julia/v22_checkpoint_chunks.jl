module WholeChunkChecks
using Test,Random,TddESCat
const T=TddESCat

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
end
