"""Ask unmeasured commands and predict the combination of invariant and varying edits."""
module WholeRoles
include("v22_partial_roles.jl")
const P=PartialRoleTrials
const S=P.S
const T=P.T
const G=P.G
const Point=G.Point
const Edit=NTuple{4,Int}

function shared(raw)
    # Each observation belongs to one public intervention family. Positions
    # index its image, not extra independent dispatches.
    roots=String[]
    images=Matrix{UInt8}[]
    unanimous=Dict{Point,Int}[]
    events=String[]
    starts=Dict{Int,Set{Point}}()
    subjects=Dict{Int,Set{String}}()
    for family in raw
        refs=String[d.event for d in family]
        append!(events,refs)
        length(family)>=2 || continue
        first_arm=first(family)
        points=reduce(intersect,[Set(d.endpoint) for d in family])
        outcomes=Dict{Point,Int}()
        for (u,v,a,b) in points
            outcomes[(u,v)]=b
            push!(get!(Set{Point},starts,a),(u,v))
            push!(get!(Set{String},subjects,a),first_arm.before)
        end
        push!(roots,T.semantic_hash((first_arm.before,refs)))
        push!(images,first_arm.initial)
        push!(unanimous,outcomes)
    end
    allunique(events) || error("Repeated intervention")
    result=NamedTuple[]
    for prior in sort!(collect(keys(starts)))
        length(starts[prior])>=2 && length(subjects[prior])>=2 || continue
        rows=NamedTuple[]
        for (panel,frame) in pairs(images), y in axes(frame,1), x in axes(frame,2)
            frame[y,x]==prior || continue
            origin=(x-1,y-1)
            event=T.semantic_hash((roots[panel],origin))
            output=Int[get(unanimous[panel],origin,prior)]
            push!(rows,(;event,panel,origin,output))
        end
        proof=S.resolve([(0,0,prior)],rows,images)
        id=T.semantic_hash((prior,roots,proof))
        push!(result,(;prior,roots,proof,id))
    end
    result
end

function project(rules,frame)
    edits=Edit[]
    missing=Point[]
    for r in rules,y in axes(frame,1),x in axes(frame,2)
        frame[y,x]==r.prior || continue
        origin=(x-1,y-1)
        outcome=S.apply(r.proof,frame,origin)
        if isnothing(outcome.after)
            push!(missing,origin)
        elseif only(outcome.after)!=r.prior
            push!(edits,(origin...,r.prior,only(outcome.after)))
        end
    end
    (;edits=sort!(edits;by=e->(e[2],e[1])),missing=sort!(missing))
end

function combine(frame,common,claims)
    outcomes=Dict{Point,Int}()
    missing=Set(common.missing)
    conflicts=Set{Point}()
    for (x,y,b,a) in common.edits
        frame[y+1,x+1]==b || error("Invalid precondition")
        outcomes[x,y]=a
    end
    for c in claims
        if isnothing(c.after)
            union!(missing,c.members)
            continue
        end
        length(c.members)==length(c.after) || error("Incomplete role")
        for (m,v) in zip(c.members,c.after)
            get!(outcomes,m,v)==v || push!(conflicts,m)
        end
    end
    edits=if isempty(missing) && isempty(conflicts)
        values=Edit[(x,y,frame[y+1,x+1],a) for ((x,y),a) in outcomes if frame[y+1,x+1]!=a]
        sort!(values;by=e->(e[2],e[1]))
    end
    (;edits,missing=sort!(collect(missing)),conflicts=sort!(collect(conflicts)))
end

