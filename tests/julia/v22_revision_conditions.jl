module V22RevisionConditions
using Test,TddESCat
const T=TddESCat

@testset "跨列扩展表达式顺序，旧结果不改号" begin
    work=T.RevisionReadings()
    prior=Any[]
    for t in 1:48
        frontier=T.ScalarFrontier()
        push!(frontier.order,"e")
        for k in unique(vcat(17t,mod.(collect(3t:3t+39).*29,197),2*t+1))
            p=T.ScalarProgram(big((isodd(k) ? -1 : 1)*mod(k,35)),k%3==1 ? ("left","right") : ())
            g=(("z",mod(k,9)),("a",k))
            frontier.claims[p,g]=(;answers=Dict("e"=>k%17==0 ? :outside : :positive))
        end
        current=T.revision_reading!(work,frontier)
        expected=T.numeric_meaning(frontier)
        @test current==expected
        @test issorted(work.expressions[work.order];by=x->(length(x.code),x.code,x.ports,x.guard))
        @test work.rank[work.order]==collect(eachindex(work.expressions))
        push!(prior,(frontier,current,expected))
    end
    for (f,old,expected) in reverse(prior)
        @test T.revision_reading!(work,f)===old
        @test old==expected
    end
end

@testset "共享历史只复用逐行判定，覆盖义务、撤证和重绑逐次重查" begin
    work=T.RevisionReadings()
    f=T.ScalarFrontier()
    append!(f.order,["a","b","c"])
    states=(:positive,:outside,:unresolved,:counterexample)
    for a in states, b in states, c in states
        h=T.NumericHistory(Dict("a"=>a,"b"=>b,"c"=>c),false)
        peer=copy(h)
        original=length(work.histories)
        ok=:positive in (a,b,c) && !(:counterexample in (a,b,c))
        @test T.valid_numeric_claim(f,(;answers=h),work.histories)==ok
        @test T.valid_numeric_claim(f,(;answers=peer),work.histories)==ok
        @test !T.valid_numeric_claim(f,(;answers=peer,cover_only=true),work.histories)
        @test T.valid_numeric_claim(f,(;answers=peer,cover_only=true,numeric_cover=("e",)),work.histories)==ok
        @test length(work.histories)==original+1
        push!(f.order,"d")
        @test !T.valid_numeric_claim(f,(;answers=h),work.histories)
        pop!(f.order)
        peer["a"]=ok ? :counterexample : :positive
        @test T.valid_numeric_claim(f,(;answers=peer),work.histories)==
            (any(==(:positive),values(peer)) && !any(==(:counterexample),values(peer)))
        @test T.valid_numeric_claim(f,(;answers=h),work.histories)==ok
        delete!(h,"c")
        @test !T.valid_numeric_claim(f,(;answers=h),work.histories)
        @test length(work.histories)==original+1
    end
    d=Dict("a"=>:positive,"b"=>:outside,"c"=>:positive)
    @test T.valid_numeric_claim(f,(;answers=d),work.histories)
    d["c"]=:counterexample
    @test !T.valid_numeric_claim(f,(;answers=d),work.histories)
end

@testset "修订中的公共条件只复用规范字节" begin
    syntax=T.RevisionSyntax()
    cache=Dict{String,T.RevisionConditionBytes}()
    function evidence(item)
        actual=T.revision_evidence!(syntax,item,cache)
        @test actual.digest==T.semantic_hash(T.JSON.parse(T.JSON.json(item)))
        @test actual.meaning.conditions===item.conditions
        actual
    end
    term=(code="3",ports=("a",),guard=(("v",1),))
    conditions=Any[Dict("kind"=>"point","offsets"=>[(0,1),(1,0)]),
                   (;kind=:history,actions=(3,4))]
    item=(;numeric=[[term]],effect="one",feasible=true,conditions)
    left=evidence(item)
    right=evidence(merge(deepcopy(item),(effect="two",feasible=false)))
    @test left.digest!=right.digest
    @test left.meaning.conditions!==right.meaning.conditions
    @test length(cache)==1
    reverse!(conditions)
    @test evidence(item).digest!=left.digest
    @test length(cache)==2
    reverse!(conditions)
    reverse!(conditions[1]["offsets"])
    @test evidence(item).digest!=left.digest
    @test length(cache)==3
    @test right.meaning.conditions[1]["offsets"]==[(0,1),(1,0)]
    reverse!(conditions[1]["offsets"])
    @test evidence(item).digest==left.digest
    @test length(cache)==3
