"""Recover command domains from paid endpoint and ordered-window fibers."""
module CommandRegions
include("v22_reader_branches.jl")
const B=GeneratedBranchTrials
const T=B.T
const N=T.NativeActionCategory
const G=B.G
const A=B.A
const Command=G.Command
const Point=G.Point

ordered(rows)=sort!(copy(rows);by=t->(t[2],t[1]))
inside(x,y,box)=box[1]<=x<=box[3] && box[2]<=y<=box[4]
distance(x,y,c)=abs(x-c[2])+abs(y-c[3])

function witness(cmd,commands,group)
    _,x,y=cmd
    if !inside(x,y,group.bounds)
        pos=findfirst(i->distance(x,y,commands[i])==1,group.members)
        !isnothing(pos) || return nothing
        return (;kind="neighbor",witness=[group.members[pos]])
    end
    proof=Int[]
    kind="product"
    for j in (2,3)
        match=findfirst(i->commands[i][j]==cmd[j],group.members)
        if !isnothing(match)
            push!(proof,group.members[match])
        else
            kind="interval"
            push!(proof,first(i for i in group.members if commands[i][j]<cmd[j]))
            push!(proof,first(i for i in group.members if commands[i][j]>cmd[j]))
        end
    end
    (;kind,witness=sort!(unique(proof)))
end

function discover(panel,request)
    Set(keys(panel))==Set(["frame","arms"]) && Set(keys(request))==Set(["frame","menu","exclude"]) &&
        request["frame"]==panel["frame"] && !isempty(panel["arms"]) &&
        all(a->Set(keys(a))==Set(["command","frames"]),panel["arms"]) ||
        error("Unrequested answer or changed frame")
    patterns=B.observations(panel)
    commands=[a.command for a in patterns]
    events=[a.event for a in patterns]
    frame=first(patterns).initial
    before=first(patterns).before
    legal(c)=first(c)==6 && first(c) in request["menu"] && G.legal(c) &&
        checkbounds(Bool,frame,c[3]+1,c[2]+1)
    excluded=Set{Command}(Tuple(Int.(c)) for c in request["exclude"])
    allunique(commands) && allunique(events) && all(legal,commands) && issubset(Set(commands),excluded) ||
        error("Reused or unverified training command")
    for (a,arm) in zip(patterns,panel["arms"])
        a.before==before && a.boundary==:continuous &&
            A.replay(a)==T.matrix_frame(last(arm["frames"])) || error("Broken window")
    end
    endpoints=[ordered(a.endpoint) for a in patterns]
    paths=[ordered.(a.windows) for a in patterns]
    common=reduce(intersect,endpoints)
    quotient=N.projection(N.labels(endpoints),N.labels(paths),ones(Int,length(commands)))
    classes=NamedTuple[]
    candidates=Dict{Command,Vector{NamedTuple}}()
    for a in unique(quotient.representative)
        members=findall(==(a),quotient.representative)
        xs=[commands[i][2] for i in members]
        ys=[commands[i][3] for i in members]
        bounds=(minimum(xs),minimum(ys),maximum(xs),maximum(ys))
        endpoint=endpoints[a]
        windows=paths[a]
        blocked=Int[i for i in eachindex(commands) if quotient.representative[i]!=a &&
            inside(commands[i][2],commands[i][3],bounds)]
        status=windows==[common] ? "baseline" : length(members)<2 ? "unreplicated" :
            !isempty(blocked) ? "blocked" : "active"
        id=T.semantic_hash((before,endpoint,windows))
        group=(;id,members,bounds,endpoint,windows,blocked,status)
        push!(classes,group)
        status=="active" || continue
        # Rectangle holes and the outer unit neighbors of real commands only.
        points=Set{Point}((x,y) for x in bounds[1]:bounds[3],y in bounds[2]:bounds[4])
        for i in members
            _,x,y=commands[i]
            union!(points,((x+1,y),(x-1,y),(x,y-1),(x,y+1)))
        end
        for (x,y) in points
            c=(first(commands[a]),x,y)
            legal(c) && c ∉ excluded || continue
            support=witness(c,commands,group)
            isnothing(support) && continue
            push!(get!(candidates,c,NamedTuple[]),(;program=id,support...))
        end
    end
    proposals=NamedTuple[]
    disputed=NamedTuple[]
    for (command,options) in sort!(collect(candidates);by=first)
        if length(options)>1
            push!(disputed,(;command,options))
        else
            push!(proposals,(;command,only(options)...))
        end
    end
    (;before,commands,events,common,quotient,classes,proposals,disputed)
end

function run(input,target,output)
    !ispath(output) || error("Reused program")
    training=T.content_hash_file(input)
    application=T.content_hash_file(target)
    backend=N.contract()
    result=N.with_backend(backend) do
        discover(T.parse_json(read(input,String)),T.parse_json(read(target,String)))
    end
    T.content_hash_file(input)==training && T.content_hash_file(target)==application ||
        error("Modified training or application")
    T.atomic_json(output,(;training,application,backend,result...))
end

function serve()
    for line in eachline(stdin)
        paths=T.parse_json(line)
        length(paths)==3 && all(p->p isa String,paths) || error("Invalid request")
        run(paths...)
        println("ISSUED ",T.content_hash_file(last(paths)))
        flush(stdout)
    end
end

if abspath(PROGRAM_FILE)==@__FILE__
    ARGS==["--stream"] ? serve() : run(ARGS...)
end
end
