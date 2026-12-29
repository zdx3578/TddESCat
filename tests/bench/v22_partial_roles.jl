"""Partial typed domains from shared, observed command neighborhoods.

Start at commands with a paid change. Expand a unit grid edge only where
both endpoints have actually been tried at the same origin. Shared shape
alone permits asking a question, never an answer in another colour.
"""
module PartialRoleTrials
include("v22_transfer_holdout.jl")
const H=TransferHoldout
const S=H.S
const T=S.T
const G=S.G
const Key=G.Command
const Origin=NTuple{3,Int}
const Shape=Vector{G.Guard}
const Pattern=Vector{G.Point}

geometry(shape)=G.Point[(x,y) for (x,y,_) in shape]
neighbors(key)=let (a,x,y)=key
    ((a,x-1,y),(a,x,y-1),(a,x,y+1),(a,x+1,y))
end

function incidence(tables)
    commands=[Set(t.commands) for t in tables]
    calibration=Dict{Pattern,Dict{Origin,NamedTuple}}()
    for (j,t) in pairs(tables)
        allunique(t.commands) || error("Repeated intervention")
        for (shape,instances) in t.classes
            roots=get!(Dict{Origin,NamedTuple},calibration,geometry(shape))
            for instance in instances
                roots[(j,instance.origin...)]=(;prior=shape[1][3],instance.answers)
            end
        end
    end
    parts=NamedTuple[]
    for (pattern,calibrated) in sort!(collect(calibration);by=first)
        origins=sort!(collect(keys(calibrated)))
        records=[calibrated[origin] for origin in origins]
        changes=Tuple{Key,Int}[]
        for (i,row) in pairs(records), (key,answers) in row.answers
            last(only(answers))==row.prior || push!(changes,(key,i))
        end
        # Test only seeds and columns adjacent to an already paid seed.
        # Key occurrences at a single address cannot certify translation.
        columns=Dict{Key,Vector{Int}}()
        function support(k)
            get!(columns,k) do
                code,dx,dy=k
                indices=findall(origins) do (panel,u,v)
                    (code,u+dx,v+dy) in commands[panel]
                end
                length(Set((origins[i][2],origins[i][3]) for i in indices))>=2 ? indices : Int[]
            end
        end
        used=Set{Key}()
        accepted=NamedTuple[]
        for (seed,_) in sort!(changes)
            (seed in used || isempty(support(seed))) && continue
            queue=Key[seed]
            push!(used,seed)
            for current in queue, next in neighbors(current)
                next in used && continue
                isdisjoint(support(current),support(next)) && continue
                push!(used,next)
                push!(queue,next)
            end
            sort!(queue)
            supports=support.(queue)
            length(reduce(union,supports))==length(origins) || continue
            positions=Dict(k=>i for (i,k) in pairs(queue))
            edges=Origin[]
            for (i,key) in pairs(queue),next in neighbors(key)
                j=get(positions,next,0)
                i<j || continue
                common=intersect(supports[i],supports[j])
                isempty(common) || push!(edges,(i,j,first(common)))
            end
            active=G.Point[(positions[k],i) for (k,i) in changes if haskey(positions,k)]
            push!(accepted,(;geometry=pattern,origins,keys=queue,supports,edges=sort!(edges),active=sort!(active)))
        end
        append!(parts,sort!(accepted;by=p->p.keys))
    end
    parts
end

function observations(panels)
    !isempty(panels) && all(p->Set(keys(p))==Set(["frame","arms"]) &&
        all(a->Set(keys(a))==Set(["command","frames"]) && first(a["command"])==6,p["arms"]),panels) ||
        error("Unexpected training fields")
    S.GeneratedBranchTrials.observations.(panels)
end

learn(panels;binding=nothing)=compile(panels,observations(panels);binding)

