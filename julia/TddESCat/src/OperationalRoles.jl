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
    scope_deletions::Vector{Vector{NTuple{5,Int}}}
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

const ROLE_AXES=(:command,:radius,:generated,:offsets,:preceding,:binding)

# Send each distinct pre-action point once. Rows preserve the original
# evidence order and bind only to the supplied relative questions.
function role_rows(pattern,origins,examples,cutoff;exposure=nothing)
    all(x->1<=x.id<=cutoff && (x.origin in origins || x.origin==exposure) && length(x.answer)==length(pattern) &&
        0<=x.previous<=7,examples) || throw(ArgumentError("post-cutoff or unbound role example"))
    allunique((x.id,x.origin) for x in examples) || throw(ArgumentError("duplicate role evidence"))
    labels=quotient_codes([x.answer for x in examples])
    questions=role_query.(examples)
    unique_questions=unique(questions)
    all(q->q[2] in 1:6,unique_questions) || throw(ArgumentError("not an ordinary command"))
    codes=quotient_codes(questions)
    bindings=Dict{Address,Int}()
    for e in examples
        get!(bindings,e.origin,length(bindings)+1)
    end
    (;pattern,origins,examples,cutoff,labels,questions,unique_questions,codes,bindings)
end

function send_role_rows(request,table)
    (;pattern,examples,labels,unique_questions,codes,bindings)=table
    send_role_group(request,role_geometry(pattern))
    println(request,join(Iterators.flatten(q[2:4] for q in unique_questions),' '))
    println(request,join(Iterators.flatten((codes[i],e.previous,bindings[e.origin],labels[i])
        for (i,e) in pairs(examples)),' '))
end

function checked_role_plan(fields,table,invent)
    (;labels,pattern,questions,unique_questions,codes)=table
    fields==[0] && return nothing
    length(fields)>=6 && fields[1]==1 || error("missing role response")
    obstruction=(fields[2],fields[3])
    n=length(labels)
    obstruction==(0,0) || (1<=obstruction[1]<obstruction[2]<=n &&
        labels[obstruction[1]]!=labels[obstruction[2]]) || error("invalid role obstruction")
    count=fields[4]
    0<=count<n && 5+count<=length(fields) || error("bad unresolved scope")
    failed=BitSet(fields[5:4+count])
    length(failed)==count && all(i->i in 1:n,failed) || error("unaligned unresolved scope")
    at=5+count
    size=fields[at]
    size>=0 && at+size<length(fields) || error("incomplete role policy")
    size==0 || (invent && obstruction!=(0,0)) || error("unsolicited generated role reader")
    reader=size==0 ? nothing : checked_role_reader(fields[at+1:at+size],questions,labels)
    words,at=checked_role_words(fields,at+size+1,[role_geometry(pattern)],unique_questions)
    offsets=words[codes]
    nkeys=fields[at]
    at+=1
    1<=nkeys<=64 || error("invalid role basis")
    alternatives=Vector{Symbol}[]
    for _ in 1:nkeys
        width=fields[at]
        at+=1
        0<=width<=length(ROLE_AXES) && at+width<=length(fields)+1 || error("invalid role arity")
        key=fields[at:at+width-1]
        issorted(key) && allunique(key) && all(i->i in eachindex(ROLE_AXES),key) &&
            (!(3 in key) || !isnothing(reader)) || error("foreign reader in role")
        push!(alternatives,Symbol[ROLE_AXES[i] for i in key])
        at+=width
    end
    axes=first(alternatives)
    last=at+2length(axes)-1
    extra=isempty(failed) ? 0 : 5sum(length,alternatives)
    allunique(alternatives) && last+extra==length(fields) || error("unbound role proof")
    deletions=Tuple{Int,Int}[(fields[i],fields[i+1]) for i in at:2:last]
    scope_deletions=Vector{NTuple{5,Int}}[]
    if !isempty(failed)
        at=last+1
        readings=Dict{Int,Tuple}()
        function input(i)
            get!(readings,i) do
                e=table.examples[i]
                role_key(ROLE_AXES,e.command,e.origin,offsets[i],e.previous,relative_read(reader,e.command,e.origin))
            end
        end
        for family in alternatives
            positions=Int[findfirst(==(name),ROLE_AXES) for name in family]
            evidence=NTuple{5,Int}[]
            for selected in positions
                a,b,x,y,z=ntuple(k->fields[at+k-1],5)
                at+=5
                differs(i,j)=all(k->(input(i)[k]!=input(j)[k])==(k==selected),positions)
                if (a,b)!=(0,0)
                    1<=a<b<=n && a ∉ failed && b ∉ failed && labels[a]!=labels[b] && differs(a,b) ||
                        error("unproven known role separation")
                end
                if (x,y,z)!=(0,0,0)
                    all(i->1<=i<=n,(x,y,z)) && x ∉ failed && y in failed && z in failed && differs(x,y) &&
                        input(y)==input(z) && labels[y]!=labels[z] || error("unproven role boundary")
                end
                (a>0 || x>0) || error("empty role separation")
                push!(evidence,(a,b,x,y,z))
            end
            push!(scope_deletions,evidence)
        end
    end
    (;obstruction,failed,reader,offsets,alternatives,axes,deletions,scope_deletions)
