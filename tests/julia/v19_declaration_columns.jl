using Test, TddESCat
@testset "按列选择编码并保留原始发前语义" begin
    T=TddESCat
    n=T.EFFECT_DECLARATIONS_CHUNK_ROWS
    shared=["first","second"]
    @test T.same_declaration_cell(Dict{String,Any}("x"=>Any[1,2]),Dict{String,Any}("x"=>Any[1,2]))
    @test !T.same_declaration_cell(Dict{String,Any}("x"=>Any[true]),Dict{String,Any}("x"=>Any[1]))
    @test !T.same_declaration_cell(Any[nothing],Any["null"])
    rows=NamedTuple[(definition=T.content_hash("a$i"),qualification=T.content_hash("b$i"),
        query_ref=T.content_hash("q$i"),reads=shared,guard=isodd(i),operand=repeat("large",100),
        before_ref="history",value=i%17,variable=Dict("i"=>i)) for i in 1:2n+1]
    original=T.parse_json(T.JSON.json(rows))
    mktempdir() do folder
        store=T.RunStore(folder)
        name="c0001.json"
        T.write_public_decision(store,name,Dict{String,Any}("effect_declarations"=>rows))
        record=T.read_json(T.store_path(store,"decisions",name))
        storage=T.effect_declarations_storage(record)
        @test storage["codec"]==T.DECLARATION_COLUMN_CODEC
        @test [get(c,"layout",nothing) for c in storage["chunks"]]==["columns-v1","columns-v1",nothing]
        restored=T.read_public_decision(store,name)["effect_declarations"]
        @test restored==original
        restored[1]["reads"][1]="mutated"
        @test restored[2]["reads"]==shared
        storage["codec"]=T.EFFECT_DECLARATIONS_CODEC
        @test_throws ErrorException T.effect_declarations_storage(record)
    end
    columns=T.parse_json(T.JSON.json(T.declaration_columns(rows[1:20])))
    function decode(plan)
        bytes=T.JSON.json(Vector{UInt8},plan)
        T.decode_declarations(bytes,Dict("layout"=>T.DECLARATION_COLUMNS,"count"=>20,"bytes"=>length(bytes)))
    end
    @test decode(columns)==original[1:20]
    for slot in (true,0,-1,2,3)
        bad=deepcopy(columns)
        bad["columns"][5]["slots"][1]=slot
        @test_throws ErrorException decode(bad)
    end
    bad=deepcopy(columns)
    bad["fields"][1]="query_ref"
    @test_throws ErrorException decode(bad)
    @test isnothing(T.declaration_columns([rows[1],merge(rows[2],(extra=1,))]))
end
