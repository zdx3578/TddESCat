const WHOLE="whole/use/"
index_key(command,column)=WHOLE*string(D.code(command),"/",column)
proof_ids(binding,event)=let tag=WHOLE*T.semantic_hash((binding,event))
    (;raw=tag*"/raw",compact=tag*"/compact",grant=tag*"/parent")
end

# Pull the failed parents through both child injections. One input slot
# can be shared by both children. Restore only bindings that are equivalent
# in the original reading, respect all previous pre-action guards and
# explain all measured uses jointly. No current response is visible here.
function alternatives(d,source,training,column,slots)
    relevant=Dict(tokens(d,source,column,p)=>p for p in slots)
    check(length(relevant)==length(slots),"Non-minimal predecessor")
    groups=Dict(p=>Dict{Vector{Vector{Int}},Int}() for p in slots)
    for i in keys(source.words)
        p=get(relevant,tokens(d,source,column,i),0)
        iszero(p) && continue
        prior=D.ink(source.frame,p)
        prior==D.ink(source.frame,i) && all(s->D.ink(s.frame,i)==prior,training) || continue
        observations=[tokens(d,s,column,i) for s in training]
        any(isempty,observations) && continue
        old=get(groups[p],observations,0)
        if old==0 || (i!=p,i)<(old!=p,old)
            groups[p][observations]=i
        end
    end
    groups
end

function restore(d,source,training,column,paths,budget)
    members=unique(reduce(vcat,paths))
    groups=alternatives(d,source,training,column,members)
    order=sort(members;by=p->(length(groups[p]),p))
    # -1 is outside all three edit columns. No powerset of arbitrary
    # positions: merge equal residual joint witnesses after every slot.
    domain=Dict([[-1] for _ in 1:2length(training)]=>Int[])
    work=0
    rank(row)=(count(k->row[k]!=order[k],eachindex(row)),Tuple(row))
    for site in order
        next=empty(domain)
        for (state,partial) in domain, (images,p) in groups[site]
            work+=1
            work>budget && return (;status=:pending,work)
            updated=copy(state)
            for (i,image) in pairs(images), j in eachindex(paths)
                site in paths[j] || continue
                k=2(i-1)+j
                updated[k]=state[k]==[-1] ? image : intersect(state[k],image)
            end
            any(isempty,updated) && continue
            row=[partial;p]
            incumbent=get(next,updated,nothing)
            if isnothing(incumbent) || rank(row)<rank(incumbent)
                next[updated]=row
            end
        end
        isempty(next) && return (;status=:unresolved,work)
        domain=next
    end
    viable=[row for (state,row) in domain if all(i->isdisjoint(state[2i-1],state[2i]),eachindex(training))]
    isempty(viable) && return (;status=:unresolved,work)
    best=first(sort!(viable;by=rank))
    substitutions=Dict(zip(order,best))
    replacement=[[substitutions[p] for p in path] for path in paths]
    restored=[[p,substitutions[p]] for p in order if p!=substitutions[p]]
    (;status=:restored,work,paths=replacement,restored)
end

function grounded(record,invalid)
    isdisjoint(invalid,record.required) && record.proofs.grant ∉ invalid &&
        (record.proofs.raw ∉ invalid || record.proofs.compact ∉ invalid)
end

# The two computational proofs share the observed roots. Neither route
# may borrow half a proof or confer authority to its own source.
function retain!(index,book,order,paid)
    trial=order.whole_trial
    verdict=paid.whole_trial
    verdict.status in ("supported","refuted") || return
    key=index_key(trial.command,trial.column)
    previous=get(book.stats,key,nothing)
    roots=unique(String[trial.sources;trial.origins;verdict.event;verdict.group])
    required=unique(String[roots;order.seal;trial.binding;trial.problem])
    if !isnothing(trial.parent)
        !isnothing(previous) && previous.proofs.grant==trial.parent || error("Stale whole predecessor")
        grounded(previous,index.invalid) || return
        push!(required,trial.parent)
    end
    verdict.event==paid.event && verdict.binding==trial.binding && verdict.served &&
        paid.selected==trial.command && verdict.separation=="separate" && verdict.event ∉ trial.sources ||
        error("Unbound whole experiment")
    proofs=proof_ids(trial.binding,paid.event)
    !isnothing(previous) && previous.event==paid.event && error("Repeated whole receipt")
    isdisjoint(index.invalid,required) && isdisjoint(index.invalid,values(proofs)) || return
    origin=(;kind=:whole_use,event=paid.event,source=order.seal,trial.problem,status=verdict.status)
    T.register_consumer!(index,proofs.raw,(;origin...,method=:expanded);reads=required)
    T.register_consumer!(index,proofs.compact,(;origin...,method=:compact);reads=required)
    family=(;origin...,proof_paths=[[proofs.raw],[proofs.compact]])
    T.register_consumer!(index,proofs.grant,family;reads=required)
    proofs.grant ∉ index.invalid || error("Unrooted whole")
    book.stats[key]=(;proofs,required,event=paid.event,status=verdict.status,
        source=trial.position,trial.problem,trial.paths,sources=[trial.sources;paid.event],
        slots=[trial.indices;length(order.reads)],verdict.failure,trial.stage)
end

function revisit(d,record,column,invalid)
    grounded(record,invalid) || return nothing
    check(length(record.slots)==length(record.sources) &&
        [d.samples[i].event for i in record.slots]==record.sources,"Whole evidence moved across segments")
    pos=record.source
    source=d.samples[pos]
    path=record.paths
    edits=Vector{Int}[]
    work=0
    if record.status=="refuted"
        training=d.samples[record.slots[2:end]]
        fix=restore(d,source,training,column,path,length(source.frame)*(length(d.samples)-last(record.slots)+1))
        fix.status==:restored && !isempty(fix.restored) || return nothing
        path=fix.paths
        edits=fix.restored
        work=fix.work
        stage="revised"
    else
        record.stage=="reused" && return nothing
        stage="reused"
    end
    guard(source.frame,path)==guard(d.frame,path) || return nothing
    method=record.proofs.compact in invalid ? "expanded" : "compact"
    (;stage,position=pos,paths=path,parent=record.proofs.grant,method,
        edits,work,indices=record.slots,failure=record.failure)
end