end

function fit_role(worker,pattern,origins,examples,cutoff;invent=true)
    isempty(examples) && return nothing
    table=role_rows(pattern,origins,examples,cutoff)
    request=IOBuffer()
    println(request,length(examples))
    println(request,length(table.unique_questions),' ',Int(invent))
    send_role_rows(request,table)
    fields=action_exchange(worker,request,"fit_role")
    plan=checked_role_plan(fields,table,invent)
    isnothing(plan) ? nothing : materialize_role(worker,table,plan)
end

function materialize_role(worker,table,plan)
    (;pattern,origins,examples,cutoff,labels)=table
    (;obstruction,failed,reader,offsets,alternatives,axes,deletions)=plan
    # Rebind only the selected observed image. No local search or ranking.
    purpose=isempty(failed) ? labels :
        quotient_codes([i in failed ? 0 : labels[i] for i in eachindex(labels)])
    keys=Tuple[role_key(axes,e.command,e.origin,offsets[i],e.previous,
        relative_read(reader,e.command,e.origin)) for (i,e) in pairs(examples)]
    for (j,(a,b)) in pairs(deletions)
        1<=a<b<=length(keys) && purpose[a]!=purpose[b] &&
            all(k->(keys[a][k]!=keys[b][k])==(k==j),eachindex(axes)) || error("invalid role deletion")
    end
    proof=quotient_factor!(worker,[quotient_codes(keys)],purpose)
    proof.witness==(0,0) || error("inconsistent local effect")
    support=[Int[] for _ in proof.table]
    classes=Dict{Tuple,Int}()
    blocked=BitSet()
    for (i,value) in pairs(keys)
        c=proof.classes[i]
        get!(classes,value,c)==c || error("nonfunctional local key")
        push!(support[c],i)
        i in failed && push!(blocked,c)
    end
    ObservedRole(pattern,origins,examples,offsets,alternatives,axes,reader,proof,labels,
        classes,support,blocked,obstruction,deletions,plan.scope_deletions,cutoff,length(failed))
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

# A goal is a total postcondition over the bound members. Identity has
# meaning here but never becomes a write to the image.
function role_goals(role,origin,result)
    isempty(result.held) && return result.targets
    Edit[(origin[1]+x,origin[2]+y,prior,result.answer[j])
        for (j,(x,y,prior)) in pairs(role.pattern)]
end

function apply_role(worker,role,frame,origin,command;previous=0)
    role_matches(frame,role.pattern,origin) || return nothing
    a,x,y=command
    (1<=a<=5 && x==y==-1 || a==6 && checkbounds(Bool,frame,y+1,x+1)) || return nothing
    query=a==6 ? (1,a,x-origin[1],y-origin[2]) : (1,a,-1,-1)
    word=only(role_offsets(worker,[role_geometry(role.pattern)],[query]))
    if !isnothing(role.reader)
        a==6 || return nothing
        point=query[3:4]
        verdict=read_role_points(worker,role.pattern,role.reader,[point])[point]
        verdict.code>0 || return nothing
        result=role_result(role,origin,command,word,previous;generated=verdict.word)
        isnothing(result) && return nothing
        role.labels[first(result.support)]==verdict.code &&
            agreement_on_role(role,origin,command,word,previous,result.answer;generated=verdict.word) || return nothing
        return result
    end
    result=role_result(role,origin,command,word,previous)
    !isnothing(result) && agreement_on_role(role,origin,command,word,previous,result.answer) ? result : nothing
