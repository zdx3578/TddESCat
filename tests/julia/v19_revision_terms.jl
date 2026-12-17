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

    # One answer, thousands of scalar terms. No decision blob is needed to
    # restore the syntax table. Keep each row's metadata and ordered columns.
    syntax=T.RevisionSyntax()
    prior=T.revision_evidence!(syntax,meaning)
    next=T.revision_evidence!(syntax,other)
    @test length(syntax.terms)==length(syntax.canonical)==2
    @test prior.digest==row["parent_semantics"] && next.digest==row["replacement_semantics"]
    @test T.parse_json(T.JSON.json(prior.meaning))==plain["revisions"][1]["parent_meaning"]
    projected=merge(row,Dict("parent_meaning"=>prior.meaning,"replacement_meaning"=>next.meaning))
    answers=[Dict("query_ref"=>"original")]
    stored=Dict{String,Any}("revisions"=>[projected],"effect_query_checks"=>answers)
    raw=T.parse_json(T.JSON.json(T.pack_revision_terms(stored,syntax)))
    @test raw==merge(wire,Dict("effect_query_checks"=>answers))
    full=merge(plain,Dict("effect_query_checks"=>answers))
    @test T.expand_effect_verdicts!(deepcopy(raw),nothing,nothing)==full
    @test T.expand_stored_verdicts!(nothing,"unused",deepcopy(raw),nothing)==full
    @test T.expand_stored_verdicts!(nothing,"unused",full,nothing)===full
    @test_throws ErrorException T.expand_effect_verdicts!(missing,nothing,nothing)
    @test_throws ErrorException T.expand_stored_verdicts!(nothing,"unused",bad,nothing)
    tiny=(numeric=[[a],typeof(a)[]],kind=:test,extra=nothing)
    tiny_syntax=T.RevisionSyntax()
    item=T.revision_evidence!(tiny_syntax,tiny)
    @test item.digest==T.semantic_hash(T.JSON.parse(T.JSON.json(tiny)))
    small=Dict("revisions"=>[Dict("parent_meaning"=>item.meaning,"replacement_meaning"=>item.meaning)])
    @test T.pack_revision_terms(small,tiny_syntax)===small
    @test T.JSON.json(item.meaning)==T.JSON.json(tiny)
end
