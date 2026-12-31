"""Re-run the archived policy as a single competitor.

Every prefix starts a fresh service round. If the chosen action differs,
the archive supplies no observation. Group names used here are proxies
for changed receipts only. No use here authorizes control.
"""
module RevisionPrefixes
using TddESCat, SHA
const T=TddESCat
const D=T.GeneratedReads
const G=T.GeneratedRoutes
const R=T.RevisionTrials
const N=T.NativeActionCategory
const Command=NTuple{3,Int}

function question(before,trial,baseline)
    ballot=R.ballot(before,trial)
    ar=T.task_arbitration((;action=G.action(baseline),reason="coverage"),nothing,nothing,nothing,nothing;
        program=false,conditional=false,continuing_contact=false,object_probes=false,
        open_questions=(ballot,),compatible_service_votes=true,source_routes=true,service=T.ServiceRound())
    contracts=T.freeze_question_contracts(ar,(;action=ar.choice.action),before,(),nothing)
    (;ar,contracts)
end

function prospect(d,book,groups,index,menu,remaining)
    commands=sort!(Command[c for c in keys(d.latest) if !iszero(menu&(1<<first(c)))])
    snapshot=(;permissions=(;mode="full"),protection=(;remaining,))
    R.proposal(book,d,commands,(;offer=nothing),groups,snapshot,index.invalid)
end

function dispatch(d,preview,baseline)
    isnothing(preview) && return (;ballot=nothing,issue=nothing,selected=baseline)
    plan=(;before=d.before,revision_preview=preview)
    ballot=isnothing(preview.trial) ? nothing : question(d.before,preview.trial,baseline)
    if isnothing(ballot)
        return (;ballot,issue=R.issue(plan,baseline,nothing),selected=baseline)
    end
    (;ar,contracts)=ballot
    issue=R.freeze(plan,ar,contracts)
    @assert issue.admission.without==baseline
    selected=T.action_key(ar.choice.action)
    R.authorize(plan,(;before=d.before,revision=issue,selected),(;ar.served,ar.ranking_ready,contracts))
    (;ballot,issue,selected)
end

function receipt!(d,book,groups,index,event,issue,command,frames)
    body=(;before=d.before,selected=command,reads=D.source_ids(d),revision=issue,
        authority=false,protection=(;image=G.route_image((;frames=[d.frame])),))
    order=(;body...,seal=T.semantic_hash(body))
    observed=R.payment(order,event,d.frame,(;frames),groups,"continuous")
    revision=R.allowed(order,observed,index.invalid)
    paid=(;event,selected=command,revision,boundary="continuous")
    R.retain!(index,book,order,paid)
    (;seal=order.seal,revision)
end

function archive(path,menu_path,destination)
    @assert bytes2hex(open(sha256,path))=="1e6c1e8c0e6f226fe06a1e419b794a348cdfe6531f58a644b441dc26d01dbc05"
    @assert bytes2hex(open(sha256,menu_path))=="b5af15277160984473f5356774a58c9e7669d8332d647eb7deb396679512db88"
    ispath(destination) && error("Separate each replay")
    source=open(path)
    menus=open(menu_path)
    output=T.CodecZlib.GzipCompressorStream(open(destination,"w"))
    d=D.History()
    book=G.Memory()
    index=T.DependencyIndex()
    groups=Dict{String,Union{String,Nothing}}()
    key=(0,0)
    events=planned=offered=settled=serviced=0
    costs=Dict{String,UInt64}()
    function record(f,name)
        t=time_ns()
        x=f()
        costs[name]=get(costs,name,UInt64(0))+(time_ns()-t)
        x
    end
    try
        while !eof(source)
            game,number,segment,menu=Int.(ltoh.(read!(menus,Vector{Int32}(undef,4))))
            header=Int.(ltoh.(read!(source,Vector{Int32}(undef,7))))
            @assert header[1]==game && header[2]==number
            frame=permutedims(read!(source,Matrix{UInt8}(undef,64,64)))
            before=string(game,'/',number-1)
            event=string(game,'/',number)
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
            preview=record("proposal") do
                prospect(d,book,groups,index,menu,301-number)
            end
            planned+=!isnothing(preview)
            # Only now expose the competitor. Freeze both the disagreement
            # and any consensus endpoint before reading the current response.
            command=Tuple(header[3:5])
            @assert !iszero(menu&(1<<first(command)))
            (;ballot,issue,selected)=record("dispatch") do
                dispatch(d,preview,command)
            end
            offered+=!isnothing(ballot)
            frames=[permutedims(read!(source,Matrix{UInt8}(undef,64,64))) for _ in 2:last(header)]
            delta=T.AdjacentEffects.action_frame_diff(event,before,command,frame,frames)
            groups[event]=all(isempty,delta.windows) ? nothing : event
            settlement=if selected==command && !isnothing(issue)
                settled+=1
                result=record("payment") do
                    receipt!(d,book,groups,index,event,issue,command,frames)
                end
                current=result.revision.prediction
                serviced+=(!isnothing(current) && current.status in ("supported","refuted")) ||
                    (!isnothing(issue.trial) && issue.admission.served)
                result
            end
            record("observation") do
                D.advance!(d,delta)
                book.last=event
            end
            println(output,T.JSON.json((;event,preview=T.semantic_hash(preview),ballot,selected,
                issue=T.semantic_hash(issue),settlement)))
            if events%250==0
                println(events," plans ",planned," offers ",offered," settled ",settled," serviced ",serviced)
                flush(stdout)
            end
        end
        @assert eof(menus) && events==6954
    finally
        close(source)
        close(menus)
        close(output)
    end
    println(T.JSON.json((;events,planned,offered,settled,serviced,cost_ns=costs,authority=false)))
end
if abspath(PROGRAM_FILE)==@__FILE__
    N.with_backend(N.contract()) do
        archive(ARGS...)
    end
end
end
