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

@testset "大回执有序列与条件可跨版本复算，编辑和损坏均逐处隔离" begin
    T=TddESCat
    terms=[(code=string(i),ports=("a",),guard=(("f",i),)) for i in 1:32]
    a=terms[[1:32;1;1;3;2]]
    m=(effect="a",numeric=[a,typeof(a)(),repeat(terms,32)],conditions=Any[(x=["甲"],n=1)])
    n=merge(m,(conditions=Any[(x=["乙"],n=2)],))
    row=Dict{String,Any}("parent_meaning"=>m,"replacement_meaning"=>n,
        "parent_semantics"=>T.semantic_hash(m),"replacement_semantics"=>T.semantic_hash(n))
    check=Dict{String,Any}("revisions"=>[merge(row,Dict("lineage"=>i)) for i in 1:10])
    parse(x)=T.parse_json(T.JSON.json(x))
    v1=parse(T.revision_slot_table(check))
    v2=parse(T.pack_revision_terms(check))
    table=v2["revision_terms"]
    @test table["format"]=="mechanism-numeric-terms/v2"
    @test length(table["columns"])==3 && length(table["conditions"])==2
    @test table["columns"][1]==[1,-31,1,1,3,2]
    @test T.restore_revision_columns(v2)==v1
    @test T.expand_revision_terms!(deepcopy(v1))==T.expand_revision_terms!(deepcopy(v2))==parse(check)
    full=T.expand_revision_terms!(deepcopy(v2))["revisions"]
    full[1]["parent_meaning"]["conditions"][1]["x"][1]="丙"
    full[1]["parent_meaning"]["numeric"][1][1]["ports"][1]="b"
    @test full[2]["parent_meaning"]["conditions"][1]["x"][1]=="甲"
    @test full[2]["parent_meaning"]["numeric"][1][1]["ports"][1]=="a"
    for words in ([-1],[0],[true],[1,2],[1,-2,-1],[1,typemin(Int)],[32,-1],[33],Int[])
        bad=deepcopy(v2)
        bad["revision_terms"]["columns"][1]=words
        before=deepcopy(bad)
        @test_throws ErrorException T.expand_revision_terms!(bad)
        @test bad==before
    end
    for kind in ("conditions","columns")
        bad=deepcopy(v2)
        values=bad["revision_terms"][kind]
        push!(values,deepcopy(first(values)))
        @test_throws ErrorException T.expand_revision_terms!(bad)
    end
    for id in (true,0,-1,2,4)
        bad=deepcopy(v2)
        bad["revisions"][1]["parent_meaning"]["numeric"]["columns"][1]=id
        @test_throws ErrorException T.expand_revision_terms!(bad)
        bad=deepcopy(v2)
        bad["revisions"][1]["parent_meaning"]["conditions"]=id
        @test_throws ErrorException T.expand_revision_terms!(bad)
    end
    bad=deepcopy(v2)
    bad["revision_terms"]["conditions"][1][1]["n"]=42
    @test_throws ErrorException T.expand_revision_terms!(bad)
    @test T.restore_revision_columns(v2)==v1
    empty=merge(m,(numeric=[repeat(terms[[1,1,1,2]],4200)],))
    sparse=Dict("revisions"=>[merge(row,Dict("parent_meaning"=>empty,"replacement_meaning"=>m))])
    @test T.pack_revision_terms(sparse)["revision_terms"].format==T.REVISION_TERM_FORMAT
end
