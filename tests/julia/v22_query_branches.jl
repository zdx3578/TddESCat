using Test, TddESCat

const T=TddESCat
function numeric_part()
    images=NamedTuple[(;expression=(;code="0",ports=("x",),guard=[("g",i)]),applicable=:proven,
        reads=[repeat("source-$i",90)],definitions=["formula"],value=i==1 ? nothing : big(i)) for i in 1:6]
    (;instance="source",basis=4,numeric_state=(slots=Dict("x"=>-2),),images)
end

function rejected_row(record,i)
    record["query_batch"]["attempts"][1]["bindings"][i]["rejections"][i]
end

function repeated_material()
    rows=T.query_scalar_branches!(nothing,numeric_part())
    record=T.parse_json(T.JSON.json(packet(rows,deepcopy(rows))))
    for i in 1:2
        row=rejected_row(record,i)
        row["condition"]=Dict("version"=>repeat("源",300))
        row["evidence"]["effects"][1]["instance"]=repeat("x",800)
    end
    record["query_batch"]["readers"]=Any[
        Dict("id"=>i,"probe"=>Dict("class"=>[repeat("p",900)])) for i in 1:2]
    record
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

@testset "按出现次序恢复条件、效果和读取程序，拒绝换址、遗漏和伪造材料" begin
    logical=repeated_material()
    encoded=T.JSON.json(T.pack_query_branches(logical))
    raw=T.parse_json(encoded)
    @test length(codeunits(encoded))<length(codeunits(T.JSON.json(T.pack_query_alternatives(logical))))
    @test logical==repeated_material()
    @test haskey(raw,"query_branch_storage")
    entries=raw["query_field_storage"]["entries"]
    @test [e["field"] for e in entries]==["condition","effects","probe"]
    @test [e["positions"] for e in entries]==[[1,3],[2,4],[5,6]]
    @test_throws ErrorException T.pack_query_branches(raw)
    restored=T.expand_query_branches(raw)
    @test restored==logical
    @test raw==T.parse_json(encoded)
    rejected_row(restored,1)["condition"]["version"]="changed"
    rejected_row(restored,1)["evidence"]["effects"][1]["instance"]="other"
    push!(branches(restored,1)[1]["reads"],"more")
    push!(restored["query_batch"]["readers"][1]["probe"]["class"],"another")
    @test rejected_row(restored,2)==rejected_row(logical,2)
    @test restored["query_batch"]["readers"][2]==logical["query_batch"]["readers"][2]
    @test T.expand_query_branches(raw)==logical
    for edit in (r->delete!(r,"query_field_storage"),
            r->r["query_field_storage"]["codec"]="other",
            r->r["query_field_storage"]["extra"]=0,
            r->pop!(r["query_field_storage"]["entries"]),
            r->push!(r["query_field_storage"]["entries"],entries[1]),
            r->delete!(rejected_row(r,2),"condition"),
            r->rejected_row(r,1)["condition"]["query_field_ref"]=true,
            r->rejected_row(r,1)["condition"]["query_field_ref"]=3,
            r->rejected_row(r,1)["condition"]["query_field_ref"]=0,
            r->rejected_row(r,1)["condition"]["extra"]="unused",
            r->r["query_batch"]["readers"][2]["probe"]=nothing)
        bad=deepcopy(raw)
        edit(bad)
        @test_throws ErrorException T.expand_query_branches(bad)
    end
    for edit in (e->e["digest"]=repeat("0",64), e->e["body"]*=" ",
            e->e["field"]="probe", e->e["extra"]=0, e->pop!(e["positions"]),
            e->reverse!(e["positions"]), e->e["positions"][1]=true,
            e->push!(e["positions"],7))
        bad=deepcopy(raw)
        edit(bad["query_field_storage"]["entries"][1])
        @test_throws ErrorException T.expand_query_branches(bad)
    end
    for body in ("[]","null","{\"query_field_ref\":1}")
        bad=deepcopy(raw)
        e=bad["query_field_storage"]["entries"][1]
        e["body"]=body
        e["digest"]=T.content_hash(body)
        @test_throws ErrorException T.expand_query_branches(bad)
    end
end

@testset "只有读者的归档保留布尔、整数、缺测和不同读序" begin
    readers=Any[(;id=i,probe=(;data=repeat("p",900),observed=v)) for (i,v) in
        enumerate((true,1,true,nothing,1))]
    batch=Dict{String,Any}("query_batch"=>(;readers))
    raw=T.parse_json(T.JSON.json(T.pack_query_branches(batch)))
    @test !haskey(raw,"query_branch_storage")
    @test [e["positions"] for e in raw["query_field_storage"]["entries"]]==[[1,3],[2,5]]
    decoded=T.expand_query_branches(raw)
    @test [r["id"] for r in decoded["query_batch"]["readers"]]==collect(1:5)
    @test decoded["query_batch"]["readers"][1]["probe"]["observed"]===true
    @test decoded["query_batch"]["readers"][2]["probe"]["observed"]===1
    @test isnothing(decoded["query_batch"]["readers"][4]["probe"]["observed"])
    @test_throws ErrorException T.pack_query_branches(Dict("query_batch"=>
        (;readers=[(;probe=(;query_field_ref=1))])))
end
