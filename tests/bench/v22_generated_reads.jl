# Replay only the original dispatch stream. Alternative interventions and
# research labels are not visible to the learner. This is archived evidence.
module GeneratedReadReplay

using TddESCat, Test
const T=TddESCat
const A=T.AdjacentEffects
const N=T.NativeActionCategory
const G=T.GeneratedReads
include("v22_observation_probe.jl")
const ROOT=normpath(joinpath(@__DIR__,"../.."))
const DATA=joinpath(ROOT,"docs/changelog/2026-12-24-V21相邻动作差分与算子验证/evidence/third")

function observation(packet,action)
    row=packet["value"]
    echo=row["action_input"]
    echo["id"]==action["id"] && all(k->get(action,k,nothing)==get(echo["data"],k,nothing),("x","y")) ||
        error("Archive command echo mismatch")
    frames=T.matrix_frame.(row["frame"])
    T.PublicObservation("archive","single",frames,row["state"],row["levels_completed"],
        row["win_levels"],action,Int.(row["available_actions"]),row["full_reset"])
end

function replay(path,trace=nothing;limit=typemax(Int),probe=false)
    digest=T.content_hash_file(path)
    d=G.History()
    index=T.DependencyIndex()
    prior=nothing
    anchor=""
    samples=Dict{String,Int}()
    counts=Dict{String,Int}()
    examples=NamedTuple[]
    function add(k,n=1)
        counts[k]=get(counts,k,0)+n
    end
    start=time_ns()
    open(path,"r") do raw
        stream=T.CodecZlib.GzipDecompressorStream(raw)
        for line in eachline(stream)
            packet=T.parse_json(line)
            packet["kind"] in ("reset","dispatch") || continue
            n=packet["number"]
            n<=limit || break
            reset=packet["kind"]=="reset"
            if reset
                action=Dict("id"=>0)
            else
                N.begin_dispatch!()
                c=Tuple(Int.(packet["value"]["action"]))
                first(c) in prior.available_actions || error("Action absent from archived menu")
                action=first(c)==6 ? Dict("id"=>6,"x"=>c[2],"y"=>c[3]) : Dict("id"=>first(c))
                paid=time_ns()
                pair=T.generated_prediction_pair(d,anchor,action)
                frozen=T.freeze_generated_reads(d,index,prior,anchor,action)
                add("freeze_ns",Int(time_ns()-paid))
                if !isnothing(trace)
                    entry=(;number=n,command=c,issue=frozen)
                    if probe
                        issued=ObservationProbe.timed(()->ObservationProbe.issue(d,index,frozen))
                        entry=merge(entry,(;probe=issued,))
                    end
                    println(trace,T.JSON.json(entry))
                end
            end
            # Reading the receipt is intentionally after both programs freeze.
            line=readline(stream)
            receipt=T.parse_json(line)
            receipt["kind"]=="receipt" && receipt["number"]==n &&
                receipt["time_ns"]>packet["time_ns"] || error("Mismatched public receipt")
            after=observation(receipt,action)
            ref="event-"*string(receipt["time_ns"])
            if reset
                G.begin!(d,ref,last(after.frames))
            else
                add("dispatches")
                event=Dict{String,Any}("event_id"=>ref,"before_ref"=>anchor,"action"=>action,
                    "sequence"=>n,"completion"=>"confirmed","response_blob"=>T.content_hash(line))
                samples[ref]=n
                paid=time_ns()
                result=isnothing(frozen) ? nothing : T.settle_generated_reads!(index,prior,after,event,frozen)
                add("settlement_ns",Int(time_ns()-paid))
                if !isnothing(trace)
                    entry=(;number=n,event,result)
                    if probe
                        checked=ObservationProbe.timed(()->ObservationProbe.settlement(index,frozen,result))
                        entry=merge(entry,(;probe=checked,))
                    end
                    println(trace,T.JSON.json(entry))
                end
                if isnothing(result) || result.status!="settled"
                    add("boundary")
                    G.begin!(d,ref,last(after.frames))
                else
                    add("comparable")
                    real=G.raster(last(after.frames))
                    before=G.raster(last(prior.frames))
                    add("last_errors",count(pair.last.!=real))
                    add("plain_errors",count(pair.plain.!=real))
                    add("joint_conditions",count(r->!isnothing(r.conditions) &&
                        any(k->length(k)>1,r.conditions.keys),frozen.rows))
                    add("alternative_supports",count(r->!isnothing(r.conditions) &&
                        length(r.conditions.keys)>1,frozen.rows))
                    add("missing_read",count(r->r.status=="missing_read",frozen.rows))
                    add("feedback_received",length(result.feedback.received))
                    add("feedback_processed",length(result.feedback.processed))
                    add("feedback_reused",length(result.feedback.reused))
                    add("feedback_improved",sum(r->r.improved,result.feedback.reused;init=0))
                    add("feedback_regressed",sum(r->r.regressed,result.feedback.reused;init=0))
                    add("history",count(r->first(r.added)>0,result.repairs))
                    add("repairs",length(result.repairs))
                    add("same_endpoint_hidden",Int(before==real && !isempty(result.omissions)))
                    add("phase_reuse",count(u->u.phase>0,result.uses))
                    add("checks",length(result.uses))
                    add("refuted",count(u->u.status=="refuted",result.uses))
                    add("supported",count(u->u.status=="supported",result.uses))
                    add("revisits",sum(t->length(t.sites),result.trials;init=0))
                    for t in result.trials
                        add("improved",t.improved)
                        add("regressed",t.regressed)
                        add("full_errors",count(!=(t.full),t.actual))
                        add("reduced_errors",count(!=(t.reduced),t.actual))
                        for (i,p) in pairs(t.sites)
                            t.full!=t.reduced && (t.full==t.actual[i] || t.reduced==t.actual[i]) || continue
                            push!(examples,(;source=samples[t.source],later=n,position=p-1,
                                t.full,t.reduced,actual=t.actual[i],t.removed))
                        end
                    end
                    paid=time_ns()
                    delta=A.action_frame_diff(ref,anchor,c,last(prior.frames),after.frames;menu=prior.available_actions)
                    G.advance!(d,delta)
                    add("update_ns",Int(time_ns()-paid))
                end
            end
            prior=after
            anchor=ref
        end
    end
    digest==T.content_hash_file(path) || error("Archive changed during replay")
    (;source=basename(path),digest,counts,examples,elapsed_ns=Int(time_ns()-start),
        phase_version=1,phase_projection_version=1,phase_availability_version=1)
