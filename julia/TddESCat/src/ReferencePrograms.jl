# Infer a transverse extent from the landing footprint. The two axes are
# interchangeable. An open end or two possible directions leaves it unknown.
function transverse_shift(frame,pose)
    pose.mode==:step && !isempty(pose.output) || return nothing
    dx,dy=pose.step
    iszero(dx) != iszero(dy) || return nothing
    along=iszero(dx) ? 2 : 1
    across=3-along
    ax=pose.origin[along]
    ay=pose.origin[across]
    stride=pose.step[along]
    f=along==1 ? frame : transpose(frame)
    l,r=extrema(z->z[along]+ax+stride+1,pose.output)
    a,b=extrema(z->z[across]+ay+1,pose.output)
    1<l<r<size(f,2) && 1<a<b<size(f,1) && r-l<abs(stride) &&
        1<=l-stride<=r-stride<=size(f,2) || return nothing
    bg=pose.background
    openrow(y,x)=all(==(bg),@view f[y,x:x+r-l])
    all(y->openrow(y,l),a:b) || return nothing
    shift=nothing
    for (dir,edge) in ((-1,a),(1,b))
        y=edge+dir
        (openrow(y,l-stride) || f[y,l-1]==bg==f[y,r+1]) && continue
        while 1<=y<=size(f,1) && openrow(y,l)
            y+=dir
        end
        extent=abs(y-edge)-1
        1<=y<=size(f,1) && extent>=max(abs(stride),b-a+1) || continue
        isnothing(shift) || return nothing
        shift=along==1 ? (0,-dir*extent) : (-dir*extent,0)
    end
    shift
end

function screen_domain(frame,sweeps)
    mask=falses(size(frame))
    for d in sweeps
        x,y,dx,dy,n,_,_=d.axis
        for k in 0:n-1
            mask[y+k*dy+1,x+k*dx+1]=true
        end
    end
    mask
end

function visible_evidence(r)
    (;common=length(r.common),equal=length(r.equal),residual=length(r.residual),
      entered=length(r.entered),lost=length(r.lost),classes=maximum(r.classes;init=0),r.blocks)
end

include("ReferenceDomains.jl")

function reference_layer(prior,localnet,pose,mask,shift,diagram)
    cleaned=copy(prior)
    for (x,y,c) in pose.form
        i,j=pose.origin.+(x+1,y+1)
        cleaned[j,i]==c && !mask[j,i] || return nothing
        cleaned[j,i]=pose.background
    end
    independent=copy(mask)
    target=pose.origin.+pose.step
    for (x,y,c) in pose.output
        i,j=target.+(x+1,y+1)
        !mask[j,i] && prior[j,i]==pose.background && localnet[j,i]==c || return nothing
        independent[j,i]=true
    end
    # A new reference does not license overwriting another local mechanism.
    all(i->independent[i] || cleaned[i]==localnet[i],eachindex(prior)) || return nothing
    r=aligned_section(cleaned,localnet,shift,diagram)
    image=copy(localnet)
    for (u,v) in r.common
        independent[v] || (image[v]=cleaned[u])
    end
    # Vacating an old object address cannot reveal the content of an
    # incoming scene. Leave it outside the write set, including cleanup.
    for v in r.entered
        independent[v] || (image[v]=prior[v])
    end
    (;image,shift,run=nothing,source=nothing,visibility=[visible_evidence(r)],windows=Vector{Edit}[])
end

function recorded_images(s)
    images=PublicImage[]
    current=copy(s.prior)
    for window in s.windows
        write_edits!(current,window)
        push!(images,copy(current))
    end
    images
end

function reference_replay(s,prior,localnet,mask,shift,diagram)
    size(s.prior)==size(prior) && length(s.windows)>1 || return nothing
    frames=recorded_images(s)
    final=last(frames)
    all(i->mask[i] || final[i]==localnet[i],eachindex(prior)) || return nothing
    net=estimate_registration(s.prior,final)
    !isnothing(net) && (isnothing(shift) || net.shift==shift) || return nothing
    runs=registered_runs(s.prior,frames,net)
    length(runs)==1 || return nothing
    run=only(runs)
    image=prior
    windows=Vector{Edit}[]
    visibility=NamedTuple[]
    for (t,expected) in pairs(frames)
        n=clamp(t-run.start+1,0,run.stop-run.start+1)
        r=aligned_section(s.prior,expected,n.*run.shift,diagram)
        push!(visibility,visible_evidence(r))
        # A fixed screen coordinate and a registered scene coordinate are
        # different roles, even where they happen to have the same colour.
        after=copy(expected)
        for (u,v) in r.equal
            after[v]=prior[u]
        end
        if expected[mask]==final[mask]
            after[mask]=localnet[mask]
        elseif expected[mask]==s.prior[mask]
            after[mask]=prior[mask]
        else
            return nothing
        end
        push!(windows,edits(image,after))
        image=after
    end
    (;image,shift=net.shift,run,source=s.event,visibility,windows)
