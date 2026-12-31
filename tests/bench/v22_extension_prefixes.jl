"""Find necessary strict-extension conditions at dispatch, without the receipt under test.

The 25 archived traces predate formal location commitments. Their event names are
content hashes and their origin proxies cannot authorize any new permission.
"""
module ExtensionPrefixes
using SHA, TddESCat
const T=TddESCat
const D=T.GeneratedReads
const X=T.ExperimentSearch
const G=T.GeneratedRoutes
const N=T.NativeActionCategory
const HISTORY=joinpath(@__DIR__,"../../docs/changelog/2026-12-24-V21相邻动作差分与算子验证/evidence/third")
const PIN="33a6263c0d21d6b27eb53534bf580366126265b2315aee69ca114d468c23b919"

function prospect(d,trials,order,before)
    c=Tuple(Int.(order["action"]))
    signed=order["forecast"]
    @assert c==Tuple(signed["command"]) && c[1] in before.observation.available_actions
    stop(reason)=(;reason,claims=NamedTuple[],base=nothing)
    c[1]==7 && return stop("isolated")
    f=(;command=c,edits=NTuple{5,Int}[Tuple(row) for row in signed["edits"]],expects_empty=signed["expects_empty"])
    input=T.freeze_effect_input(before,G.action(c))
    endpoint=T.effect_reference(input,f)
    (isnothing(endpoint) || isempty(endpoint)) && return stop("empty")
    exact=filter(s->s.command==c,d.samples)
    length(unique(s.phases for s in exact))<2 && return stop("fixed_or_new")
    any(s->isempty(s.words),exact) && return stop("missing_group")
    origins=[isempty(s.words) ? nothing : s.event for s in d.samples]
    result=X.position_solve(d,c,eachindex(d.samples),Ref(X.COMMAND_BUDGET);ordered=true,origins,endpoint)
    isnothing(result) && return stop("incomplete")
    claims=NamedTuple[]
    for fit in result.fits
        fit.status=="defined" || continue
        (;targets,prior,value)=fit
        held=sort!(Int[k for (k,v) in endpoint if v==value && D.ink(d.frame,k)==prior])
        !isempty(held) && length(held)<length(targets) && issubset(held,targets) || continue
        added=setdiff(targets,held)
        foreign=Int[k for k in added if haskey(endpoint,k)]
        # This is the weakest occupied set. New proposals and other
        # consumers can only add occupied sites, never remove these.
        (;used)=X.placement_roles(d,c,(;choice=nothing),(;offer=nothing),nothing,nothing)
        occupied=intersect(added,used)
        push!(claims,(;prior,value,targets,held,added,foreign,occupied))
    end
    isempty(claims) && return stop("no_strict_fit")
    base=T.freeze_effect_task(trials,before,G.action(c))
    (;reason=T.terminal_gap(base) ? "blank" : "prior_obligations",claims,base)
end

function trace(file,output)
    d=D.History()
    trials=NamedTuple[]
    count=kept=0
    sequence=0
    before=nothing
    stream=T.CodecZlib.GzipDecompressorStream(open(file))
    try
        while !eof(stream)
            raw=readline(stream)
            issued=T.parse_json(raw)
            issued["kind"]=="window" && continue
            reset=issued["kind"]=="reset"
            @assert reset || issued["kind"]=="dispatch"
            count+=!reset
            @assert issued["number"]==count
            sequence+=1
            command=reset ? (0,-1,-1) : Tuple(Int.(issued["value"]["action"]))
            if !reset
                @assert d.before==before.event["event_id"] && d.frame==last(before.observation.frames)
                prediction=prospect(d,trials,issued["value"],before)
                println(output,T.JSON.json((;before=d.before,issue=bytes2hex(sha256(raw)),prediction...,authority=false)))
            end
            raw_reply=readline(stream)
            response=T.parse_json(raw_reply)
            settlement=T.parse_json(readline(stream))
            @assert response["kind"]=="receipt" && settlement["kind"]=="settlement"
            @assert count==response["number"]==settlement["number"]
            @assert issued["time_ns"]<response["time_ns"]<settlement["time_ns"]
            id=bytes2hex(sha256(raw_reply))
            action=reset ? Dict("id"=>0) : G.action(command)
            data=response["value"]
            obs=T.PublicObservation("public","archive",T.matrix_frame.(data["frame"]),data["state"],
                data["levels_completed"],data["win_levels"],action,Int.(data["available_actions"]),data["full_reset"])
            event=Dict{String,Any}("event_id"=>id,"before_ref"=>reset ? nothing : d.before,
                "action"=>action,"sequence"=>sequence,"response_blob"=>id,"completion"=>"confirmed")
            entry=(;event,observation=obs)
            if reset || !settlement["value"]["continuous"]
                empty!(trials)
                D.begin!(d,id,last(obs.frames))
            else
                kept+=1
                pattern=T.receipt_pattern(before,entry)
                sample=T.MotionExample(id,d.before,command[1],d.frame,last(obs.frames),Int[],nothing,
                    command[1]==6 ? command[2:3] : nothing)
                push!(trials,(;sample,action,effects=(;pattern)))
                D.advance!(d,T.AdjacentEffects.action_frame_diff(id,d.before,command,d.frame,obs.frames))
            end
            before=entry
        end
    finally
        close(stream)
    end
    @assert count==300
    kept
end

function replay(destination)
    sources=sort!(filter(endswith(".jsonl.gz"),readdir(HISTORY;join=true)))
    @assert length(sources)==25 && bytes2hex(sha256(reduce(vcat,open(sha256,p) for p in sources)))==PIN
    ispath(destination) && error("Separate each replay")
    open(destination,"w") do output
        @assert sum(trace(file,output) for file in sources)==6954
    end
    println(T.JSON.json((;source=PIN,output=bytes2hex(open(sha256,destination)),authority=false)))
end

if abspath(PROGRAM_FILE)==@__FILE__
    N.with_backend(N.contract()) do
        replay(only(ARGS))
    end
end
end
