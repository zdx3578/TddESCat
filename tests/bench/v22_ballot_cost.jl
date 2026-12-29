# 改动前后分别在新进程中运行，逐项比较 cold 第七列的完整结果摘要。
using TddESCat
const T=TddESCat
function equivalent_vote(f,key,rows)
    item=merge((action=Dict("id"=>1),reason="ordinary",forecasts=NamedTuple[]),NamedTuple{(Symbol(:feature,key),)}((key,)))
    options=(program=false,continuing_contact=false,conditional=false,object_probes=false,
             qualify=let n=Val(key); q->n!==nothing;end,
             evidence_frame=zeros(Int,3,3),open_questions=rows,compatible_service_votes=true)
    Base.invokelatest(f,item,nothing,nothing,nothing,nothing;options...)
end
function measure_vote(f)
    key=0
    counts=[1,10,100,1000]
    for n in counts
        qs=NamedTuple[(action=Dict("id"=>mod1(i,5)),definition=string(i),identity=("source",i)) for i in 1:n]
        for j in 1:4
            key+=1
            r=@timed equivalent_vote(f,key,qs)
            x=T.content_hash(codeunits(T.JSON.json(r.value)))
            println(join(("cold",n,j,r.time,r.compile_time,r.bytes,x)," "))
            flush(stdout)
        end
        stats=@timed for _ in 1:20
            equivalent_vote(f,key,qs)
        end
        println(join(("warm",n,0,stats.time,stats.compile_time,stats.bytes,"same")," "));flush(stdout)
    end
end
measure_vote(T.task_arbitration)
