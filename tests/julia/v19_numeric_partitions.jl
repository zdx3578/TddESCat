using Test,TddESCat

@testset "重拟合键、缺测与覆盖接管保持原始判决次序" begin
    T=TddESCat
    # Existing checkpoints use the nested tuple hash, including the seed
    # supplied by a surrounding dictionary key.
    for code in BigInt[0,1,-1,big(2)^129+1], ports in ((),("a",),("","b"),ntuple(string,39)),
        seed in (UInt(0),UInt(1),typemax(UInt))
        term=T.ScalarProgram(code,ports)
        @test hash(term,seed)==hash((term.code,term.ports),seed)
        @test hash((term,(("k",0),)),seed)==hash(((term.code,term.ports),(("k",0),)),seed)
    end
    f=T.ScalarFrontier()
    term=T.ScalarProgram(0)
    guards=[(),(("a",0),),(("a",1),),(("missing",0),),(("missing",0),("a",1))]
    # Each key gets its own history, even when several give the same answer.
    for g in guards
        T.schedule_numeric!(f,term,g;immediate=true)
    end
    ordered=copy(f.work)
    for (e,x,y,v) in (("e2",0,0,0),("e1",1,0,1),("e2",0,nothing,1),("e1",1,1,nothing))
        state=(;features=isnothing(v) ? Dict{String,Int}() : Dict("a"=>v),slots=Dict{String,Int}())
        T.observe_numeric!(f,e,x,y,state)
        @test f.work[eachindex(ordered)]==ordered
        for g in guards, event in f.order
            @test f.claims[(term,g)].answers[event]===T.numeric_verdict(term,g,f.rows[event])
        end
    end
    @test allunique(objectid(f.claims[(term,g)].answers) for g in guards)
    # A fixed-length map with a missing row cannot own a reusable plan.
    answers=Dict("e2"=>:positive,"stale"=>:counterexample)
    batch=T.RefitSeedBatch(T.RefitSingletons(f))
    T.seed_singletons!(f,term,(;answers),nothing,batch)
    @test isempty(batch.plans) && isempty(batch.run.issued)
    @test batch.run.requested==batch.run.scheduled==0
    # A partial answer already visible to another frontier must split
    # before completing a cover, even if ordinary syntax later finds it.
    source=T.ScalarFrontier()
    guard=(("a",0),("missing",0))
    key=(term,guard)
    partial=T.NumericHistory()
    partial["e2"]=T.numeric_verdict(term,guard,f.rows["e2"])
    source.claims[key]=f.claims[key]=(;answers=partial,cover_only=true)
    work=copy(f.work)
    T.schedule_numeric!(f,term,guard;immediate=true,cover_only=true,source)
    @test haskey(f.claims[key].answers,"e1") && !haskey(source.claims[key].answers,"e1")
    @test f.claims[key].answers!==partial && f.claims[key].cover_only
    T.schedule_numeric!(f,term,guard;immediate=true,source)
    @test !f.claims[key].cover_only && source.claims[key].cover_only && f.work==work
end

@testset "数值守卫只共享同一前缀的完整回答，缺测、证据顺序与许可独立" begin
    T=TddESCat
    function panel()
        f=T.ScalarFrontier()
        for i in reverse(1:23)
            event="event-$i"
            features=Dict("a"=>i%2,"b"=>i%2,"c"=>i%3,"other"=>i%2)
            i==7 && delete!(features,"other")
            i==13 && (delete!(features,"a"); delete!(features,"b"))
            slots=Dict{String,Int}("q"=>i%2)
            i==11 && empty!(slots)
            state=(;features,slots)
            push!(f.order,event)
            f.rows[event]=(;before=i==19 ? nothing : i%2,after=i==5 ? nothing : 0,
                state,phase=:final,capacity=nothing,reads=[event])
        end
        append!(f.literals,sort!(unique([entry for row in values(f.rows)
            for entry in Tuple.(collect(row.state.features))])))
        for term in [T.ScalarProgram(0),T.ScalarProgram(1),T.ScalarProgram(2),T.ScalarProgram(0,("q",))]
            T.remember_term!(f,term;immediate=true)
        end
        f
    end
    guards=[(),(("a",0),),(("b",0),),(("other",1),),(("c",1),),
        (("a",0),("c",1)),(("c",1),("a",0)),(("no",1),("b",1))]
    for branch in (:ordinary,:joint,:refit)
        f=panel()
        projection=branch===:ordinary ? T.NumericSeedBatch() :
            branch===:joint ? T.numeric_partition_batch() : T.RefitSeedBatch(T.RefitSingletons(f))
        trace=T.ExecutionTrace("","test",ReentrantLock(),"","",0,0,Dict(),Dict())
        expected=0
        Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
            for term in f.terms, guard in guards
                key=T.schedule_numeric!(f,term,guard;immediate=true,projection,cover_only=branch===:joint)
                answers=f.claims[key].answers
                reference=Dict{String,Symbol}()
                for e in f.order
                    r=f.rows[e]
                    reference[e]=T.numeric_verdict(term,guard,r)
                    if !isempty(guard) && all(a->get(r.state.features,a[1],nothing)==a[2],guard)
                        expected+=!isnothing(r.before) && !isnothing(r.after)
                    end
                end
                @test collect(answers)==collect(reference)
                # Already scheduled and complete, no new projection opportunity.
                T.schedule_numeric!(f,term,guard;immediate=true,projection,cover_only=branch===:joint)
            end
        end
        fresh=length(f.terms)*(length(guards)-1)
        @test trace.counters==Dict("numeric_guard_image_opportunities"=>fresh,
            "numeric_guard_image_rows"=>fresh*length(f.order),
            "numeric_guard_image_builds"=>length(projection.images.columns),
            "numeric_guard_image_reuses"=>fresh-length(projection.images.columns),
            "numeric_guard_image_evaluations_saved"=>expected)
        a=f.claims[(first(f.terms),guards[2])].answers
        b=f.claims[(first(f.terms),guards[3])].answers
        c=f.claims[(f.terms[2],guards[2])].answers
        @test a!==b && b!==c && a.entries===b.entries===c.entries
        @test b["event-13"]==:unresolved && b["event-5"]==:outside
        @test allunique(objectid(r.answers) for r in values(f.claims))
        @test length(projection.images.columns)<length(f.claims)-length(f.terms)
        @test T.valid_numeric_claim(f,f.claims[(first(f.terms),guards[2])])==(branch!==:joint)
        # Restore prior to any intervention, then split the two leaves separately.
        reopened=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(f))))
        @test reopened.order==f.order && reopened.work==f.work && reopened.claims==f.claims
        k=(first(f.terms),guards[2])
        reopened.claims[k].answers["event-2"]=:counterexample
        @test reopened.claims[k].answers["event-2"]==:counterexample
        @test reopened.claims[(first(f.terms),guards[3])].answers["event-2"]==:positive
        @test a["event-2"]==:positive
        delete!(a,"event-4")
        @test !haskey(a,"event-4") && haskey(b,"event-4") && haskey(c,"event-4")
        @test a.entries!==b.entries && b.entries===c.entries
        # The projection is bound to this frozen occurrence order.
        reverse!(f.order)
        @test_throws ErrorException T.schedule_numeric!(f,first(f.terms),(("c",0),);immediate=true,projection)
    end
    # A stale equal-length map or a missing answer must take the raw path.
    for fake in (false,true)
        f=panel()
        term=first(f.terms)
        raw=f.claims[(term,())].answers
        delete!(raw,"event-2")
        fake && (raw["elsewhere"]=:positive)
        projection=T.NumericSeedBatch()
        trace=T.ExecutionTrace("","test",ReentrantLock(),"","",0,0,Dict(),Dict())
        key=Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
            T.schedule_numeric!(f,term,guards[2];immediate=true,projection)
        end
        reason=fake ? "numeric_guard_image_invalid_base" : "numeric_guard_image_incomplete"
        @test trace.counters==Dict("numeric_guard_image_opportunities"=>1,reason=>1)
        a=f.claims[key].answers
        @test !a.shared && a["event-2"]==:positive && !haskey(a,"elsewhere")
        @test all(a[e]==T.numeric_verdict(term,guards[2],f.rows[e]) for e in f.order)
    end
    source=panel()
    term=first(source.terms)
    key=T.schedule_numeric!(source,term,guards[2])
    previous=source.claims[key].answers
    previous["event-2"]=:unresolved
    fork=T.advanced_numeric_frontier(source,0)
    T.schedule_numeric!(fork,term,guards[2];immediate=true,source,projection=T.NumericSeedBatch())
    @test length(previous)==1 && length(fork.claims[key].answers)==length(fork.order)
    @test fork.claims[key].answers["event-2"]==previous["event-2"]==:unresolved
end

