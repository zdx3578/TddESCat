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
    # Independently certified extent remains complete as one proof branch is cut.
    e.atoms["alternative"] = T.RelationTable(table.columns,e.scope,copy(table.rows),true,true,true,c)
    T.read_relation_range!(e,"alternative",(3,))
    before = e.reads[("alternative",(3,))]
    T.withdraw_relation_premises!(e,["a"])
    @test T.relation_support(e,either).events == Set(["c","d"])
    @test T.relation_member(T.read_relation_range!(e,"output",(3,)),(3,)) == T.proven
    surviving = T.read_relation_range!(e,"alternative",(3,))
    @test surviving.domain_complete && surviving.rows[(3,)]!=either
    @test !T.relation_read_current(before,e)
    @test T.relation_support(e,surviving.rows[(3,)]).events==Set(["c","d"])
    T.withdraw_relation_premises!(e,[d])
    @test T.relation_member(T.read_relation_range!(e,"output",(3,)),(3,)) == T.unknown_truth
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
        bytes = UInt8[mod(div(i,13)+7i,251) for i in 1:800000]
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

@testset "Paused separately supported guards preserve all local queues" begin
    ids = ["p1","p2","n"]
    atoms = T.RecentAction.(1:4)
    verdict(a,i) = i==3 ? T.disproven : isodd(a.id)==(i==1) ? T.proven : T.disproven
    go(;kw...) = T.search_guards(ids,[1,2],[3],atoms,verdict;kw...)
    one = go(max_work=1)
    work = one.visited
    for _ in 1:16
        one.complete && break
        @test !isnothing(one.frontier)
        frozen = T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(one.frontier))))
        one = go(max_work=1,frontier=frozen)
        work += one.visited
    end
    whole = go()
    @test one.complete && one.feasible
    @test Set(Tuple(p.id for p in s) for s in T.guard_alternatives(one.atoms))==Set((i,) for i in 1:4)
    @test T.predicate_record.(one.atoms)==T.predicate_record.(whole.atoms)
    @test isempty(one.support) && Set(one.unresolved)==Set(ids[1:2]) && one.excluded==["n"]
    @test work == whole.visited
end
