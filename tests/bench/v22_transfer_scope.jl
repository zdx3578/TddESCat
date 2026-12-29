"""Narrow a generated role only after paid interventions disagree.

Separate training and application files. Emit the entire minimal-key proof
and freeze the new projection before a separate verifier opens any answers.
"""
module TransferScopeTrials
include("v22_reader_branches.jl")
using TddESCat
const T=TddESCat
const G=T.GeneratedReads
const N=T.NativeActionCategory
const Point=G.Point

function collision(columns,outcomes,key,removed=0)
    seen=Dict{Vector{Int},Int}()
    best=nothing
    for i in eachindex(outcomes)
        input=Int[columns[k][i] for k in key if k!=removed]
        j=get!(seen,input,i)
        outcomes[j]==outcomes[i] && continue
        pair=(j,i)
        if isnothing(best) || pair<best
            best=pair
        end
    end
    best
end

# A row admits a minimal key exactly when all its ports matching the
# current observation are jointly sufficient. Delete whole blocks of such
# ports when possible. Descending order gives the same witness as individual
# descending deletions; the independent verifier uses explicit transversals.
function demand_keys(demand,ports,columns,outcomes,events)
    frame,sites=demand
    applications=NamedTuple[]
    witnesses=Set{Vector{Int}}()
    choices=[Set([n]) for n in outcomes]
    for origin in sort!(unique(sites))
        values=readings(frame,origin,ports)
        rejected=G.Guard[]
        for i in eachindex(events)
            allowed=Int[j for j in eachindex(columns) if values[j]==columns[j][i]]
            problem=collision(columns,outcomes,allowed)
            if !isnothing(problem)
                push!(rejected,(i,problem...))
                continue
            end
            # Removing the higher half can only reduce opportunities for
            # the lower half. A failed joint deletion must be split.
            active=copy(allowed)
            function reduce!(lo,hi)
                lo>hi && return
                smaller=[j for j in active if !(allowed[lo]<=j<=allowed[hi])]
                if isnothing(collision(columns,outcomes,smaller))
                    active=smaller
                elseif lo<hi
                    mid=(lo+hi)÷2
                    reduce!(mid+1,hi)
                    reduce!(lo,mid)
                end
            end
            reduce!(1,length(allowed))
            active in witnesses && continue
            trial=G.joint_reads(columns[active],choices,events)
            while trial.status=="limited"
                trial=G.joint_reads(columns[active],choices,events;resume=trial.cursor)
            end
            trial.status=="complete" && only(trial.minimal)==collect(eachindex(active)) ||
                error("Unverified projected key")
            push!(witnesses,active)
        end
        push!(applications,(;origin,values,rejected))
    end
    sort!(collect(witnesses)),applications
end

function readings(frame,origin,ports)
    u,v=origin
    [checkbounds(Bool,frame,v+y+1,u+x+1) ? Int(frame[v+y+1,u+x+1]) : nothing for (x,y) in ports]
end

function resolve(shape,rows,frames;demand=nothing)
    events=[r.event for r in rows]
    !isempty(rows) && allunique(events) || error("Duplicate or missing evidence")
    origins=Point[r.origin for r in rows]
    outputs=[r.output for r in rows]
    names=Dict{Vector{Int},Int}()
    outcomes=Int[get!(names,output,length(names)+1) for output in outputs]
    # Compute only the common observable rectangle. Shells expand on a
    # witnessed failure of all ports generated so far, never on a test loss.
    minx=maximum(-x for (x,_) in origins)
    miny=maximum(-y for (_,y) in origins)
    maxx=minimum(size(frames[r.panel],2)-r.origin[1]-1 for r in rows)
    maxy=minimum(size(frames[r.panel],1)-r.origin[2]-1 for r in rows)
    seen=Set{Point}((x,y) for (x,y,_) in shape)
    shell=collect(seen)
    columns=Vector{Int}[]
    ports=Point[]
    radius=0
    while !isnothing(collision(columns,outcomes,eachindex(columns)))
        next=Point[]
        for (x,y) in shell,(u,v) in ((x,y-1),(x,y+1),(x-1,y),(x+1,y))
            minx<=u<=maxx && miny<=v<=maxy && (u,v) ∉ seen || continue
            push!(next,(u,v))
            push!(seen,(u,v))
        end
        if isempty(next)
            return (;events,origins,outputs,status="inseparable",radius=nothing,
                ports,columns,keys=Vector{Int}[],deletions=Vector{G.Guard}[])
        end
        radius+=1
        shell=sort!(next)
        for (x,y) in shell
            column=Int[frames[r.panel][r.origin[2]+y+1,r.origin[1]+x+1] for r in rows]
            allequal(column) && continue
            push!(ports,(x,y))
            push!(columns,column)
        end
    end
    keys=Vector{Int}[Int[]]
    extensions=(;)
    if radius>0 && !isnothing(demand)
        keys,applications=demand_keys(demand,ports,columns,outcomes,events)
        extensions=(;applications)
    elseif radius>0
        choices=[Set([n]) for n in outcomes]
        result=G.joint_reads(columns,choices,events)
        while result.status=="limited"
            result=G.joint_reads(columns,choices,events;resume=result.cursor)
        end
        result.status=="complete" && !isempty(result.minimal) || error("Lost distinguishing port")
        keys=sort!(result.minimal)
    end
    deletions=Vector{G.Guard}[]
    for key in keys
        isnothing(collision(columns,outcomes,key)) || error("Insufficient condition")
        witnesses=G.Guard[]
        for k in key
            pair=collision(columns,outcomes,key,k)
            isnothing(pair) && error("Redundant port")
            push!(witnesses,(k,pair...))
        end
        push!(deletions,witnesses)
    end
    status=radius==0 ? "constant" : "narrowed"
    (;events,origins,outputs,status,radius,ports,columns,keys,deletions,extensions...)
