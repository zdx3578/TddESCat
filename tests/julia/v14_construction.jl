using Test, TddESCat
const T = TddESCat

@testset "Independent powerset oracle for all inclusion-minimal guards" begin
    for n in 1:4, k in 1:3
        atoms = T.RecentAction.(1:n)
        negatives = [Set(j for j in 1:n if isodd(j*i+k) || j==i) for i in 1:k]
        value(a,i) = i==1 ? T.proven : a.id in negatives[i-1] ? T.disproven : T.unknown_truth
        rows = ["e-$i" for i in 1:k+1]
        result = T.search_guards(rows,[1],2:k+1,atoms,value)
        covers(s) = all(c->!isdisjoint(c,s),negatives)
        expected = Set(Tuple(i for i in 1:n if !iszero(mask & (1<<(i-1)))) for mask in 0:(1<<n)-1
            if let s=Set(i for i in 1:n if !iszero(mask & (1<<(i-1))))
                covers(s) && all(i->!covers(setdiff(s,[i])),s)
            end)
        actual = result.feasible ? Set(Tuple(sort!([p.id for p in terms])) for terms in T.guard_alternatives(result.atoms)) : Set()
        @test actual == expected
        factored = T.factored_guard_subsets(negatives,n;work=256)
        expanded = Set(Tuple(sort!(collect(terms))) for cover in factored.covers
            for terms in Iterators.product(factored.factors[cover]...))
        @test expanded == expected && parse(Int,factored.represented)==length(expected)
    end
end

@testset "All source-compatible integer programs keep identities, cutoff and counterexamples" begin
    rows = [(before=2,after=5,event="first")]
    images = T.scalar_images(rows,4,15)
    @test Set(i.value for i in images) == Set([3,5,7])
    push!(rows,(before=4,after=7,event="experiment"))
    @test only(T.scalar_images(rows,6,15)).value == 9
    f = T.ScalarFrontier()
    T.observe_scalar!(f,"first",2,4)
    T.advance_scalar!(f,47)
    saved = T.parse_json(T.JSON.json(T.scalar_checkpoint(f)))
    restored = T.restore_scalar(saved)
    @test T.advance_scalar!(f,103) == T.advance_scalar!(restored,103)
    T.observe_scalar!(f,"second",3,6)
    T.observe_scalar!(restored,"second",3,6)
    # Reclassify the changed observation without throwing away the unvisited suffix.
    T.observe_scalar!(f,"second",3,9)
    direct = T.ScalarFrontier()
    T.observe_scalar!(direct,"first",2,4)
    T.observe_scalar!(direct,"second",3,9)
    T.advance_scalar!(direct,150)
    @test f.compatible == direct.compatible
    @test all(c->T.scalar_value(T.ScalarProgram(c),3)==9,f.compatible)
    @test f.next_code == direct.next_code
    bad = deepcopy(saved)
    bad["next_code"] = "999"
    @test_throws ErrorException T.restore_scalar(bad)
end

@testset "Complete color counts distinguish zero from an unreadable query" begin
    function reading(cells)
        groups = T.public_components(cells)
        T.bound_numeric_state(length(groups),:count,cells,groups,groups,Dict("id"=>1))
    end
    absence = reading(zeros(UInt8,3,3))
    later = reading(UInt8[0 0 0; 0 3 0; 0 0 0])
    name = "component-count/color/3"
    @test absence.features[name] == absence.slots[name] == 0
    @test later.features[name] == later.slots[name] == 1
    f = T.ScalarFrontier()
    T.observe_numeric!(f,"first",1,2,absence)
    @test name ∉ f.slots && (name,0) ∉ f.literals
    T.observe_numeric!(f,"second",2,2,later)
    @test name in f.slots && (name,0) in f.literals
    @test T.scalar_guard(((name,0),),absence) == T.proven
    @test T.scalar_guard(((name,0),),T.numeric_state(nothing)) == T.unknown_truth
    state = T.edge_numeric_state((0,0,2,2),1,(facts=[((0,0,2,2),UInt8(0))],))
    @test state.features["rectangles/color/0"] == 1
    @test state.features["rectangles/color/3"] == 0
