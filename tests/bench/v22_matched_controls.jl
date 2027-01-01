"""The isolated known-program and production controls for one prefix at a time."""
module MatchedControls
using TddESCat
import JSON
include(joinpath(ARGS[1],"tests","bench","v22_revision_prefixes.jl"))
const T = TddESCat
const F = T.FiniteTransports
const D = T.GeneratedReads
const G = T.GeneratedRoutes
const N = T.NativeActionCategory
const R = T.RevisionTrials
const RP = RevisionPrefixes

function supports(frame)
    s = Dict{Int,Vector{F.Point}}()
    for y in axes(frame,1), x in axes(frame,2)
        k = Int(frame[y,x])
        push!(get!(Vector{F.Point},s,k),(x-1,y-1))
    end
    s
end

function known(memory, s, cmd, programs)
    outcomes = Dict{Int,Any}()
    for (k,points) in s
        samples = get(memory,(cmd,k),nothing)
        isnothing(samples) && continue
        model = F.fit(samples)
        status, result = model.status == :finite ? F.advance(model,points,programs) : (model.status,nothing)
        answer = isnothing(result) ? nothing : sort([(y,x) for (x,y) in result])
        carriers = [(c.axis,c.size,c.step,c.first,c.last) for c in model.carriers]
        outcomes[k] = (;status=String(status),answer,carriers,samples=length(samples),model.constraints)
    end
    outcomes
end

function prepare(d,book,groups,index,menu,remaining,cmd)
    plan = RP.prospect(d,book,groups,index,menu,remaining)
    selection = RP.dispatch(d,plan,cmd)
    choice = selection.selected
    row = isnothing(plan) ? nothing : only_or_none([a for a in plan.predictions if a.command==cmd])
    # A different policy choice never receives this action's payment.
    # Score only the consensus commitment that was made for the common command.
    edits = isnothing(row) ? nothing : sort!(collect(R.endpoints(d.frame,row.forecast)),by=first)
    cells = isnothing(edits) ? nothing : [(i-1,v) for (i,v) in edits]
    id = isnothing(row) ? nothing : row.prediction
    issue = choice == cmd ? selection.issue : nothing
    (;choice,cells,id),issue
end
only_or_none(v) = isempty(v) ? nothing : only(v)
frame(s,h,w) = permutedims(reshape(hex2bytes(s),w,h))

function reply(x)
    println(JSON.json(x))
    flush(stdout)
end

function run(contract)
    reply((;ready=true,versions=contract["versions"],program=contract["program"]))
    memory = Dict{Tuple{F.Command,Int},Vector{F.Trial}}()
    programs = Dict{Int,F.Normalizer}()
    d, book, index = D.History(), G.Memory(), T.DependencyIndex()
    groups = Dict{String,Union{Nothing,String}}()
    s = Dict{Int,Vector{F.Point}}()
    cmd = nothing
    issue = nothing
    n = 0
    begun = false
    for line in eachline(stdin)
        q = JSON.parse(line)
        op = q["op"]
        if op=="end"
            @assert isnothing(cmd)
            reply((;closed=n))
            return
        elseif op=="start"
            @assert isnothing(cmd) && !begun
            empty!(memory)
            empty!(programs)
            empty!(groups)
            book, index = G.Memory(), T.DependencyIndex()
            D.begin!(d,"public/"*string(n),frame(q["data"],q["height"],q["width"]))
            G.align!(book,d.anchor)
            s = supports(d.frame)
            begun = true
            reply((;started=true))
        elseif op=="select"
            @assert isnothing(cmd) && begun
            n += 1
            cmd = Tuple(Int.(q["command"]))
            mask = Int(q["mask"])
            @assert !iszero(mask & (1<<first(cmd))) && q["event"]==n
            t = time_ns()
            special = first(cmd)==7 ? nothing : known(memory,s,cmd,programs)
            u = time_ns()
            production, issue = first(cmd)==7 ? (nothing,nothing) :
                prepare(d,book,groups,index,mask,Int(q["remaining"]),cmd)
            v = time_ns()
            reply((;event=n,special,production,known_ns=u-t,production_ns=v-u))
        elseif op=="pay"
            @assert !isnothing(cmd) && q["event"]==n
            h,w = size(d.frame)
            used = false
            answer = nothing
            t = u = v = time_ns()
            if q["continuous"]
                @assert first(cmd)!=7
                frames = [frame(raw,h,w) for raw in q["frames"]]
                event = "public/"*string(n)
                next = supports(last(frames))
                for (k,points) in s
                    row = F.Trial(event,cmd,(h,w),k,points,get(next,k,F.Point[]))
                    push!(get!(Vector{F.Trial},memory,(cmd,k)),row)
                end
                s = next
                u = time_ns()
                delta = T.AdjacentEffects.action_frame_diff(event,d.before,cmd,d.frame,frames)
                groups[event] = all(isempty,delta.windows) ? nothing : event
                if !isnothing(issue)
                    settled = RP.receipt!(d,book,groups,index,event,issue,cmd,frames)
                    used = true
                    prediction = settled.revision.prediction
                    answer = isnothing(prediction) ? nothing : prediction.status
                end
                D.advance!(d,delta)
                book.last = event
                v = time_ns()
            else
                begun = false
            end
            cmd = issue = nothing
            reply((;event=n,used,answer,known_ns=u-t,production_ns=v-u))
        else
            error("invalid control request")
        end
    end
    error("unterminated control stream")
end
identity_contract = N.contract()
N.with_backend(identity_contract) do
    run(identity_contract)
end
end