end

function apply(proof,frame,origin;exclude=Int[])
    if hasproperty(proof,:applications)
        current=readings(frame,origin,proof.ports)
        isempty(exclude) && any(c->c.origin==origin && c.values==current,proof.applications) ||
            error("Recompile changed demand")
    end
    u,v=origin
    width,height=size(frame,2),size(frame,1)
    used=Int[]
    witnesses=BitSet()
    for (j,key) in pairs(proof.keys)
        isdisjoint(key,exclude) || continue
        matches=collect(eachindex(proof.events))
        for k in key
            x,y=proof.ports[k]
            if !(0<=u+x<width && 0<=v+y<height)
                empty!(matches)
                break
            end
            value=Int(frame[v+y+1,u+x+1])
            filter!(i->proof.columns[k][i]==value,matches)
            isempty(matches) && break
        end
        isempty(matches) && continue
        push!(used,j)
        union!(witnesses,matches)
    end
    support=collect(witnesses)
    values=unique(proof.outputs[support])
    status=isempty(values) ? "unbound" : length(values)==1 ? "accepted" : "disagreement"
    (;after=length(values)==1 ? only(values) : nothing,status,used,support)
end

function learn(panels;binding=nothing)
    !isempty(panels) && all(p->Set(keys(p))==Set(["frame","arms"]) &&
        all(a->Set(keys(a))==Set(["command","frames"]) && first(a["command"])==6,p["arms"]),panels) ||
        error("Unexpected training fields")
    models=GeneratedBranchTrials.learn.(panels)
    events=reduce(vcat,[m.events for m in models])
    allunique(events) || error("Reused historical arm")
    frames=T.matrix_frame.([p["frame"] for p in panels])
    table=Dict{Tuple{Vector{G.Guard},G.Command},Dict{String,NamedTuple}}()
    for (j,p) in pairs(panels)
        commands=G.Command[Tuple(Int.(a["command"])) for a in p["arms"]]
        allunique(commands) || error("Duplicate arm command")
        for m in models
            shapes=Dict(c.id=>c.shape for c in m.charts)
            for (i,result) in pairs(G.transfer_apply(m,frames[j],commands;binding))
                event=models[j].events[i]
                terminal=last(p["arms"][i]["frames"])
                for c in result.claims
                    rows=get!(Dict{String,NamedTuple},table,(shapes[c.chart],c.key))
                    output=Int[terminal[y+1][x+1] for (x,y) in c.members]
                    atom=(;event,panel=j,origin=first(c.members),output)
                    get!(rows,event,atom)==atom || error("Inconsistent binding order")
                end
            end
        end
    end
    rules=NamedTuple[]
    for ((shape,key),group) in sort!(collect(table);by=first)
        proof=resolve(shape,[group[e] for e in events if haskey(group,e)],frames)
        id=T.semantic_hash((shape,key,proof))
        push!(rules,(;shape,key,proof,id))
    end
    models,rules
end

function predict(models,rules,request;binding=nothing)
    Set(keys(request))==Set(["frame","commands","menu"]) || error("Unexpected application fields")
    frame=T.matrix_frame(request["frame"])
    commands=G.Command[Tuple(Int.(c)) for c in request["commands"]]
    allunique(commands) && all(c->first(c) in request["menu"],commands) || error("Unissued command")
    index=Dict((r.shape,r.key)=>r for r in rules)
    claims=NamedTuple[]
    for (model,m) in pairs(models)
        shapes=Dict(c.id=>c.shape for c in m.charts)
        for row in G.transfer_apply(m,frame,commands;binding),c in row.claims
            r=index[(shapes[c.chart],c.key)]
            projected=apply(r.proof,frame,first(c.members))
            before=isnothing(c.value) ? nothing : fill(c.value,length(c.members))
            push!(claims,(;model,c.chart,row.command,c.members,new=c.new_binding,before,rule=r.id,projected...))
        end
    end
    claims
end

function run(training_path,request_path,output)
    ispath(output) && error("Refusing to overwrite prior projection")
    training=T.content_hash_file(training_path)
    backend=N.contract()
    programs,rules=N.with_backend(backend) do
        learn(T.parse_json(read(training_path,String)))
    end
    training==T.content_hash_file(training_path) || error("Training changed while learning")
    models=T.semantic_hash.(programs)
    application=T.content_hash_file(request_path)
    claims=predict(programs,rules,T.parse_json(read(request_path,String)))
    application==T.content_hash_file(request_path) || error("Request changed during binding")
    T.atomic_json(output,(;training,application,models,rules,claims,backend))
end
if abspath(PROGRAM_FILE)==@__FILE__
    run(ARGS...)
end
end