end

@testset "Numeric continuation preserves the predecessor and includes resource scopes" begin
    binding = T.MeterBinding(T.MeterFace(T.Window(0,0,5,1),UInt8(1),UInt8(2),"seen"),
        UInt8(0),false,"calibrated")
    meter = T.VisualMeterUse(binding)
    for (i,x) in enumerate((4,3,5,2,1))
        T.record_meter_transition!(meter.dynamics,1,(),true,true,x,x-1,"event-$i")
    end
    source = meter.dynamics.frontiers[1]
    T.advance_numeric!(source,20)
    frozen = T.scalar_checkpoint(source)
    expected = T.advance_numeric!(deepcopy(source),200)
    next = T.advanced_numeric_frontier(source,200)
    @test T.scalar_checkpoint(source) == frozen
    @test T.scalar_checkpoint(next) == T.scalar_checkpoint(expected)
    @test next.cursor == source.cursor + 200
    @test next.terms !== source.terms

    knowledge = T.OnlineKnowledge()
    original_count = length(source.order)
    original_cursor = source.cursor
    T.continue_numeric_construction!(knowledge,20;visual_meters=Dict(T.meter_identity(binding)=>meter))
    @test source.cursor == original_cursor + 20
    @test length(source.order) == original_count
    @test length(knowledge.numeric_rotation) == 1
end

@testset "Scalar comparison is stable across rehashes but preserves operations and ownership" begin
    f=T.ScalarFrontier()
    f.cursor=1
    append!(f.terms,T.ScalarProgram.(0:95))
    for term in f.terms
        f.claims[(term,())]=(;answers=Dict{String,Symbol}())
    end
    append!(f.work,[(term,()) for term in f.terms])
    previous=T.scalar_checkpoint(f)
    # Rehash just the index. A deep copy can also duplicate the BigInt
    # objects shared between a term and its work key.
    original=f.claims
    f.claims=empty(original)
    sizehint!(f.claims,1024)
    for key in reverse(f.work)
        f.claims[key]=original[key]
    end
    @test collect(keys(original))!=collect(keys(f.claims))
    @test previous==T.scalar_checkpoint(f)
    function reload(c)
        T.restore_scalar(T.parse_json(T.JSON.json(c)))
    end
    @test T.scalar_checkpoint(reload(T.scalar_checkpoint(reload(previous))))==previous
    reverse!(f.work)
    @test previous!=T.scalar_checkpoint(f)
    reverse!(f.work)
    f.claims[f.work[2]]=f.claims[f.work[1]]
    shared=T.scalar_checkpoint(f)
    @test previous!=shared
    restored=reload(shared)
    @test restored.claims[restored.work[1]].answers===restored.claims[restored.work[2]].answers
    @test restored.claims[restored.work[1]].answers!==restored.claims[restored.work[3]].answers
    bad=T.parse_json(T.JSON.json(previous))
    bad["scoped_digest"]=repeat("0",64)
    @test_throws ErrorException T.restore_scalar(bad)
end

@testset "Absent relation subscription invalidates exactly when its table appears" begin
    scope = T.RelationScope("episode","frame","interpretation","public","before")
    context = T.RelationEvaluation(scope,Dict("e"=>1),2)
    header = [("Integer","before")]
    signature = Dict{String,Any}("schema_version"=>3,"signature_id"=>"missing-atom",
        "sorts"=>Dict{String,Any}[],"operators"=>Dict{String,Any}[])
    atom = T.relation_atom!(signature,"unseen",header)
    loadatom() = T.evaluate_relation(atom.term,context,signature;slots=["SceneBefore"])
    @test T.relation_member(loadatom(),(2,)) == T.unknown_truth
    dependency = only(values(context.reads))
    @test T.relation_read_current(dependency,context)
    T.observe_relation!(context,"other",header,[(5,)];event_reads=["e"],domain_complete=true)
    @test T.relation_read_current(dependency,context)
    T.observe_relation!(context,"unseen",header,[(2,)];event_reads=["e"],domain_complete=true)
    @test !T.relation_read_current(dependency,context)
    @test T.relation_member(loadatom(),(2,)) == T.proven
