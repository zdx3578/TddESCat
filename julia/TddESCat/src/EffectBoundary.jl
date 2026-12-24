# A new observation is justified only by a collision after geometric
# summaries. Its operands come from the same component and the inferred
# direction. Neither example labels nor destination values are captured.
const EFFECT_BOUNDARY=Base.ScopedValues.ScopedValue(false)

function boundary_colour(frame,p,d)
    x,y=p[1]+d[1]+1,p[2]+d[2]+1
    return checkbounds(Bool,frame,y,x) ? Int(frame[y,x]) : -1
end

function boundary_histogram(frame,group,d)
    counts=Dict{Int,Int}()
    for p in group
        c=boundary_colour(frame,p,d)
        counts[c]=get(counts,c,0)+1
    end
    return counts
end

function boundary_condition(kind)
    kind=="presence" && return handler_condition()
    kind=="count" && return handler_condition(0;numeric=true)
    error("Unknown destination purpose")
end

function boundary_conditions(fields)
    conditions=NamedTuple[]
    for f in fields
        haskey(f,:axis) && continue
        f.colour isa Int && -1<=f.colour<=255 || error("Invalid signed colour")
        c=boundary_condition(f.kind)
        c in conditions || push!(conditions,c)
    end
    isempty(conditions) && error("Missing destination read")
    return Tuple(conditions)
end

# The actual continuation is a tail return to a non-escaping caller.
# Lower the two finite operation shapes once, bind the component,
# direction, frame, pre-action cutoff and operand at the call site.
function boundary_interface(kind,answer)
    dim=DimensionDefinition(:destination,:range,kind;phase=:before,uses=(:predict,))
    op=ComputationOperation(dim,(:range,:natural),answer)
    receiver=computation_instance("before/destination/"*kind,op)
    site=computation_site(op,((),0);reads=("before",))
    program=lower_computation_requests((site,),(),(receiver,);purpose=:predict,phase=:before,allowed=("before",))
    return (;op,receiver=only(program.steps).receiver)
end
const BOUNDARY_EXISTS=boundary_interface("presence",:flag)
const BOUNDARY_COUNT=boundary_interface("count",:natural)

function boundary_request(input,reader,group,field,port)
    s=input.scope
    s.purpose=="public_phase" && positive_integer(s.cutoff) || error("Wrong destination scope")
    binding=(s.before,s.cutoff,s.frame,s.command,s.extent,reader.source,reader.arity,first(group),reader.direction)
    iface=field.kind=="count" ? BOUNDARY_COUNT : BOUNDARY_EXISTS
    return computation_site(iface.op,(binding,field.colour+1);port,instance=iface.receiver,reads=("before",))
end

function checked_boundary_reader(reader,code)
    conditions=boundary_conditions(reader.fields)
    # Finite abstraction: the answer may change only at a count
    # breakpoint or when the producer changes availability.
    for r in handler_cells(conditions)
        interpret_handler_decision(code,r.args)==r.reply || error("Unproved destination handler")
    end
    return (;reader...,code)
end

function complete_motion_boundaries!(trials,unresolved,samples,d)
    isnothing(unresolved) && return trials
    for problem in unresolved
        fit=repair_motion_boundary(problem,samples,d)
        push!(trials,fit)
        fit.status=="candidate" && break
    end
    return trials
end

