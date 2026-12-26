# Executable effects are fitted to a finite, prefix-bounded relation.
# A program can supply a local trial. Independent causality, migration
# and authority to dispatch are deliberately outside this type.
include("RoleReaders.jl")
struct ObservedRole
    pattern::RolePattern
    origins::Vector{Address}
    examples::Vector{RoleExample}
    offsets::Vector{OffsetWord}
    # Names of the minimal read programs. A key can have several names.
    alternatives::Vector{Vector{Symbol}}
    axes::Vector{Symbol}
    reader::Union{Nothing,RoleReader}
    proof::QuotientProof
    labels::Vector{Int}
    classes::Dict{Tuple,Int}
    support::Vector{Vector{Int}}
    conflict::BitSet
    obstruction::Tuple{Int,Int}
    deletions::Vector{Tuple{Int,Int}}
    frontier::Int
    unresolved::Int
end

function preceding_action(index,record,id)
    j=get(index.by_event,record.change.before,0)
    0<j<id ? index.records[j].change.command[1] : 0
end

function append_role_examples!(examples,index,pattern,origin,first_id,cutoff)
    first_id>cutoff && return 0
    tests=0
    sites=bound_sites(pattern,origin)
    for id in first_id:cutoff
        receipt=index.records[id]
        matches,attempts=role_match_cost(receipt.prior,pattern,origin)
        tests+=attempts
        matches || continue
        output=Int[]
        for (j,site) in pairs(sites)
            code=get(receipt.net,site,1)
            push!(output,code==1 ? pattern[j][3] : (code-2)%256)
        end
        push!(examples,RoleExample(id,origin,receipt.change.command,preceding_action(index,receipt,id),output))
    end
    tests
end

function role_examples(index,pattern,origins,cutoff)
    1<=cutoff<=length(index.records) || throw(ArgumentError("invalid training cutoff"))
    examples=RoleExample[]
    for origin in origins
        append_role_examples!(examples,index,pattern,origin,1,cutoff)
    end
    sort!(examples;by=x->(x.id,x.origin))
end

# Immutable receipt order makes the old prefix, including every failed
# visibility test, reusable. Restrictions and restorations create a fresh
# ResponseIndex. No authority, label or applied action is memoized here.
function projection_examples!(work,index,pattern,origins)
    cutoff=length(index.records)
    examples=RoleExample[]
    for origin in origins
        key=(pattern,origin)
        prior=get(index.work.scopes,key,nothing)
        through=isnothing(prior) ? 0 : prior.through
        0<=through<=cutoff || error("Member projection crossed its source boundary")
        rows=isnothing(prior) ? RoleExample[] : through==cutoff ? prior.examples : copy(prior.examples)
        tested=append_role_examples!(rows,index,pattern,origin,through+1,cutoff)
        total=tested+(isnothing(prior) ? 0 : prior.tests)
        work.scopes[key]=MemberProjection(cutoff,total,rows)
        work.queries+=cutoff
        work.executed+=cutoff-through
        work.prior_tests+=total
        work.tested+=tested
        if isnothing(work.expected) || length(pattern)>length(first(work.expected))
            work.expected=key
        end
        append!(examples,rows)
    end
    length(origins)<=1 ? examples : sort!(examples;by=x->(x.id,x.origin))
end

function projection_diagnosis(old,work)
    summary=(;work.queries,work.executed,work.prior_tests,work.tested,bindings=length(work.scopes))
    previous=old.expected
    retained=count(k->haskey(work.scopes,k),keys(old.scopes))
    next=nothing
    if !isnothing(work.expected)
        key=work.expected
        scope=work.scopes[key]
        next=(;pattern=first(key),origin=last(key),scope.through,matched=length(scope.examples))
    end
    outcome=if isnothing(previous)
        nothing
    elseif !haskey(work.scopes,previous)
        (;status=:out_of_scope,avoided=0)
    else
        (;status=:reused,avoided=old.scopes[previous].through)
    end
    (;version=1,summary,outcome,retained,retired=length(old.scopes)-retained,next)
end

function role_query(example)
    a,x,y=example.command
    a==6 ? (1,a,x-example.origin[1],y-example.origin[2]) : (1,a,-1,-1)
end

function role_feature(name,command,origin,word,previous)
    name===:command && return command[1]
    name===:radius && return isempty(word) ? -1 : sum(abs,first(word))
    name===:offsets && return word
    name===:preceding && return previous
    name===:binding && return origin
    error("unregistered or posterior role reading")
