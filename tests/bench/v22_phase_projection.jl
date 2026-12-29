"""Independent native reproduction of the pre-registered stage projection.

The only transport carries an old, aligned prefix followed by a command. No
learner receives a later answer before the current reader has been sealed.
"""
module PhaseProjection

using TddESCat
const T=TddESCat
const D=T.GeneratedReads
const N=T.NativeActionCategory
const RULE="project_declared_full_members_at_announced_phase_else_original/v1"

function outcome(d,i,sites,t)
    t>0 && !isempty(sites) && allunique(sites) && all(p->1<=p<=length(d.frame),sites) ||
        error("Invalid signed phase")
    t>d.samples[i].phases && return nothing
    # Positive lag is mandatory, even for a phase whose local input now matches.
    Int[D.read_at(d,i+1,(1,-((t-1)*length(d.frame)+p))) for p in sites]
end

function project(d,c,sites,t)
    rows=Vector{Union{Nothing,Vector{Int}}}()
    labels=Int[]
    codes=Dict{Vector{Int},Int}()
    latest=nothing
    for (i,s) in pairs(d.samples)
        value=outcome(d,i,sites,t)
        push!(rows,value)
        # Missing time is a genuine outcome class, distinct from any ink value.
        push!(labels,isnothing(value) ? 0 : get!(codes,value,length(codes)+1))
        if s.command==c && all(p->D.ink(s.frame,p)==D.ink(d.frame,p),sites)
            latest=value
        end
    end
    function answer(reference)
        q=D.query(d,c,labels;reference)
        value=q.status=="known" ? rows[first(q.active)] : nothing
        status=q.status=="known" && isnothing(value) ? "no_frame" : q.status
        obstruction=if status in ("inseparable","missing_read")
            step=last(q.steps)
            [step.i,step.j]
        else
            nothing
        end
        active=String[d.samples[j].event for j in q.active]
        (;status,value,path=q.path,obstruction,active)
    end
    (;main=answer(false),competitor=answer(true),latest)
end

function generate(d,c,r)
    sites=Int[D.site(size(d.frame,2),x,y) for (x,y) in r.members]
    q=project(d,c,sites,r.phase)
    raw=q.main.value
    old=fill(r.value,length(sites))
    candidate=isnothing(raw) ? old : raw
    program=T.semantic_hash((RULE,c,r.phase,r.members,r.prior,q.main.path,q.main.status,q.main.value))
    support=isnothing(raw) ? r.sources : q.main.active
    (;r.id,r.phase,r.members,r.sources,program,old,hold=fill(r.prior,length(sites)),
      recent=q.latest,reference=q.competitor.value,projection=q.main,q.competitor,
      q.main.status,withdrawn=false,support,raw,candidate)
end

function reconcile(rows)
    groups=Dict{Vector{D.Point},Set{String}}()
    seen=Set{Tuple{D.Point,Int}}()
    for r in rows
        for member in r.members
            key=(member,r.phase)
            key in seen && error("Duplicate phase obligation")
            push!(seen,key)
        end
        if haskey(groups,r.members)
            intersect!(groups[r.members],r.support)
        else
            groups[r.members]=Set{String}(r.support)
        end
    end
    map(rows) do r
        joint_sources=sort!(collect(groups[r.members]))
        coherent=!isempty(joint_sources)
        merge(r,(;coherent,joint_sources,joint=coherent ? r.candidate : r.old))
    end
end

function prepare(d,before,c)
    before==d.before && D.legal(c) || error("Detached or unavailable command")
    rows=NamedTuple[]
    for r in D.phase_rows(d,c)
        push!(rows,generate(d,c,r))
    end
    (;rule=RULE,before,command=c,reads=D.source_ids(d),rows=reconcile(rows))
end

function experiment(input,output)
    d=D.History()
    for line in eachline(input)
        req=T.parse_json(line)
        op=req["op"]
        N.begin_dispatch!()
        if op=="begin"
            h,w=req["extent"]
            frame=permutedims(reshape(hex2bytes(req["frame"]),w,h))
            D.begin!(d,req["before"],frame)
        elseif op=="observe"
            c=Tuple(Int.(req["command"]))
            h,w=size(d.frame)
            images=[permutedims(reshape(hex2bytes(body),w,h)) for body in req["frames"]]
            delta=T.AdjacentEffects.action_frame_diff(req["event"],req["before"],c,d.frame,images)
            D.advance!(d,delta)
        elseif op=="prepare"
            c=Tuple(Int.(req["command"]))
            Set(keys(req))==Set(["op","before","command"]) || error("Post-action contents in issue")
            plan=prepare(d,req["before"],c)
            println(output,T.JSON.json(plan))
            flush(output)
        else
            error("Unknown operation")
        end
    end
end

if abspath(PROGRAM_FILE)==@__FILE__
    N.with_backend(N.contract()) do
        experiment(stdin,stdout)
    end
end
end
