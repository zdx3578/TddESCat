# Separate an attempted motion from its terminal effect. Fit an ordered
# schedule only within one supported binding, excluding independent clocks.
function family_schedule(r,case,clock,shape,restored)
    state=Dict{Address,Int}()
    steps=Symbol[]
    body=nothing
    pivot=case.pivot
    for rows in r.windows
        for (x,y,_,v) in rows
            p=(x,y)
            p in clock && continue
            r.prior[y+1,x+1]==v ? delete!(state,p) : (state[p]=v)
        end
        if isempty(state)
            push!(steps,:start)
        elseif isnothing(body)
            body=copy(state)
            push!(steps,:display)
        elseif state==body
            push!(steps,:display)
        elseif !isnothing(pivot)
            # Can the differing state be obtained by substituting a
            # single observed label on the projected member support?
            alternate=copy(body)
            for xy in shape.hubs
                p=pivot.+xy
                inside_process(r.prior,p) || return nothing
                x,y=p
                old=Int(r.prior[y+1,x+1])
                get(body,p,old)==case.tag || return nothing
                shape.active==old ? delete!(alternate,p) : (alternate[p]=Int(shape.active))
            end
            state==alternate || return nothing
            push!(steps,:substitution)
        else
            return nothing
        end
    end
    restored==isempty(state) || return nothing
    isempty(steps) && return nothing
    (;steps,source=case.event)
end

function family_window_source(bank,model,cmd,mode,frame)
    touched=family_colours(model,frame,cmd)
    rejected=setdiff(model.blocked,model.clear)
    trigger=intersect(touched,rejected)
    # Prefer exact trigger matches. A smaller common trigger is useful
    # only while all of its compatible trajectories agree on the schedule.
    function rank(c)
        mode!=:hold && return 2
        prior=intersect(c.contacts,rejected)
        prior==trigger ? 2 : !isdisjoint(prior,trigger) ? 1 : 0
    end
    cases=Dict(c.event=>(c,rank(c)) for c in model.cases if c.mode==mode && rank(c)>0)
    priority=0
    conflict=false
    isempty(cases) && return nothing
    signature=nothing
    sources=String[]
    for r in Iterators.reverse(bank.cases)
        haskey(cases,r.event) || continue
        case,score=cases[r.event]
        score<priority && continue
        sample=family_schedule(r,case,bank.clock,model.shape,mode==:hold)
        isnothing(sample) && continue
        if score>priority
            priority=score
            signature=sample.steps
            empty!(sources)
            conflict=false
        end
        conflict|=signature!=sample.steps
        push!(sources,r.event)
    end
    isnothing(signature) || conflict ? nothing : (;steps=signature,sources)
end

function family_windows(bank,model,frame,cmd,net,defs,mode)
    isempty(defs) && return nothing
    projected_orders!(bank,defs)
    plan=family_window_source(bank,model,cmd,mode,frame)
    isnothing(plan) && return nothing
    (;steps,sources)=plan
    count=length(steps)
    ticks=filter(e->e[1:2] in bank.clock,net)
    residual=filter(e->e[1:2] ∉ bank.clock,net)
    isempty(net) && all(==(:start),steps) && return nothing
    screen=copy(frame)
    after=write_edits!(copy(frame),residual)
    display=copy(after)
    alternate=nothing
    if last(steps)==:start
        isempty(residual) || return nothing
        if :display in steps
            attempt=family_cast(model,frame,cmd,:move)
            isnothing(attempt) && return nothing
            for ((x,y),v) in attempt.dst
                (x,y) in bank.clock || (display[y+1,x+1]=v)
            end
            if :substitution in steps
                pos=attempt.final[model.pose.keys[model.pose.selected]]
                alternate=copy(display)
                for delta in model.shape.hubs
                    p=pos.+delta
                    inside_process(frame,p) && p ∉ bank.clock || return nothing
                    alternate[p[2]+1,p[1]+1]=model.shape.active
                end
            end
        end
    elseif last(steps)!=:display || :substitution in steps
        return nothing
    end
    windows=Vector{Edit}[]
    for step in steps
        image=step==:start ? frame : step==:display ? display : alternate
        isnothing(image) && return nothing
        push!(windows,sort!(edits(screen,image)))
        screen=image
    end
    screen==after || return nothing
    if !isempty(ticks)
        time=sample_schedule(bank,cmd,count,ticks)
        isnothing(time) && return nothing
        when,source=time
        sort!(append!(windows[when],ticks))
        source in sources || push!(sources,source)
    end
    (;status=:separated,count,windows,sources)
end

function family_order(state,frame,cmd,net,programs)
    exterior=programs.exterior
    !isnothing(exterior) && hasproperty(exterior,:family) || return nothing
    mem=state.rebindings
    adjacent=frame==mem.observed
    roles=adjacent ? mem.roles : rebind_roles(rebind_bodies(frame))
    model=family_context(mem,roles,frame,adjacent)
    isnothing(model) && return nothing
    family_windows(state.ordered,model,frame,cmd,net,programs.sweeps,exterior.mode)
end
