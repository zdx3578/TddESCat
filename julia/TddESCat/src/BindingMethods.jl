"""Induce a scoped binding reader from paid, typed projection collisions.

A binding here means that an exact command was recorded at a public input.
It never grants authority to repeat it. The history cell is an independent
restriction applied after the learned lookup. All state is reconstructed
from the same frozen checkpoint and the next unpaid problem.
"""
mutable struct BindingMethodState
    processed::Int
    epochs::Dict{Symbol,NamedTuple}
    withdrawn::Set{String}
    index::Dict{Tuple,Dict{NTuple{3,Int},Vector{Int}}}
    indexed::Int
end
BindingMethodState()=BindingMethodState(0,Dict(),Set(),Dict(),0)

# A typed path can be recovered from different tasks without copying a
# coordinate, frame, goal, game name or training event into the program.
binding_columns()=(:context,:point)
binding_fields(context,key)=(;id=first(key),context,point=key[2:3])
binding_op(column)=(;op=:join_equal,left=column,right=column,
    input=column==:context ? :public_context : :command_parameters,restore=:witness)
function binding_key(op,row)
    op==binding_op(op.left) && op.left in binding_columns() || error("Invalid binding expression")
    value=getproperty(row,op.left)
    (op.input==:public_context ? value isa String : value isa NTuple{2,Int}) ||
        error("Ill-typed binding input")
    return value
end

# The first projection is deliberately limited to the command identifier.
# Each negative row must have a private separating field. Solve the exact
# minimum over available typed columns, including tied solutions.
function binding_repair(task)
    changes=[[k for k in binding_columns() if getproperty(task.fact,k)!=getproperty(row,k)]
        for row in task.probes if row.id==task.fact.id && row!=task.fact]
    isempty(changes) && return (;status=:no_conflict,solutions=NamedTuple[])
    any(isempty,changes) && return (;status=:unobservable,solutions=NamedTuple[])
    cols=binding_columns()
    choices=NamedTuple[]
    for n in 1:length(cols)
        for m in 1:(1<<length(cols))-1
            count_ones(m)==n || continue
            fields=[c for (i,c) in pairs(cols) if !iszero(m & (1<<(i-1)))]
            all(r->!isdisjoint(r,fields),changes) || continue
            deletion=[(;field=f,row=findfirst(r->intersect(r,fields)==[f],changes)) for f in fields]
            push!(choices,(;fields,deletion))
        end
        isempty(choices) || break
    end
    return (;status=length(choices)==1 ? :separated : :needs_distinction,solutions=choices)
end

function binding_comparison(task,program)
    # Freeze four independent answers before scoring any of them.
    function execute(ops,order)
        answers=fill(false,length(task.probes))
        work=0
        for i in order
            p=task.probes[i]
            work+=1
            same=task.fact.id==p.id
            for op in ops
                same || break
                work+=1
                same=binding_key(op,task.fact)==binding_key(op,p)
            end
            answers[i]=same
        end
        return (;answers,work)
    end
    ids=eachindex(task.probes)
    cold=execute((),ids)
    order=execute((),reverse(ids))
    # Common subexpression reuse, with no access to the new columns.
    cache=Dict{Int,Bool}()
    reused=[get!(() -> task.fact.id==p.id,cache,p.id) for p in task.probes]
    reuse=(answers=reused,work=length(cache))
    generated=execute(program,ids)
    expected=[p==task.fact for p in task.probes]
    return (;cold,order,reuse,generated,expected,new_solution=generated.answers==expected &&
        all(x->x.answers!=expected,(cold,order,reuse)),lost=any(i->cold.answers[i]==expected[i] &&
        generated.answers[i]!=expected[i],ids))
end