@testset "同一数值前沿的反例分区仅生成一次证明" begin
    T=TddESCat
    state(i)=(;features=Dict("a"=>i,"b"=>i),slots=Dict{String,Int}())
    function learn!(f,event,i,y;instance="g")
        T.observe_numeric!(f,event,0,y,state(i);guard_input=(;instance,meters=()))
    end
    Base.ScopedValues.with(T.NUMERIC_GUARD_COVER=>true) do
        f=T.ScalarFrontier()
        learn!(f,"p",0,0)
        learn!(f,"n",1,1)
        key(i,s)=(T.ScalarProgram(i),((s,0),))
        claims=[f.claims[key(i,s)] for i in (0,1) for s in ("a","b")]
        proofs=[c.numeric_cover for c in claims]
        @test all(p->p.anchor=="p" && p.negatives==["n"],proofs)
        @test all(p->p.cover===first(proofs).cover,proofs)
        @test proofs[1].negatives===proofs[3].negatives
        @test allunique([p.expression for p in proofs])
        @test all(claims[i].answers !== claims[j].answers for i in eachindex(claims) for j in 1:i-1)
        @test all(c->c.answers==Dict("p"=>:positive,"n"=>:outside),claims)
        @test all(p->p.cover.requirements==[(source="n",columns=[1])],proofs)
        restored=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(f))))
        @test restored.claims==f.claims
        @test restored.claims[key(0,"a")].numeric_cover.cover===restored.claims[key(1,"b")].numeric_cover.cover
        learn!(restored,"n2",2,1)
        @test restored.claims[key(0,"a")].numeric_cover.negatives==["n","n2"]
        @test first(proofs).negatives==["n"]
        learn!(restored,"counter",0,1)
        @test isnothing(restored.claims[key(0,"a")].numeric_cover)
        @test restored.claims[key(0,"a")].answers["counter"]==:counterexample
        @test !haskey(f.claims[key(0,"a")].answers,"counter")
        learn!(f,"different",2,1;instance="other")
        @test isnothing(f.claims[key(0,"a")].numeric_cover)
    end
end

@testset "相同训练判决推导守卫，未来反例仍可拆分" begin
    T=TddESCat
    function prepared()
        f=T.ScalarFrontier()
        for (e,x,y,features) in (("left",0,0,Dict("a"=>0,"b"=>0)),("right",0,1,Dict("a"=>1,"b"=>1)),
                ("missing",0,0,Dict("a"=>0)))
            push!(f.order,e)
            state=(;features,slots=Dict{String,Int}())
            f.rows[e]=(;state,before=x,after=y,phase=:final,guard_input=(instance="g",meters=()))
        end
        push!(f.literals,("a",0),("b",0))
        for code in (0,1,2)
            T.remember_term!(f,T.ScalarProgram(code);immediate=true)
        end
        return f
    end
    Base.ScopedValues.with(T.NUMERIC_GUARD_COVER=>true) do
        f,ref=prepared(),prepared()
        seeds=T.NumericSeedBatch()
        batch=T.numeric_partition_batch()
        for term in f.terms
            T.seed_numeric_guards!(ref,term)
            T.seed_numeric_guards!(f,term;batch,seeds)
        end
        @test f.claims==ref.claims && f.work==ref.work
        @test seeds.reuses==2 && seeds.projected==4
        key(i,k)=(T.ScalarProgram(i),((k,0),))
        @test f.claims[key(0,"b")].answers["missing"]==:unresolved
        @test f.claims[key(0,"a")].answers!==f.claims[key(1,"a")].answers
        T.observe_numeric!(f,"split",1,1,(features=Dict("a"=>0),slots=Dict{String,Int}());
            guard_input=(instance="g",meters=()))
        @test f.claims[key(0,"a")].answers["split"]==:positive
        @test f.claims[key(1,"a")].answers["split"]==:counterexample
        partial=prepared()
        delete!(partial.claims[(first(partial.terms),())].answers,"missing")
        isolated=T.NumericSeedBatch()
        T.seed_numeric_guards!(partial,first(partial.terms);seeds=isolated)
        @test isempty(isolated.patterns)
    end
end

