# A hold is a positive assertion about every returned frame. An empty
# endpoint forecast alone is neither a witness nor a positive label.
function hold_reading(bank,index,frame,command)
    centre=order_colour(frame,command)
    local_pattern=links=-1
    if centre>=0
        _,x,y=command
        local_pattern=links=0
        for (i,(dx,dy)) in enumerate(((0,1),(0,-1),(1,0),(-1,0)))
            row,col=y+dy+1,x+dx+1
            v=checkbounds(Bool,frame,row,col) ? Int(frame[row,col]) : 256
            local_pattern=257*local_pattern+v
            v==centre && (links|=1<<(i-1))
        end
    end
    prev=process_register(bank,index)
    (centre,local_pattern,links,prev[4],prev[5],prev[1],sign(prev[1]))
end

# Separate the point being queried from every observed counterexample.
# A zero difference denotes the current input, not a new settled example.
# Verify the extension on several distinct, already settled inputs.
function hold_condition(bank,frame,command,menu,q,solve,equalize)
    q.status==:uncertain && !isnothing(q.count) && first(command) in 1:6 || return nothing
    rows=bank.cases
    allowed=sort!(unique!(collect(Int,menu)))
    current=hold_reading(bank,length(rows)+1,frame,command)
    ids=Int[]
    labels=Int[]
    differences=Readout[]
    for (i,r) in pairs(rows)
        first(r.command)==first(command) && size(r.prior)==size(frame) && r.menu==allowed || continue
        r.command==command && frame==r.prior && return nothing
        value=hold_reading(bank,i,r.prior,r.command)
        # Click targets must themselves be comparable. Locations and
        # neighbours can differ, and past activity is optional.
        value[1]==current[1] || continue
        push!(ids,i)
        push!(labels,(all(isempty,r.windows) ? 1 : -1)*length(r.windows))
        push!(differences,ntuple(k->Int(current[k]!=value[k]),7))
    end
    length(ids)>=3 || return nothing
    constant=equalize([(q.count,label) for label in labels])
    zero=ntuple(_->0,7)
    rejects=Set(differences[.!constant])
    zero in rejects && return nothing
    count(constant)>=3 || return nothing
    mask=0
    if !isempty(rejects)
        problem=Revision()
        push!(problem.accepted,zero)
        union!(problem.rejected,rejects)
        mask,_,unresolved=only(solve([problem]))
        iszero(unresolved) || return nothing
    end
    accepted=Int[]
    support=String[]
    for j in eachindex(ids)
        project_readout(differences[j],mask)==zero || continue
        constant[j] || error("Unseparated motion inside a hold cell")
        r=rows[ids[j]]
        # Keep an actual basis for the assertion. Replaying a single
        # command on the same screen cannot increase its rank.
        any(i->rows[i].command==r.command && rows[i].prior==r.prior,accepted) && continue
        push!(accepted,ids[j])
        push!(support,r.event)
        length(support)==3 && break
    end
    length(support)==3 || return nothing
    (;version=1,seed=q.sources,count=q.count,current,mask,support,
        sources=String[rows[i].event for i in ids])
end