end

function role_key(axes,command,origin,word,previous,generated=nothing)
    Tuple(name===:generated ? generated : role_feature(name,command,origin,word,previous) for name in axes)
end

function role_column(name,examples,offsets)
    quotient_codes([role_feature(name,item.command,item.origin,word,item.previous)
        for (item,word) in zip(examples,offsets)])
end

function fit_role(worker,pattern,origins,examples,cutoff;invent=true)
    isempty(examples) && return nothing
    all(x->1<=x.id<=cutoff && x.origin in origins && length(x.answer)==length(pattern),examples) ||
        throw(ArgumentError("post-cutoff or unbound role example"))
    allunique((x.id,x.origin) for x in examples) || throw(ArgumentError("duplicate role evidence"))
    # Multiple events with the same relative question need one native read.
    questions=role_query.(examples)
    codes=quotient_codes(questions)
    words=role_offsets(worker,[role_geometry(pattern)],unique(questions))
    offsets=words[codes]
    labels=quotient_codes([x.answer for x in examples])
    names=Symbol[:command]
    click=any(x->x.command[1]==6,examples)
    click && push!(names,:radius)
    columns=[role_column(name,examples,offsets) for name in names]
    obstruction=quotient_conflict(columns,labels)
    reader=nothing
    if obstruction!=(0,0) && click
        if invent
            reader=grow_role_reader(worker,pattern,questions,labels)
            if !isnothing(reader)
                push!(names,:generated)
                push!(columns,quotient_codes([reader.observed[q[3:4]] for q in questions]))
            end
        end
        push!(names,:offsets)
        push!(columns,role_column(:offsets,examples,offsets))
    end
    # Read a predecessor or preserve the local binding only on a true
    # counterexample to the relative command. Both are knowable at issue.
    if quotient_conflict(columns,labels)!=(0,0)
        for name in (:preceding,:binding)
            push!(names,name)
            push!(columns,role_column(name,examples,offsets))
        end
    end
    full=joint_column(columns,length(labels))
    conflicts=BitSet()
    seen=Dict{Int,Int}()
    for (k,c) in pairs(full)
        get!(seen,c,labels[k])!=labels[k] && push!(conflicts,c)
    end
    failed=BitSet(i for (i,c) in pairs(full) if c in conflicts)
    length(failed)==length(examples) && return nothing
    # Unresolved cells have their own result, never a successful hold.
    purpose=isempty(failed) ? labels :
        quotient_codes([i in failed ? 0 : labels[i] for i in eachindex(labels)])
    search=partition_search(worker,columns,purpose)
    keys=materialize_minima(search)
    isempty(keys) && error("missing sufficient local program")
    # Preserve incomparable definitions. Prefer ones not tied to one
    # location, then fewer fields, then coarser observed images.
    sort!(keys;by=k->(:binding in names[k],length(k),:preceding in names[k],
        maximum(joint_column(columns[k],length(labels))),k))
    key=first(keys)
    axes=names[key]
    selected=columns[key]
    proof=quotient_factor!(worker,selected,purpose)
    proof.witness==(0,0) || error("inconsistent local effect")
    deletions=Tuple{Int,Int}[quotient_conflict(columns[setdiff(key,[j])],purpose) for j in key]
    all(!=((0,0)),deletions) || error("unnecessary role read")
    support=[Int[] for _ in proof.table]
    classes=Dict{Tuple,Int}()
    blocked=BitSet()
    for (i,example) in pairs(examples)
        c=proof.classes[i]
        value=role_key(axes,example.command,example.origin,offsets[i],example.previous,
            relative_read(reader,example.command,example.origin))
        get!(classes,value,c)==c || error("nonfunctional local key")
        push!(support[c],i)
        i in failed && push!(blocked,c)
    end
    ObservedRole(pattern,origins,examples,offsets,[names[k] for k in keys],axes,reader,proof,labels,
        classes,support,blocked,obstruction,deletions,cutoff,length(failed))
end

function fit_role(worker,index,pattern,origins;cutoff=length(index.records))
    sites=sort!(unique(origins))
    examples=role_examples(index,pattern,sites,cutoff)
    fit_role(worker,pattern,sites,examples,cutoff)
end