@testset "数值声明按列归档，判决内容共享而可变表独立" begin
    T=TddESCat
    terms=T.ScalarProgram.(1:10)
    guard(j)=(("feature",j),)
    key(i,j)=(terms[i],guard(j))
    table=T.ScalarClaimTable()
    evidence=[1]
    for i in eachindex(terms), j in 1:6
        answers=Dict("p"=>:positive,"q"=>:outside)
        expression=(;code=string(i),ports=(),guard=guard(j))
        table[key(i,j)]=j==1 ? (;answers) : j==2 ? (;answers,cover_only=true) :
            j==3 ? (;answers,numeric_cover=nothing) : (;answers,cover_only=false,numeric_cover=(;expression,evidence))
    end
    shared=table[key(1,1)].answers
    other=table[key(2,1)].answers
    table[key(1,2)]=(;answers=shared)
    long=Dict("e$i"=>:positive for i in 1:200)
    epoch=T.CognitiveEpoch()
    work=Tuple[collect(keys(table)); [key(1,1),key(1,1)]]
    function save_columns()
        root=T.pack_cognition((;table,shared,other,evidence,long,work);epoch).root
        T.parse_json(T.JSON.json((;schema_version=1,types=epoch.types,nodes=epoch.nodes,root)))
    end
    raw=save_columns()
    entry(w)=w["nodes"][epoch.objects[table]]
    snapshot(w,d)=w["nodes"][epoch.objects[d]]
    @test entry(raw)[1]=="scalar_claims"
    # Even if the key and proof columns match, mutable children are still
    # visited and the answer column is built against the new root.
    live=epoch.nodes[epoch.objects[table]]
    canonical=[ref[2] for column in live[2:4] for ref in column]
    @test epoch.edges[epoch.objects[table]][1:length(canonical)]==canonical
    # A known slot avoids an identity lookup. The parent still emits
    # every edge in the original order and the child is visited normally.
    checked=Int[]
    visited=Int[]
    visit_known=function(v,i,compact)
        @test compact && v===epoch.by_slot[i]
        push!(visited,i)
        T.ScalarWireRef(i)
    end
    repeated_entry=T.repeated_claim_columns(table,live,epoch.by_slot,visit_known,checked)
    @test checked==visited==canonical
    @test all(repeated_entry[i]===live[i] for i in 2:5)
    # Reopened references can use a valid non-native integer. They must
    # retain every edge just like the writer's ordinary Int representation.
    for cast in (Int32,UInt,BigInt)
        wide=deepcopy(live)
        for column in wide[2:4], ref in column
            ref[2]=cast(ref[2])
        end
        empty!(checked)
        empty!(visited)
        restored=T.repeated_claim_columns(table,wide,epoch.by_slot,visit_known,checked)
        @test all(restored[i]===wide[i] for i in 2:5)
        @test checked==visited==canonical
    end
    for bad in (Any["bad",1],Any["ref",0],Any["ref",true],
                Any["ref",1.0],Any["ref",big(typemax(UInt))+2],Any["ref",1,1])
        altered=deepcopy(live)
        altered[4][end]=bad
        empty!(checked)
        empty!(visited)
        @test_throws ErrorException T.repeated_claim_columns(table,altered,epoch.by_slot,visit_known,checked)
        @test isempty(checked) && isempty(visited)
    end
    missing=copy(epoch.by_slot)
    missing[last(canonical)]=nothing
    @test_throws ErrorException T.repeated_claim_columns(table,live,missing,visit_known,checked)
    @test isempty(checked) && isempty(visited)
    initial=deepcopy(epoch.edges)
    @test save_columns()==raw
    @test epoch.edges==initial
    function repeated()
        visits=Any[]
        claims=T.repeated_claim_columns(table,live,epoch.by_slot,v->push!(visits,v))
        if isnothing(claims)
            @test isempty(visits)
        else
            @test claims[5]===live[5] && isempty(claims[6])
            @test length(visits)==sum(length,live[2:4])
        end
        claims
    end
    @test !isnothing(repeated())
    push!(evidence,2)
    @test !isnothing(repeated())
    @test T.unpack_cognition(save_columns()).evidence==[1,2]
    pop!(evidence)
    before=table[key(1,4)]
    cover=before.numeric_cover
    table[key(1,4)]=merge(before,(;numeric_cover=merge(cover,(;expression=merge(cover.expression,(;code="0"))))))
    @test isnothing(repeated())
    table[key(1,4)]=merge(before,(;numeric_cover=merge(cover,(;evidence=copy(evidence)))))
    @test isnothing(repeated())
    table[key(1,4)]=merge(before,(;cover_only=true))
    @test isnothing(repeated())
    table[key(1,4)]=before
    @test !isnothing(repeated())
    @test isnothing(T.repeated_claim_columns(table,nothing,epoch.by_slot,identity))
    @test isnothing(T.repeated_claim_columns(table,Any["dict"],epoch.by_slot,identity))
    @test T.unpack_cognition(save_columns()).evidence==[1]
    @test snapshot(raw,shared)[1]=="answer_map"
    @test snapshot(raw,shared)==snapshot(raw,other)
    @test snapshot(raw,long)[1]=="dict"
    @test snapshot(raw,work)[1]=="scalar_work"
    @test length(entry(raw))==7 && length(entry(raw)[7])==1
    @test count(T.strict_integer,entry(raw)[6])==length(table)-3
    @test length(epoch.objects)<2length(table)
    # Both the wire and the retained slot vectors must preserve order.
    unpackref=ref->epoch.by_slot[ref[2]]
    for I in (UInt,BigInt)
        block=deepcopy(entry(raw))
        block[5]=[I.(row) for row in block[5]]
        block[6]=Any[T.strict_integer(ref) ? I(ref) : ref for ref in block[6]]
        before=T.restore_scalar_claims(block,unpackref)
        @test eltype(first(block[5]))===I
        retained=T.restore_scalar_claims(block,unpackref,true)
        positions=block[5]
        @test positions isa Vector{NTuple{3,Int}}
        after=T.restore_scalar_claims(block,unpackref,true)
        @test positions===block[5]
        @test before==retained==after==table
        @test collect(keys(before))==collect(keys(retained))==collect(keys(after))
        @test retained[key(1,1)].answers===after[key(1,2)].answers===shared
        @test before[key(1,4)].answers!==after[key(1,4)].answers
        @test after[key(1,4)].numeric_cover.evidence===evidence
    end
    for j in 1:3, bad in (false,1.0,-1,0,2,big(typemax(UInt))+2)
        block=deepcopy(entry(raw))
        rows=block[5]
        rows[1][j]=bad
        @test_throws ErrorException T.restore_scalar_claims(block,unpackref,true)
        @test rows===block[5]
    end
    for bad in (true,0,big(typemax(UInt))+2)
        block=deepcopy(entry(raw))
        rows=block[5]
        block[6][end]=bad
        @test_throws ErrorException T.restore_scalar_claims(block,unpackref,true)
        @test rows===block[5]
    end
    for suffix in ((contrast_only=7,),(numeric_cover=(expression=nothing,),))
        block=deepcopy(entry(raw))
        rows=block[5]
        decode=ref->ref===block[4][1] ? suffix : unpackref(ref)
        @test_throws ErrorException T.restore_scalar_claims(block,decode,true)
        @test rows===block[5]
    end
    restored_epoch=T.CognitiveEpoch()
    # A live writer owns its decoded node vector. Keep the original wire image separate.
    r=T.unpack_cognition(deepcopy(raw);epoch=restored_epoch)
    @test r.table==table && r.long==long && r.work==work
    @test r.shared===r.table[key(1,1)].answers===r.table[key(1,2)].answers
    @test r.other===r.table[key(2,1)].answers && r.shared!==r.other
    @test r.table[key(1,4)].numeric_cover.evidence===r.evidence
    @test length(Set(objectid(v.answers) for v in values(r.table)))==length(table)-1
    @test !isempty(restored_epoch.nodes)
    # Independently materialise the legacy arrays, including both repeats.
    old_pairs=Any[Any[Any["ref",epoch.objects[k[1]]],Any["ref",epoch.objects[k[2]]]] for k in work]
    @test snapshot(raw,work)[2]==old_pairs
    for snapshot_epoch in (epoch,restored_epoch)
        queue=snapshot_epoch.nodes[epoch.objects[work]][2]
        slots=snapshot_epoch.nodes[epoch.objects[table]][5]
        @test isbitstype(eltype(queue)) && sizeof(queue)==2sizeof(Int)*length(work)
        @test isbitstype(eltype(slots)) && sizeof(slots)==3sizeof(Int)*length(table)
        @test T.JSON.json(queue)==T.JSON.json(old_pairs)
        @test T.JSON.json(slots)==T.JSON.json(entry(raw)[5])
        @test queue[end]==queue[end-1]
        @test_throws BoundsError queue[1][1][3]
    end
    for bad in (0,-1,true,1.0,length(raw["nodes"])+1)
        broken=deepcopy(raw)
        snapshot(broken,work)[2][end][1][2]=bad
        @test_throws ErrorException T.unpack_cognition(broken;epoch=T.CognitiveEpoch())
    end
    popfirst!(r.work)
    reverse!(r.work)
    @test T.unpack_cognition(raw).work==work
    r.shared["p"]=:counterexample
    @test r.other["p"]==:positive
    packed=T.pack_cognition(r;epoch=restored_epoch)
    current=T.parse_json(T.JSON.json((;schema_version=1,types=restored_epoch.types,
        nodes=restored_epoch.nodes,packed.root)))
    @test T.unpack_cognition(current).table==r.table
    @test T.unpack_cognition(current).work==reverse(work[2:end])
    @test T.unpack_cognition(raw).table==table
    other["p"]=:unresolved
    second=save_columns()
    @test T.unpack_cognition(second).table==table
    @test snapshot(second,shared)!=snapshot(second,other)
    @test T.unpack_cognition(raw).other["p"]==:positive
    for bad in (0,true,2,1.0)
        broken=deepcopy(raw)
        column=entry(broken)[6]
        column[findfirst(T.strict_integer,column)]=bad
        @test_throws ErrorException T.unpack_cognition(broken)
    end
    unused=deepcopy(raw)
    push!(entry(unused)[7],first(entry(unused)[7]))
    @test_throws ErrorException T.unpack_cognition(unused)
    for bad in (0,true,3,100)
        broken=deepcopy(raw)
        entry(broken)[5][1][1]=bad
        @test_throws ErrorException T.unpack_cognition(broken)
    end
    broken=deepcopy(raw)
    pop!(entry(broken)[6])
    @test_throws ErrorException T.unpack_cognition(broken)
    broken=deepcopy(raw)
    cells=broken["nodes"][snapshot(broken,shared)[2][2]][2]
    cells[3]=cells[1]
    @test_throws ErrorException T.unpack_cognition(broken)
    table[key(1,3)]=table[key(1,4)]
    @test entry(save_columns())[1]=="dict"
    @test T.unpack_cognition(save_columns()).table==table
    table[key(1,3)]=(;answers=shared,unknown=true)
    @test entry(save_columns())[1]=="dict"
    @test T.unpack_cognition(save_columns()).table==table
end

@testset "重复封存逐字段核对端口、守卫和原始见证身份" begin
    T=TddESCat
    slots=[(1,1,1)]
    guards=((),(("f",1),),(("f",1),("g",2)))
    for ports in ((),("p",),("","p"),ntuple(string,35)), guard in guards
        term=T.ScalarProgram(17,ports)
        key=(term,guard)
        code=string(term.code)
        expression=(;code,ports,guard)
        evidence=[1]
        rest=(;anchor="e",evidence,extension=(;order=("x","y")))
        extra=(;numeric_cover=rest)
        claim=(;answers=T.NumericHistory(),numeric_cover=(;expression,rest...))
        matches(c,e=extra)=T.same_scalar_claim(key,c,slots,1,Any[term],Any[guard],Any[e],[code])
        @test matches(claim)
        @test matches(merge(claim,(;answers=Dict("e"=>:positive))))
        @test !matches(merge(claim,(;answers="missing")))
        @test !matches(merge(claim,(;cover_only=false)))
        @test !matches(merge(claim,(;cover_only=false)),merge(extra,(;cover_only=false)))
        @test matches((;claim.answers,cover_only=false,claim.numeric_cover),(;cover_only=false,extra...))
        @test !matches(claim,(;numeric_cover=merge(rest,(;evidence=copy(evidence)))))
        @test !matches(claim,(;numeric_cover=(;evidence,anchor="e",rest.extension)))
        @test !matches(claim,(;numeric_cover=merge(rest,(;extension=(;order=("y","x"))))))
        # Old tuple equality checks exact layout even when == identifies
        # a value written with abstract field types.
        wide=NamedTuple{(:code,:ports,:guard),Tuple{AbstractString,Tuple,Tuple}}((code,ports,guard))
        @test wide==expression && wide!==expression
        for expr in (wide,(;ports,code,guard),(;code,ports,guard,future=true),(;code,ports),
                     (;code="017",ports,guard),(;code,ports=(ports...,"q"),guard),
                     (;code,ports,guard=(guard...,("extra",3))),nothing)
            broken=merge(claim,(;numeric_cover=(;expression=expr,rest...)))
            @test !matches(broken)
            @test isnothing(T.scalar_claim_suffix(broken,key,code))
        end
        late=merge(claim,(;numeric_cover=(;rest...,expression)))
        @test !matches(late)
        @test isnothing(T.scalar_claim_suffix(late,key,code))
        push!(evidence,2)
        @test matches(claim) && extra.numeric_cover.evidence==[1,2]
    end
