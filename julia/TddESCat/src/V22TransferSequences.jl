# Earlier levels can supply repeated directed actions. No such action
# appears in questions() or propose(), which also feed the command selector.
const SequenceRole=Tuple{Bool,Vector{Point}}
mutable struct SequenceIndex
    event::String
    action::Int
    edits::Vector{Edit}
    previous::Vector{NamedTuple}
    rows::Dict{SequenceRole,Vector{NamedTuple}}
end
SequenceIndex()=SequenceIndex("",0,Edit[],NamedTuple[],Dict())

function observe_sequence!(index,changes,before,event,command)
    linked=index.event==before && index.action==command[1]
    prior=linked && !isempty(index.previous) ? index.edits : Edit[]
    reply=isempty(prior) && isempty(changes) ? [0] :
        ask(8,vcat(prior,changes);head=(1,length(prior),0,0))
    k=first(reply)
    k==(linked ? length(index.previous) : 0) || error("Missing directed support")
    for i in 1:k
        old=index.previous[i]
        delta=(reply[2*i],reply[2*i+1])
        row=(;old.start,before=old.event,event,old.action,old.u,old.v,old.members,delta)
        push!(get!(Vector{NamedTuple},index.rows,old.role),row)
    end
    empty!(index.previous)
    pos=2*k+2
    while pos<=length(reply)
        count=reply[pos]
        count>0 || error("Empty directed observation")
        slots=view(reply,pos+1:pos+count)
        members=Point[changes[j][1:2] for j in slots]
        u,v=changes[first(slots)][3:4]
        role=(command[1]==6,[p.-first(members) for p in members])
        push!(index.previous,(;start=before,event,action=command[1],u,v,members,role))
        pos+=count+1
    end
    index.event=event
    index.action=command[1]
    index.edits=changes
    nothing
end

function continuation_trial(witness,source,target,frame)
    (;members,u,v)=witness
    dx,dy=first(source).delta
    n=length(members)
    sample(x,y)=checkbounds(Bool,frame,y+1,x+1) ? Int(frame[y+1,x+1]) : -1
    # The kernel sees one row per distinct observed answer on each side.
    # Keep every witness, including equal answers, in the receipt below.
    representatives=unique(r->r.delta,source)
    alternatives=unique(r->r.delta,target)
    rows=NTuple{6,Int}[]
    for (side,evidence) in enumerate((representatives,alternatives)), r in evidence
        push!(rows,(side-1,r.delta...,0,0,0))
    end
    for i in eachindex(members)
        x,y=members[i]
        push!(rows,(x,y,first(source).members[i]...,sample(x,y),sample(x+dx,y+dy)))
    end
    reply=ask(8,rows;head=(2,n,u,v))
    status,wrong,blank,obstruction,blocked=reply[1:5]
    offset=5+blocked
    wrong==6 && blank==2 && status in (1,3,4,8,9,10) &&
        (status==3)==(obstruction>0) && (status==9)==(blocked>0) &&
        length(reply)==offset+(status==1 ? 4*n : 0) || error("Incomplete continuation evidence")
    withheld=Set(alternatives[i].delta for i in view(reply,6:offset))
    blockers=String[r.event for r in target if r.delta in withheld]
    peer=iszero(obstruction) ? nothing : representatives[obstruction].event
    peer_origin=iszero(obstruction) ? nothing : first(representatives[obstruction].members)
    changes=Edit[ntuple(k->reply[j+k],4) for j in offset:4:length(reply)-4]
    game=(;key=(Int(witness.action==6),n,dx,dy),status=2,wrong,blank,value=0,
          agreement=n,changes=Edit[],blockers=String[])
    level=merge(game,(;status,value=Int(status==1),changes,blockers))
    reads=String[witness.start,witness.event]
    for r in Iterators.flatten((source,target))
        append!(reads,(r.start,r.before,r.event))
    end
    providers=isempty(changes) ? String[] : ["level"]
    (;kind="continuation",witness.start,origin=witness.start,witness=witness.event,members,u,v,
      game,level,dispute=false,changes,providers,reads=sort!(unique!(reads)),peer,peer_origin,
      sources=String[r.event for r in source],origins=Point[first(r.members) for r in source],
      target_sources=String[r.event for r in target])
end

function issued_trials(state,frame,command)
    control=questions(state,frame,command)
    haskey(control,:issued) && return control.issued
    current=state.local_sequence
    if isempty(state.source_sequence.rows) || current.event!=state.before || current.action!=command[1]
        return control.trials
    end
    issued=copy(control.trials)
    for witness in current.previous
        source=get(state.source_sequence.rows,witness.role,())
        isempty(source) && continue
        target=NamedTuple[r for r in get(current.rows,witness.role,()) if
            r.action==witness.action && r.u==witness.u && r.v==witness.v]
        push!(issued,continuation_trial(witness,source,target,frame))
    end
    state.cached[command]=merge(control,(;issued))
    issued
end