end

@testset "Relation expressions retain only their own reads and live absence proofs" begin
    mktempdir() do dir
        T.with_compression_run(T.RunStore(dir)) do _
            context = T.RelationEvaluation(T.RelationScope("epi","frame","world","visible","before"),
                Dict("present"=>1,"domain"=>2,"unrelated"=>3),4)
            header = [("Integer","before")]
            signature = Dict{String,Any}("schema_version"=>3,"signature_id"=>"scoped-cache",
                "sorts"=>Dict{String,Any}[],"operators"=>Dict{String,Any}[])
            role = T.relation_atom!(signature,"role",header)
            domain = T.relation_atom!(signature,"domain",header)
            unrelated = T.relation_atom!(signature,"unrelated",header)
            T.observe_relation!(context,"unrelated",header,[(5,)];event_reads=["unrelated"],domain_complete=true)
            T.observe_relation!(context,"domain",header,[(2,)];event_reads=["domain"],domain_complete=true)
            head = T.relation_operator!(signature,"SafeNegate",[role.sort,domain.sort],domain.sort)
            result = T.Call(head,role.term,domain.term)
            lookup(term) = T.evaluate_relation(term,context,signature;slots=["SceneBefore"])
            lookup(unrelated.term)
            @test T.relation_member(lookup(result),(2,)) == T.unknown_truth
            key, first_record = only(context.expressions)
            @test Set(keys(first_record.reads)) == Set([("role",(nothing,)),("domain",(nothing,))])

            T.relation_atom!(signature,"added",[("Event","timeless")])
            T.withdraw_relation_premises!(context,["unrelated"])
            @test T.relation_member(lookup(result),(2,)) == T.unknown_truth
            @test context.expressions[key] === first_record

            T.observe_relation!(context,"role",header,[];event_reads=["present"],domain_complete=true)
            table = lookup(result)
            @test T.relation_member(table,(2,)) == T.proven
            proof = table.rows[(2,)]
            T.withdraw_relation_premises!(context,[proof])
            @test T.relation_member(lookup(result),(2,)) == T.unknown_truth
        end
    end
end


@testset "Alternatives retain independent support after premise withdrawal" begin
    e = T.RelationEvaluation(T.RelationScope("episode","frame","world","visible","before"),
        Dict(id=>i for (i,id) in enumerate(["a","b","c","d"])),5)
    atom(id) = T.relation_witness!(e,"atom",[];events=[id])
    a,b,c,d = atom.(["a","b","c","d"])
    ab = T.relation_witness!(e,"and",[a,b])
    cd = T.relation_witness!(e,"and",[c,d,c])
    either = T.relation_witness!(e,"or",[ab,cd,cd])
    table = T.RelationTable([("Integer","before")],e.scope,Dict{Tuple,String}((3,)=>either),
        true,true,true,ab)
    e.atoms["output"] = table
    @test T.relation_support(e,either).events == Set(["a","b","c","d"])
    T.withdraw_relation_premises!(e,["a"])
    @test T.relation_support(e,either).events == Set(["c","d"])
    @test T.relation_member(T.read_relation_range!(e,"output",(3,)),(3,)) == T.proven
    T.withdraw_relation_premises!(e,[d])
    @test T.relation_member(T.read_relation_range!(e,"output",(3,)),(3,)) == T.unknown_truth
end