function binding_task(agenda,i)
    r=agenda.samples[i]
    event=relation_ref(r)
    before=r.effects.before_id
    key=action_key(r.effects.action)
    fact=binding_fields(r.context,key)
    probes=[fact,binding_fields(r.next_context,key)]
    refs=[before,event]
    # Only a previously issued command at this same public input can
    # provide a parameter contrast. Never fabricate a nearby click.
    if r.coverage_previous>0
        prior=agenda.samples[r.coverage_previous]
        other=action_key(prior.effects.action)
        if prior.context==r.context && first(key)==first(other) && key!=other
            push!(probes,binding_fields(r.context,other))
            push!(refs,prior.effects.before_id)
        end
    end
    usable=!r.advanced && r.state=="NOT_FINISHED" && first(key)!=7
    return (;event,refs,usable,fact,probes)
end

function new_binding_epoch(column,parent=nothing)
    return (;column,parent,sources=String[],reads=String[],groups=String[],program=nothing,
        status=:induction,definition=nothing)
end

function withdraw_binding!(memory,epoch,reason)
    cause=(;epoch.column,epoch.definition,epoch.sources,reason)
    ref=semantic_hash(parse_json(JSON.json(cause)))
    push!(memory.withdrawn,ref)
    memory.epochs[epoch.column]=new_binding_epoch(epoch.column,ref)
    empty!(memory.index)
    memory.indexed=0
    return (;cause...,id=ref)
end

function study_binding!(memory,task,groups,invalid)
    # The eligible tasks and their roles are fixed from the prefix and
    # types before inspecting whether the new public inputs differ.
    staged=[c for (j,c) in pairs(binding_columns()) if j<length(task.probes) &&
        length(get(memory.epochs,c,new_binding_epoch(c)).sources)>=2]
    repair=binding_repair(task)
    missing=[r for r in task.refs if isnothing(get(groups,r,nothing))]
    ancestors=sort!(unique(String[groups[r] for r in task.refs if r ∉ missing]))
    basis=(;task.event,task.refs,ancestors,missing,repair)
    task.usable && isdisjoint(task.refs,invalid) || return merge(basis,(status=:out_of_scope,))
    isempty(missing) || return merge(basis,(status=:missing_origin,))
    fields=repair.status==:separated ? only(repair.solutions).fields : Symbol[]
    isempty(fields) && isempty(staged) && return merge(basis,(status=repair.status,))
    # The same higher-order join template is fitted independently to
    # each necessary type. Never borrow a validation between types.
    steps=NamedTuple[]
    for column in union(staged,fields)
        epoch=get!(() -> new_binding_epoch(column),memory.epochs,column)
        if !isdisjoint(epoch.groups,ancestors) || !isdisjoint(epoch.reads,task.refs)
            push!(steps,(;column,status=:shared_ancestor))
            continue
        end
        n=length(epoch.sources)
        phase=n<2 ? :induction : n==2 ? :selection : n==3 ? :holdout : :ordinary
        program=n<2 ? [binding_op(column)] : epoch.program
        # Use the private witness and the original positive. The complete
        # command is checked again after independently qualified joins.
        contrast=if n<2
            witness=only(d for d in only(repair.solutions).deletion if d.field==column)
            negatives=[p for p in task.probes if p.id==task.fact.id && p!=task.fact]
            negatives[witness.row]
        else
            task.probes[1+findfirst(==(column),binding_columns())]
        end
        example=merge(task,(probes=[task.fact,contrast],))
        result=binding_comparison(example,program)
        if result.generated.answers!=result.expected || result.lost
            withdrawal=withdraw_binding!(memory,epoch,(;task.event,phase))
            push!(steps,(;column,status=:withdrawn,phase,result,withdrawal))
            continue
        end
        if n==3 && !result.new_solution
            # No extension credit on a retained-only holdout. Never reuse
            # its ancestors as another validation.
            epoch=merge(epoch,(reads=union(epoch.reads,task.refs),groups=sort!(union(epoch.groups,ancestors))))
            memory.epochs[column]=epoch
            push!(steps,(;column,phase,result,status=:retained_only,epoch.definition))
            continue
        elseif n<4
            sources=[epoch.sources;task.event]
            reads=union(epoch.reads,task.refs)
            used=sort!(union(epoch.groups,ancestors))
            status=(:induction,:generated,:selected,:certified)[n+1]
            definition=n==0 ? nothing : n==1 ? semantic_hash(parse_json(JSON.json((;program,sources,epoch.parent)))) : epoch.definition
            epoch=(;column,epoch.parent,sources,reads,groups=used,program=n==0 ? nothing : program,status,definition)
            memory.epochs[column]=epoch
        end
        push!(steps,(;column,phase,result,epoch.status,epoch.definition))
    end
    return merge(basis,(status=:compared,steps))
