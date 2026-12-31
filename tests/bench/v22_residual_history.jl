"""Replay with v22_residual_history.py prepare inputs, then independently audit.

The projections supplied in the input are the two *local* forecasts. No
estimated external edits, time laws or responses enter their composition.
"""
module ResidualHistory
using TddESCat, SHA
include("v22_whole_history.jl")
const T=TddESCat
const D=T.GeneratedReads
const R=T.ResidualProcesses
const BATCHES=((300,"1e6c1e8c0e6f226fe06a1e419b794a348cdfe6531f58a644b441dc26d01dbc05"),
               (50,"00683c094a403185d7379a40b0cc9f95cb03e1fd17d05d668e729ee8c7df653f"))

function fill_sites(before,edits)
    frame=copy(before)
    for (p,color) in edits
        x,y=D.point(size(frame,2),p)
        frame[y+1,x+1]=color
    end
    frame
end

function combine(plan,frame,ports)
    isnothing(ports) && return (nothing,nothing)
    local_frame=fill_sites(frame,ports)
    joined=R.protect(plan,first.(ports);frame) ? fill_sites(local_frame,plan.writes) : nothing
    (local_frame,joined)
end

function freeze(d,request,mode,rebuild)
    group=Int.(request["group"])
    start=Int(request["start"])
    t=@timed R.propose(d,group,start,();mode,rebuild)
    plan=t.value
    @assert !plan.authority && !isempty(plan.sources) && last(plan.sources)==d.before
    base,previous=combine(plan,d.frame,request["base"])
    revised,joined=combine(plan,d.frame,request["revised"])
    if mode=="rate" && plan.status=="defined"
        # Removing an intermediate observation must disable the first
        # consumer, even if the newly missing event was an empty step.
        invalid=[plan.sources[cld(length(plan.sources),2)]]
        @assert !R.protect(plan,();invalid)
        @assert R.propose(d,group,start,invalid;mode).status=="withdrawn"
    end
    (;plan,base,previous,revised,joined,ns=round(Int,1e9*t.time),bytes=t.bytes)
end

function payment(frozen,origins,event,before,after)
    (;plan,base,previous,revised,joined)=frozen
    hit(x)=isnothing(x) ? nothing : x==after
    scored=@timed R.measure(plan,plan.group,before,after)
    outside=scored.value
    independence=string(T.assess_source_independence(origins,event,plan.sources).status)
    cost=(;frozen.ns,frozen.bytes,measure_ns=round(Int,1e9*scored.time),measure_bytes=scored.bytes)
    row=(;event,plan.group,plan.start,plan.mode,plan.ref,plan.status,plan.writes,independence,outside,
        base=hit(base),previous=hit(previous),revised=hit(revised),joined=hit(joined))
    (;row,cost)
end

function archive(root,out,modes,rebuild)
    ispath(out) && error("Use a separate ledger for each run")
    open(out,"w") do stream
        for (size,checksum) in BATCHES
            binary=joinpath(root,"$size.bin")
            @assert bytes2hex(open(sha256,binary))==checksum
            d=D.History()
            key=(0,0)
            origins=Dict{String,Union{String,Nothing}}()
            count=opportunities=0
            open(binary) do source
                for line in eachline(joinpath(root,"$size.jsonl"))
                    request=T.parse_json(line)
                    row=WholeHistory.replay(source)
                    (;before,event,command,frame)=row.sample
                    @assert request["event"]==event && request["tick"]==row.number &&
                        Tuple(request["command"])==command
                    segment=(row.game,Int(request["segment"]))
                    if key!=segment
                        key=segment
                        D.begin!(d,before,frame)
                        empty!(origins)
                    end
                    @assert d.before==before && d.frame==frame
                    count+=1
                    opportunities+=length(request["offers"])
                    trials=[freeze(d,r,m,rebuild) for r in request["offers"] for m in modes]
                    # Only now use this decision's response and origin.
                    origins[event]=request["origin"]
                    for trial in trials
                        result=payment(trial,origins,event,frame,last(row.images))
                        println(stream,T.JSON.json((;size,result...)))
                    end
                    D.advance!(d,T.AdjacentEffects.action_frame_diff(event,before,command,frame,row.images[2:end]))
                    if count%1000==0
                        println(size," checked ",count," proposals ",opportunities)
                        flush(stdout)
                    end
                end
                @assert eof(source)
            end
            @assert (count,opportunities)==(size==300 ? (6954,561) : (1235,109))
            println(size," complete ",count," hypotheses ",opportunities," modes ",modes)
        end
    end
end
if abspath(PROGRAM_FILE)==@__FILE__
    modes=length(ARGS)==2 ? ["rate","period","consensus","removed"] : ARGS[3:end]
    generator="rebuilt" in modes ? T.FactorUses.FiniteDiscovery.rebuild : nothing
    archive(ARGS[1],ARGS[2],modes,generator)
end
end
