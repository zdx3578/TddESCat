# A prefix is a commitment about returned images, not about the last one.
# A later sample can extend the same pulse with an inferred relative walk,
# a registered scene walk and a terminal plateau. No unseen strip is filled.
function course_origin(frame,form)
    isempty(form) && return nothing
    x,y,c=first(form)
    found=nothing
    for index in CartesianIndices(frame)
        frame[index]==c || continue
        u,v=index[2]-x-1,index[1]-y-1
        all(t->checkbounds(Bool,frame,v+t[2]+1,u+t[1]+1) &&
            frame[v+t[2]+1,u+t[1]+1]==t[3],form) || continue
        isnothing(found) || return nothing
        found=(u,v)
    end
    found
end

function clean_course(prior,pose,mask)
    clean=copy(prior)
    for (x,y,c) in pose.form
        i,j=pose.origin.+(x+1,y+1)
        checkbounds(Bool,prior,j,i) && !mask[j,i] && prior[j,i]==c || return nothing
        clean[j,i]=pose.background
    end
    clean
end

function course_pulse(clean,frame,pose,mask)
    signal=NTuple{3,Int}[]
    for z in CartesianIndices(clean)
        (mask[z] || clean[z]==frame[z]) && continue
        clean[z]==pose.background || return nothing
        x,y=(z[2]-1,z[1]-1).-pose.origin
        push!(signal,(x,y,Int(frame[z])))
    end
    isempty(signal) ? nothing : sort!(signal)
end

function paint_course!(image,pose,pulse,shift,mask)
    for (x,y,c) in pulse
        i,j=pose.origin.+shift.+(x+1,y+1)
        checkbounds(Bool,image,j,i) && !mask[j,i] && image[j,i]==pose.background || return false
        image[j,i]=c
    end
    true
end

function course_members(signals)
    RegisteredReading[RegisteredReading((1,k,1),(x,y),c) for (k,signal) in pairs(signals)
        for (x,y,c) in signal]
end

function course_iterations(net,step)
    p=findfirst(!iszero,step)
    isnothing(p) && return nothing
    n=div(net[p],step[p])
    n>0 && n.*step==net ? n : nothing
end

# Learn the phase reader only from past registered steps. Its result is
# also the stop test in the action language. An alternative reading cannot
# silently choose another duration after rebinding.
function course_clock(step,offsets,net)
    n=course_iterations(net,step)
    isnothing(n) && return nothing
    ports=[ReadPort(:stride,:offset),ReadPort(:phase,:phase,:projected)]
    data(k)=Dict(:stride=>ReadDatum(step,:before,"run"),:phase=>ReadDatum(k,:projected,"phase"))
    examples=[ReadExample(string(i),data(i),v) for (i,v) in pairs(offsets)]
    fit=synthesize_read(ports,:offset,examples;allowed=[:dx,:dy,:scale,:step,:measure_phase])
    fit.status==:matched && length(fit.solutions)==1 || return nothing
    for i in 1:n
        v=predict_read(fit,data(i))
        v.known && v.value==i.*step || return nothing
    end
    p=ReadPort
    g=ReadGraph(ports...,p(:travel,:offset),p(:visible,:sites),p(:enabled,:truth),
        p(:source_value,:colour,:projected))
    delta=bind_read!(g,fit.graph,only(fit.solutions),Dict(:stride=>1,:phase=>2))
    stop=compose_read!(g,:equal_offset,delta,3)
    moved=compose_read!(g,:arrows,4,1)
    program=ChangeProgram(g,[[LocalChange(:scene,5,moved,6)]],stop)
    (;program,n,syntax=g.ops)
end

function advance_scene(initial,clock,step,net)
    valid=Set{Address}()
    for i in CartesianIndices(initial)
        p=(i[2]-1,i[1]-1)
        inside_process(initial,p.+step) && push!(valid,p)
    end
    given(v)=ReadDatum(v,:before,"registration")
    args=Dict(:visible=>given(valid),:stride=>given(step),:travel=>given(net),:enabled=>given(true))
    walk=execute_changes(clock.program,initial,args;max_windows=clock.n,limit=clock.n*length(initial))
    walk.status==:stopped && walk.summary.duration==clock.n || return nothing
    images=PhaseImage[]
    walk_claims(initial,walk.claims;visit=(_,_,x)->push!(images,x))
    images