end

function binding_probe_index!(memory,agenda,groups,invalid,obs)
    withdrawals=NamedTuple[]
    for c in binding_columns()
        epoch=get(memory.epochs,c,nothing)
        isnothing(epoch) && continue
        causes=filter(r->r in invalid,epoch.reads)
        isempty(causes) || push!(withdrawals,withdraw_binding!(memory,epoch,(;causes)))
    end
    trials=NamedTuple[]
    for i in memory.processed+1:length(agenda.samples)
        push!(trials,study_binding!(memory,binding_task(agenda,i),groups,invalid))
        memory.processed=i
    end
    epochs=[memory.epochs[c] for c in binding_columns() if haskey(memory.epochs,c)]
    qualified=[e for e in epochs if e.status==:certified]
    ops=reduce(vcat,(e.program for e in qualified);init=NamedTuple[])
    # Restrict the executable domain before using any generated result.
    # A missing parameter program never turns a kind into a concrete click.
    scope=any(e->e.column==:context,qualified)
    parameters=any(e->e.column==:point,qualified)
    eligible(key)=key[2:3]==(-1,-1) ? scope : parameters
    index=Dict{NTuple{3,Int},Vector{Int}}()
    work=0
    if scope || parameters
        # Reopen the index if the constructor learned a new parameter.
        if any(t->any(s->get(s,:phase,nothing)==:holdout && s.status==:certified,get(t,:steps,())),trials)
            empty!(memory.index)
            memory.indexed=0
        end
        for j in memory.indexed+1:length(agenda.samples)
            r=agenda.samples[j]
            key=action_key(r.effects.action)
            eligible(key) || continue
            f=binding_fields(r.context,key)
            # Without a learned context key the original public context
            # remains a mandatory partition. Only the parameter join is new.
            k=(scope ? binding_key(first(ops),f) : r.context,)
            table=get!(Dict{NTuple{3,Int},Vector{Int}},memory.index,k)
            args=parameters ? binding_key(only(o for o in ops if o.left==:point),f) : (-1,-1)
            push!(get!(Vector{Int},table,(f.id,args...)),j)
            work+=1
        end
        memory.indexed=length(agenda.samples)
        context=relation_context(obs)
        key=(scope ? binding_key(first(ops),binding_fields(context,(0,-1,-1))) : context,)
        history=relation_history_key(agenda,context,agenda.previous)
        for (k,ids) in get(memory.index,key,())
            hits=filter(ids) do j
                work+=1
                r=agenda.samples[j]
                relation_history_key(agenda,context,r.coverage_previous)==history
            end
            isempty(hits) || (index[k]=hits)
        end
    end
    matches=[(;key,events=relation_ref.(agenda.samples[index[key]])) for key in sort!(collect(keys(index)))]
    audit=(;version=2,trials,withdrawals,epochs,matches,work,scope,parameters,
        consumer=scope || parameters ? :frontier_coverage : nothing)
    return (;index,audit)
end

function binding_coverage(lookup,existing)
    isnothing(lookup) && return existing
    (;scope,parameters)=lookup.audit
    scope || parameters || return existing
    (scope && parameters || isnothing(existing)) && return lookup.index
    fallback=Dict(k=>v for (k,v) in existing if !(k[2:3]==(-1,-1) ? scope : parameters))
    return merge(lookup.index,fallback)
end
