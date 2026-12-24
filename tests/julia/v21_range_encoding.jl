using TddESCat,Test

@testset "按字节复核范围摘要、物化行序、空域和多字节来源" begin
    T=TddESCat
    scope=T.RelationScope("ep","a","order","roles","before")
    columns=[T.BEFORE_ROLE_COLUMN,T.BEFORE_COLOR_COLUMN]
    # Keys include a prefix, non-ASCII, delimiters and escaped control characters.
    names=["role-11","role-2","role-1","角色","𠀋","\u0000","\u007f","\\","\"","]",[string(k) for k in 10:120]...]
    for n in (0,1,2,5,10,11,16,32,64,90,length(names)), bits in 0:7
        rows=Dict{Tuple,String}((names[j],j%16)=>"证明\n$j-"^3 for j in 1:n)
        t=T.RelationTable(columns,scope,rows,isodd(bits),isodd(bits>>1),isodd(bits>>2),nothing)
        input=collect(rows)
        expected=sort!([(row,ref) for (row,ref) in input];by=T.canonical_bytes)
        ref=T.relation_range_digest(t,(nothing,nothing))
        original=T.canonical_bytes([columns,t.enumerated,t.domain_complete,t.witnesses_complete,expected])
        for materialize in (true,false), values in (input,Iterators.reverse(input))
            trial=T.encode_relation_range(t,values,materialize)
            @test trial.result.digest==ref==T.content_hash(original)
            @test trial.encodings==n && trial.bytes==ncodeunits(original)
            @test materialize ? trial.result.rows==expected : isnothing(trial.result.rows)
        end
    end
    # Even a repeated value with different proof ids must retain the exact
    # comparison order when the encoder is given pre-joined input.
    raw=[(("a",2),"p2"),(("a",2),"p11"),(("b",0),"p1")]
    t=T.RelationTable(columns,scope,Dict{Tuple,String}(),true,true,true,nothing)
    result=T.encode_relation_range(t,raw,true).result
    @test result.rows==sort(raw;by=T.canonical_bytes)
    @test result.digest==T.relation_range_digest(t,(nothing,nothing);matching=raw)
end

@testset "摘要消费不保留行，后继分页、重复命中、撤证与重开" begin
    T=TddESCat
    scope=T.RelationScope("ep","a","range","role","before")
    e=T.RelationEvaluation(scope,Dict("a"=>1),2)
    t=T.observe_relation!(e,"near",fill(("Integer","before"),2),[(i%3,i) for i in 1:217];
        event_reads=["a"],domain_complete=true)
    key=(1,nothing)
    range()=T.indexed_relation_range(e,T.live_relation_table(e,t),key;source="near")
    cost=T.RelationRangeCost(current_task(),nothing,0,0,0,0,0,0)
    Base.ScopedValues.with(T.RELATION_RANGE_COST=>cost) do
        a=range()
        @test a.digest==T.relation_range_digest(t,key) && isnothing(a.rows)
        @test cost.sorted==73 && cost.materialized==0 && cost.encoded_bytes>0
        bytes=cost.encoded_bytes
        @test a==range() && cost.hits==1 && cost.encoded_bytes==bytes
        page=T.relation_page!(e,"near",key,7)
        @test page.coverage=="partial" && cost.sorted==146 && cost.materialized==73
        @test cost.encoded_bytes==2bytes && range().digest==a.digest
        full=range().rows
        @test length(full)==73 && page.rows==full[1:7]
        @test full==sort([(r,id) for (r,id) in t.rows if r[1]==1];by=T.canonical_bytes)
        next=T.relation_page!(e,"near",key,100;cursor=page.cursor)
        @test next.coverage=="complete" && [page.rows;next.rows]==full
        @test cost.sorted==146 && cost.encoded_bytes==2bytes
        id=last(first(full))
        T.withdraw_relation_premises!(e,[id])
        @test T.relation_page!(e,"near",key,7;cursor=page.cursor).execution=="invalidated"
        altered=range()
        @test altered.digest!=a.digest && altered.digest==T.relation_range_digest(T.live_relation_table(e,t),key)
        @test isempty(e.postings)
        T.restore_relation_premises!(e,[id])
        @test range()==a
    end
end