end

@testset "私有答案遇到外部别名时恢复可变身份" begin
    T=TddESCat
    buckets=Dict{UInt,Vector{Tuple{T.ScalarAnswerMap,Int}}}()
    original=Dict("a"=>:positive,"b"=>:outside)
    @test T.scalar_snapshot_slot!(buckets,original,1)==1
    @test T.scalar_snapshot_slot!(buckets,copy(original),2)==1
    # Force a collision independently of the Julia hash seed.
    only(values(buckets))[1]=(Dict("a"=>:counterexample,"b"=>:outside),1)
    @test T.scalar_snapshot_slot!(buckets,original,2)==2
    @test T.scalar_snapshot_slot!(buckets,copy(original),3)==2
    key(i)=(T.ScalarProgram(i),())
    function claims()
        T.ScalarClaimTable(key(i)=>(;answers=Dict("a"=>:positive,"b"=>:outside)) for i in 1:40)
    end
    function save(root,epoch;stable_owners=nothing)
        packed=T.pack_cognition(root;epoch,stable_owners)
        wire=T.JSON.json((;schema_version=1,packed.root,epoch.nodes,epoch.types))
        return T.unpack_cognition(T.parse_json(wire))
    end
    for crossed in (false,true)
        epoch=T.CognitiveEpoch()
        one=claims()
        owner=(;one,)
        initial=save(owner,epoch)
        @test initial.one==one
        @test count(m->haskey(epoch.objects,m.answers),values(one))==0
        @test initial.one[key(1)].answers!==initial.one[key(2)].answers
        m=one[key(1)].answers
        extra=if crossed
            two=claims()
            two[key(3)]=(;answers=m)
            two
        else
            m
        end
        stable=Base.IdSet()
        push!(stable,owner)
        root=(;owner,extra)
        result=save(root,epoch;stable_owners=stable)
        same=crossed ? result.extra[key(3)].answers : result.extra
        @test same===result.owner.one[key(1)].answers
        @test haskey(epoch.objects,m)
        same["b"]=:counterexample
        @test result.owner.one[key(1)].answers["b"]==:counterexample
        @test result.owner.one[key(2)].answers["b"]==:outside
        @test initial.one[key(1)].answers["b"]==:outside
        m["a"]=:unresolved
        @test save(root,epoch).owner.one==one
    end
end

@testset "休眠标记保持声明按列封存及独立纠错" begin
    T=TddESCat
    table=T.ScalarClaimTable()
    for i in 1:8, j in 0:6
        key=(T.ScalarProgram(i),iszero(j) ? () : (("tag",j),))
        answers=Dict("a"=>:positive,"b"=>:outside)
        table[key]=iszero(j) ? (;answers,contrast_only=0) : (;answers)
    end
    epoch=T.CognitiveEpoch()
    root=T.pack_cognition(table;epoch).root
    @test epoch.nodes[epoch.objects[table]][1]=="scalar_claims"
    w=T.parse_json(T.JSON.json((;schema_version=1,types=epoch.types,nodes=epoch.nodes,root)))
    decoded=T.unpack_cognition(w)
    @test decoded==table
    a,b=map(i->decoded[(T.ScalarProgram(i),())],(1,2))
    a.answers["a"]=:counterexample
    @test b.answers["a"]===:positive
    @test b.contrast_only===0
    @test !T.valid_scalar_suffix((;contrast_only=false))
    @test !T.valid_scalar_suffix((;contrast_only=0,cover_only=true))
end

@testset "数值问题按实收顺序入队，事件、回答与特征索引重排不改变恢复结果" begin
    T=TddESCat
    f=T.ScalarFrontier()
    term=T.ScalarProgram(0)
    # Each positive has a distinct single-literal solution. Visiting the
    # answer hash table in either physical order would enqueue a different
    # sequence and affect partial searches.
    for i in 17:-1:1
        e="row-$i"
        push!(f.order,e)
        features=Dict("q-$j"=>Int(i==j) for j in 2:17)
        f.rows[e]=(;state=(;features,slots=Dict{String,Int}()),before=0,after=Int(i==1),
            phase=:final,reads=[e,"r-$i"],guard_input=nothing)
        i>1 && push!(f.literals,("q-$i",1))
    end
    T.remember_term!(f,term;immediate=true)
    raw=T.scalar_checkpoint(f)
    function rehash(d)
        dst=sizehint!(empty(d),1024)
        for (k,v) in reverse(collect(d))
            dst[k]=v
        end
        return dst
    end
    prior=f.rows
    f.rows=rehash(prior)
    @test collect(keys(prior))!=collect(keys(f.rows))
    for (e,r) in f.rows
        f.rows[e]=merge(r,(;state=merge(r.state,(;features=rehash(r.state.features)))))
    end
    unconditional=(term,())
    orig=f.claims[unconditional].answers
    f.claims[unconditional]=(;answers=rehash(orig))
    @test collect(keys(orig))!=collect(keys(f.claims[unconditional].answers))
    @test T.scalar_checkpoint(f)==raw
    restore=T.restore_scalar(T.parse_json(T.JSON.json(raw)))
    @test T.scalar_checkpoint(restore)==raw
    batch=T.NumericSeedBatch()
    T.seed_singletons!(f,term,f.claims[unconditional],nothing,batch)
    T.seed_singletons!(restore,only(restore.terms),restore.claims[unconditional],nothing,nothing)
    @test f.work==restore.work
    @test [only(k[2]) for k in f.work if !isempty(k[2])]==f.literals
    @test first.(only(keys(batch.patterns)))==f.order
    @test T.scalar_checkpoint(f)==T.scalar_checkpoint(restore)
    reverse!(restore.rows[first(f.order)].reads)
    @test T.scalar_checkpoint(f)!=T.scalar_checkpoint(restore)
    reverse!(restore.rows[first(f.order)].reads)
    @test T.scalar_checkpoint(f)==T.scalar_checkpoint(restore)
    reverse!(restore.order)
    @test T.scalar_checkpoint(f)!=T.scalar_checkpoint(restore)
end

@testset "数值单项按首个正例顺序展开，缺列、改证与角色同义保持逐原子语义" begin
    T=TddESCat
    function prepared(calibrated)
        f=T.ScalarFrontier()
        for (id,x,other) in (("e3",0,2),("e1",0,1),("e4",1,1),("e2",2,nothing))
            features=Dict("value"=>x,"role-members"=>x,"a"=>x,"latent"=>x)
            isnothing(other) || (features["b"]=other)
            state=(;features,slots=Dict(k=>x for k in T.COMPONENT_COUNT_FEATURES))
            capacity=calibrated && id=="e2" ? 3 : nothing
            push!(f.order,id)
            f.rows[id]=(;before=x,after=0,phase=:final,state,capacity)
        end
        append!(f.literals,[(name,i) for i in 0:2 for name in ("b","role-members","a","value")])
        return f
    end
    function enumerate_atoms(f,answers,calibrated)
        result=T.NumericAtom[]
        for e in f.order
            get(answers,e,nothing)==:positive || continue
            for (k,v) in sort!(collect(f.rows[e].state.features);by=first)
                (k,v) in f.literals || continue
                !calibrated && k=="role-members" && continue
                valid=true
                for n in f.order
                    get(answers,n,nothing)==:counterexample || continue
                    row=f.rows[n].state.features
                    if !haskey(row,k) || row[k]==v
                        valid=false
                        break
                    end
                end
                valid && push!(result,(k,v))
            end
        end
        return unique(result)
    end
    choices=(:positive,:counterexample,:unknown,nothing)
    Base.ScopedValues.with(T.NUMERIC_ROLE_DEMAND=>true) do
        for calibrated in (true,false)
            f=prepared(calibrated)
            seeds=T.NumericSeedBatch()
            term=T.ScalarProgram(0)
            for verdicts in Iterators.product(ntuple(_->choices,4)...)
                answers=Dict{String,Symbol}(e=>v for (e,v) in zip(f.order,verdicts) if !isnothing(v))
                expected=enumerate_atoms(f,answers,calibrated)
                for _ in 1:2
                    empty!(f.claims)
                    empty!(f.work)
                    T.seed_singletons!(f,term,(;answers),nothing,seeds)
                    @test [only(last(k)) for k in f.work]==expected
                    @test length(f.claims)==length(expected)
                end
            end
            @test seeds.reuses==3^4
            @test length(seeds.eligible)==4
            # A new request gets its own effective observations and language.
            delete!(f.rows["e3"].state.features,"a")
            push!(f.literals,("latent",0))
            corrected=T.eligible_numeric_atoms(f,"e3",T.NumericSeedBatch())
            @test ("latent",0) in corrected && ("a",0) ∉ corrected
            @test ("latent",0) ∉ seeds.eligible["e3"] && ("a",0) in seeds.eligible["e3"]
        end
    end