end

# Ordered process, participation and endpoint classes can overlap.
# Preserve each purpose for the same concrete geometry. Restriction to a
# visible value is performed per receipt, never across an unseen frame.
function observed_bindings(index;purposes=ResponsePurposes)
    roots=Dict{RolePattern,Dict{Address,Vector{Symbol}}}()
    for purpose in purposes
        partition=index.ports[purpose]
        for group in partition.groups
            length(group)>=2 || continue
            points=sort!(collect(group))
            origin=first(points)
            for id in index.positions[origin]
                record=index.records[id]
                haskey(response_sources(record,purpose),origin) || continue
                pattern=role_pattern(points,record.prior)
                locations=get!(Dict{Address,Vector{Symbol}},roots,pattern)
                names=get!(Vector{Symbol},locations,origin)
                purpose in names || push!(names,purpose)
            end
        end
    end
    roots
end

# The rows for each projection refer to the frozen (event, origin) atoms.
# A recovered process has no endpoint witness. An ordered witness is never
# converted into a permission to write any of its intermediate colours.
function role_membership(index,role)
    results=NamedTuple[]
    for origin in role.origins
        sites=bound_sites(role.pattern,origin)
        sources=NamedTuple[]
        for purpose in ResponsePurposes
            partition=index.ports[purpose]
            owner=get(partition.owner,origin,0)
            owner>0 && length(partition.groups[owner])==length(sites) &&
                all(s->get(partition.owner,s,0)==owner,sites) || continue
            rows=Int[i for (i,e) in pairs(role.examples) if e.origin==origin &&
                haskey(response_sources(index.records[e.id],purpose),origin)]
            isempty(rows) || push!(sources,(;purpose=string(purpose),rows))
        end
        isempty(sources) && error("No surviving member source")
        push!(results,(;origin,sources))
    end
    results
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

# A single menu and history cut governs every projected member group.
# Do not filter unpromising roles or supply an inverse list to the kernel.
function bound_role_request(worker,tables,jobs,frame,menu,previous)
    request=IOBuffer()
    println(request,length(jobs))
    println(request,"-1 1")
    println(request,join((size(frame,2),size(frame,1),previous,(Int(a in menu) for a in 1:6)...),' '))
    for (table,job) in zip(tables,jobs)
        prior=last.(table.pattern)
        position=findfirst(x->x.answer==prior,table.examples)
        hold=isnothing(position) ? 0 : table.labels[position]
        println(request,length(table.examples),' ',length(table.unique_questions),' ',hold)
        send_role_rows(request,table)
        # Preserve the id for fitting. A negative tag distinguishes actual
        # measurements at the destination from a structural source.
        sign=job.basis===:translated ? -1 : 1
        send_role_group(request,[(o...,sign*get(table.bindings,o,0)) for o in job.locations])
    end
    return action_exchange(worker,request,"fit_role")
end

function agreement_on_role(role,origin,command,word,previous,answer;
                           generated=relative_read(role.reader,command,origin))
    # This is a check on a returned or already proposed command. Unknown
    # and disputed fibres cannot serve as a verified negative witness.
    for axes in role.alternatives
        axes==role.axes && continue
        key=role_key(axes,command,origin,word,previous,generated)
        observed=false
        for (i,e) in pairs(role.examples)
            role_key(axes,e.command,e.origin,role.offsets[i],e.previous,
                relative_read(role.reader,e.command,e.origin))==key || continue
            e.answer==answer && role.proof.classes[i] ∉ role.conflict || return false
            observed=true
        end
        observed || return false
    end
    true
end
