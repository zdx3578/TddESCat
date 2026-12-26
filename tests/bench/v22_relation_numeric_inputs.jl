# Re-run only the relation followups of a settled public observation. Both
# arms enumerate every scene candidate and use fresh, per-view profile tables.
include("v21_program_rankings.jl")
using Test
function panel(h)
    obs=h.entry.observation
    event=h.entry.event
    refs=String[]
    while true
        event["action"]["id"]==0 || push!(refs,event["event_id"])
        isnothing(event["before_ref"]) && break
        event=T.experiment_event(h.store,event["before_ref"])
    end
    rec=(;before_ref=h.entry.event["event_id"],confirmed_refs=reverse!(refs))
    frame=last(obs.frames)
    groups=T.public_components(frame)
    scene=T.intervention_scene(frame,groups)
    meters=collect(values(h.state.measurement.bindings))
    context=T.relation_context(obs)
    (;obs,rec,frame,groups,scene,meters,context)
end

function followups(h,p,share,store)
    view=T.relation_condition_view(h.state.knowledge,p.rec,h.state.history,p.obs)
    profiles=IdDict{T.ScalarFrontier,Dict{Any,NamedTuple}}()
    cache=share ? view.numeric_cache : profiles
    input=merge(view,(;source=T.GuardQueryFrame(p.rec.before_ref,p.frame),numeric_cache=cache))
    absent=Set{T.PublicActionKey}()
    trace=T.ExecutionTrace(store)
    GC.gc()
    m=Base.ScopedValues.with(T.ACTIVE_EXECUTION=>trace) do
        @timed T.object_effect_followups(h.state.relations,p.obs,p.context,p.scene;
            groups=p.groups,meters=p.meters,condition_view=input,empty_followups=absent)
    end
    records=share ? cache.profiles : cache
    results=(;share,m.time,m.compile_time,m.bytes,m.gctime,trace.counters,frontiers=length(records),
        profiles=sum(length,values(records)),empty_results=length(absent),offers=length(m.value))
    @show results
    flush(stdout)
    (;offers=m.value,absent,records,results)
end

function trial(h,p,store,i)
    legacy()=followups(h,p,false,store)
    current()=followups(h,p,true,store)
    (a,b)=isodd(i) ? (legacy(),current()) : reverse((current(),legacy()))
    @test isequal(a.offers,b.offers) && a.absent==b.absent
    @test length(a.records)==length(b.records)>0
    for (frontier,expected) in a.records
        @test haskey(b.records,frontier)
        @test isequal(expected,b.records[frontier])
    end
    for name in ("numeric_read_requests","numeric_read_calibrations","numeric_read_roles","numeric_read_prefixes")
        @test get(a.results.counters,name,0)==get(b.results.counters,name,0)
    end
    @test get(b.results.counters,"relation_numeric_scene_builds",0)==1
    @test get(b.results.counters,"relation_numeric_scene_reuses",0)>0
    (;before=a.results,after=b.results)
end

function run_panel(source,digest,output)
    ispath(output) && error("Existing output")
    restored=@timed frozen_offer(source,digest)
    h=restored.value
    p=panel(h)
    @show digest restored.time length(p.scene) length(h.state.relations.producers)
    flush(stdout)
    mktempdir() do scratch
        store=T.RunStore(scratch)
        T.with_session_learning(h.session,false) do
            rows=[trial(h,p,store,i) for i in 1:4]
            T.atomic_json(output,(;digest,event=h.entry.event["event_id"],scene=length(p.scene),
                producers=length(h.state.relations.producers),restored=restored.time,rows))
        end
    end
end
@testset "同一已结算公开图的逐位置关系提议和全部数值像" begin
    run_panel(ARGS[1:3]...)
end