end

@testset "成批修订只跳过已入列的单原子，答案、证书和历史次序分别保留" begin
    T=TddESCat
    function line(i,t)
        value=mod(i+t,3)
        fields=Dict{String,Int}("a"=>mod(i,2),"b"=>mod(i+div(t,2),4),"value"=>value,
            "role-members"=>value,"new-$t"=>mod(i,3))
        mod(i+t,5)==0 && delete!(fields,"a")
        slots=Dict(k=>0 for k in T.COMPONENT_COUNT_FEATURES)
        slots[first(T.COMPONENT_COUNT_FEATURES)]=value
        (;features=fields,slots)
    end
    for enabled in (true,false), calibrated in (false,true)
        Base.ScopedValues.with(T.NUMERIC_GUARD_COVER=>enabled,T.NUMERIC_RELEVANCE=>enabled,
            T.NUMERIC_ROLE_DEMAND=>true) do
            source=T.ScalarFrontier()
            for code in 0:5
                T.remember_term!(source,T.ScalarProgram(code);immediate=true)
            end
            left=T.refit_numeric_frontier(source)
            right=T.refit_numeric_frontier(source)
            run=T.RefitSingletons(right)
            for t in 0:3, i in 1:7
                event="e$i"
                state=line(i,t)
                x=state.features["value"]
                y=t==2 && i==1 ? nothing : isodd(i) ? x : x+1
                options=(;guard_input=(instance="shared",meters=()),capacity=calibrated ? 9 : nothing)
                T.observe_numeric!(left,event,x,y,state;options...)
                T.observe_numeric!(right,event,x,y,state;options...,refit=run)
                T.advance_numeric!(left,2)
                T.advance_numeric!(right,2)
                @test left.work==right.work && left.claims==right.claims
                @test left.rows==right.rows && left.order==right.order && left.literals==right.literals
                @test left.terms==right.terms && left.grammar_revision==right.grammar_revision
                @test all(left.claims[k].answers!==right.claims[k].answers for k in keys(left.claims))
            end
            @test run.requested>run.scheduled>0
            @test isempty(source.order)
            @test_throws ErrorException T.seed_singletons!(left,first(left.terms),
                left.claims[(first(left.terms),())],nothing,T.RefitSeedBatch(run))
        end
    end
end

@testset "私有数值历史逐个分离，同一事件同一判定才复用扩展" begin
    T=TddESCat
    source=T.NumericHistory()
    for i in 1:12
        source["e$i"]=iseven(i) ? :positive : :outside
    end
    before=collect(source)
    a,b,c,d=[copy(source) for _ in 1:4]
    @test a!==b && b!==c && c!==d
    @test a.entries===b.entries===c.entries===d.entries===source.entries
    batch=T.NumericExtensions("new")
    for (member,verdict) in ((a,:outside),(b,:outside),(c,:unresolved))
        T.record_numeric_verdict!(batch,member,"new",verdict)
    end
    @test a.entries===b.entries && a.entries!==c.entries && a.entries!==d.entries
    @test a["new"]==b["new"]==:outside && c["new"]==:unresolved
    @test_throws ErrorException T.record_numeric_verdict!(batch,d,"other",:outside)
    @test collect(d)==before==collect(source)
    # A later observation and a correction to an earlier one cannot
    # update any sibling, including the branch cached by the first call.
    a["new"]=:counterexample
    delete!(a,"e1")
    T.record_numeric_verdict!(batch,d,"new",:outside)
    @test b["new"]===d["new"]===:outside && b["e1"]==:outside
    @test b.entries===d.entries && a.entries!==b.entries
    corrected=T.NumericExtensions("e2")
    T.record_numeric_verdict!(corrected,d,"e2",:counterexample)
    @test d["e2"]==:counterexample && b["e2"]==:positive
    @test collect(keys(d))==collect(keys(b))
    @test isempty(empty!(c)) && !isempty(a) && !isempty(b)
    @test collect(source)==before
    @test get!(c,"missing",:positive)==:positive
    @test c==Dict("missing"=>:positive)
    @test get(()->:outside,c,"absent")==:outside
    key(i)=(T.ScalarProgram(i),())
    table=T.ScalarClaimTable(key(i)=>(;answers=copy(source)) for i in 1:64)
    function roundtrip(root)
        epoch=T.CognitiveEpoch()
        packed=T.pack_cognition(root;epoch)
        data=T.parse_json(T.JSON.json((;schema_version=1,packed.root,epoch.types,epoch.nodes)))
        T.unpack_cognition(data)
    end
    restored=roundtrip(table)
    @test restored==table
    rows=[restored[key(i)].answers for i in 1:64]
    @test all(m->m.entries===first(rows).entries,rows)
    @test length(union!(Base.IdSet(),rows))==64
    rows[1]["e2"]=:unresolved
    @test all(m->m["e2"]==:positive,rows[2:end])
    again=roundtrip((;restored,seen=rows[2]))
    @test again.seen===again.restored[key(2)].answers
    again.seen["e3"]=:counterexample
    @test again.restored[key(2)].answers["e3"]==:counterexample
    @test again.restored[key(3)].answers["e3"]==:outside
    @test rows[2]["e3"]==source["e3"]==:outside
end

@testset "按完整反例列编译数值守卫，逐项核对所有原始判决及首个证明" begin
    T=TddESCat
    function panel(rows,mask;reverse=false)
        f=T.ScalarFrontier()
        for (i,(a,b)) in enumerate(rows)
            event="e$i"
            state=(;features=Dict("a"=>a,"b"=>b),slots=Dict{String,Int}())
            y=Int(!iszero(mask & (1<<(i-1))))
            push!(f.order,event)
            f.rows[event]=(;state,before=0,after=y,phase=:final,guard_input=(instance="measurement",meters=()))
        end
        append!(f.literals,[("a",0),("a",1),("b",0),("b",1)])
        reverse && reverse!(f.literals)
        f
    end
    # The reference visits every positive and every witness without the
    # schedule. It independently interprets each expression on every row.
    function original(f,term,negatives)
        results=Dict{Tuple,NamedTuple}()
        for e in f.order
            e in negatives && continue
            features=[f.rows[n].state.features for n in negatives]
            for p in T.numeric_guard_distinctions(f.rows[e].state.features,features,negatives)
                guard=Tuple(p.literals[p.cover.selected])
                haskey(results,guard) && continue
                verdicts=Dict(n=>T.numeric_verdict(term,guard,f.rows[n]) for n in f.order)
                results[guard]=(;anchor=e,answers=verdicts,path=p.path,literals=p.literals,cover=p.cover)
            end
        end
        results
    end
    reductions=0
    cases=0
    for rows in ([(0,0),(0,0),(1,0),(0,1),(1,1)],[(1,1),(1,1),(1,1),(0,0),(0,0)]),
        mask in 1:30, reverse in (false,true)
        f=panel(rows,mask;reverse)
        answers=Dict(e=>f.rows[e].after==0 ? :positive : :counterexample for e in f.order)
        negatives=filter(e->answers[e]==:counterexample,f.order)
        batch=T.numeric_partition_batch()
        for i in (0,1,2)
            term=T.ScalarProgram(i)
            expected=original(f,term,negatives)
            T.seed_numeric_covers!(f,term,answers;batch)
            @test length(batch.schedules)==1
            plan=only(values(batch.schedules))
            @test length(batch)==length(f.order)-length(negatives)
            @test length(plan.visits)==length(expected)
            reductions+=plan.opportunities-length(plan.visits)
            actual=Dict(g=>c for ((m,g),c) in f.claims if m==term)
            @test keys(actual)==keys(expected)
            for (a,b) in plan.visits
                anchor,partition=plan.anchors[a]
                (;proof,guard)=partition.alternatives[b]
                cover=actual[guard].numeric_cover
                @test keys(cover)==(:expression,:anchor,:negatives,:path,:literals,:cover)
                @test cover.anchor==anchor && cover.negatives===partition.negatives
                @test cover.literals===proof.literals && cover.cover===proof.cover
            end
            for (g,record) in expected
                c=actual[g]
                p=c.numeric_cover
                @test c.answers==record.answers && p.anchor==record.anchor
                @test p.negatives==negatives && p.literals==record.literals
                @test p.path==record.path && p.cover==record.cover
                @test p.expression==(;code=string(i),ports=(),guard=g)
            end
            cases+=1
        end
        @test allunique(objectid(c.answers) for c in values(f.claims))
        @test isempty(f.work)
        # The same negative rows with an uncovered observation do not
        # entitle another term to the earlier projection.
        unknown=copy(answers)
        unknown[first(e for e in f.order if answers[e]==:positive)]=:unresolved
        count=length(f.claims)
        T.seed_numeric_covers!(f,T.ScalarProgram(3),unknown;batch)
        @test length(f.claims)==count
    end
    @test cases==360 && reductions>0
    f=panel([(0,0),(0,0),(1,0),(0,1)],12;reverse=true)
    term=T.ScalarProgram(0)
    answers=Dict(e=>f.rows[e].after==0 ? :positive : :counterexample for e in f.order)
    mask=(("b",0),("a",0))
    T.schedule_numeric!(f,term,mask)
    T.seed_numeric_covers!(f,term,answers;batch=T.numeric_partition_batch())
    @test collect(keys(f.claims))==[(term,mask)]
    @test f.work==[(term,mask)] && isempty(f.claims[term,mask].answers)
    # A future proof with another field must retain its complete witness.
    expanded=panel([(0,0),(0,0),(1,0),(0,1)],12)
    plan=T.numeric_guard_schedule(expanded,["e3","e4"])
    a,b=only(plan.visits)
    anchor,partition=plan.anchors[a]
    alternative=partition.alternatives[b]
    proof=merge(alternative.proof,(;witness="extended"))
    k=T.schedule_numeric!(expanded,term,alternative.guard;immediate=true)
    expanded.claims[k]=merge(expanded.claims[k],(;parent="original"))
    T.apply_numeric_cover!(expanded,term,anchor,partition.negatives,merge(alternative,(;proof)),nothing,nothing,nothing)
    extended=expanded.claims[k]
    @test extended.parent=="original" && extended.numeric_cover.witness=="extended"
    @test extended.numeric_cover.cover===proof.cover
    @test keys(extended.numeric_cover)==(:expression,:anchor,:negatives,keys(proof)...)