end

include("ReferenceCourses.jl")

function reference_candidate(bank,prior,command,generated,diagram)
    p=generated.trace.programs
    (;heading,section)=p
    reuse=!isnothing(section) && section.mode==:replaced
    (reuse || !isnothing(heading)) && first(command) in 1:6 &&
        !generated.prediction.expects_empty && something(generated.trace.ordered.count,0)>1 || return nothing
    shift=isnothing(heading) ? nothing : transverse_shift(prior,heading)
    # A visible landing imposes its own guard. An unseen stop cannot
    # authorize reuse of the earlier reference distance.
    isnothing(shift) && !isnothing(heading) && return nothing
    mask=screen_domain(prior,p.sweeps)
    localnet=write_edits!(copy(prior),Edit[Base.tail(e) for e in generated.prediction.edits if e[1]==0])
    if reuse
        idx=findlast(r->r.event==section.source,bank.cases)
        isnothing(idx) && return nothing
        sample=bank.cases[idx]
        sample.command==command || return nothing
        claim=reference_replay(sample,prior,localnet,mask,shift,diagram)
    else
        claim=reference_layer(prior,localnet,heading,mask,shift,diagram)
    end
    isnothing(claim) && return nothing
    image=claim.image
    # The expansion must preserve the qualification of every prior promise.
    all(e->e[1]!=0 || image[e[3]+1,e[2]+1]==e[5],generated.prediction.confirmed) || return nothing
    net=edits(prior,image)
    isempty(net) && return nothing
    for r in bank.cases
        if r.command==command && r.prior==prior && r.endpoint!=net
            return nothing
        end
    end
    changes=edits(localnet,image)
    isempty(changes) && isempty(claim.windows) && return nothing
    anchor=isnothing(shift) ? nothing : heading.source
    mode=reuse ? :rebound : :visible
    course=reuse ? nothing : reference_course(bank,prior,command,heading,mask,localnet,claim,
        generated.trace.ordered,diagram)
    proof=(;version=1,mode,anchor,claim.shift,claim.run,claim.source,claim.visibility,changes,course)
    sources=String[reuse ? claim.source : anchor]
    if !isnothing(course)
        union!(sources,[course.seed])
        isnothing(course.loop) || union!(sources,[course.loop.source])
    end
    candidate=(;status=reuse ? :registered : :incomplete_view,
        count=reuse ? length(claim.windows) : isnothing(course) ? nothing : course.duration,claim.windows,sources)
    ordered=ordered_predict(bank,prior,command,net,false,p.sweeps;candidate)
    prediction=generated.prediction
    full=sort!(vcat(filter(e->e[1]!=0,prediction.edits),[(0,e...) for e in net]))
    revised=merge(prediction,(;edits=full,predicted=length(net),reads=sort!(union(prediction.reads,sources))))
    trace=merge(generated.trace,(;ordered))
    merge(generated,(;prediction=revised,trace)),proof
end

function settle_reference(proof,frames,continuous;prior=nothing,programs=nothing,forecast=nothing)
    isnothing(proof) && return nothing
    continuous || return (;status=:boundary)
    image=last(frames)
    revised=count(e->image[e[2]+1,e[1]+1]==e[4],proof.changes)
    original=count(e->image[e[2]+1,e[1]+1]==e[3],proof.changes)
    result=(;status=:settled,original,revised,unresolved=length(proof.changes)-original-revised)
    if hasproperty(proof,:domain)
        result=merge(result,(;domain=score_domain(prior,image,proof,programs,forecast)))
    end
    isnothing(get(proof,:course,nothing)) && return result
    merge(result,(;course=settle_course(proof.course,prior,programs,frames)))
end
