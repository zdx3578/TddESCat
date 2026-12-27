# Same-index comparison with the old atom-union lower bound. No game I/O.
module V22OrderFrontier
using TddESCat
const T=TddESCat

function atom_union(index,request)
    value=request.value
    g=T.order_group(value)
    posting(x)=get(index.postings,(g...,index.digest(x)),Set{String}())
    ids=copy(posting(""))
    for atom in value.possible
        union!(ids,posting(atom))
    end
    union!(ids,get(index.partial,g,()))
    for (d,other) in get(index.definitions,g,())
        d==value.definition || union!(ids,other)
    end
    return sort!(collect(ids))
end

function timed(f,expected,repetitions)
    @assert f()==expected
    observation=@timed for _ in 1:repetitions
        @assert length(f())==length(expected)
    end
    return (;observation.time,observation.bytes)
end

function measure(n;repetitions=50)
    index=T.AssociationOrders()
    d=T.DimensionDefinition(:attribute,:member,"projection";comparison=:extension,version=3)
    value(j)=T.order_value(d,"D",[0,j])
    put(j)=T.revise_order!(index,string(j),value(j),Dict("id"=>string(j));reads=["event-$j"])
    build=@timed for i in 1:n
        put(i)
    end
    request=(value=value(n),direction=:below)
    full=T.query_orders(index,[request];indexed=false,compressed=false)
    actual=T.query_orders(index,[request])
    @assert full.rows==actual.rows && full.reads==actual.reads && full.unknown==actual.unknown
    @assert only(actual.rows)["id"]==string(n) && actual.work==1 && full.work==n
    old=timed(()->atom_union(index,request),sort!(string.(1:n)),repetitions)
    new=timed(()->T.order_candidates(index,request,true),[string(n)],repetitions)
    return (;n,repetitions,old,new,comparisons=actual.work,unindexed=full.work,build=(;build.time,build.bytes))
end

measure(8;repetitions=1)
for n in (256,2048,16384)
    println(T.JSON.json(measure(n)))
    flush(stdout)
end
end