function ask(models,rules,frame,menu,exclude)
    index=Dict((r.shape,r.key)=>r.proof for r in rules)
    by_command=Dict{G.Command,Dict{Point,Int}}()
    uncertain=Set{G.Command}()
    # Enumerate only commands reachable from a legally typed landing.
    for m in models,chart in m.charts,y in axes(frame,1),x in axes(frame,2)
        origin=(x-1,y-1)
        all(chart.shape) do (dx,dy,v)
            checkbounds(Bool,frame,y+dy,x+dx) && frame[y+dy,x+dx]==v
        end || continue
        for r in chart.readings
            a,u,v=r.key
            c=(a,x-1+u,y-1+v)
            a in menu && G.legal(c) && checkbounds(Bool,frame,c[3]+1,c[2]+1) || continue
            c ∉ exclude && c ∉ uncertain || continue
            points=get!(Dict{Point,Int},by_command,c)
            projected=S.apply(index[(chart.shape,r.key)],frame,origin)
            if isnothing(projected.after)
                push!(uncertain,c)
                continue
            end
            for ((dx,dy,_),value) in zip(chart.shape,projected.after)
                pos=(origin[1]+dx,origin[2]+dy)
                get!(points,pos,value)==value || push!(uncertain,c)
            end
        end
    end
    labels=Dict{G.Command,String}()
    for (c,points) in by_command
        changed=any(frame[y+1,x+1]!=v for ((x,y),v) in points)
        labels[c]=c in uncertain ? "uncertain" : changed ? "change" : "hold"
    end
    labels
end

function sample(labels)
    changing=sort!([c for (c,v) in labels if v=="change"];by=T.semantic_hash)
    stable=sort!([c for (c,v) in labels if v=="hold"];by=T.semantic_hash)
    n=min(length(changing),length(stable))
    study=sort!([changing[1:2:n];stable[1:2:n]])
    held=sort!([changing[2:2:n];stable[2:2:n]])
    seal=T.semantic_hash([(c,labels[c]) for c in sort!(collect(keys(labels)))])
    (;study,held,seal,change=length(changing),hold=length(stable),uncertain=count(==("uncertain"),values(labels)))
end

function bind(panels,models,rules,invariants,request)
    frame=T.matrix_frame(request["frame"])
    menu=Int.(request["menu"])
    history=Set(H.command(a["command"]) for p in panels for a in p["arms"])
    proposal=if Set(keys(request))==Set(["frame","menu","exclude"])
        excluded=Set(H.command(c) for c in request["exclude"])
        issubset(history,excluded) || error("Missing historical exclusion")
        sample(ask(models,rules,frame,menu,excluded))
    elseif Set(keys(request))!=Set(["frame","menu","commands"])
        error("Unexpected application fields")
    end
    commands=isnothing(proposal) ? G.Command[H.command(c) for c in request["commands"]] :
        [proposal.study;proposal.held]
    isdisjoint(commands,history) || error("Reused training command")
    issue=Dict{String,Any}("frame"=>request["frame"],"menu"=>menu,"commands"=>commands)
    claims=S.predict(models,rules,issue)
    common=project(invariants,frame)
    selected=Dict(c=>NamedTuple[] for c in commands)
    for c in claims
        push!(selected[c.command],c)
    end
    forecasts=[(;command=c,roles=length(selected[c]),combine(frame,common,selected[c])...) for c in commands]
    (;proposal,common,claims,forecasts)
end
const H=P.H

function run(input,target,output)
    !ispath(output) || error("Reusing issued plan")
    training=T.content_hash_file(input)
    panels=T.parse_json(read(input,String))
    application=T.content_hash_file(target)
    request=T.parse_json(read(target,String))
    focused=Set(keys(request))==Set(["frame","commands","menu"]) ? request : nothing
    backend=S.N.contract()
    prior,rules,invariants=S.N.with_backend(backend) do
        raw=P.observations(panels)
        models,programs=P.compile(panels,raw;application=focused)
        models,programs,shared(raw)
    end
    T.content_hash_file(input)==training || error("Changed training")
    result=bind(panels,prior,rules,invariants,request)
    T.content_hash_file(target)==application || error("Changed pre-action inputs")
    T.atomic_json(output,(;training,application,backend,models=T.semantic_hash.(prior),rules,invariants,result...))
end
function serve(input=stdin,output=stdout)
    for line in eachline(input)
        files=T.parse_json(line)
        length(files)==3 && all(p->p isa String,files) || error("Malformed request")
        run(files...)
        println(output,"ISSUED ",T.content_hash_file(last(files)))
        flush(output)
    end
end
if abspath(PROGRAM_FILE)==@__FILE__
    ARGS==["--stream"] ? serve() : run(ARGS...)
end
end
