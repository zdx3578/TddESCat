# The next observation and its catalogue of active questions are the
# only inputs. The controller's next command is not an argument.
module SiteTrials
include("v22_inverse_sites.jl")
import JSON, CodecZlib
const S=InverseSites
const I=S.I
const Role=Tuple{I.Command,Int,Int}

function problem(rows,a,b,shape)
    proof=I.fit(rows,shape,a,b)
    if !isnothing(proof.third) || isnothing(proof.rechecked) || !isnothing(proof.rejected)
        return nothing
    end
    p=S.supports(rows,a,b)
    isdisjoint(p.yes,p.no) || return nothing
    (;proof,yes=p.yes,no=p.no)
end

function ask(history,queries,cache,frame)
    trials=NamedTuple[]
    for key in sort!(collect(keys(queries)))
        cmd,a,b=key
        model=get!(cache,key) do
            problem(history[cmd],a,b,size(frame.frame))
        end
        isnothing(model) && continue
        predictions=NTuple{4,Int}[]
        unsupported=outside=ambiguous=0
        conflict=false
        for p in I.positions(frame,a)
            n=I.site(frame,p)
            if n ∉ model.yes && n ∉ model.no
                unsupported+=1
                continue
            end
            value=I.decide(model.proof,frame,n)
            if value=="outside"
                outside+=1
                continue
            elseif value=="ambiguous"
                ambiguous+=1
                continue
            end
            value in ("restore","agrees") || error("Unresolved alternative")
            rel=value=="agrees" ? b : a
            fixed=n in model.yes ? b : a
            conflict |= rel!=fixed
            push!(predictions,(n,fixed,rel,Int(n in queries[key])))
        end
        !conflict && continue
        push!(trials,(;command=cmd,prior=a,target=b,predictions,unsupported,outside,ambiguous,
            positive=length(model.yes),offsets=model.proof.offsets,teachers=[r.event for r in history[cmd]]))
    end
    trials
end

function solve(native,sink)
    history=Dict{I.Command,Vector{I.Receipt}}()
    queries=Dict{Role,BitSet}()
    cache=Dict{Role,Union{NamedTuple,Nothing}}()
    frame=nothing
    idx=0
    seen=Set{String}()
    lines=eachline(native)
    while !isempty(lines)
        src=JSON.parse(first(lines))
        if src["op"]=="start"
            empty!(history)
            empty!(queries)
            empty!(cache)
            frame=I.snapshot(src["frame"])
            continue
        end
        src["op"]=="issue" && !isnothing(frame) || error("Unbound observation")
        idx+=1
        trials=ask(history,queries,cache,frame)
        println(sink,JSON.json((;step=idx,trials)))
        all(I.realint,src["command"]) || error("Bad command")
        cmd=Tuple(Int.(src["command"]))
        cmd isa I.Command && 1<=cmd[1]<=7 && (cmd[1]!=7 || isempty(src["targets"])) &&
            (cmd[1]==6 ? all(i->0<=i<64,cmd[2:3]) : cmd[2:3]==(-1,-1)) || error("Bad coordinates")
        close=JSON.parse(first(lines))
        ev=close["event"]
        close["op"]=="close" && ev isa AbstractString && !isempty(ev) && ev ∉ seen || error("Bad payment")
        push!(seen,ev)
        after=I.snapshot(close["frame"])
        if close["continuous"]
            cmd[1]!=7 && size(after.frame)==size(frame.frame) || error("Broken continuity")
            for item in src["targets"]
                length(item)==2 && all(I.realint,item) || error("Bad earlier role")
                n,b=Int.(item)
                0<=b<=255 || error("Bad target")
                a=I.readat(frame,I.coord(frame,n))
                a==b || push!(get!(BitSet,queries,(cmd,a,b)),n)
            end
            push!(get!(Vector{I.Receipt},history,cmd),I.Receipt(ev,frame,after))
            filter!(p->p.first[1]!=cmd,cache)
        else
            empty!(history)
            empty!(queries)
            empty!(cache)
        end
        frame=after
    end
    idx
end

function run(input,output)
    ispath(output) && error("Output exists")
    open(input) do stream
        open(output,"w") do sink
            n=solve(CodecZlib.GzipDecompressorStream(stream),sink)
            println("recomputed competing trials before ",n," commands")
        end
    end
end
end

if abspath(PROGRAM_FILE)==@__FILE__
    SiteTrials.run(ARGS...)
end