function compile(panels,raw;binding=nothing,application=nothing)
    current=isnothing(application) ? nothing : T.matrix_frame(application["frame"])
    tables=[G.transfer_observations(changes;changed_only=true) for changes in raw]
    events=reduce(vcat,[t.events for t in tables])
    allunique(events) || error("Reused arm in a role proof")
    frames=T.matrix_frame.([p["frame"] for p in panels])
    sections=incidence(tables)
    domains=Dict{Pattern,Vector{Key}}()
    for p in sections
        append!(get!(Vector{Key},domains,p.geometry),p.keys)
    end
    shapes=sort!(unique(Shape[shape for t in tables for shape in keys(t.classes)]))
    charts=NamedTuple[]
    rules=NamedTuple[]
    for shape in shapes
        isnothing(binding) || shape==binding.shape || continue
        candidates=get(domains,geometry(shape),Key[])
        isempty(candidates) && continue
        origins=sort!(unique(G.Point[c.origin for t in tables for c in get(t.classes,shape,NamedTuple[])]))
        readings=NamedTuple[]
        for key in sort!(candidates)
            isnothing(binding) || key==binding.key || continue
            demand=nothing
            if !isnothing(application)
                targets=G.Point[]
                for c in application["commands"]
                    first(c)==first(key) || continue
                    u,v=c[2]-key[2],c[3]-key[3]
                    all(shape) do (x,y,value)
                        checkbounds(Bool,current,v+y+1,u+x+1) && current[v+y+1,u+x+1]==value
                    end || continue
                    push!(targets,(u,v))
                end
                isempty(targets) && continue
                demand=(current,targets)
            end
            rows=NamedTuple[]
            support=Int[]
            indices=0
            for (j,t) in pairs(tables)
                frame=frames[j]
                for (i,c) in pairs(t.commands)
                    first(c)==first(key) || continue
                    u,v=c[2]-key[2],c[3]-key[3]
                    all(shape) do (x,y,value)
                        checkbounds(Bool,frame,v+y+1,u+x+1) && frame[v+y+1,u+x+1]==value
                    end || continue
                    terminal=last(panels[j]["arms"][i]["frames"])
                    output=Int[terminal[v+y+1][u+x+1] for (x,y,_) in shape]
                    push!(rows,(;event=t.events[i],panel=j,origin=(u,v),output))
                    push!(support,indices+i)
                end
                indices+=length(t.commands)
            end
            length(Set(r.origin for r in rows))>=2 || continue
            proof=S.resolve(shape,rows,frames;demand)
            id=T.semantic_hash((shape,key,proof))
            push!(rules,(;shape,key,proof,id))
            answers=sort!(unique(Int[value for r in rows for value in r.output]))
            push!(readings,(;key,answers,support))
        end
        isempty(readings) && continue
        id=T.semantic_hash((shape,origins,readings,events))
        push!(charts,(;shape,origins,readings,id))
    end
    before=T.semantic_hash([t.before for t in tables])
    [(;before,events,charts,sections)],rules
end

function prepare(panels,n)
    domains=[(;hashed,plans=H.train(panels,n;builder=learn,hashed)) for hashed in (false,true)]
    # The original ordered control has a separate ticket. Also train the
    # unchanged compiler on the digest partition, before seeing the query.
    (;domains,control=H.train(panels,n;hashed=true))
end

function bind(trained,request,n)
    answers=map(trained.domains) do p
        order,phases=p.plans
        projections=H.predict(order,phases,request,n;hashed=p.hashed)
        plans=[(;a...,sections=only(f.models).sections) for (a,f) in zip(projections,phases)]
        (;p.hashed,plans)
    end
    order,phases=trained.control
    control=H.predict(order,phases,request,n;hashed=true)
    (;answers,control)
end

function run(input,target,output)
    !ispath(output) || error("Reusing a previous role projection")
    training=T.content_hash_file(input)
    backend=S.N.contract()
    n=5
    trained=S.N.with_backend(backend) do
        prepare(T.parse_json(read(input,String)),n)
    end
    training==T.content_hash_file(input) || error("Changed paid observations")
    application=T.content_hash_file(target)
    extension=bind(trained,T.parse_json(read(target,String)),n)
    application==T.content_hash_file(target) || error("Changed application")
    T.atomic_json(output,(;training,application,n,extension...,backend))
end
if abspath(PROGRAM_FILE)==@__FILE__
    run(ARGS...)
end
end
