# Independent interventions branch from a single confirmed predecessor.
# Never append these siblings to a sequential history. Shared member sets
# are inferred from every raw pixel, not a test harness's selected roots.
function transfer_observations(changes;changed_only=false)
    isempty(changes) && error("Missing intervention panel")
    panel=first(changes)
    frame=panel.initial
    width=size(frame,2)
    groups=[Fiber(collect(1:length(frame)),Int[])]
    commands=Command[]
    events=String[]
    for delta in changes
        delta.before==panel.before && delta.initial==frame && delta.boundary==:continuous &&
            delta.event!=delta.before && delta.event ∉ events && legal(delta.command) &&
            first(delta.command) in delta.menu || error("Disconnected intervention")
        A.replay(delta)
        writes=Dict(site(width,x,y)=>token(a,b) for (x,y,a,b) in delta.endpoint)
        groups=refine(groups,writes)
        push!(commands,delta.command)
        push!(events,delta.event)
    end
    classes=Dict{Vector{Guard},Vector{NamedTuple}}()
    for block in groups
        length(block.sites)>1 && any(!iszero,block.answers) || continue
        members=sort!(point.(width,block.sites))
        u,v=first(members)
        shape=Guard[(x-u,y-v,ink(frame,site(width,x,y))) for (x,y) in members]
        prior=last(first(shape))
        all(t->t[3]==prior,shape) || error("Incorrect input fiber")
        answers=Dict{Command,Vector{Point}}()
        for (i,c) in pairs(commands)
            # A connected-domain search starts only from changed members.
            # Other observed addresses remain reconstructible from commands.
            changed_only && iszero(block.answers[i]) && continue
            # A click is typed by the public point it binds. Translation
            # preserves that point relative to an entire observed member.
            key=first(c)==6 ? (6,c[2]-u,c[3]-v) : c
            push!(get!(Vector{Point},answers,key),(i,paint(block.answers[i],prior)))
        end
        push!(get!(Vector{NamedTuple},classes,shape),(;origin=(u,v),answers))
    end
    (;before=panel.before,events,commands,classes)
end

function transfer_program(changes)
    (;before,events,classes)=transfer_observations(changes)
    charts=NamedTuple[]
    for (shape,instances) in sort!(collect(classes);by=first)
        length(instances)>1 || continue
        sort!(instances;by=i->i.origin)
        common=reduce(intersect,[Set(keys(i.answers)) for i in instances])
        isempty(common) && continue
        origins=Point[i.origin for i in instances]
        readings=NamedTuple[]
        for key in sort!(collect(common))
            measured=FinitePresentations.measured_outputs([i.answers[key] for i in instances],events)
            answers=measured.answers
            support=measured.support
            push!(readings,(;key,answers,support))
        end
        id=semantic_hash((shape,origins,readings,events))
        push!(charts,(;id,shape,origins,readings))
    end
    (;before,events,charts)
end

function transfer_apply(program,frame,commands;binding=nothing)
    height,width=size(frame)
    results=NamedTuple[]
    for c in commands
        legal(c) || error("Illegal branch command")
        claims=NamedTuple[]
        for chart in program.charts, r in chart.readings
            first(c)==first(r.key) || continue
            if !isnothing(binding)
                r.key==binding.key && chart.shape==binding.shape || continue
            end
            roots=first(c)==6 ? ((c[2]-r.key[2],c[3]-r.key[3]),) : chart.origins
            for (u,v) in roots
                all(chart.shape) do (dx,dy,value)
                    x,y=u+dx,v+dy
                    0<=x<width && 0<=y<height && Int(frame[y+1,x+1])==value
                end || continue
                # A template uses chart order. A real frame arrives in
                # raster order and two equal colours need not play the
                # same role. Return only the checked local section.
                observed=sort!(Point[(u+dx,v+dy) for (dx,dy,_) in chart.shape];by=t->(last(t),first(t)))
                slots=Guard[(x-u,y-v,Int(frame[y+1,x+1])) for (x,y) in observed]
                transfer=FinitePresentations.bind_roles(chart.shape,slots)
                members=observed[transfer.binding]
                sources=program.events[r.support]
                value=length(r.answers)==1 ? only(r.answers) : nothing
                push!(claims,(;chart=chart.id,r.key,members,value,r.answers,sources,
                    new_binding=(u,v) ∉ chart.origins,control=false))
            end
        end
        push!(results,(;command=c,claims))
    end
    results
end

# A surviving witness must apply both before and after withdrawing paid
# occurrences. A freshly learned constant cannot expand an old conditional
# use automatically. Fresh claims have their own verification path.
function rebind_transfer(previous, replacements, withdrawn)
    !isempty(previous.application) && legal(previous.command) && !isempty(previous.members) &&
        allunique(previous.members) || error("Missing application")
    !isempty(previous.sources) && allunique(previous.sources) || error("Missing authorization")
    key=(previous.application,previous.command,previous.members)
    for p in replacements
        (p.application,p.command,p.members)==key || error("Different role request")
        isdisjoint(p.sources,withdrawn) || error("Retired transfer source")
        allunique(p.sources) && (isnothing(p.after) || !isempty(p.sources) && length(p.after)==length(p.members)) ||
            error("Unpaid replacement")
    end
    values=unique([p.after for p in replacements])
    covered=sort!(unique(String[e for p in replacements for e in p.sources if e in previous.sources]))
    status=isempty(values) ? "lost" :
        length(values)>1 || isnothing(only(values)) ? "unresolved" :
        isempty(covered) ? "missing_support" : "accepted"
    (;status,covered,after=status=="accepted" ? only(values) : nothing)
end