end

@testset "超过三十二个事件的私有历史保持旧字典判决和外部别名" begin
    T=TddESCat
    key(i)=(T.ScalarProgram(i),())
    for n in (32,33,63,64,65,300)
        source=Dict{String,Symbol}()
        for j in 1:n
            source["事件-$j"]=isodd(j) ? :outside : :positive
        end
        table=T.ScalarClaimTable(key(i)=>(;answers=copy(source)) for i in 1:60)
        alias=table[key(1)].answers
        epoch=T.CognitiveEpoch()
        packed=T.pack_cognition((;table,alias);epoch)
        raw=T.parse_json(T.JSON.json((;schema_version=1,packed.root,epoch.types,epoch.nodes)))
        block=raw["nodes"][epoch.objects[table]]
        @test block[1]=="scalar_claims" && length(block)==7
        @test length(block[7])==1 && count(T.strict_integer,block[6])==59
        image=raw["nodes"][only(block[7])[2]][2]
        if n>32
            @test first(image)==["symbol","ordered_numeric_answers_v1"]
            @test length(image)==cld(n,32)+1
            @test raw["nodes"][epoch.objects[alias]][1]=="dict"
            wrong=deepcopy(raw)
            firstpage=wrong["nodes"][image[2][2]][2]
            lastpage=wrong["nodes"][last(image)[2]][2]
            lastpage[1]=firstpage[1]
            @test_throws ErrorException T.unpack_cognition(wrong)
        end
        out=T.unpack_cognition(raw)
        @test out.table==table
        @test out.table[key(1)].answers===out.alias
        left,right=out.table[key(2)].answers,out.table[key(3)].answers
        @test collect(left)==collect(out.alias)
        @test left!==right && left.entries===right.entries
        left["事件-1"]=:counterexample
        @test right["事件-1"]===out.alias["事件-1"]===:outside
        @test left.entries!==right.entries
    end
    full=Tuple([isodd(i) ? "e$i" : :positive for i=1:64])
    for invalid in ((T.NUMERIC_ANSWER_PAGES,full), (T.NUMERIC_ANSWER_PAGES,full,()),
                    (T.NUMERIC_ANSWER_PAGES,full,("e1",:positive)), (T.NUMERIC_ANSWER_PAGES,full,("e",)),
                    (T.NUMERIC_ANSWER_PAGES,full,("e","not-a-symbol")),
                    (T.NUMERIC_ANSWER_PAGES,("short",:positive),full), (full...,"e",:outside))
        @test_throws ErrorException T.restore_private_answers(invalid,identity)
    end
end

@testset "独立历史只在事件、判决和字典布局逐项相同时共享下一步" begin
    T=TddESCat
    choices=[:positive,:outside,:unresolved,:counterexample]
    seed=Dict{String,Symbol}()
    for i in 1:20
        seed["e$i"]=choices[mod1(i,4)]
    end
    batch=T.NumericExtensions("new")
    peers=T.NumericHistory[]
    for result in choices
        a,b=(T.NumericHistory(copy(seed),true) for _ in 1:2)
        T.record_numeric_verdict!(batch,a,"new",result)
        T.record_numeric_verdict!(batch,b,"new",result)
        @test a.entries===b.entries
        @test all(old->old.entries!==a.entries,peers)
        expected=copy(seed)
        expected["new"]=result
        @test collect(a)==collect(expected)
        push!(peers,a)
        b["new"]=:revised
        @test a["new"]===result
        @test !haskey(seed,"new")
    end
    @test length(batch.images)==1
    enlarged=copy(seed)
    sizehint!(enlarged,1000)
    separate=T.NumericHistory(enlarged,true)
    T.record_numeric_verdict!(batch,separate,"new",:positive)
    @test length(batch.images)==2
    @test separate.entries!==first(peers).entries
    left=T.NumericHistory(Dict("a"=>:positive),true)
    right=T.NumericHistory(Dict("b"=>:positive),true)
    @test hash(T.NumericSourceImage(left.entries))==hash(T.NumericSourceImage(right.entries))
    for h in (left,right)
        T.record_numeric_verdict!(batch,h,"new",:outside)
    end
    @test !haskey(left,"b") && !haskey(right,"a") && left.entries!==right.entries
    @test length(batch.images)==4
    own=T.NumericHistory(copy(seed),false)
    original=own.entries
    T.record_numeric_verdict!(batch,own,"new",:positive)
    @test own.entries===original && length(batch.images)==4
end

@testset "数值反例索引与逐行证据相同，缺字段、未入词表和联合条件互不替代" begin
    T=TddESCat
    f=T.ScalarFrontier()
    # Cross a machine-word boundary and repeat positive and negative rows.
    common=Dict("fixed-$i"=>i for i in 1:66)
    for (i,changes) in enumerate((Dict("a"=>0,"b"=>0,"only-here"=>2),Dict("a"=>0,"b"=>0),
            Dict("a"=>0,"b"=>1,"c"=>1),Dict("a"=>1,"b"=>0),Dict("a"=>1,"b"=>1,"c"=>2),
            Dict("a"=>1,"c"=>3),Dict("a"=>1,"b"=>0)))
        event="e$i"
        push!(f.order,event)
        f.rows[event]=(state=(features=merge(common,changes),),)
    end
    for vocabulary in ([("a",0),("a",1),("b",0),("b",1)], [("b",1),("c",2),("c",3)], T.NumericAtom[])
        empty!(f.literals)
        append!(f.literals,vocabulary)
        batch=T.numeric_partition_batch()
        for mask in 1:126
            negative=[e for (i,e) in pairs(f.order) if !iszero(mask & (1<<(i-1)))]
            expected=T.numeric_guard_schedule(f,negative)
            actual=T.numeric_guard_schedule(f,negative,batch)
            @test actual.opportunities==expected.opportunities
            @test actual.visits==expected.visits
            @test isequal(actual.anchors,expected.anchors)
        end
        @test !isnothing(batch.index)
    end
    append!(f.literals,[("a",0),("b",0)])
    for negatives in (["e3","e4","e7"],["e6","e7"],["e4","e5"])
        for indexed in (false,true)
            traced=Dict{Symbol,NamedTuple}()
            Base.ScopedValues.with(T.DISCOVERY_TRACES=>traced) do
                T.numeric_guard_schedule(f,negatives,indexed ? T.numeric_partition_batch() : nothing)
            end
            if negatives==["e3","e4","e7"]
                @test haskey(traced,:numeric_guard)
                @test traced[:numeric_guard].reads==["e1","e3","e4","e7"]
                @test traced[:numeric_guard].pairs==[[(0,0),(0,1)],[(0,1),(0,0)],[(0,1),(0,0)]]
            end
        end
    end
end