end

@testset "数值与非数值端口交错时版本和语义沿原端口顺序" begin
    function counter(n)
        effect=T.EffectModel(:count,T.ColorCell[(0,0,0x03)],nothing,[1,n],T.ColorCell[],false,
            nothing,T.CountDomain(),[(before=1,after=n,event="training")])
        T.advance_numeric!(effect.numeric,4)
        effect
    end
    plain=T.EffectModel(:translation,T.ColorCell[(0,0,0x03)],nothing,[1,2],T.ColorCell[],false)
    first,second=counter(2),counter(3)
    guard=T.GuardSearch(T.MotionPredicate[T.RecentAction(1)],["training"],String[],String[],true,true,1)
    for effects in ([plain],[first,plain,second],[plain,second,first,plain])
        rule=T.JointMechanism("scoped",1,effects,["lib"],"training",T.Pixel[],T.Pixel[],UInt8[],nothing,nothing)
        model=T.ActiveMechanism(rule,guard,String[],String[])
        numeric=T.mechanism_numeric(model)
        @test length(numeric)==count(e->!isnothing(e.numeric),effects)
        @test T.mechanism_version(model,numeric)==T.active_id(model)
        work=T.RevisionReadings()
        sorted=T.revision_readings!(work,model)
        @test T.mechanism_version(model,sorted,work)==T.active_id(model)
        @test T.mechanism_version(model,sorted,work)==T.mechanism_version(model,numeric)
        @test length(work.version_text)==length(work.groups)
        @test T.mechanism_meaning(model,numeric)==T.mechanism_meaning(model)
        @test T.revision_evidence!(T.RevisionSyntax(),T.mechanism_meaning(model,numeric),
                Dict{String,T.RevisionConditionBytes}()).digest==T.mechanism_digest(model)
    end
end

@testset "同一冻结画面中的版本读取逐个复核来源和条件" begin
    count=T.EffectModel(:count,T.ColorCell[(0,0,0x03)],nothing,[1,2],T.ColorCell[],false,
        nothing,T.CountDomain(),[(before=1,after=2,event="training")])
    T.advance_numeric!(count.numeric,4)
    key=(T.ScalarProgram(big(91),("new",)),(("visible",1),))
    count.numeric.claims[key]=(;answers=Dict("training"=>:positive))
    plain=T.EffectModel(:translation,T.ColorCell[(0,0,0x03)],nothing,[1,2],T.ColorCell[],false)
    function build(effects)
        rule=T.JointMechanism("same",1,effects,["lib"],"training",T.Pixel[],T.Pixel[],UInt8[],nothing,nothing)
        choices=T.CompetingGuards([T.MotionPredicate[T.RecentAction(1)],T.MotionPredicate[T.TransientColor(0x05)]])
        guard=T.GuardSearch(T.MotionPredicate[choices],["training"],String[],String[],true,true,1)
        T.ActiveMechanism(rule,guard,String[],String[])
    end
    base=build([count,plain])
    reader=T.relation_version_inputs()
    unmeasured=build([plain])
    @test T.relation_version!(reader,unmeasured)==T.active_id(unmeasured)
    @test isnothing(reader[])
    original=T.active_id(base)
    @test T.relation_version!(reader,base)==original
    @test T.relation_version!(reader,deepcopy(base))==original
    @test reader[].columns==2
    @test isempty(reader[].histories) && isempty(reader[].groups) && isempty(reader[].ordered_ids)
    @test isempty(reader[].version_text) && !isempty(reader[].term_text)
    models=T.ActiveMechanism[base]
    for change in ((m,f)->reverse!(only(m.condition.atoms).alternatives),
                   (m,f)->(f.claims[key].answers["training"]=:counterexample),
                   (m,f)->push!(f.rows["training"].reads,"later"),
                   (m,f)->(f.rows["training"]=merge(f.rows["training"],(;capacity=18))),
                   (m,f)->push!(m.meter_scopes,("other",1)))
        m=deepcopy(base)
        change(m,first(m.rule.effects).numeric)
        @test original!=T.active_id(m)
        @test T.relation_version!(reader,m)==T.active_id(m)
        push!(models,m)
    end
    function observation()
        receipt=(;event="before",frames=[nothing],transients=Set{UInt8}())
        knowledge=(;active=models,observed_conditions=Dict(),receipt)
        rec=(;confirmed_refs=["training","before"],before_ref="before")
        T.relation_condition_view(knowledge,rec,Int[],nothing)
    end
    initial=observation()
    for m in [models;reverse(models)]
        @test initial.version(m)==T.active_id(m)
        @test T.binding_role(m.condition,initial.guard_leaves_cache)===T.role_boundary_condition(m.condition)
        @test T.binding_role(m.condition,nothing)===T.role_boundary_condition(m.condition)
    end
    push!(count.numeric.rows["training"].reads,"after")
    role=T.RoleBoundary([((1,0),UInt8(2))],UInt8[1],["training"])
    push!(base.condition.atoms,role)
    next=observation()
    @test next.guard_leaves_cache!==initial.guard_leaves_cache
    @test next.version(base)==T.active_id(base)!=original
    @test T.binding_role(base.condition,next.guard_leaves_cache)===role
    push!(base.condition.atoms,role)
    @test isnothing(T.binding_role(base.condition,observation().guard_leaves_cache))