end

function course_images(prior,pose,mask,course)
    clean=clean_course(prior,pose,mask)
    isnothing(clean) && return nothing
    for (x,y,b,a) in course.fixed
        mask[y+1,x+1] && prior[y+1,x+1]==b || return nothing
        clean[y+1,x+1]=a
    end
    images=PhaseImage[]
    function place(signal,delta)
        f=copy(clean)
        paint_course!(f,pose,signal,delta,mask) || return false
        push!(images,PhaseImage(f))
        true
    end
    for signal in course.pulses
        place(signal,(0,0)) || return nothing
    end
    train=course.loop
    isnothing(train) && return images
    (;step,offsets,net,tail)=train
    clock=course_clock(step,offsets,net)
    !isnothing(clock) && clock.syntax==train.syntax || return nothing
    for k in 1:clock.n-1
        place(last(course.pulses),(-k).*step) || return nothing
    end
    place(pose.output,pose.step.-net) || return nothing
    # A fixed screen site must not be transported back into the scene.
    for i in findall(mask)
        j=CartesianIndex(i[1]+step[2],i[2]+step[1])
        checkbounds(Bool,mask,j) && !mask[j] && return nothing
    end
    run=advance_scene(last(images).pixels,clock,step,net)
    isnothing(run) && return nothing
    for f in run
        f.pixels[mask]=clean[mask]
        f.known[mask].=true
        push!(images,f)
    end
    append!(images,fill(last(images),tail))
    images
end

function course_sample(r,pose,mask,len)
    at=course_origin(r.prior,pose.form)
    isnothing(at) && return nothing
    role=merge(pose,(origin=at,))
    clean=clean_course(r.prior,role,mask)
    isnothing(clean) && return nothing
    frames=recorded_images(r)
    all(f->f[mask]==last(frames)[mask],frames) || return nothing
    pulses=Vector{NTuple{3,Int}}[]
    for k in 1:len
        pulse=course_pulse(clean,frames[k],role,mask)
        isnothing(pulse) && return nothing
        push!(pulses,pulse)
    end
    fixed=filter(e->mask[e[2]+1,e[1]+1],r.endpoint)
    (;role,frames,pulses,fixed)
end

function course_agreement(images,frames)
    length(images)==length(frames) && all(zip(images,frames)) do (image,frame)
        all(i->!image.known[i] || image.pixels[i]==frame[i],eachindex(frame))
    end
end

function course_extension(r,pose,mask,seed,net)
    source=course_sample(r,pose,mask,length(seed.pulses))
    isnothing(source) && return nothing
    (;role,frames,pulses,fixed)=source
    # Keep the common members, let additional members evolve, and refuse
    # both disappearing members and a conflicting reading of a shared one.
    all(z->issubset(first(z),last(z)),zip(seed.pulses,pulses)) || return nothing
    observed=estimate_registration(r.prior,last(frames))
    !isnothing(observed) && transverse_shift(r.prior,role)==observed.shift || return nothing
    runs=registered_runs(r.prior,frames,observed)
    length(runs)==1 || return nothing
    run=only(runs)
    step=run.shift
    run.start-1-length(pulses)==run.stop-run.start+1 || return nothing
    n=course_iterations(net,step)
    isnothing(n) && return nothing
    offsets=Address[]
    delta=(0,0)
    for k in run.start:run.stop
        move=estimate_registration(frames[k-1],frames[k])
        delta=delta.+move.shift
        push!(offsets,delta)
    end
    clock=course_clock(step,offsets,observed.shift)
    isnothing(clock) && return nothing
    loop=(;source=r.event,step,offsets,net=observed.shift,tail=length(frames)-run.stop,clock.syntax)
    prior=course_images(r.prior,role,mask,(;fixed,pulses,loop))
    !isnothing(prior) && course_agreement(prior,frames) || return nothing
    (;seed=seed.seed,fixed=seed.fixed,pulses,loop=merge(loop,(;net)))