@testset "检查点保留队列每次出现的边，换序或换身份后逐项重建" begin
    T=TddESCat
    programs=[T.ScalarProgram(i) for i in 1:4]
    queue=Tuple[(p,(("n",i),)) for i in 1:9 for p in programs]
    append!(queue,queue)
    function snapshot(root,epoch)
        x=T.pack_cognition(root;epoch)
        T.parse_json(T.JSON.json((;schema_version=1,root=x.root,epoch.types,epoch.nodes)))
    end
    for first_queue in (true,false)
        epoch=T.CognitiveEpoch()
        owner=first_queue ? (;queue,programs) : (;programs,queue)
        original=snapshot(owner,epoch)
        slot=epoch.objects[queue]
        @test copy(epoch.edges[slot])==[epoch.objects[item] for pair in queue for item in pair]
        @test snapshot(owner,epoch)==original
        expected=copy(queue)
        queue[1],queue[2]=queue[2],queue[1]
        changed=snapshot(owner,epoch)
        @test changed!=original
        @test T.unpack_cognition(original).queue==expected
        @test T.unpack_cognition(changed).queue==queue
        queue[1]=(deepcopy(queue[1][1]),queue[1][2])
        renewed=snapshot(owner,epoch)
        @test renewed!=changed && T.unpack_cognition(renewed).queue==queue
        pop!(queue)
        @test T.unpack_cognition(snapshot(owner,epoch)).queue==queue
        push!(queue,expected[end])
        queue[1],queue[2]=expected[1],expected[2]
    end
end

@testset "数值证明按实际端口和回答布局组装，扩展见证不得丢失" begin
    T=TddESCat
    for ports in ((),("x",),("x","y"),ntuple(string,35)),
        guard in ((("a",0),),(("b",0),("a",0))), shared in (false,true), extended in (false,true)
        f=T.ScalarFrontier()
        term=T.ScalarProgram(big(2)^65+1,ports)
        key=(term,guard)
        append!(f.order,["before","n2","n1"])
        answers=shared ? T.NumericHistory() : Dict{String,Symbol}()
        answers["before"]=:positive
        answers["n1"]=answers["n2"]=:outside
        original=shared ? (;answers,numeric_cover=nothing) : (;answers,cover_only=true)
        f.claims[key]=original
        negatives=T.FrozenProofColumn{String}(("n2","n1"))
        columns=T.FrozenProofColumn{T.NumericAtom}(guard)
        evidence=["raw"]
        base=(;path="test",literals=columns,cover=(;selected=collect(eachindex(guard))))
        proof=extended ? merge(base,(;evidence)) : base
        alternative=(;proof,guard,mask_order=guard)
        attach(code)=T.apply_numeric_cover!(f,term,"before",negatives,alternative,nothing,nothing,code)
        code=attach(nothing)
        expected=(;expression=(;code=string(term.code),ports,guard),anchor="before",negatives,proof...)
        @test code==string(term.code)
        @test f.claims[key]==merge(original,(;numeric_cover=expected))
        @test f.claims[key].answers===answers && f.claims[key].numeric_cover.negatives===negatives
        @test !extended || f.claims[key].numeric_cover.evidence===evidence
        @test attach(code)===code && isempty(f.work)
        f.claims[key]=original
        answers["n1"]=:unresolved
        @test_throws ErrorException attach(code)
        @test f.claims[key]===original
        answers["n1"]=:outside
        answers["before"]=:counterexample
        @test_throws ErrorException attach(code)
        @test f.claims[key]===original
    end
end

@testset "逐项覆盖不跳过缺测补读、撤回重建与仅供证明的接管" begin
    T=TddESCat
    for ports in ((),("x",),ntuple(string,35)), incomplete in (false,true),
        mode in (:ordinary,:withdrawn,:cover_only,:metadata)
        source=T.ScalarFrontier()
        append!(source.order,["p","n"])
        source.rows["n"]=(;state=(;features=Dict("a"=>1),slots=Dict{String,Int}()),before=0,after=1)
        term=T.ScalarProgram(big(2)^65+1,ports)
        atom=("a",0)
        guard=(atom,)
        key=(term,guard)
        answers=T.NumericHistory()
        answers["p"]=:positive
        incomplete || (answers["n"]=:outside)
        metadata=mode==:withdrawn ? (;numeric_cover=nothing) : mode==:cover_only ?
            (;cover_only=true) : mode==:metadata ? (;reason=["prior"]) : NamedTuple()
        source.claims[key]=initial=(;answers,metadata...)
        push!(source.work,key)
        negatives=T.FrozenProofColumn{String}(("n",))
        proof=(;path="proof",literals=T.FrozenProofColumn{T.NumericAtom}(guard),
                cover=(;selected=[1]),evidence=["receipt"])
        alternative=(;guard,proof,mask_order=guard)
        partition=(;negatives,alternatives=[alternative])
        plan=(;anchors=[("p",partition)],visits=[(1,1),(1,1)])
        f=T.advanced_numeric_frontier(source,0)
        T.apply_numeric_plan!(f,term,plan,source,nothing)
        claim=f.claims[key]
        @test claim.answers["n"]==:outside
        @test (claim.answers===answers)==!incomplete
        @test claim.numeric_cover==(;expression=(;code=string(term.code),ports,guard),
                                     anchor="p",negatives,proof...)
        @test claim.numeric_cover.evidence===proof.evidence
        @test get(claim,:cover_only,false)==(mode==:cover_only)
        @test mode!=:metadata || claim.reason===initial.reason
        seeds=T.NumericSeedBatch()
        @test T.issued_singleton!(f,term,atom,source,seeds)===claim.answers
        @test seeds.completed==Int(mode!=:cover_only) && iszero(seeds.projected)
        @test !get(f.claims[key],:cover_only,false)
        @test f.claims[key].numeric_cover===claim.numeric_cover
        direct=T.advanced_numeric_frontier(source,0)
        seeds=T.NumericSeedBatch()
        @test T.issued_singleton!(direct,term,atom,source,seeds)["n"]==:outside
        @test seeds.completed==Int(!incomplete && mode!=:cover_only)
        @test direct.work==f.work==source.work==[key]
        @test source.claims[key]===initial && haskey(answers,"n")!=incomplete
    end
end

@testset "完整数值分区共用有序单条件，未完队列与覆盖接管各自处理" begin
    T=TddESCat
    function prepared(mask,mode)
        f=T.ScalarFrontier()
        for (i,features) in enumerate((Dict("a"=>0,"b"=>0,"latent"=>1),Dict("b"=>1,"a"=>0),
                Dict("a"=>1,"b"=>0),Dict("a"=>1,"b"=>1),Dict("a"=>1)))
            e="e$i"
            push!(f.order,e)
            state=(;features,slots=Dict{String,Int}())
            guard_input=mode==:missing && i==3 ? nothing : (instance="unit",meters=())
            f.rows[e]=(;state,before=0,after=Int(!iszero(mask & (1<<(i-1)))),phase=:final,guard_input)
        end
        append!(f.literals,[("b",0),("a",1),("b",1),("a",0)])
        for code in (0,1,2)
            T.remember_term!(f,T.ScalarProgram(code);immediate=true)
        end
        T.schedule_numeric!(f,f.terms[1],(("b",0),);immediate=true)
        T.schedule_numeric!(f,f.terms[2],(("a",1),))
        T.schedule_numeric!(f,f.terms[3],(("a",0),);immediate=true,cover_only=true)
        if mode==:partial
            delete!(f.claims[(first(f.terms),())].answers,"e3")
        end
        f
    end
    Base.ScopedValues.with(T.NUMERIC_GUARD_COVER=>true) do
        skipped=0
        for mode in (:direct,:fork,:missing,:partial), mask in 1:30
            ref=prepared(mask,mode)
            original=deepcopy(ref)
            source=mode==:fork ? prepared(mask,mode) : nothing
            trial=isnothing(source) ? prepared(mask,mode) : T.advanced_numeric_frontier(source,0)
            seeds=T.NumericSeedBatch()
            batch=T.numeric_partition_batch()
            for term in trial.terms
                T.seed_numeric_guards!(ref,term)
                T.seed_numeric_guards!(trial,term;source,batch,seeds)
            end
            @test ref.work==trial.work
            @test isequal(ref.claims,trial.claims)
            @test all(collect(c.answers)==collect(ref.claims[k].answers) for (k,c) in trial.claims)
            @test collect(keys(ref.claims))==collect(keys(trial.claims))
            if mode in (:direct,:fork)
                @test seeds.partitions==1 && seeds.reuses==2
                @test isempty(seeds.eligible)
            elseif mode==:missing
                @test seeds.partitions==0 && !isempty(seeds.eligible)
            else
                @test seeds.reuses==1
            end
            if !isnothing(source)
                @test original.work==source.work && isequal(original.claims,source.claims)
            end
            skipped+=seeds.completed
        end
        @test skipped>0
    end
end

