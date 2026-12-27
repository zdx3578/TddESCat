using Test, TddESCat

@testset "V21 同代偏序分支检查规范内容，读域之外的改动保持有效" begin
    T=TddESCat
    base=T.AssociationOrders(;digest=_ -> "collision")
    value=T.order_value(:set,"D",[1])
    T.revise_order!(base,"id",value,Dict("source"=>"base");reads=["base"])
    T.close_order_domain!(base,:set,"D")
    restored(index)=T.restore_orders(T.parse_json(T.canonical_bytes(T.order_checkpoint(index)));digest=_ -> "collision")
    query(index)=T.query_orders(index,[(;value)])
    root=query(base)
    function branch(source,read)
        idx=restored(base)
        T.revise_order!(idx,"id",value,Dict("source"=>source);reads=[read])
        return idx
    end
    a,b,c=branch("a","event-a"),branch("b","event-a"),branch("a","event-c")
    qa,qb,qc=query(a),query(b),query(c)
    @test qa.dependencies==qb.dependencies==qc.dependencies
    @test qa.rows!=qb.rows && qa.rows==qc.rows && qa.reads!=qc.reads
    @test T.orders_current(restored(a),qa)
    @test !T.orders_current(a,root)
    @test !T.orders_current(b,qa)
    @test !T.orders_current(c,qa)
    @test !T.orders_current(a,(;qa.dependencies))
    @test !T.orders_current(a,(status=:invalidated,))
    T.revise_order!(a,"other",T.order_value(:set,"outside",[2]),Dict("source"=>"other"))
    @test T.orders_current(a,qa)
    @test query(a).rows==qa.rows
    @test T.invalidate_order_read!(a,"event-a")==Set(["id"])
    @test !T.orders_current(a,qa)
    @test !T.orders_current(restored(a),qa)
    @test query(a).unknown==qa.rows

    absent=T.order_value(:set,"D",[2])
    negative=T.query_orders(b,[(value=absent,)])
    @test negative.complete && isempty(negative.rows) && T.orders_current(b,negative)
    T.revise_order!(b,"added",absent,Dict("source"=>"new"))
    @test !T.orders_current(b,negative)
    page=T.query_orders(b,[(;value)];max_work=1,compressed=false)
    @test page.status==:partial && T.orders_current(b,page)
    @test T.query_orders(restored(b),[(;value)];cursor=page.cursor,compressed=false).rows==qb.rows
end

@testset "V21 撤掉递归证明唯一外根，替代路径与必须读数分别结算" begin
    T=TddESCat
    register!(g,id,paths;kw...)=T.register_consumer!(g,id,(kind=:verification,proof_paths=paths);kw...)
    restore(g)=T.unpack_cognition(T.parse_json(T.JSON.json(T.pack_cognition(g))))
    graph=T.DependencyIndex()
    register!(graph,"A",[["root"]])
    register!(graph,"B",[["A"]])
    register!(graph,"A",[["root"],["B"]])
    T.track_reads!(graph,"next",["A","B"])
    register!(graph,"outside",[["other"]])
    no_root=restore(graph)
    result=T.revalidate_consumers!(no_root;withdrawn=["root"])
    @test result==(isolated=["A","B","next","root"],preserved=String[],recheck=String[])
    @test "outside" ∉ no_root.invalid
    @test T.dependency_proof_status(no_root,"A",no_root.owners["A"],_ -> true)==:withdrawn
    after=restore(no_root)
    @test after.invalid==no_root.invalid
    @test T.revalidate_consumers!(after;withdrawn=["root"])==result
    register!(after,"A",[["root"],["B"]])
    @test "A" in after.invalid

    register!(graph,"B",[["A"],["independent","scope"]];reads=["scope"])
    with_root=restore(graph)
    @test T.revalidate_consumers!(with_root;withdrawn=["root"])==
        (isolated=["root"],preserved=["A"],recheck=String[])
    @test isdisjoint(["A","B","next"],with_root.invalid)
    @test T.invalidate_dependents!(restore(with_root),["independent"])==["A","B","independent","next"]
    @test T.invalidate_dependents!(restore(graph),["scope"])==["B","next","scope"]
    @test T.invalidate_dependents!(restore(graph),["root","scope"])==["A","B","next","root","scope"]

    # A range hit is a forced recheck even when the owner has alternative proofs.
    register!(graph,"B",[["A"],["independent"]];watches=[(;kind=:range,space="D",pattern=(1,nothing))])
    hit=T.revalidate_consumers!(graph;withdrawn=["root"],updates=[(;kind=:range,space="D",values=(1,2))])
    @test hit.recheck==["B"] && hit.isolated==["A","B","next","root"]
