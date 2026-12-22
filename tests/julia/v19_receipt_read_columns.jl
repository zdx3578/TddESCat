using Test,TddESCat

@testset "旧问询读者只封存无可变后代的列，按身份重访动作和撤证索引" begin
    T=TddESCat
    action=Dict{String,Any}("id"=>1)
    index=T.DependencyIndex()
    operands=NamedTuple[(definition="def",scope="base")]
    choice=(;query="q",definition="def",qualification="r",status=:supported,operands)
    equivalent=NamedTuple[choice]
    uses=NamedTuple[(kind=:question,question="lookup",consumer=:effect)]
    origin=(;kind=:effect_adjudication,event="e",action,uses,choice,equivalent)
    watches=NamedTuple[T.effect_dependency_watch("def","r")]
    make(id,o=origin)=(;id,origin=o,reads=["input/"*id,"source"],watches)
    cyclic=T.DependencyIndex()
    T.register_receipt_effect_reads!(cyclic,[merge(make("a"),(reads=["a","source"],))])
    @test cyclic.invalid==Set(["a"])
    wire_cycle=T.parse_json(T.JSON.json(T.pack_cognition(cyclic)))
    @test T.unpack_cognition(wire_cycle).invalid==cyclic.invalid
    T.register_receipt_effect_reads!(index,[make("a"),make("b")])
    @test isempty(index.invalid)
    a=index.owners["a"]
    b=index.owners["b"]
    @test a.origin==origin && b.origin==origin
    @test T.frozen_reader_action(a)===T.frozen_reader_action(b)===action
    @test a.origin.equivalent===b.origin.equivalent
    @test a.reads!==b.reads
    @test_throws Exception push!(a.reads,"forged")
    @test_throws Exception setproperty!(a.reads,:cells,("forged",))
    @test_throws ErrorException T.FrozenReadColumn{NamedTuple}([(;mutable_field=["external"])])
    e=T.CognitiveEpoch()
    save()=T.pack_cognition(index;epoch=e)
    wire(p)=T.parse_json(T.JSON.json((;schema_version=1,e.types,e.nodes,p.root)))
    first=save()
    original=wire(first)
    @test first.incremental.retained_readers==0
    empty!(operands)
    empty!(equivalent)
    @test length(a.origin.choice.operands)==length(a.origin.equivalent)==1
    action["id"]=4
    T.invalidate_dependents!(index,["a"])
    @test index.invalid==Set(["a"])
    second=save()
    @test second.incremental.retained_readers==2
    @test second.incremental.reader_actions==1
    @test second.incremental.changed_slots==2
    @test second.examined<first.examined
    restored=T.unpack_cognition(wire(second))
    @test restored.owners==index.owners && restored.watches==index.watches
    @test restored.readers==index.readers && restored.invalid==Set(["a"])
    @test restored.owners["a"].origin.action===restored.owners["b"].origin.action
    @test restored.owners["a"].origin.action["id"]==4
    @test T.unpack_cognition(original).owners["a"].origin.action["id"]==1
    @test T.affected_by(restored;changed=["source"])==T.affected_by(index;changed=["source"])
    T.forget_consumer!(index,"a")
    T.register_receipt_effect_reads!(index,[make("b",merge(origin,(;event="changed")))])
    revised=save()
    @test revised.incremental.retained_readers==0
    @test T.unpack_cognition(wire(revised)).owners==index.owners
    action["extra"]=["future"]
    @test save().incremental.retained_readers==0
    push!(action["extra"],"read")
    @test T.unpack_cognition(wire(save())).owners["b"].origin.action["extra"]==["future","read"]
    delete!(action,"extra")
    control=merge(origin,(;uses=NamedTuple[(kind=:control,question="q",consumer=:use)]))
    extended=merge(origin,(;extra=String[]))
    T.register_receipt_effect_reads!(index,[make("c",control),make("d",extended)])
    @test isnothing(T.frozen_reader_action(index.owners["c"]))
    @test isnothing(T.frozen_reader_action(index.owners["d"]))
    push!(extended.extra,"new")
    @test T.unpack_cognition(wire(save())).owners["d"].origin.extra==["new"]
    bad=deepcopy(original)
    k=findfirst(n->!isnothing(n) && n[1]=="read_column",bad["nodes"])
    bad["nodes"][k][3]=Any[Any["ref",k]]
    @test_throws ErrorException T.unpack_cognition(bad)
end
