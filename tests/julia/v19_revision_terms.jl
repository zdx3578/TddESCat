using Test,TddESCat

@testset "修订目录恢复同一端口内及跨谱系的全部重复项" begin
    T=TddESCat
    a=(code="3",ports=("a",),guard=(("v",1),))
    b=merge(a,(code="4",))
    meaning=(effect="e",numeric=[repeat([a,b],1025),[a],typeof(a)[]])
    other=merge(meaning,(numeric=[[a],repeat([a,b],1025)],))
    row=Dict{String,Any}("parent_meaning"=>meaning,"parent_semantics"=>T.semantic_hash(meaning),
        "replacement_meaning"=>other,"replacement_semantics"=>T.semantic_hash(other))
    check=Dict{String,Any}("revisions"=>[row])
    plain=T.parse_json(T.JSON.json(check))
    packed=T.pack_revision_terms(check)
    @test length(packed["revision_terms"].terms)==2
    @test !haskey(check,"revision_terms") && T.parse_json(T.JSON.json(check))==plain
    wire=T.parse_json(T.JSON.json(packed))
    restored=T.expand_revision_terms!(deepcopy(wire))
    @test restored==plain
    slots=restored["revisions"][1]["parent_meaning"]["numeric"][1]
    slots[1]["ports"][1]="foreign"
    @test slots[3]["ports"][1]=="a"
    missing=deepcopy(wire)
    delete!(missing,"revision_terms")
    @test_throws ErrorException T.expand_revision_terms!(missing)
    for value in (0,-1,true,2,3)
        bad=deepcopy(wire)
        bad["revisions"][1]["parent_meaning"]["numeric"]["slots"][1][1]=value
        @test_throws ErrorException T.expand_revision_terms!(bad)
    end
    bad=deepcopy(wire)
    bad["revision_terms"]["terms"][2]["code"]="99"
    @test_throws ErrorException T.expand_revision_terms!(bad)
    bad=deepcopy(wire)
    pop!(bad["revisions"][1]["replacement_meaning"]["numeric"]["slots"][2])
    @test_throws ErrorException T.expand_revision_terms!(bad)
    @test T.pack_revision_terms(Dict("revisions"=>[]))==Dict("revisions"=>[])
end