@testset "多事件重拟合只在后续确会撤回时省去展示证明" begin
    T=TddESCat
    trial(id,present=true)=(;sample=(event_id=id,),effects=present ? () : nothing)
    backfill=Set(["alignment"])
    f=T.ScalarFrontier()
    f.rows["known"]=(;placeholder=true)
    pending=[trial("fresh"),trial("known"),trial("alignment"),trial("missing",false)]
    refit=T.frozen_numeric_refit(f,pending,backfill)
    @test refit.owner===f && refit.boundary=="fresh"
    @test T.pending_numeric_retraction(f,refit)
    @test_throws ErrorException T.pending_numeric_retraction(T.ScalarFrontier(),refit)
    @test_throws ErrorException T.check_numeric_refit(f,refit)
    f.rows["fresh"]=(;placeholder=true)
    @test !T.pending_numeric_retraction(f,refit)
    @test isnothing(T.check_numeric_refit(f,refit))
    @test isnothing(T.frozen_numeric_refit(f,pending,backfill).boundary)
    @test isnothing(T.frozen_numeric_refit(f,[trial("alone")],backfill))
    @test !T.pending_numeric_retraction(f,nothing)
    @test !T.pending_numeric_retraction(f,T.RefitSingletons(f))
    @test isnothing(T.check_numeric_refit(f,nothing))
    Base.ScopedValues.with(T.NUMERIC_GUARD_COVER=>true,T.NUMERIC_ROLE_DEMAND=>true,T.NUMERIC_RELEVANCE=>true) do
        for appending in (true,false), work in (0,1,3)
            left=T.ScalarFrontier()
            right=T.ScalarFrontier()
            rows=[("p",0,0,0),("n",1,0,1),("q",0,1,1),("end",0,0,0)]
            stream=[trial(first(x)) for x in rows]
            lastrow=appending ? stream : stream[1:3]
            run=T.frozen_numeric_refit(right,lastrow,backfill)
            for (i,(event,a,b,y)) in enumerate(rows)
                inputs=(features=Dict("a"=>a,"b"=>b),slots=Dict{String,Int}())
                for owner in (left,right)
                    refit=owner===left ? nothing : run
                    T.observe_numeric!(owner,event,0,y,inputs;refit,guard_input=(instance="g",meters=()))
                end
                @test collect(keys(left.claims))==collect(keys(right.claims))
                @test collect(left.work)==collect(right.work)
                @test map(T.withdraw_numeric_cover,collect(values(left.claims)))==
                      map(T.withdraw_numeric_cover,collect(values(right.claims)))
                if i==2
                    @test any(c->!isnothing(get(c,:numeric_cover,nothing)),values(left.claims))
                    @test all(c->isnothing(get(c,:numeric_cover,nothing)),values(right.claims))
                elseif i>=length(lastrow)
                    @test left.claims==right.claims
                    @test !T.pending_numeric_retraction(right,run)
                end
                T.advance_numeric!(left,work)
                T.advance_numeric!(right,work)
            end
            @test isnothing(T.check_numeric_refit(right,run))
            @test collect(left.claims)==collect(right.claims)
            @test collect(left.work)==collect(right.work)
            @test (left.order,left.grammar_cursor,left.cursor)==(right.order,right.grammar_cursor,right.cursor)
        end
    end
end

@testset "部分判决只共享历史行的读取，所有缺行仍由本项独立求值" begin
    T=TddESCat
    function partial_rows()
        f=T.ScalarFrontier()
        # Deliberately differ from lexical, insertion and first-witness order.
        for (id,x,a,b) in (("p2",0,2,1),("p1",0,0,2),("n",1,1,1),("hole",1,1,2))
            features=Dict("a"=>a,"b"=>b,"role-members"=>x,"value"=>x,"foreign"=>a)
            id=="hole" && delete!(features,"a")
            slots=Dict(k=>x for k in T.COMPONENT_COUNT_FEATURES)
            push!(f.order,id)
            f.rows[id]=(;before=x,after=id=="hole" ? nothing : 0,state=(;features,slots),
                phase=:final,capacity=nothing,reads=[id])
        end
        append!(f.literals,[("value",0),("a",0),("a",2),("role-members",0),("b",2)])
        f
    end
    # Keep an unrelated event so that all 5^4 histories use the
    # partial route, including equal-length histories missing a real row.
    term=T.ScalarProgram(0)
    states=(nothing,:positive,:counterexample,:outside,:unresolved)
    for demand in (true,false)
        Base.ScopedValues.with(T.NUMERIC_ROLE_DEMAND=>demand) do
            for combination in Iterators.product(ntuple(_->states,4)...)
                a=partial_rows()
                b=partial_rows()
                history=Dict{String,Symbol}("stale"=>:positive)
                for (id,value) in zip(reverse(a.order),combination)
                    isnothing(value) || (history[id]=value)
                end
                batch=T.RefitSeedBatch(T.RefitSingletons(b))
                T.seed_singletons!(a,term,(;answers=history),nothing,nothing)
                T.seed_singletons!(b,term,(;answers=history),nothing,batch)
                @test a.work==b.work
                @test collect(a.claims)==collect(b.claims)
                @test isempty(batch.plans) && isempty(batch.run.issued) &&
                    batch.run.requested==batch.run.scheduled==0
            end
        end
    end
    Base.ScopedValues.with(T.NUMERIC_ROLE_DEMAND=>true) do
        left,right=partial_rows(),partial_rows()
        batch=T.RefitSeedBatch(T.RefitSingletons(right))
        first_term=T.ScalarProgram(0)
        # A cover-only obligation must be promoted and its missing row
        # evaluated even when the unconditional history is incomplete.
        for f in (left,right)
            key=(first_term,(("a",2),))
            f.claims[key]=(;answers=T.NumericHistory(),cover_only=true)
        end
        for (j,answers) in pairs([
            Dict("n"=>:counterexample,"p1"=>:positive,"p2"=>:positive),
            Dict("p2"=>:positive,"n"=>:counterexample,"stale"=>:positive,"p1"=>:positive),
            Dict("p2"=>:positive,"n"=>:counterexample,"hole"=>:counterexample),
            Dict("p1"=>:positive,"hole"=>:unresolved,"p2"=>:outside,"stale"=>:counterexample),
            Dict("hole"=>:outside,"n"=>:counterexample),
            Dict("p1"=>:positive,"n"=>:counterexample,"p2"=>:positive,"hole"=>:unresolved,"stale"=>:outside)])
            term=T.ScalarProgram(j-1)
            original=copy(answers)
            T.seed_singletons!(left,term,(;answers),nothing,nothing)
            T.seed_singletons!(right,term,(;answers),nothing,batch)
            @test answers==original
            @test left.work==right.work
            @test collect(left.claims)==collect(right.claims)
            @test isempty(batch.run.issued) && isempty(batch.plans)
            @test batch.run.requested==batch.run.scheduled==0
            @test all(!haskey(c.answers,"stale") for c in values(right.claims))
            for ((t,g),claim) in right.claims, id in right.order
                @test claim.answers[id]===T.numeric_verdict(t,g,right.rows[id])
            end
        end
        @test length(batch.rows)==4
        @test !right.claims[(first_term,(("a",2),))].cover_only
        @test filter(k->first(k)==first_term,right.work)==
            [(first_term,((name,v),)) for (name,v) in (("value",0),("a",0),("b",2))]
        @test !haskey(right.claims,(T.ScalarProgram(2),(("a",2),)))
        @test !any(k->first(only(last(k)))=="role-members",keys(right.claims))
        @test allunique(objectid(c.answers) for c in values(right.claims))
        @test_throws ErrorException T.seed_singletons!(left,first_term,(;answers=Dict()),nothing,batch)
    end
end

@testset "单条件逐行复判保持旧字典、撤证和延迟对比状态" begin
    T=TddESCat
    f=T.ScalarFrontier()
    t=T.ScalarProgram(0)
    for i in 1:36
        guard=(("f",i),)
        answers=i==1 ? Dict{String,Symbol}() : T.NumericHistory()
        f.claims[(t,guard)]=i==2 ? (;answers,contrast_only=1) :
            i==3 ? (;answers,numeric_cover=(;proof=1),cover_only=true) :
            iseven(i) ? (;answers,numeric_cover=nothing) : (;answers)
    end
    f.claims[(t,(("f",1),("g",0)))]=(;answers=T.NumericHistory())
    for (j,data) in enumerate((Dict("f"=>1),Dict("f"=>2),Dict{String,Int}(),Dict("f"=>3)))
        state=(;features=data,slots=Dict{String,Int}())
        T.observe_numeric!(f,"same",1,j==3 ? nothing : 1,state)
        for ((term,guard),claim) in f.claims
            @test claim.answers["same"]===T.numeric_verdict(term,guard,f.rows["same"])
        end
        @test hasproperty(f.claims[(t,(("f",2),))],:contrast_only)==(j==1)
        @test isnothing(f.claims[(t,(("f",3),))].numeric_cover)
        @test f.claims[(t,(("f",3),))].cover_only
        @test f.claims[(t,(("f",1),))].answers isa Dict
    end
end