end

function traced_replay(path,out;probe=false)
    name=joinpath(dirname(out),"events-"*basename(path))
    ispath(name) && error("Archive comparison trace already exists")
    open(name,"w") do raw
        trace=T.CodecZlib.GzipCompressorStream(raw;level=1)
        try
            replay(path,trace;probe)
        finally
            close(trace)
        end
    end
end

function run(out,names;trace=false,probe=false)
    probe && !trace && error("An availability intervention requires a trace")
    mkpath(dirname(out))
    ispath(out) && error("Archive comparison output already exists")
    native=N.contract()
    results=NamedTuple[]
    paths=sort!(filter(f->endswith(f,".gz") && (isempty(names) || first(split(basename(f),'-')) in names),
        readdir(DATA;join=true)))
    isempty(paths) && error("No original archive")
    N.with_backend(native) do
        for path in paths
            info=trace ? traced_replay(path,out;probe) : replay(path)
            push!(results,info)
            println(T.JSON.json((;info.source,info.counts,info.elapsed_ns)))
            flush(stdout)
            T.atomic_json(out,(;native,results))
        end
    end
    @testset "第39篇原件与两种相反结局" begin
        for (game,older,later,position,full,reduced,actual) in
            (("cd82",14,18,2073,5,2,5),("dc22",166,171,2570,14,2,2))
            isempty(names) || game in names || continue
            rows=only(filter(r->startswith(r.source,game),results)).examples
            @test any(r->(r.source,r.later,r.position,r.full,r.reduced,r.actual)==
                (older,later,position,full,reduced,actual),rows)
        end
        if isempty(names)
            total(k)=sum(r->get(r.counts,k,0),results)
            @test length(results)==25
            @test total("dispatches")==7500 && total("comparable")==6954
            @test total("plain_errors")==180102 && total("last_errors")==213819
            @test total("same_endpoint_hidden")==371
            @test total("revisits")==72065 && total("full_errors")==18741 && total("reduced_errors")==16713
            @test total("history")>0 && total("joint_conditions")>0 && total("phase_reuse")>0
            @test total("feedback_received")>=total("feedback_processed")>=total("feedback_reused")>0
            @test total("feedback_improved")+total("feedback_regressed")>0
        end
    end
end
run(abspath(first(ARGS)),filter(arg->arg ∉ ("--trace","--availability-probes"),ARGS[2:end]);
    trace="--trace" in ARGS,probe="--availability-probes" in ARGS)
end
