# A failed input projection leaves a measured family of arrival sets.
# Restrict the public order to its nonempty fibres, then ask whether one
# translation commutes with BOTH endpoints and the order differences.
# No command, colour, displacement, period or target is specified here.
arrival_gap(f)=arrival_gap(f.status)
arrival_gap(state::AbstractString)=state in ("missing","conflict","ambiguous","conditional_ambiguity")
function relative_shape(points,width)
    origin=D.point(width,first(points))
    [D.point(width,k).-origin for k in points]
end

function continue_arrivals(d,g,f,images,kept,origins,budget)
    hits=sort!(collect(keys(images)))
    # Keep all previous equations. A hole after the first witness cannot
    # silently shorten a path or count as evidence for an empty image.
    gap=length(hits)>1 ? hits[2]-hits[1] : nothing
    trace(state)=(;parent=f.status,state,hits,period=gap)
    # The same construction can separate two explanations that have
    # agreed on every previously comparable command.
    competing=!isempty(f.targets)
    stop(state)=competing ? f : merge(f,(;continuation=trace(state)))
    isnothing(gap) && return stop("need_successor")
    n=length(d.samples)
    seed=first(hits)
    if !isnothing(g.projection) && !all(i->i in kept,seed:n)
        budget[]-=n-seed+1
        budget[]<0 && return nothing
        return stop("broken_chain")
    end
    budget[]-=n-seed+1+sum(length,values(images))
    budget[]<0 && return nothing
    all(i->i in kept,seed:n) || return stop("broken_chain")
    isnothing(origins) || all(i->!isnothing(origins[i]),seed:n) || return stop("unassigned")
    height,width=size(d.frame)
    source=images[seed]
    delta=D.point(width,first(images[hits[2]])).-D.point(width,first(source))
    delta==(0,0) && return stop("same_sites")
    for j in 2:length(hits)
        hits[j]-hits[j-1]==gap || return stop("different_spacing")
        target=images[hits[j]]
        length(source)==length(target) || return stop("different_extent")
        # Sites are in raster order. Translation preserves this order.
        # Both typed ends of each arc were taken from the public writes.
        all(i->move_site(source[i],delta,height,width)==target[i],eachindex(source)) ||
            return stop("different_motion")
        source=target
    end
    age=n+1-last(hits)
    age>gap && return stop("missed")
    # The same complete command must have supplied both
    # sides of the question after this relation came into existence.
    observed=BitSet(hits)
    any(i->i>seed && i in observed,g.exact) || return stop("no_command_hit")
    if competing
        # The timing projection concerns this exact moving image only.
        # A silent step predicts no such event, not a colour at any site.
        age<gap && delta==f.offset || return f
        [move_site(k,delta,height,width) for k in source]==f.targets || return f
        timing=(;hits,period=gap,age,shape=relative_shape(source,width))
        return merge(f,(;context=merge(f.context,(;timing))))
    end
    any(i->i>seed && i ∉ observed,g.exact) || return stop("no_command_contrast")
    age<gap && return stop("waiting")
    targets=[move_site(k,delta,height,width) for k in source]
    all(k->!iszero(k) && D.ink(d.frame,k)==f.prior,targets) || return stop("outside")
    context=(;state="successor",parent=f.status,hits,period=gap,shape=relative_shape(source,width),
              misses=Int[],missing=Int[])
    merge(f,(;context,offset=delta,targets,status="defined",continuation=trace("defined")))
end

function complete_arrivals!(d,g,kept,origins,fits,budget;repair=true)
    eligible(f)=(repair && arrival_gap(f) && haskey(g.arrivals,(f.prior,f.value))) || (!isempty(f.targets) && f.context.state=="consistent")
    wanted=Dict((f.prior,f.value)=>Dict{Int,Vector{Int}}() for f in fits if eligible(f))
    isempty(wanted) && return true
    retained=BitSet(kept)
    if isnothing(g.history)
        for i in retained
            s=d.samples[i]
            budget[]-=length(s.writes)+1
            budget[]<0 && return false
            for (k,w) in s.writes
                fibre=get(wanted,D.ends(w),nothing)
                isnothing(fibre) || push!(get!(Vector{Int},fibre,i),k)
            end
        end
    else
        # These entries were built from this deletion's retained rows.
        for pair in keys(wanted)
            wanted[pair]=g.history[pair]
        end
    end
    for (slot,f) in pairs(fits)
        eligible(f) || continue
        images=wanted[(f.prior,f.value)]
        foreach(sort!,values(images))
        solution=continue_arrivals(d,g,f,images,retained,origins,budget)
        isnothing(solution) && return false
        fits[slot]=solution
    end
    true
end

function arrival_table(d,graph,hits)
    seed=first(hits)
    observed=BitSet(hits)
    exact=Int[i-seed for i in graph.exact if i>seed]
    ages=Int[]
    active=Int[]
    previous=seed
    for i in seed+1:length(d.samples)
        push!(ages,i-previous)
        push!(active,Int(i in observed))
        i in observed && (previous=i)
    end
    age=length(d.samples)+1-previous
    (;exact,age,active,probe=(;columns=[ages],answers=active,query=[age]))
end

function timing_test(d,graph,timing)
    (;exact,age,probe)=arrival_table(d,graph,timing.hits)
    gate=proved_factor([probe],Native.structure_factors!(Native.CHANNEL[],[probe]),1,exact)
    gate.status=="defined" && gate.value==0 && !isempty(gate.support) &&
        age==timing.age<timing.period && !isnothing(first(gate.deletions)) ||
        error("Unobserved timing disagreement")
    # A missing same-command witness never earns a positive permission.
    # Both alternatives will be judged on the next complete effect.
    gate
end

function successor_program(d,graph,f)
    (;hits,period)=f.context
    (;exact,age,active,probe)=arrival_table(d,graph,hits)
    labels=active.*(f.value+1)
    requests=[probe,
              (;columns=[active],answers=labels,query=[1])]
    native=Native.structure_factors!(Native.CHANNEL[],requests)
    condition=proved_factor(requests,native,1,exact)
    proof=proved_factor(requests,native,2,exact)
    age==period && condition.status==proof.status=="defined" &&
        condition.value==1 && proof.value==f.value+1 && !isempty(condition.eligible) &&
        !isnothing(first(condition.deletions)) || error("Unsupported successor term")
    s=d.samples[last(hits)]
    sources=sort!([k for (k,w) in s.writes if D.ends(w)==(f.prior,f.value)])
    (;sources,condition,proof)
end

# The retained table is actually run on the latest observed event and
# its transported ports. The cold derivation is a separate comparator.
function invoke_successor(d,f,old,program)
    body=old.test
    height,width=size(d.frame)
    for i in reverse(eachindex(d.samples))
        points=sort!([k for (k,w) in d.samples[i].writes if D.ends(w)==(f.prior,f.value)])
        isempty(points) && continue
        age=length(d.samples)+1-i
        gate=T.finite_table(body.body.domain,body.body.values)
        age==body.period==f.context.period && gate([age])==program.condition.value==1 &&
            body.shape==relative_shape(points,width)==f.context.shape &&
            [move_site(k,old.offset,height,width) for k in points]==f.targets ||
            error("Retained successor outside its old image")
        return points
    end
    error("No grounded predecessor")
end

function placement_condition(law)
    gate=law.program.condition
    isnothing(gate) && return nothing
    c=law.context
    c.state=="contact" && return deepcopy((;c.via,body=gate.body))
    result=c.state=="successor" ? (;c.period,c.shape,body=gate.body) : (;c.required,body=gate.body)
    deepcopy(result)
end
