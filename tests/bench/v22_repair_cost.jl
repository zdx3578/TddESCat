# Synthetic cost comparison on identical requests. No trajectory or result
# from the public audit enters this benchmark. Run in an ordinary Julia process.
using TddESCat
const T=TddESCat

function requests(count)
    rows=NamedTuple[]
    for i in 1:count
        width=6+i%2
        slot=1+(i÷2)%4
        a=Int[i%7;fill(2,width-1)]
        b=Int[i%7;fill(3,width-1)]
        events=["e1/$i","e2/$i","e3/$i"]
        failure=(;event=events[3],row=3,ports=[slot],issued=2i,settled=2i+1,expected=2,
            program=T.term_shape(T.revision_term(T.Slot(0),[slot])))
        query=i%5==0 ? copy(a) : copy(b)
        target=[1,2,i%3==0 ? 4 : 3]
        push!(rows,(;rows=[a,b,query],target,at=2i+1,events,failure))
    end
    rows
end

function trial(shared,work)
    table=shared ? T.repair_programs() : nothing
    verdicts=[T.valid_repair(x,table) for x in work]
    (;verdicts,programs=shared ? length(table) : length(work))
end

function run_trials()
    work=requests(1024)
    expected=[i%5!=0 for i in eachindex(work)]
    for shared in (true,false)
        trial(shared,work[1:8])
    end
    println("round shared requests compilations accepted time_ns allocated_bytes")
    for i in 1:6,shared in (isodd(i),iseven(i))
        GC.gc()
        t=@timed trial(shared,work)
        t.value.verdicts==expected && t.value.programs==(shared ? 8 : length(work)) ||
            error("Changed result or compiled domain")
        println(join((i,shared,length(work),t.value.programs,count(t.value.verdicts),
                     round(Int,t.time*1e9),t.bytes)," "))
    end
end
run_trials()
