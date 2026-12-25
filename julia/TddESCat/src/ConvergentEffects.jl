# Independently identify a command that repeatedly restores a public
# reference on members touched by other commands. Keep any members moved
# only by this command separate. Their output needs a matching prior state.
mutable struct RebindConvergence
    reference::Matrix{UInt8}
    by::Matrix{UInt8}
    sites::Vector{Int}
    changed::BitVector
    active::BitVector
    observed::Vector{Vector{RebindEvent}}
end
RebindConvergence()=RebindConvergence(zeros(UInt8,0,0),zeros(UInt8,0,0),
    Int[],falses(6),falses(6),[RebindEvent[] for _ in 1:6])

function rebind_record_return!(mem,row)
    data=mem.convergence
    pre,post=row.before,row.after
    if size(data.reference)!=size(pre)
        data=mem.convergence=RebindConvergence()
        data.reference=pre
        data.by=zeros(UInt8,size(pre))
    end
    idx=row.command[1]
    signal=false
    code=UInt8(1)<<(idx-1)
    h,w=size(pre)
    for j in 1:w, i in 1:h
        pre[i,j]!=post[i,j] || continue
        # Require local support. Leave independent singleton events outside.
        (i>1 && pre[i-1,j]!=post[i-1,j] || i<h && pre[i+1,j]!=post[i+1,j] ||
         j>1 && pre[i,j-1]!=post[i,j-1] || j<w && pre[i,j+1]!=post[i,j+1]) || continue
        signal=true
        data.by[i,j]==0 && push!(data.sites,(j-1)*h+i)
        data.by[i,j]|=code
    end
    if data.active[idx]
        push!(data.observed[idx],row)
        data.changed[idx]|=signal
    end
    signal && fill!(data.active,true)
    data.active[idx]=false
    nothing
end

function rebind_return!(taken,mem,frame,command,trace,held)
    data=mem.convergence
    idx=command[1]
    data.active[idx] && data.changed[idx] && size(data.reference)==size(frame) || return
    rows=data.observed[idx]
    length(rows)>1 || return
    reference=data.reference
    code=UInt8(1)<<(idx-1)
    exclusive=Int[]
    shared=Int[]
    for p in data.sites
        if data.by[p]==code
            push!(exclusive,p)
        else
            push!(shared,p)
        end
    end
    (isempty(exclusive) || isempty(shared)) && return
    # Require different actual inputs. An identical replay cannot show
    # convergence, and a single discrepant member refutes the common claim.
    any(p->any(r->r.before[p]!=first(rows).before[p],rows),shared) || return
    for row in rows
        if any(p->row.after[p]!=reference[p],shared)
            isnothing(trace) || rebind_note!(trace,:convergence,:counterexample,mem.records;
                support=(),conflict=(row,))
            return
        end
    end
    dst=Dict{RebindPoint,UInt8}()
    h=size(frame,1)
    for p in shared
        if frame[p]!=reference[p] || any(r->r.before[p]==r.after[p]==frame[p],rows)
            dst[(div(p-1,h),mod(p-1,h))]=reference[p]
        end
    end
    # Compute the fiber of the current exclusive-site input. Classify
    # distinct value pairs once and lift the equalizer back to examples.
    wanted=Dict{Tuple{Int,Int},Int}()
    candidates=Vector{Int}[]
    for row in rows
        push!(candidates,unique!(Int[get!(wanted,(row.before[p],frame[p]),length(wanted)+1)
                                      for p in exclusive]))
    end
    readings=sort!(collect(keys(wanted));by=k->wanted[k])
    agree=taken.equalize(readings)
    length(agree)==length(readings) || error("incomplete reference equalizer")
    matches=rows[[all(i->agree[i],ids) for ids in candidates]]
    if !isempty(matches)
        for p in exclusive
            value=first(matches).after[p]
            all(r->r.after[p]==value,matches) || continue
            dst[(div(p-1,h),mod(p-1,h))]=value
        end
    end
    isempty(dst) || rebind_commit!(taken,dst,trace,:convergence,frame,mem.records;support=rows,held)
end