function repair_motion_boundary(problem,samples,d)
    (;arity,instances,values,alias)=problem
    summaries=Dict{Int,Dict{Int,Int}}()
    function observe(i)
        get!(summaries,i) do
            r=instances[i]
            boundary_histogram(samples[r.j].frame,r.group,d)
        end
    end
    support()=(;arity,alias,observations=length(summaries),
        sites=sum(i->length(instances[i].group),keys(summaries);init=0))
    # A concrete pair with identical full histograms remains a conflict
    # for every predicate over those histograms. No other group is opened.
    observe(first(alias))==observe(last(alias)) && return (;support()...,status="equal_destination")
    histograms=[observe(i) for i in eachindex(instances)]
    boundary=NamedTuple[]
    first_alias=nothing
    for kind in ("presence","count")
        append!(boundary,frontier_fields(histograms,eachindex(instances),kind))
        vectors=[(values[i]...,Tuple(frontier_value(h,f) for f in boundary)...) for (i,h) in pairs(histograms)]
        seen=Dict{Tuple,Int}()
        collision=nothing
        for (i,x) in pairs(vectors)
            prior=get!(seen,x,i)
            if instances[i].move!=instances[prior].move
                collision=(prior,i)
                break
            end
        end
        if !isnothing(collision)
            isnothing(first_alias) || return (;support()...,status="unseparated_destination",first_alias,collision)
            first_alias=collision
            continue
        end
        # The whole directed gather is a common producer. Pay once for
        # that dependency even when two predicates consume it.
        ports=NamedTuple[(;cost=1,inputs=()) for _ in 1:3]
        append!(ports,[(;cost=1,inputs=(("destinations",1),)) for _ in boundary])
        fit=classify_motion(instances,arity,first_alias,vectors,ports)
        result=(;support()...,fit...,boundary)
        fit.status=="candidate" || return result
        selected=[boundary[k-3] for k in fit.selected if k>3]
        handler=fit_handler_decision(handler_cells(boundary_conditions(selected)),DiscoveryWork(100000))
        handler.status===:solved || return (;support()...,status="missing_handler")
        return (;result...,handler.code)
    end
    error("Lost a directional conflict")
end

mutable struct BoundaryMeter
    existence::Int
    numeric::Int
    positions::Int
    examined::Int
    replies::Int
    short::Int
end
BoundaryMeter()=BoundaryMeter(0,0,0,0,0,0)
boundary_work(m::BoundaryMeter)=(;m.existence,m.numeric,m.positions,m.examined,m.replies,m.short)

# The reference pays for every destination. The executable form asks
# the generated handler after each item and closes at the last reply.
function boundary_signature!(meter,input,frame,group,r;direct=false)
    signature=zeros(Int,length(r.fields))
    pending=BitSet()
    requests=Dict{Int,NamedTuple}()
    updates=0
    for (j,f) in pairs(r.fields)
        if haskey(f,:axis)
            signature[j]=motion_read(group,f,direct)
            updates+=length(group)
            continue
        end
        requests[j]=boundary_request(input,r,group,f,j)
        push!(pending,j)
        f.kind=="presence" ? (meter.existence+=1) : (meter.numeric+=1)
    end
    isempty(pending) && error("Empty destination operation")
    meter.positions+=length(group)
    if direct
        histogram=boundary_histogram(frame,group,r.direction)
        meter.examined+=length(group)
        updates+=length(group)*length(pending)
        for j in pending
            signature[j]=frontier_value(histogram,r.fields[j])
            meter.replies+=1
        end
    else
        done=Int[]
        for (i,p) in pairs(group)
            colour=boundary_colour(frame,p,r.direction)
            meter.examined+=1
            empty!(done)
            for j in pending
                site=requests[j]
                signature[j]+=Int(colour+1==last(site.args))
                updates+=1
                c=boundary_condition(r.fields[j].kind)
                phase=i==length(group) ? "end" : "read"
                answer=interpret_handler_decision(r.code,handler_features(c,signature[j],phase))
                answer=="more" && continue
                reply=answer=="number" ? signature[j] : answer=="yes" ? true : answer=="no" ? false :
                    error("Invalid response on a complete frame")
                computation_matches(site.accept,reply) || error("Wrong destination answer sort")
                signature[j]=Int(reply)
                push!(done,j)
                meter.replies+=1
                i<length(group) && (meter.short+=1)
            end
            for j in done
                delete!(pending,j)
            end
            isempty(pending) && break
        end
        isempty(pending) || error("Unresolved destination on a complete frame")
    end
    return (;key=Tuple(signature),updates)
end