function role_result(role,origin,command,word,previous;generated=relative_read(role.reader,command,origin))
    key=role_key(role.axes,command,origin,word,previous,generated)
    c=get(role.classes,key,0)
    (c==0 || c in role.conflict) && return nothing
    support=role.support[c]
    # Omission of the command or coordinates from a sufficient program
    # does not authorize an action never seen in its own fibre.
    any(i->role.examples[i].command[1]==command[1],support) || return nothing
    source=role.examples[first(support)]
    answer=source.answer
    targets=Edit[]
    held=Address[]
    for (j,(x,y,prior)) in pairs(role.pattern)
        col=x+origin[1]; row=y+origin[2]
        if prior==answer[j]
            push!(held,(col,row))
        else
            push!(targets,(col,row,prior,answer[j]))
        end
    end
    (;targets,held,answer,group=c,support)
end

function apply_role(worker,role,frame,origin,command;previous=0)
    role_matches(frame,role.pattern,origin) || return nothing
    a,x,y=command
    (1<=a<=5 && x==y==-1 || a==6 && checkbounds(Bool,frame,y+1,x+1)) || return nothing
    query=a==6 ? (1,a,x-origin[1],y-origin[2]) : (1,a,-1,-1)
    word=only(role_offsets(worker,[role_geometry(role.pattern)],[query]))
    if :generated in role.axes
        a==6 || return nothing
        point=query[3:4]
        value=read_role_points(worker,role.pattern,role.reader,[point])[point]
        return role_result(role,origin,command,word,previous;generated=value)
    end
    role_result(role,origin,command,word,previous)
end

# The participating and exact-answer quotients can overlap. Preserve both
# sources of evidence for the same concrete geometry. Restriction to a
# visible value is performed per receipt, never across an unseen frame.
function observed_bindings(index;purposes=(:participation,:endpoint))
    roots=Dict{RolePattern,Dict{Address,Vector{Symbol}}}()
    for purpose in purposes
        partition=index.ports[purpose]
        for group in partition.groups
            length(group)>=2 || continue
            points=sort!(collect(group))
            origin=first(points)
            for id in index.positions[origin]
                record=index.records[id]
                haskey(record.net,origin) || continue
                pattern=role_pattern(points,record.prior)
                locations=get!(Dict{Address,Vector{Symbol}},roots,pattern)
                names=get!(Vector{Symbol},locations,origin)
                purpose in names || push!(names,purpose)
            end
        end
    end
    roots
end

# Retain one action relation for all bindings proven to be translations
# of the same oriented coloured support. An unseen binding must pass a
# complete current visibility test before any action can be offered.
function discover_roles(worker,index)
    roots=observed_bindings(index)
    roles=ObservedRole[]
    for pattern in sort!(collect(keys(roots)))
        origins=sort!(collect(keys(roots[pattern])))
        role=fit_role(worker,index,pattern,origins)
        isnothing(role) || push!(roles,role)
    end
    roles
end

# Invert only observed whole-group actions. A zero-write example can
# license an opponent prediction, never an intervention for a change.
function role_preimages(worker,role,previous,menu)
    prior=last.(role.pattern)
    if :generated in role.axes
        # Invert only the measured relative points. A novel point in a
        # larger predicted fibre has no support for changing the command.
        result=Tuple{Command,OffsetWord}[]
        6 in menu || return result
        points=Address[]
        seen=Set{Address}()
        for (i,e) in pairs(role.examples)
            all(e.answer .!= prior) || continue
            point=role_query(e)[3:4]
            point in seen && continue
            push!(seen,point)
            push!(points,point)
            push!(result,((6,point...),role.offsets[i]))
        end
        readings=read_role_points(worker,role.pattern,role.reader,points)
        all(p->readings[p]==role.reader.observed[p],points) || error("Reader no longer binds")
        return result
    end
    words=OffsetWord[]
    ordinary=Set{Command}()
    for (i,row) in pairs(role.examples)
        a=row.command[1]
        a in menu && all(row.answer .!= prior) || continue
        if a==6
            push!(words,role.offsets[i])
        else
            push!(ordinary,row.command)
        end
    end
    unique!(words)
    inverses=inverse_offsets(worker,role_geometry(role.pattern),words)
    # Several candidate positions can belong to the same tied fibre.
    # The caller still checks screen visibility, menu and prior authority.
    result=Tuple{Command,OffsetWord}[(key,Address[]) for key in sort!(collect(ordinary))]
    for (word,inverse) in zip(words,inverses)
        for (x,y) in inverse.points
            push!(result,((6,x,y),word))
        end
    end
    result
end
