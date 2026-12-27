# Profile actual lookup, generation change and resume with a fixed source set.
using TddESCat
const T=TddESCat

function study(n,repeats)
    index=T.AssociationOrders()
    d=T.DimensionDefinition(:attribute,:member,"projection";comparison=:extension,version=3)
    val(i)=T.order_value(d,"D",[i])
    store(i,tag="r")=T.revise_order!(index,string(i),val(i),Dict("v"=>string(i));reads=["$tag/$i"])
    load=@timed begin
        for i in 1:n
            store(i)
        end
        T.revise_order!(index,"open",T.order_value(d,"D",[];possible=nothing),Dict("v"=>"open"))
        T.revise_order!(index,"foreign",T.order_value(:attribute,"D",[0]),Dict("v"=>"foreign"))
        T.revise_order!(index,"missing",val(n+2),Dict("v"=>"missing");indexed=false)
        T.close_order_domain!(index,:attribute,"D")
    end
    r=(;value=val(1))
    ids=["1","foreign","missing","open"]
    @assert T.order_candidates(index,r,true)==ids
    full=T.query_orders(index,[r];indexed=false)
    expected=(full.rows,full.unknown,full.reads,full.complete)
    meter=@timed begin
        for _ in 1:repeats
            @assert T.order_candidates(index,r,true)==ids
        end
    end
    query=@timed begin
        for j in 1:8
            store(n,"change$j")
            result=T.query_orders(index,[r])
            @assert (result.rows,result.unknown,sort(result.reads),result.complete)==
                (expected[1],expected[2],sort(expected[3]),expected[4])
            @assert result.work==4 && T.orders_current(index,result)
        end
    end
    reopened=T.restore_orders(T.order_checkpoint(index))
    @assert T.orders_current(reopened,T.query_orders(index,[r]))
    println("n=",n," repetitions=",repeats," candidates=",ids,
        " full_work=",full.work," selected_work=4 load=",(load.time,load.bytes),
        " candidates=",(meter.time,meter.bytes)," query8=",(query.time,query.bytes))
    flush(stdout)
end
study(8,1)
for n in (256,2048,16384)
    study(n,100)
end