end

function reference_course(bank,prior,command,pose,mask,localnet,claim,order,diagram)
    isempty(get(order,:windows,())) && return nothing
    duration=length(order.windows)
    isempty(order.sources) && return nothing
    idx=findfirst(r->r.event==first(order.sources),bank.cases)
    isnothing(idx) && return nothing
    r=bank.cases[idx]
    r.command==command && size(prior)==size(r.prior) && length(r.windows)==duration || return nothing
    sample=course_sample(r,pose,mask,duration)
    isnothing(sample) && return nothing
    fixed=filter(e->mask[e[2]+1,e[1]+1],edits(prior,localnet))
    seed=(;seed=r.event,fixed,pulses=sample.pulses,loop=nothing)
    short=course_images(prior,pose,mask,seed)
    !isnothing(short) && last(short).pixels==localnet || return nothing
    previous=prior
    for (image,w) in zip(short,order.windows)
        edits(previous,image.pixels)==w || return nothing
        previous=image.pixels
    end
    selected=seed
    answer=short
    for s in bank.cases
        s.command==command && size(s.prior)==size(prior) && length(s.windows)>duration || continue
        long=course_extension(s,pose,mask,seed,claim.shift)
        isnothing(long) && continue
        trial=course_images(prior,pose,mask,long)
        isnothing(trial) && continue
        final=last(trial)
        all(i->!final.known[i] || final.pixels[i]==claim.image[i],eachindex(prior)) || continue
        if !isnothing(selected.loop)
            # Evidence-equivalent readings may split on the next binding.
            length(trial)==length(answer) && all(z->first(z).known==last(z).known &&
                first(z).pixels==last(z).pixels,zip(trial,answer)) || return nothing
        end
        selected,answer=long,trial
    end
    for s in bank.cases
        s.command==command && s.prior==prior || continue
        frames=recorded_images(s)
        length(frames)>=length(answer) || return nothing
        isnothing(selected.loop) || length(frames)==length(answer) || return nothing
        course_agreement(answer,frames[1:length(answer)]) || return nothing
    end
    # Compare occurrence, window, relative site and value. New sites are
    # explicit evidence from the second binding, never guessed extensions.
    left=course_members(sample.pulses)
    right=course_members(selected.pulses)
    common=registered_section(left,right,diagram)
    length(common.equal)==length(left) || error("invalid course extension")
    push!(claim.visibility,visible_evidence(common))
    merge(selected,(;duration=isnothing(selected.loop) ? nothing : length(answer)))
end

function settle_course(course,prior,programs,frames)
    mask=screen_domain(prior,programs.sweeps)
    images=course_images(prior,programs.heading,mask,course)
    isnothing(images) && error("lost registered phase binding")
    claims=PhaseClaim[program_claim(prior,f,k) for (k,f) in pairs(images)]
    isnothing(course.duration) || push!(claims,end_claim(length(images)+1))
    known=correct=complete=exact=hits=writes=0
    first_error=nothing
    function inspect(k,prev,image)
        view=phase_view(k,:adjacent,prev,image)
        writes+=length(view.changes)
        known+=count(image.known)
        complete+=all(image.known)
        if k>length(frames)
            isnothing(first_error) && (first_error=k)
            return
        end
        f=frames[k]
        previous=k==1 ? prior : frames[k-1]
        hits+=count(e->previous[e[2]+1,e[1]+1]==e[3] && f[e[2]+1,e[1]+1]==e[4],view.changes)
        n=count(i->image.known[i] && image.pixels[i]==f[i],eachindex(f))
        correct+=n
        exact+=n==length(f)
        n<count(image.known) && isnothing(first_error) && (first_error=k)
    end
    path=walk_claims(prior,claims;visit=inspect)
    path.duration==course.duration || error("changed duration")
    (;predicted=length(images),actual=length(frames),known,correct,complete,exact,hits,writes,first_error,
        stopped=isnothing(course.duration) ? nothing : course.duration==length(frames))
end
