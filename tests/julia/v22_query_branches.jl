using Test, TddESCat

const T=TddESCat
function numeric_part()
    images=NamedTuple[(;expression=(;code="0",ports=("x",),guard=[("g",i)]),applicable=:proven,
        reads=[repeat("source-$i",90)],definitions=["formula"],value=i==1 ? nothing : big(i)) for i in 1:6]
    (;instance="source",basis=4,numeric_state=(slots=Dict("x"=>-2),),images)
end

function packet(a,b)
    effect(branches)=(;branches,port=1,reads=["other"])
    rejected(branches,action)=(;evidence=(;effects=[effect(branches)],command=action),reason="deferred")
    bindings=NamedTuple[(;action=1,rejections=[rejected(a,1)]),
        (;action=3,rejections=NamedTuple[(evidence=nothing,),rejected(b,3)])]
    return Dict{String,Any}("query_batch"=>(;attempts=[(;bindings,version=T.semantic_hash(bindings))]))
end
branches(record,i)=record["query_batch"]["attempts"][1]["bindings"][i]["rejections"][i]["evidence"]["effects"][1]["branches"]

@testset "逐个数值候选检查实际操作数、引用、读序和生存期" begin
    part=numeric_part()
    library=T.query_role_library()
    read(p)=T.query_scalar_branches!(library,p)
    rows=read(part)
    @test rows[1].status=="outside_domain" && rows[1].raw==-2
    @test read(deepcopy(part))===rows
    @test T.query_scalar_branches!(nothing,part)==rows
    @test T.query_scalar_branches!(T.query_role_library(),part)!==rows
    @test read(merge(part,(;instance="second")))[1].definition!=rows[1].definition
    @test read(merge(part,(;images=reverse(part.images))))==reverse(rows)
    p=deepcopy(part)
    empty!(p.numeric_state.slots)
    @test read(p)[1].status=="missing_operand"
    p=deepcopy(part)
    push!(p.images[5].reads,"extra")
    @test read(p)[5].reads!=rows[5].reads
    @test read(part)===rows
    @test !hasproperty(T.frozen_query_roles(library),:branches)
end

@testset "同次提问内外的原值、个数和封印" begin
    mktempdir() do directory
        store=T.RunStore(directory)
        rows=T.query_scalar_branches!(nothing,numeric_part())
        filename="c000000003.json"
        for repeat_rows in (rows,deepcopy(rows))
            record=packet(rows,repeat_rows)
            logical=T.parse_json(T.JSON.json(record))
            hash=T.write_public_decision(store,filename,record)
            path=T.store_path(store,"decisions",filename)
            @test hash==T.content_hash_file(path)
            @test T.parse_json(T.JSON.json(record))==logical
            raw=T.read_json(path)
            @test branches(raw,1)==branches(raw,2)
            @test length(raw["query_branch_storage"]["entries"])==1
            @test T.expand_query_branches(raw)==logical
            @test raw==T.read_json(path)
            @test_throws ErrorException T.pack_query_branches(raw)
            restored=T.read_public_decision(store,filename)
            @test restored==logical
            push!(branches(restored,1)[1]["reads"],"other")
            @test branches(restored,2)==branches(logical,2)
            @test T.read_public_decision(store,filename)==logical
            bad=deepcopy(raw)
            delete!(bad,"query_branch_storage")
            @test_throws ErrorException T.expand_query_branches(bad)
            key=only(keys(raw["query_branch_storage"]["entries"]))
            for edit in (s->s["codec"]="other",
                    s->s["entries"][key]["bytes"]+=1,
                    s->s["entries"][repeat("0",64)]=s["entries"][key],
                    s->s["entries"][key]["payload"]="00")
                bad=deepcopy(raw)
                edit(bad["query_branch_storage"])
                @test_throws Exception T.expand_query_branches(bad)
            end
            bad=deepcopy(raw)
            branches(bad,2)["query_branch_list"]=repeat("9",64)
            @test_throws ErrorException T.expand_query_branches(bad)
            bad=deepcopy(raw)
            branches(bad,1)["extra"]=1
            @test_throws ErrorException T.expand_query_branches(bad)
        end
        @test T.expand_query_branches(packet([],[])) isa Dict
        small=packet([],[])
        @test T.pack_query_branches(small)===small
        mixed=packet(rows,rows[1:1])
        @test T.expand_query_branches(T.parse_json(T.JSON.json(T.pack_query_branches(mixed))))==
            T.parse_json(T.JSON.json(mixed))
    end
end