end

@testset "只共享完全相同的数值表达式集合" begin
    function observed(order,excluded,origin="event")
        frontier=T.ScalarFrontier()
        push!(frontier.order,origin)
        for k in order
            program=T.ScalarProgram(big(mod(k,7)^4),isodd(k) ? ("offset",) : ())
            guard=(("feature",k),)
            status=k in excluded ? :counterexample : :positive
            frontier.claims[program,guard]=(;answers=Dict(origin=>status))
        end
        frontier
    end
    work=T.RevisionReadings()
    syntax=T.RevisionSyntax()
    first=observed(1:25,Int[])
    other=observed(25:-1:1,[6,7])
    rebound=observed([26;collect(25:-1:1)],[26],"new")
    a=T.revision_reading!(work,first)
    b=T.revision_reading!(work,other)
    c=T.revision_reading!(work,rebound)
    @test a==T.numeric_meaning(first)==T.numeric_meaning(rebound)
    @test b==T.numeric_meaning(other) && b!=a
    @test a===c
    @test work.columns==3 && length(work.groups)==2
    @test work.claims==73 && length(work.expressions)==25
    @test isempty(syntax.terms)
    # The first changed reading determines the public numbering.
    meaning=(numeric=[b,c,a],effect="one",feasible=true,conditions=[])
    result=T.revision_evidence!(syntax,meaning,nothing,work)
    @test length(work.projections)==2 && length(work.semantic_text)==2
    @test T.JSON.json(T.revision_version_column!(work,a))==T.JSON.json(a)
    @test T.JSON.json(T.revision_version_column!(work,c))==T.JSON.json(c)
    @test length(work.version_text)==1
    @test T.JSON.json(T.revision_version_column!(work,b))!=T.JSON.json(a)
    @test length(work.version_text)==2
    changed=(;meaning...,numeric=[a,c,b])
    swapped=T.revision_evidence!(syntax,changed,nothing,work)
    @test swapped.digest==T.semantic_hash(T.JSON.parse(T.JSON.json(changed)))
    @test swapped.digest!=result.digest
    @test length(work.semantic_text)==2
    @test syntax.terms[1:length(b)]==b
    @test result.digest==T.semantic_hash(T.JSON.parse(T.JSON.json(meaning)))
    @test result.meaning.numeric[2].slots!==result.meaning.numeric[3].slots
    @test result.meaning.numeric[2].slots==result.meaning.numeric[3].slots
    @test collect.(result.meaning.numeric)==[b,c,a]
    @test work.slot_reuses==length(b)
    @test length(work.public_ids)==length(work.expressions)
    # Private ranking belongs to the comparison. A new public table can
    # begin from a different column and supply its own numbering.
    other_syntax=T.RevisionSyntax()
    published=T.revision_evidence!(other_syntax,changed,nothing,work)
    @test other_syntax.terms==a
    @test published.meaning.numeric[1].slots==collect(eachindex(a))
    @test collect.(published.meaning.numeric)==[a,c,b]
    @test published.digest==swapped.digest
    @test syntax.terms[1:length(b)]==b && collect.(result.meaning.numeric)==[b,c,a]
    again=T.revision_evidence!(syntax,meaning,nothing,work)
    @test T.JSON.json(again.meaning)==T.JSON.json(result.meaning)
    @test again.digest==result.digest
    empty!(first.claims)
    @test isempty(T.revision_reading!(work,first))
    @test T.revision_reading!(work,rebound)===c
    @test T.revision_reading!(T.RevisionReadings(),rebound)!==c
    guard=T.CompetingGuards([T.MotionPredicate[T.RecentAction(1)],
        T.MotionPredicate[T.RecentAction(2),T.RecentAction(3)]])
    reference=Dict("kind"=>"competing_guards","alternatives"=>[T.predicate_record.(v) for v in guard.alternatives])
    @test T.JSON.json(T.predicate_record(guard))==T.JSON.json(reference)
    @test T.predicate_meaning(guard).alternatives==[T.predicate_meaning.(v) for v in guard.alternatives]
