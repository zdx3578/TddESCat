# The two endpoints travel together, qualified by one interpretation, clock
# and unit. Order zero denotes the same instant. Explicit null means that the
# order at a coincident tick has not been observed.
function temporal_window(scope,clock,unit,start,finish;start_closed=true,finish_closed=true,
        start_order=0,finish_order=0)
    return (;scope,clock,unit,start,finish,start_closed,finish_closed,start_order,finish_order)
end

time_field(row,key)=row isa NamedTuple ? get(row,key,nothing) :
    row isa AbstractDict ? get(row,String(key),nothing) : nothing
time_label(x)=x isa AbstractString && !isempty(x) && strip(x)==x &&
    lowercase(x) ∉ ("unknown","unbound","absent")
function temporal_input(row)
    fields=(:scope,:clock,:unit,:start,:finish,:start_closed,:finish_closed,:start_order,:finish_order)
    w=NamedTuple{fields}(map(k->time_field(row,k),fields))
    all(time_label,(w.scope,w.clock,w.unit)) && strict_integer(w.start) && strict_integer(w.finish) &&
        w.start_closed isa Bool && w.finish_closed isa Bool &&
        all(v->isnothing(v) || strict_integer(v),(w.start_order,w.finish_order)) || return nothing
    w.start<=w.finish || return nothing
    # Empty or indeterminate windows cannot witness a passage.
    if w.start==w.finish
        (isnothing(w.start_order) || isnothing(w.finish_order) || w.start_order>w.finish_order ||
            w.start_order==w.finish_order && !(w.start_closed && w.finish_closed)) && return nothing
    end
    return w
end

# A clock conversion is a declared positive affine relation, restricted
# to its source domain. Do not infer one from a duration or round to a tick.
function translate_window(w,target,relation)
    getfieldof(k)=time_field(relation,k)
    getfieldof(:scope)==w.scope && getfieldof(:from_clock)==w.clock && getfieldof(:from_unit)==w.unit &&
        getfieldof(:to_clock)==target.clock && getfieldof(:to_unit)==target.unit &&
        getfieldof(:preserves_order)===true || return nothing
    reads=getfieldof(:reads)
    reads isa Union{Tuple,AbstractVector} && !isempty(reads) && all(time_label,reads) || return nothing
    lo,hi,p,q,b=map(getfieldof,(:lower,:upper,:numerator,:denominator,:offset))
    all(strict_integer,(lo,hi,p,q,b)) && 0<p && 0<q && lo<=w.start<=w.finish<=hi || return nothing
    first,t=divrem(big(w.start)*p,q)
    last,u=divrem(big(w.finish)*p,q)
    iszero(t) && iszero(u) || return nothing
    return merge(w,(;clock=target.clock,unit=target.unit,start=first+b,finish=last+b))
end

function time_precedes(a,ao,b,bo,tie)
    a!=b && return a<b ? proven : disproven
    (isnothing(ao) || isnothing(bo)) && return unknown_truth
    return (ao==bo ? tie : ao<bo) ? proven : disproven
end
time_both(a,b)=a==disproven || b==disproven ? disproven :
    a==proven && b==proven ? proven : unknown_truth

"""Read one availability window against one requirement. A deadline alone
does not establish coverage, and a zero numeric margin does not settle ties."""
function temporal_reading(available,required;mapping=nothing)
    unresolved(reason)=(;reason,overlap=unknown_truth,covers=unknown_truth,deadline=unknown_truth,
        margin=nothing,opening=nothing)
    a,b=temporal_input(available),temporal_input(required)
    (isnothing(a) || isnothing(b)) && return unresolved(:invalid_window)
    a.scope==b.scope || return unresolved(:different_interpretation)
    if a.clock!=b.clock || a.unit!=b.unit
        a=translate_window(a,b,mapping)
        isnothing(a) && return unresolved(:unmapped_clock)
    elseif !isnothing(mapping)
        return unresolved(:unexpected_mapping)
    end
    left=time_precedes(a.start,a.start_order,b.start,b.start_order,a.start_closed || !b.start_closed)
    deadline=time_precedes(b.finish,b.finish_order,a.finish,a.finish_order,a.finish_closed || !b.finish_closed)
    overlap=time_both(time_precedes(a.start,a.start_order,b.finish,b.finish_order,a.start_closed && b.finish_closed),
        time_precedes(b.start,b.start_order,a.finish,a.finish_order,b.start_closed && a.finish_closed))
    covers=time_both(left,deadline)
    reason=covers==proven ? :covered : covers==unknown_truth ? :unknown_order :
        left==disproven ? :late_start : :early_end
    return (;reason,overlap,covers,deadline,margin=big(a.finish)-b.finish,opening=big(b.start)-a.start)
end

# Quantify whole alternatives only. A disagreement is a request for a
# distinguishing observation. It is not a certificate of global failure.
function temporal_alternatives(rows;complete=false)
    readings=NamedTuple[]
    scopes=Set{String}()
    clocks=Set{Tuple{String,String}}()
    closed=complete===true
    for (index,row) in enumerate(rows)
        a,b=time_field(row,:available),time_field(row,:required)
        mapping=time_field(row,:mapping)
        answer=temporal_reading(a,b;mapping)
        scope=time_field(b,:scope)
        push!(readings,(;index,scope,available=a,required=b,mapping,answer))
        if isnothing(answer.margin) || scope in scopes
            closed=false
        else
            push!(scopes,scope)
            push!(clocks,(time_field(b,:clock),time_field(b,:unit)))
        end
    end
    closed &= !isempty(readings)
    truth=!closed ? unknown_truth : all(r->r.answer.covers==proven,readings) ? proven :
        all(r->r.answer.covers==disproven,readings) ? disproven : unknown_truth
    lower=closed && length(clocks)==1 ? minimum(r->r.answer.margin,readings) : nothing
    return (;truth,lower,readings,complete=closed)
end

# A finite series names exactly its sampled ticks. The first failure or
# missing reading cuts the run; later successes cannot fill a hole. Any
# margin is a lower bound in this series, never a continuous path claim.
function sampled_coverage(scope,clock,unit,values,first_tick,last_tick)
    n=length(values)
    strict_integer(first_tick) && strict_integer(last_tick) && 0<=first_tick<=last_tick<n ||
        throw(ArgumentError("Invalid public time window"))
    points=first_tick+1:last_tick+1
    missing=[i-1 for i in points if !(values[i] isa Bool)]
    failed=[i-1 for i in points if values[i]===false]
    stop=findnext(v->v!==true,values,first_tick+1)
    observed_until=isnothing(stop) ? n-1 : stop-2
    required=temporal_window(scope,clock,unit,first_tick,last_tick)
    available=observed_until<first_tick ? nothing : temporal_window(scope,clock,unit,first_tick,observed_until)
    result=temporal_reading(available,required)
    status=!isempty(failed) ? :refuted : !isempty(missing) || result.covers!=proven ? :unknown : :covered
    return (;status,required,available,missing,failed,margin_lower=status==:covered ? result.margin : nothing)
end
