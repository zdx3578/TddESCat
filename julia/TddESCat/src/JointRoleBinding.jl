function joint_role_footprints(frame,movers,tracked)
    vacated=Set(point for part in movers for point in effect_points(part.basis))
    occupied=Dict{Pixel,Tuple{Int,UInt8}}()
    for (i,part) in pairs(movers), (x,y,pigment) in part.basis
        u,v=(x,y) .+ part.expected
        checkbounds(Bool,frame,v+1,u+1) && !haskey(occupied,(u,v)) || return false
        occupied[(u,v)]=(i,pigment)
    end
    for ((x,y),(i,pigment)) in occupied
        (x,y) ∉ vacated && ((x,y) in tracked || frame[y+1,x+1]==pigment) && return false
        for (dx,dy) in FOUR_NEIGHBORS
            point=(x+dx,y+dy)
            other=get(occupied,point,nothing)
            if !isnothing(other)
                other[1]!=i && other[2]==pigment && return false
            elseif point ∉ vacated && checkbounds(Bool,frame,point[2]+1,point[1]+1)
                frame[point[2]+1,point[1]+1]==pigment && return false
            end
        end
    end
    return true
end

function census_change(before,after)
    return (removed=setdiff(before,after),added=setdiff(after,before))
end

function projected_census(anchors,change)
    return sort!([setdiff(anchors,change.removed);change.added])
end

function joint_role_cases(rule,frame,groups;bindings=nothing)
    templates=shape_template.(getproperty.(rule.effects,:template))
    cohort_templates=unique(templates)
    members=Dict(t=>MotionShape[] for t in cohort_templates)
    for support in groups
        template=shape_template(support)
        haskey(members,template) && push!(members[template],support)
    end
    cohorts=[(;template,anchors=sort!(anchor.(members[template]))) for template in cohort_templates]
    ids=[findfirst(==(t),cohort_templates)::Int for t in templates]
    ports=[(;cohort,offset,source,delta=Tuple(model.values))
        for (cohort,offset,source,model) in zip(ids,rule.spacing,rule.anchors,rule.effects)]
    visible=reduce(vcat,values(members);init=MotionShape[])
    tracked=Set(point for support in visible for point in effect_points(support))
    rows=motion_role_bindings(rule,eachindex(rule.effects),visible,(),nothing)
    cases=NamedTuple[]
    for row in rows
        all(shape_template(s)==t for (s,t) in zip(row,templates)) || continue
        isnothing(bindings) || push!(bindings,Tuple(anchor.(row)))
        movers=[(basis=s,expected=p.delta) for (s,p) in zip(row,ports)]
        origin=anchor(first(row))
        colors=destination_colors(frame,movers)
        if isnothing(colors) || !joint_role_footprints(frame,movers,tracked)
            push!(cases,(;origin,forecast="unread",changes=nothing))
            continue
        end
        if colors!=rule.entry_colors
            push!(cases,(;origin,forecast="outside_entry_scope",changes=nothing))
            continue
        end
        changes=NamedTuple[]
        for (i,cohort) in pairs(cohorts)
            origins=[anchor(s) for (s,p) in zip(row,ports) if p.cohort==i]
            destinations=[anchor(s) .+ p.delta for (s,p) in zip(row,ports) if p.cohort==i]
            after=sort!([setdiff(cohort.anchors,origins);destinations])
            push!(changes,census_change(cohort.anchors,after))
        end
        # A same-template exchange can hide a role even when another port moves.
        readable=sum(c->length(c.removed),changes)==length(ports)
        push!(cases,(;origin,forecast=readable ? "predicted" : "unread",changes=readable ? changes : nothing))
    end
    sort!(cases;by=c->c.origin)
    return (;joint=(;cohorts,ports),cases)
end

# Condition each hypothetical assignment on its first anchor. Each other
# port can start at any anchor of its cohort, but their choices must extend
# to ONE observed spacing. A change of colour is an experiment, not proof
# of object identity. Failure to recover the whole census remains unknown.
function joint_vacancy_reader(premise,origins,frame;max_work=20000)
    (;ports,cohorts)=premise.joint
    width=length(ports)
    locations=Pixel[]
    bindings=Tuple[]
    projections=NamedTuple[]
    for origin in origins
        binding=Tuple(origin .+ p.offset for p in ports)
        first(binding)==origin && allunique(binding) || return nothing
        push!(bindings,binding)
        departing=Set{Pixel}[]
        arriving=Dict{Pixel,Int}()
        for (p,anchor) in zip(ports,binding)
            cohort=cohorts[p.cohort]
            anchor in cohort.anchors || return nothing
            support=Set{Pixel}()
            for (x,y,c) in cohort.template
                old=(x,y) .+ anchor
                next=old .+ p.delta
                checkbounds(Bool,frame,next[2]+1,next[1]+1) && !haskey(arriving,next) || return nothing
                push!(support,old)
                arriving[next]=Int(c)
            end
            push!(departing,support)
        end
        prior=union(departing...)
        entering=setdiff(keys(arriving),prior)
        sort!(unique([frame[y+1,x+1] for (x,y) in entering]))==premise.entry_colors || return nothing
        for support in departing
            vacated=setdiff(support,keys(arriving))
            isempty(vacated) || push!(locations,minimum(vacated))
        end
        push!(projections,(;prior,arriving))
    end
    sort!(unique!(locations))
    isempty(locations) && return nothing
    colors=[Int(frame[y+1,x+1]) for (x,y) in locations]
    answers=[[haskey(p.arriving,point) ? p.arriving[point]!=color : point in p.prior
              for (point,color) in zip(locations,colors)] for p in projections]
    # Equal summaries force a common choice for each role until a visible
    # column separates two hypotheses. Do not combine incompatible ports.
    domains=[j==1 ? [origin] : cohorts[ports[j].cohort].anchors for origin in origins for j in 1:width]
    tables=[(;ports=Tuple((i-1)*width+j for j in 1:width),allowed=bindings) for i in eachindex(origins)]
    reads=[(;values=[row[k] for row in answers for _ in ports],cost=1) for k in eachindex(locations)]
    public_keys=[(binding,j) for binding in bindings for j in 1:width]
    section=discover_section(domains,tables;public_keys,summaries=last.(public_keys),reads,max_work)
    section.status==:solved || return nothing
    section.assignment==[a for binding in bindings for a in binding] || error("Mixed motion binding")
    selected=section.selected
    pairs=[(i,j) for i in eachindex(origins) for j in i+1:length(origins)]
    requirements=[(;source=(i,j),columns=findall(answers[i].!=answers[j])) for (i,j) in pairs]
    deletion=[(;column,source=first(r.source for r in requirements if intersect(selected,r.columns)==[column]))
              for column in selected]
    return (;bindings,locations,colors,answers,cover=(;status="covered",selected,requirements,deletion,unresolved=Int[]))
end