end

@testset "修改目录或待用预测必须逐项重新核验" begin
    @test !T.same_prediction_input(Any[true],Any[1])
    @test !T.same_prediction_input(Dict{String,Any}("a"=>1),Dict{String,Any}("b"=>1))
    family=:translation
    language=T.output_construction_language(family,nothing)
    base=T.compile_relation_effect(family)
    T.merge_semantic_signature!(language.sig,base.signature)
    registry,_=T.registry_from(language.sig,[])
    root=T.decode_program(base.program,registry)
    atom=only(root["args"])
    term=T.Call(root["operator"],T.Call(atom["operator"],T.Parameter(0)))
    entry=T.constructed_definition(term,["SceneBefore"],registry[root["operator"]]["output"],registry)
    front=(signature=language.sig,library=[entry],output=language.output)
    image=only(filter(x->hasproperty(x,:prediction_probe),T.output_construction_seeds(front,family)))
    seed=T.pending_prediction(family,image)
    mktempdir() do dir
        trace=T.ExecutionTrace(T.RunStore(dir))
        Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
            seed_batch=IdDict{Any,Any}()
            predictions=IdDict{Any,Any}()
            for _ in 1:2
                seeds=T.initial_output_seeds(front,family;seed_batch)
                queue=(;front,family,seeds)
                T.take_output_seed!(queue,predictions)
                @test T.take_output_seed!(queue,predictions)==image
            end
        end
        @test trace.counters["initial_output_catalog_builds"]==1
        @test trace.counters["initial_output_catalog_reuses"]==1
        @test trace.counters["initial_output_predictions_deferred"]==2
        @test trace.counters["prediction_registry_builds"]==1
        @test trace.counters["prediction_registry_reuses"]==1
    end
    task=(;family,front,seeds=NamedTuple[seed,seed,seed])
    batch=IdDict{Any,Any}()
    first=T.take_output_seed!(task,batch)
    @test first==image
    frozen=only(values(batch))
    @test frozen.source.signature!==front.signature && frozen.source.library!==front.library
    empty!(first.signature["operators"])
    empty!(first.library)
    @test T.take_output_seed!(task,batch)==image
    @test frozen===only(values(batch))
    # A successful earlier use cannot hide an in-place change or a forged digest.
    front.signature["schema_version"]=2
    @test_throws ErrorException T.take_output_seed!(task,batch)
    @test only(task.seeds)===seed
    front.signature["schema_version"]=3
    old=entry["stable_id"]
    entry["stable_id"]="altered"
    @test_throws ErrorException T.take_output_seed!(task,batch)
    @test only(task.seeds)===seed
    entry["stable_id"]=old
    task.seeds[1]=merge(seed,(pending_prediction="wrong",))
    @test_throws ErrorException T.take_output_seed!(task,batch)
    @test only(task.seeds).pending_prediction=="wrong"
    task.seeds[1]=seed
    peer=deepcopy(task)
    @test T.take_output_seed!(task,batch)==T.take_output_seed!(peer,batch)==image
    @test length(batch)==2
end

@testset "复用缓冲区后只核对当前修订的精确原文" begin
    work=T.RevisionReadings()
    for n in (0,1,17,16383,16384,16385,65001,9,90000,0,42)
        raw=repeat("x",n)*"\n\t\\\"\x7f折"
        item=Any[Dict("source"=>raw,"answer"=>n),Any["",n,nothing,true],raw]
        @test T.revision_digest!(T.revision_json,work,item)==T.content_hash(T.JSON.json(item))
        @test String(copy(work.scratch))==T.JSON.json(item)
        @test T.revision_digest!(T.canonical_write,work,item)==T.semantic_hash(item)
        @test String(copy(work.scratch))==T.canonical_bytes(item)
        terms=Any[T.JSON.JSONText(T.JSON.json(item)),true,[],n]
        @test T.revision_digest!(T.revision_json,work,terms)==T.content_hash(T.JSON.json(terms))
        @test String(copy(work.scratch))==T.JSON.json(terms)
    end