end

@testset "V21 联合替代证明的局部更新与从外根重算一致" begin
    T=TddESCat
    roots=["r","s","t","u","v"]
    rules=Dict("A"=>[["r"],["B","C"]],"B"=>[["s"],["A"],["D"]],
        "C"=>[["t"],["B","u"]],"D"=>[["u","v"],["C"]])
    graph=T.DependencyIndex()
    for (id,paths) in rules
        T.register_consumer!(graph,id,(kind=:verification,proof_paths=paths,);reads=id=="C" ? ["v"] : String[])
    end
    T.track_reads!(graph,"dispatch",["A","D"])
    for mask in 0:31
        lost=[r for (i,r) in pairs(roots) if !iszero(mask & (1<<(i-1)))]
        live=Set(setdiff(roots,lost))
        prior=-1
        while prior!=length(live)
            prior=length(live)
            for (id,paths) in rules
                id=="C" && "v" ∉ live && continue
                any(p->issubset(p,live),paths) && push!(live,id)
            end
        end
        issubset(["A","D"],live) && push!(live,"dispatch")
        expected=setdiff(union(Set(roots),keys(rules),["dispatch"]),live)
        batch=deepcopy(graph)
        @test Set(T.invalidate_dependents!(batch,lost))==expected
        stepwise=deepcopy(graph)
        for root in reverse(lost)
            T.invalidate_dependents!(stepwise,[root])
        end
        @test stepwise.invalid==expected
    end
end

@testset "自定义偏序使用完整定义，修订和撤证只改变相关来源" begin
    T=TddESCat
    d=T.DimensionDefinition(:attribute,:member,"projection";comparison=:extension,version=3)
    variant=T.DimensionDefinition(:attribute,:member,"projection";comparison=:extension,version=3,phase=:after)
    ix=T.AssociationOrders()
    function install(index,name,value;indexed=true,read=name)
        T.revise_order!(index,name,value,Dict("row"=>name);indexed,reads=[read])
    end
    val(i)=T.order_value(d,"D",[i])
    for j in 1:128
        install(ix,string(j),val(j))
    end
    install(ix,"foreign",T.order_value(:attribute,"D",[101]))
    install(ix,"other",T.order_value(variant,"D",[101]))
    install(ix,"open",T.order_value(d,"D",[];possible=nothing))
    install(ix,"missing",val(101);indexed=false)
    install(ix,"empty",T.order_value(d,"D",Int[]))
    T.close_order_domain!(ix,:attribute,"D")
    g=(:attribute,"D")
    @test ix.partial[g]==Set(["open","missing"])
    @test length(ix.definitions[g][d])==129
    # Any lookup of domains, records or the matching definition's members
    # would fail in this index. Posting retrieval needs none of them.
    buckets=Dict(g=>Dict{Any,Any}(key=>(key==d ? nothing : value) for (key,value) in ix.definitions[g]))
    only_postings=(;ix.postings,ix.endpoints,ix.digest,ix.partial,definitions=buckets)
    req=(;value=val(1))
    requests=[req]
    @test T.order_candidates(only_postings,req,true)==["1","foreign","missing","open","other"]
    @test T.order_candidates(only_postings,(;req...,direction=:below),true)==["1","empty","foreign","missing","open","other"]
    function compare(index,r)
        full=T.query_orders(index,[r];indexed=false,compressed=false)
        actual=T.query_orders(index,[r])
        for key in (:rows,:unknown,:missing,:conflict,:complete,:dependencies,:fingerprints)
            @test getproperty(full,key)==getproperty(actual,key)
        end
        @test sort!(full.reads)==sort!(actual.reads)
        @test T.orders_current(index,actual)
    end
    for v in (val(1),T.order_value(d,"D",[]),T.order_value(d,"D",[2];possible=[2,3]),
              T.order_value(d,"D",[2];possible=nothing),T.order_value(variant,"D",[1])),
            direction in (:above,:below), use in (:recall,:undeclared)
        compare(ix,(value=v,direction=direction,use=use))
    end
    before=T.query_orders(ix,requests)
    page=T.query_orders(ix,requests;max_work=1)
    @test page.status==:partial
    snapshot=T.order_checkpoint(ix)
    mirror=T.AssociationOrders(;digest=x->"collision")
    for id in reverse(sort!(collect(keys(ix.records))))
        row=ix.records[id]
        T.revise_order!(mirror,id,row.value,row.bindings;reads=row.reads,indexed=row.indexed)
    end
    T.close_order_domain!(mirror,:attribute,"D")
    @test T.orders_current(mirror,before)
    @test T.order_checkpoint(mirror)==snapshot
    @test T.orders_current(T.restore_orders(snapshot),before)
    @test T.query_orders(T.restore_orders(snapshot),requests;cursor=page.cursor).rows==before.rows
    @test T.query_orders(mirror,requests;cursor=page.cursor).status==:invalidated
    compare(mirror,(;req...,direction=:below))
    for index in (ix,mirror)
        @test T.invalidate_order_read!(index,"1")==Set(["1"])
        @test !T.orders_current(index,before)
        @test T.query_orders(index,requests;cursor=page.cursor).status==:invalidated
        @test "1" in index.partial[g] && "1" ∉ index.definitions[g][d]
        compare(index,req)
        install(index,"1",val(2);read="moved")
        install(index,"other",val(2))
        @test !haskey(index.definitions[g],variant)
        @test !haskey(index.readers,"1")
        compare(index,req)
        for id in sort!(collect(keys(index.records)))
            T.withdraw_order_record!(index,id,index.records[id])
        end
        @test all(isempty,(index.domains,index.readers,index.stamps,index.definitions,index.partial,index.postings,index.endpoints))
    end
