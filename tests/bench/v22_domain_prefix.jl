# Fixed archive. Test intake, public candidate construction and admission only.
# No ranking, arbitration or real dispatch is credited by this reader.
using TddESCat
import JSON
const T=TddESCat
const A=T.AdjacentEffects
const N=T.NativeActionCategory
read_frame()=permutedims(reshape(hex2bytes(readline()),64,64))

function entry(id,parent,frames,menu,action,seq)
    observation=T.PublicObservation("public","fixed",frames,"NOT_FINISHED",0,1,action,menu,false)
    event=Dict("event_id"=>id,"before_ref"=>parent,"sequence"=>seq,"action"=>action,
        "command_ref"=>"id-"*id,"response_blob"=>"image-"*id,"completion"=>"confirmed")
    (;event,observation)
end

function drive()
    attempts=Dict{A.Command,Int}()
    k=T.OnlineKnowledge()
    m=A.Memory(solve=N.solve)
    previous=nothing
    number=0
    while !eof(stdin)
        raw=readline()
        raw=="end" && return
        number+=1
        header=parse.(Int,split(raw))
        menu=header[2:end]
        image=read_frame()
        if first(header)==1
            k=T.OnlineKnowledge()
            m=A.Memory(solve=N.solve)
            empty!(attempts)
            previous=nothing
        end
        if isnothing(previous)
            current=entry("root-$number",nothing,[image],menu,Dict("id"=>0),number)
        else
            current=previous
            last(current.observation.frames)==image || error("incorrect replay edge")
            current.observation.available_actions==menu || error("incorrect public menu")
        end
        started=time_ns()
        prefix=T.prepare_response_prefix!(m,k,current,attempts;locked=false)
        worker=N.CHANNEL[]
        op=A.action_number("public_domain")
        before=worker.kernel.traffic[op]
        visible=T.public_action_candidates(current.observation,512;role_points=prefix.points)
        traffic=worker.kernel.traffic[op].-before
        first(traffic)==1 || error("unconsumed public menu")
        candidates=[(;action) for action in visible.actions]
        decision=(;ranked=candidates,visible.click_domain)
        accepted=T.admit_response_roles(prefix,m,k,current,decision,512)
        report=T.freeze_response_domain(accepted,candidates)
        elapsed=time_ns()-started
        # The isolated reference cannot contribute a position to the native call.
        # Compare full order, enclosure links, excess and every optional omission.
        reference=Base.ScopedValues.with(N.CHANNEL=>nothing) do
            T.public_action_candidates(current.observation,512;role_points=prefix.points)
        end
        visible==reference || error("public menu disagreement at prefix $number")
        println(JSON.json((;number,report,candidates,elapsed,prefix.plan.projection,traffic)))
        flush(stdout)
        # The withheld decision, boundary and reply become available here.
        values=parse.(Int,split(readline()))
        a,x,y,n=values[1:4]
        a in menu || error("unavailable historical action")
        if n==0
            previous=nothing
            continue
        end
        action=a==6 ? Dict("id"=>a,"x"=>x,"y"=>y) : Dict("id"=>a)
        next=entry(string(number),current.event["event_id"],[read_frame() for _ in 1:n],
            values[5:end],action,number+1)
        facts=T.observed_effects(current,next)
        push!(k.trials,T.PublicTrial(T.motion_example(current,next),action,facts))
        T.read_action_object!(k.dependencies,current,next,facts.pattern,"read-$number",(),Dict())
        attempts[(a,x,y)]=get(attempts,(a,x,y),0)+1
        previous=next
    end
    error("truncated public replay")
end
N.with_backend(drive,N.contract())