end

@testset "修订行按规范内容复用，修改来源、相位与读数后立即分离" begin
    work=T.RevisionReadings()
    state=(;slots=Dict("x"=>0,"y"=>2),features=Dict("a"=>0,"b"=>3))
    row=(;before=0,after=1,state,capacity=9,phase=:final,reads=["before","event"])
    check(r)=begin
        version=T.revision_row!(work,r)
        @test version==T.semantic_hash([r.before,r.after,r.state,r.capacity,string(r.phase),r.reads])
        version
    end
    id=check(row)
    same=(features=Dict("b"=>3,"a"=>0),slots=Dict("y"=>2,"x"=>0))
    @test check(merge(deepcopy(row),(;state=same)))==id
    @test check(merge(row,(;guard_input=(;instance="second"))))==id
    @test length(work.rows)==1
    for change in ((;before=1),(;after=nothing),(;phase=:initial),(;capacity=nothing),
                   (;reads=reverse(row.reads)),(;reads=["before","other"]))
        @test check(merge(row,change))!=id
    end
    copy_row=deepcopy(row)
    row.state.features["a"]=7
    @test check(row)!=id
    row.state.slots["x"]=3
    @test check(row)!=id
    reverse!(row.reads)
    @test check(row)!=id
    @test check(copy_row)==id && length(work.rows)==10
    # Numeric equality alone cannot decide the canonical representation.
    @test check(merge(copy_row,(;before=false)))!=id
    @test check(merge(copy_row,(;phase="final")))==id
    @test work.seen_rows==15 && work.separate_rows==2
    @test isempty(T.RevisionReadings().rows)
end

@testset "排序按前缀复用关系读者，不合并不同端口或见证" begin
    first_read=T.RelationPredicate(["id"],["p"],Dict{String,Any}(),Dict{String,Any}(),"proof",
        Dict{String,Any}[],String[])
    second_read=T.EffectPortPredicate(2,first_read)
    left=T.CompetingGuards([T.MotionPredicate[first_read,T.RecentAction(4)],
        T.MotionPredicate[second_read,first_read]])
    right=T.CompetingGuards([T.MotionPredicate[left,T.RecentAction(3)],T.MotionPredicate[first_read]])
    terms=T.MotionPredicate[right,second_read]
    cache=T.relation_leaf_cache()
    @test isempty(cache)
    expected=T.MotionPredicate[a for term in terms for a in T.guard_leaves(term)
        if T.inner_predicate(a) isa T.RelationPredicate]
    got=T.ranking_relation_leaves!(cache,terms)
    @test got==expected==T.MotionPredicate[first_read,second_read,first_read,first_read,second_read]
    @test T.ranking_relation_leaves!(cache,terms)===got
    @test T.ranking_relation_leaves!(cache,copy(terms))!==got
    @test length(cache)==2
    plain=T.MotionPredicate[T.RecentAction(1)]
    absent=T.ranking_relation_leaves!(cache,plain)
    @test isempty(absent)
    @test T.ranking_relation_leaves!(cache,plain)===absent
    pop!(left.alternatives[2])
    revised=T.ranking_relation_leaves!(T.relation_leaf_cache(),terms)
    @test revised==T.MotionPredicate[first_read,second_read,first_read,second_read]
    @test length(got)==5
    role=T.RoleBoundary([((1,0),UInt8(2))],UInt8[1],["a"])
    wrapped=T.EffectPortPredicate(2,role)
    alt=T.CompetingGuards([T.MotionPredicate[right,role],T.MotionPredicate[wrapped]])
    withrole=T.MotionPredicate[alt,second_read]
    for extra in (T.MotionPredicate[],T.MotionPredicate[role],T.MotionPredicate[wrapped],
                  T.MotionPredicate[alt],T.MotionPredicate[first_read])
        terms2=[withrole;extra]
        stored=T.ranking_guard_leaves!(cache,terms2)
        @test stored===T.ranking_guard_leaves!(cache,terms2)
        allterms=[a for t in terms2 for a in T.guard_leaves(t)]
        hits=filter(a->a isa T.RoleBoundary,allterms)
        @test stored.role==T.role_boundary_condition((;atoms=terms2))==(length(hits)==1 ? role : nothing)
        @test stored.relations==filter(a->T.inner_predicate(a) isa T.RelationPredicate,allterms)
    end
    previous=T.ranking_guard_leaves!(T.relation_leaf_cache(),withrole)
    @test previous.role===role
    push!(alt.alternatives[2],role)
    @test isnothing(T.ranking_guard_leaves!(T.relation_leaf_cache(),withrole).role)
    @test previous.role===role