end

@testset "自定义同域下界按首尾共同查找，保留异定义、开界、碰撞与重复" begin
    T=TddESCat
    for op in (:subset,:extension,:prefix,:subsequence)
        d=T.DimensionDefinition(:attribute,:member,"projection";comparison=op,version=3)
        value(v)=T.order_value(d,"shared",v)
        ix=T.AssociationOrders()
        put(i,v;indexed=true)=T.revise_order!(ix,string(i),value(v),Dict("i"=>string(i));indexed,reads=["source-$i"])
        for i in 1:256
            put(i,[0,i])
            put(-i,[i,999])
        end
        put("empty",Int[])
        put("same",[0,1])
        put("outer",[0,2,999])
        put("interior",[0,4,999])
        put("repeat",[0,0,1])
        put("not-indexed",[1,2,3];indexed=false)
        T.revise_order!(ix,"gap",T.order_value(d,"shared",[0];possible=nothing),Dict("i"=>"gap"))
        T.revise_order!(ix,"different",T.order_value(:attribute,"shared",[9]),Dict("i"=>"different"))
        T.close_order_domain!(ix,:attribute,"shared")
        request(v)=(;value=value(v),direction=:below)
        sparse=request([0,1])
        @test length(T.order_candidates(ix,sparse,true))<=8
        @test length(T.order_candidates(ix,request([1,999]),true))<=8
        # No records, population or definition bucket are exposed here.
        dictionary=(;ix.postings,ix.endpoints,ix.partial,ix.digest,definitions=ix.definitions)
        @test T.order_candidates(dictionary,sparse,true)==T.order_candidates(ix,sparse,true)
        function verify(index)
            for v in (Int[],[1],[0,1],[1,0],[0,0,1],[1,999],[0,2,999],[0,999],[0,1,2,4,999])
                req=request(v)
                full=T.query_orders(index,[req];indexed=false,compressed=false)
                hit=T.query_orders(index,[req])
                @test Set(hit.rows)==Set(full.rows) && Set(hit.unknown)==Set(full.unknown)
                @test hit.complete==full.complete && hit.missing==full.missing && hit.conflict==full.conflict
                @test Set(hit.reads)==Set(full.reads)
            end
        end
        verify(ix)
        page=T.query_orders(ix,[sparse];max_work=2,compressed=false)
        @test page.status==:partial
        before=T.query_orders(ix,[sparse])
        mirror=T.restore_orders(T.order_checkpoint(ix))
        @test Set(T.query_orders(mirror,[sparse];cursor=page.cursor,compressed=false).rows)==Set(before.rows)
        @test T.invalidate_order_read!(ix,"source-1")==Set(["1"])
        @test T.query_orders(ix,[sparse];cursor=page.cursor,compressed=false).status==:invalidated
        source=T.query_orders(ix,[sparse])
        @test any(r->r["i"]=="1",source.unknown) && any(r->r["i"]=="same",source.rows)
        verify(T.restore_orders(T.order_checkpoint(ix)))
        put(1,[0,2])
        @test "1" ∉ T.order_candidates(ix,sparse,true)
        put(1,[0,1])
        @test Set(T.query_orders(ix,[sparse]).rows)==Set(before.rows) && !T.orders_current(ix,before)
        verify(T.restore_orders(T.order_checkpoint(ix);digest=_->"collision"))
    end
end
