# One source, one vote per prefix. Replay the archived policy's command as
# a competing base offer. Never invent the outcome of a different choice.
module WholePrefixes
using TddESCat, SHA
include("v22_whole_history.jl")
const T=TddESCat
const N=T.NativeActionCategory
const D=T.GeneratedReads
const G=T.GeneratedRoutes
const R=T.RecursiveWholes
const Command=NTuple{3,Int}

function choose(d,book,groups,index,menu,remaining)
    commands=sort!(Command[c for c in keys(d.latest) if !iszero(menu&(1<<first(c)))])
    snap=(;prefix=d.before,permissions=(;mode="full"),protection=(;remaining,))
    R.proposal(book,d,commands,(;offer=nothing),groups,snap,index.invalid)
end

function compete(before,trial,baseline)
    ballot=R.ballot(before,trial)
    ar=T.task_arbitration((;action=G.action(baseline),reason="coverage"),nothing,nothing,nothing,nothing;
        program=false,conditional=false,continuing_contact=false,object_probes=false,
        open_questions=(ballot,),compatible_service_votes=true,source_routes=true,service=T.ServiceRound())
    contracts=T.freeze_question_contracts(ar,(;action=ar.choice.action),before,(),nothing)
    admission=R.admission((;before,whole_trial=trial),ar,contracts)
    @assert admission.without==baseline
    (;admission,selected=T.action_key(ar.choice.action),ar,contracts)
end

function archive(path,menu_path,destination)
    @assert bytes2hex(open(sha256,path))=="1e6c1e8c0e6f226fe06a1e419b794a348cdfe6531f58a644b441dc26d01dbc05"
    @assert bytes2hex(open(sha256,menu_path))=="b5af15277160984473f5356774a58c9e7669d8332d647eb7deb396679512db88"
    ispath(destination) && error("Separate each replay")
    source=open(path)
    menus=open(menu_path)
    d=D.History()
    book=G.Memory()
    index=T.DependencyIndex()
    groups=Dict{String,Union{String,Nothing}}()
    key=(0,0)
    events=proposed=served=0
    costs=Dict{String,UInt64}()
    function measure(f,name)
        t=time_ns()
        x=f()
        costs[name]=get(costs,name,UInt64(0))+(time_ns()-t)
        x
    end
    try
        open(destination,"w") do out
            while !eof(source)
                game,number,segment,menu=Int.(ltoh.(read!(menus,Vector{Int32}(undef,4))))
                row=WholeHistory.replay(source)
                @assert game==row.game && number==row.number
                (;before,event,command,frame)=row.sample
                if key!=(game,segment)
                    D.begin!(d,before,frame)
                    book=G.Memory()
                    G.align!(book,d.anchor)
                    index=T.DependencyIndex()
                    empty!(groups)
                    key=(game,segment)
                end
                @assert d.frame==frame && d.before==before
                events+=1
                # Neither the command nor the current response is an input
                # to generation. The archived ballot is added only now.
                trial=measure("proposal") do
                    choose(d,book,groups,index,menu,301-number)
                end
                result=if !isnothing(trial)
                    proposed+=1
                    measure("arbitration") do
                        compete(before,trial,command)
                    end
                end
                # Reveal the receipt after both decisions are frozen.
                groups[event]=isempty(row.sample.words) ? nothing : event
                paid=nothing
                if !isnothing(result) && result.selected==command
                    served+=Int(result.admission.served)
                    body=(;before,selected=command,reads=D.source_ids(d),
                        whole_trial=trial,whole_admission=result.admission)
                    order=(;body...,seal=T.semantic_hash(body))
                    paid=measure("settlement") do
                        after=(;frames=row.images[2:end])
                        payment=R.payment(order,event,frame,after,groups,"continuous")
                        receipt=(;event,selected=command,whole_trial=payment)
                        R.retain!(index,book,order,receipt)
                        (;order,receipt)
                    end
                end
                measure("observation") do
                    delta=T.AdjacentEffects.action_frame_diff(event,before,command,frame,row.images[2:end])
                    D.advance!(d,delta)
                    book.last=event
                end
                println(out,T.JSON.json((;event,trial,result,paid)))
                if events%250==0
                    println("events ",events," proposals ",proposed," served ",served)
                    flush(stdout)
                end
            end
            @assert eof(menus) && events==6954
        end
    finally
        close(source)
        close(menus)
    end
    println("complete ",events," proposed ",proposed," served ",served," measured_ns ",costs)
end
if abspath(PROGRAM_FILE)==@__FILE__
    N.with_backend(N.contract()) do
        archive(ARGS...)
    end
end
end