end
end

module V22RevisionEncoding
using Test,TddESCat
const T=TddESCat

@testset "修订的字段原文保持异构槽位、转义与空数值列" begin
    work=T.RevisionReadings()
    shared=T.ScalarFrontier()
    push!(shared.order,"真")
    empty_terms=T.revision_reading!(work,shared)
    empty_text=T.revision_version_column!(work,empty_terms)
    @test T.JSON.json(empty_text)=="[]"
    prior=nothing
    for i in 1:4
        for j in 1:300
            term=T.ScalarProgram(big(13)^j,(string(i),"折\n\t\"\\"))
            shared.claims[term,(("图像",j),)]=(;answers=Dict("真"=>:positive))
        end
        terms=T.revision_reading!(work,shared)
        text=T.revision_version_column!(work,terms)
        @test T.JSON.json(text)==T.JSON.json(T.numeric_meaning(shared))
        @test length(work.term_text)==length(work.expressions)==300i
        fields=Any["机制",[(;label=:符号,items=["转义\n\t"])],false,true,["scope"],
            (["真"],text,String[]),(["\""],empty_text,[""]),(["新"],text,["读数"])]
        @test T.revision_digest!(T.revision_version_json,work,fields)==T.content_hash(T.JSON.json(fields))
        @test String(copy(work.scratch))==T.JSON.json(fields)
        isnothing(prior) || @test T.JSON.json(T.revision_version_column!(work,prior))==T.JSON.json(prior)
        prior=terms
    end
    @test T.JSON.json(T.revision_version_column!(work,copy(prior)))==T.JSON.json(prior)
end

@testset "单条件与复合条件按同一顺序出证，首次发布的槽位不得回写内部次序" begin
    work=T.RevisionReadings()
    syntax=T.RevisionSyntax()
    f=T.ScalarFrontier()
    push!(f.order,"初")
    one=(("特征，甲",1),)
    two=(only(one),("特征，乙",0))
    term=T.ScalarProgram(big(2)^111+17,("端口\n\"\\",))
    for guard in (two,(),one)
        f.claims[term,guard]=(;answers=T.NumericHistory(Dict("初"=>:positive),false))
    end
    group=T.revision_reading!(work,f)
    @test group==T.numeric_meaning(f)
    @test length(work.single_indices)==1 && length(work.indices)==2
    @test sort!([collect(values(work.single_indices));collect(values(work.indices))])==[1,2,3]
    versions=T.revision_version_column!(work,group)
    @test T.JSON.json(versions)==T.JSON.json(group)
    @test_throws Base.CanonicalIndexError setindex!(versions,versions[2],1)
    fallback=T.revision_version_column!(work,copy(group))
    fields=Any["机制",(["初"],fallback,[]),(["初"],versions,["旧"])]
    @test T.revision_digest!(T.revision_version_json,work,fields)==T.content_hash(T.JSON.json(fields))
    meaning=(;numeric=[group,group],conditions=[],effect="原始",feasible=true)
    first=T.revision_evidence!(syntax,meaning,nothing,work)
    @test first.digest==T.semantic_hash(meaning)
    a,b=first.meaning.numeric
    @test a.slots!==b.slots && a.slots!==work.projections[group]
    reverse!(a.slots)
    @test collect(a)!=group && collect(b)==group
    again=T.revision_evidence!(syntax,meaning,nothing,work)
    @test collect.(again.meaning.numeric)==[group,group]
    @test again.digest==first.digest
    @test T.canonical_bytes(work.semantic_text[group])==T.canonical_bytes(group)
    f.claims[term,one].answers["初"]=:counterexample
    withdrawn=T.revision_reading!(work,f)
    @test withdrawn==T.numeric_meaning(f) && length(withdrawn)==2
    @test T.JSON.json(versions)==T.JSON.json(group)
    @test T.canonical_bytes(work.semantic_text[group])==T.canonical_bytes(group)
    f.claims[term,one].answers["初"]=:positive
    @test T.revision_reading!(work,f)===group
end
end