@testset "Shared range reads retain the ordinary consumer's completion proof" begin
    context=T.RelationEvaluation(T.RelationScope("e","f","world","visible","before"),Dict("a"=>1),2)
    signature=Dict{String,Any}("schema_version"=>3,"signature_id"=>"range-proof",
        "sorts"=>Dict{String,Any}[],"operators"=>Dict{String,Any}[])
    atom=T.relation_atom!(signature,"values",[("Integer","before")])
    T.observe_relation!(context,"values",[("Integer","before")],[(1,),(2,)];event_reads=["a"],domain_complete=true)
    input=T.read_relation_range!(context,"values",(nothing,))
    read=context.reads[("values",(nothing,))]
    old=T.relation_page!(context,"values",(nothing,),1)
    @test old.coverage=="partial" && only(old.rows)[1]==(1,)
    @test T.relation_read_current(read,context;preserve_proof=true)
    @test read.digest==T.relation_range_digest(input,(nothing,))
    T.evaluate_relation(atom.term,context,signature;slots=["SceneBefore"],consumer="ordinary")
    head=T.relation_operator!(signature,"SelectEqual",[atom.sort],atom.sort;layout=Dict("left"=>0,"value"=>1))
    query=T.Call(head,atom.term)
    reads=Dict{Tuple{String,Tuple},T.RelationRead}()
    selected=T.evaluate_relation(query,context,signature;slots=["SceneBefore"],read_set=reads,consumer="value-one")
    @test only(keys(reads))==("values",(1,)) && only(keys(selected.rows))==(1,)
    @test only(values(reads)).digest==T.relation_range_digest(input,(1,))
    @test input.completion_ref in context.dependencies.owners["ordinary"].proofs
    T.withdraw_relation_premises!(context,[input.completion_ref])
    @test all(in(context.dependencies.invalid),["ordinary","value-one"])
    @test T.relation_page!(context,"values",(nothing,),1;cursor=old.cursor).execution=="invalidated"
    @test T.relation_member(T.read_relation_range!(context,"values",(nothing,)),(1,))==T.proven
end


@testset "Paused condition synthesis resumes without losing equivalent-looking alternatives" begin
    terms = T.RecentAction.(1:4)
    edges = [Set([1,2]),Set([3,4])]
    eval_literal(p,i) = i==1 ? T.proven : p.id in edges[i-1] ? T.disproven : T.unknown_truth
    args = (["a","b","c"],[1],[2,3],terms,eval_literal)
    answer = T.search_guards(args...;max_work=1)
    @test !answer.complete && !isnothing(answer.frontier)
    saved = T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(answer.frontier))))
    while !answer.complete
        answer = T.search_guards(args...;max_work=1,frontier=saved)
    end
    @test Set(Tuple(x.id for x in s) for s in T.guard_alternatives(answer.atoms)) ==
        Set([(1,3),(1,4),(2,3),(2,4)])
end

@testset "Content-addressed scientific snapshots verify chunks, ordering and full state" begin
    mktempdir() do dir
        store = T.RunStore(dir)
        # Force multiple chunks even when this periodic input never hits
        # the rolling boundary before the current one-MiB maximum.
        bytes = UInt8[mod(div(i,13)+7i,251) for i in 1:1_200_000]
        record=T.parse_json(T.JSON.json(T.write_cognitive_owner(store,bytes)))
        @test T.read_cognitive_owner(store,record)==bytes
        original=Set(readdir(joinpath(dir,"blobs")))
        @test length(record["chunks"])>1
        @test T.write_cognitive_owner(store,bytes).sha256==record["sha256"]
        @test Set(readdir(joinpath(dir,"blobs")))==original
        reordered=deepcopy(record)
        reverse!(reordered["chunks"])
        @test_throws ErrorException T.read_cognitive_owner(store,reordered)
        legacy=T.write_blob(store,bytes)
        @test T.read_cognitive_owner(store,legacy)==bytes
    end
end
