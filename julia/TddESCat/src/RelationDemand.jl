# Pull one proof through the existing RelationExecution DAG. Compilation
# checks all ports; only a visited branch receives a producer position.
# Internal Dict positions are host-local and never serialized for replay.
const PULL_KINDS=("Atom","Project","Rename","SelectEqual","Union","Join","CountDistinct")
const PULL_STOP=:exhausted
const PULL_PAUSE=:slice

mutable struct PullPosition
    index::Int
    pattern::Tuple
    child::Union{Nothing,PullPosition}
    right::Union{Nothing,PullPosition}
    parent_row::Union{Nothing,NamedTuple}
    branch::Int
    mode::Symbol
    scan::Any
    cursor::Any
    done::Bool
    repeated::Bool
end
PullPosition(i,p,repeated=false)=PullPosition(i,p,nothing,nothing,nothing,1,:init,nothing,nothing,false,repeated)

# A repeatedly rebound join input consumes each previously unseen row at
# most once per binding layout. Never create an index by sorting a cold
# table up front. The activation retains only entries already paid for.
mutable struct PullGroups
    rows::Dict{Tuple,Vector{Pair{Tuple,String}}}
    cursor::Union{Nothing,Int}
    done::Bool
end
PullGroups()=PullGroups(Dict(),nothing,false)

# A finite aggregate needs evidence for the declared domain as well as
# the contributing relation. One demanded group owns the distinct set.
# A count has a global precondition, including for a single requested
# key. Push it back through projections and through the one join operand
# supplying the key. This over-approximates possible groups. If even that
# set is inside the declared domain we never need the unbound join.
function count_key_source(run,i,columns;upper)
    node=run.nodes[i]
    if node.kind in ("Project","Rename")
        mapped=Tuple(node.layout["columns"][j+1] for j in columns)
        return count_key_source(run,only(node.inputs),mapped;upper)
    elseif upper && node.kind=="SelectEqual"
        return count_key_source(run,only(node.inputs),columns;upper)
    elseif upper && node.kind=="Join"
        mapped=Tuple(node.layout["output"][j+1] for j in columns)
        left,right=node.inputs
        n=length(run.nodes[left].header)
        all(x->x<n,mapped) && return count_key_source(run,left,mapped;upper)
        all(x->x>=n,mapped) && return count_key_source(run,right,Tuple(x-n for x in mapped);upper)
    end
    return (;i,columns)
end

# A host fact about two tables produced by one component construction.
# It is not inferred from atom names, coincident values or an old answer.
# Record only these two immutable table identities and their mutation ages.
const COMPONENT_KEY_VERSION=1
const COMPONENT_KEY_PROOFS=Base.ScopedValues.ScopedValue(false)

function component_key_protocol(session,frozen)
    version=get(session,"component_key_version",0)
    version===0 && return false
    version===COMPONENT_KEY_VERSION && !frozen && get(session,"member_revision_version",0)===1 ||
        error("Unsupported component inclusion contract")
    return true
end

struct ComponentKeyProof
    edges::RelationTable
    colors::RelationTable
    before_edges::UInt
    before_colors::UInt
end

function remember_component_keys!(e,edges,colors)
    ages=pull_epoch(edges.rows),pull_epoch(colors.rows)
    any(isnothing,ages) && return false
    store=get!(e.count_workspace,:component_keys) do
        (;facts=ComponentKeyProof[])
    end
    push!(store.facts,ComponentKeyProof(edges,colors,ages...))
    return true
end

function project_component_keys!(probe,e)
    registry=get(e.count_workspace,:component_keys,nothing)
    isnothing(registry) && return
    for fact in registry.facts
        all(table->any(t->t===table,values(probe.atoms)),(fact.edges,fact.colors)) || continue
        # Never reissue a stamp from mutable rows during a trial.
        store=get!(probe.count_workspace,:component_keys) do
            (;facts=ComponentKeyProof[])
        end
        push!(store.facts,fact)
    end
    return nothing
end

function component_keys_cover(job,upper,domain)
    registry=get(job.evaluation.count_workspace,:component_keys,nothing)
    isnothing(registry) && return false
    isempty(job.run.withdrawn) && isempty(job.evaluation.withdrawn) || return false
    upper.columns in ((0,),(1,)) && domain.columns==(0,) || return false
    a,b=job.run.nodes[upper.i],job.run.nodes[domain.i]
    a.kind==b.kind=="Atom" || return false
    first=job.stamps[a.layout["name"]]
    second=job.stamps[b.layout["name"]]
    for fact in registry.facts
        first.table===fact.edges && second.table===fact.colors || continue
        fact.edges.scope==fact.colors.scope==job.evaluation.scope || continue
        first.epoch==fact.before_edges && second.epoch==fact.before_colors || continue
        first.header==(BEFORE_ROLE_COLUMN,BEFORE_ROLE_COLUMN) &&
            second.header==(BEFORE_ROLE_COLUMN,BEFORE_COLOR_COLUMN) || continue
        return true
    end
    return false
end

mutable struct PullCountDomain
    upper::NamedTuple
    keys::Set{Tuple}
    read::Union{Nothing,PullPosition}
    probe::Union{Nothing,PullPosition}
    target::Union{Nothing,Tuple}
    bound::Union{Nothing,NamedTuple}
    phase::Symbol
end

function pull_domain_pos!(job,index,pattern=nothing)
    range=isnothing(pattern) ? ntuple(_->nothing,length(job.run.nodes[index].header)) : pattern
    job.work.positions+=1
    return PullPosition(index,range)
end

function pull_count_domain(job,node,group)
    input,domain=node.inputs
    upper=count_key_source(job.run,input,Tuple(node.layout["groups"]);upper=true)
    keys=count_key_source(job.run,domain,Tuple(0:length(node.header)-2);upper=false)
    a,b=job.run.nodes[upper.i],job.run.nodes[keys.i]
    if upper.columns==keys.columns && (upper.i==keys.i ||
            a.kind==b.kind=="Atom" && a.layout["name"]==b.layout["name"] && a.header==b.header)
        return PullCountDomain(upper,Set{Tuple}(),nothing,nothing,nothing,nothing,:included)
    end
    if COMPONENT_KEY_PROOFS[] && component_keys_cover(job,upper,keys)
        # Only inclusion is discharged. The requested group must still
        # be witnessed (or refuted) by its own authorized domain producer.
        job.work.counts.inclusions+=1
        return PullCountDomain(upper,Set{Tuple}(),nothing,nothing,nothing,nothing,:included)
    end
    target=all(!isnothing,group) ? group : nothing
    return PullCountDomain(upper,Set{Tuple}(),pull_domain_pos!(job,domain),nothing,target,nothing,:domain)
end

function validate_pull_domain!(job,node,d)
    paid=job.work.counts
    while d.phase!==:included
        if !isnothing(d.probe)
            item=next_pull!(job,d.probe)
            item===PULL_PAUSE && return PULL_PAUSE
            item===PULL_STOP || error("Count input escaped its declared group domain")
            d.probe=nothing
            continue
        end
        item=next_pull!(job,d.read)
        item===PULL_PAUSE && return PULL_PAUSE
        if item===PULL_STOP
            if d.phase===:domain
                d.phase=:input
                d.read=pull_domain_pos!(job,d.upper.i)
            else
                d.phase=:included
                d.read=nothing
                empty!(d.keys)
            end
            continue
        end
        if d.phase===:domain
            push!(d.keys,item.key)
            isnothing(d.bound) && item.key==d.target && (d.bound=item)
            paid.domain_rows+=1
        else
            key=Tuple(item.key[k+1] for k in d.upper.columns)
            paid.key_rows+=1
            key in d.keys && continue
            # A filter may have eliminated this upper-bound key.
            # Test the exact input producer only for this missing key.
            d.upper.i==first(node.inputs) && error("Count input escaped its declared group domain")
            push!(d.keys,key)
            paid.rechecks+=1
            d.probe=bind_count_group(job,node,(;key),true)
        end
    end
    return nothing
end


mutable struct PullCountState
    names::Vector{String}
    domain::Union{Nothing,PullCountDomain}
    coverage::Union{Nothing,NamedTuple}
    completion::Union{Nothing,String}
    groups::Set{Tuple}
    members::Dict{Tuple,String}
end

mutable struct PullCountWork
    domain_rows::Int
    key_rows::Int
    rechecks::Int
    domains::Int
    duplicates::Int
    inputs::Int
    distinct::Int
    exceeded::Int
    outputs::Int
    open::Int
    inclusions::Int
    certificates::Vector{String}
end
PullCountWork()=PullCountWork(0,0,0,0,0,0,0,0,0,0,0,String[])
function pull_count_cost(c)
    counts=(;c.domain_rows,c.key_rows,c.rechecks,c.domains,c.duplicates,c.inputs,c.distinct,c.exceeded,c.outputs,c.open)
    return c.inclusions==0 ? counts : (;counts...,c.inclusions)
end

mutable struct PullCost
    positions::Int
    probes::Int
    examined::Int
    lookups::Int
    postings::Int
    pairs::Int
    grouped::Int
    reused::Int
    produced::Int
    closure_rows::Int
    waits::Int
    deliveries::Int
    first::Union{Nothing,NamedTuple}
    counts::Union{Nothing,PullCountWork}
end
PullCost()=PullCost(1,0,0,0,0,0,0,0,0,0,0,0,nothing,nothing)
function pull_cost(c::PullCost)
    base=(;c.positions,c.probes,c.examined,c.lookups,c.postings,c.pairs,
        c.grouped,c.reused,c.produced,c.closure_rows,c.waits,c.deliveries,c.first)
    return isnothing(c.counts) ? base : merge(base,(counts=pull_count_cost(c.counts),))
end

mutable struct RelationDemand
    evaluation::RelationEvaluation
    run::RelationExecution
    handler::VerifiedRowHandler
    condition::NamedTuple
    stamps::Dict{String,NamedTuple}
    context::NamedTuple
    program::Union{Nothing,NamedTuple}
    account::ComputationClaims
    root::PullPosition
    groups::Dict{Tuple{String,Tuple},PullGroups}
    summary::HandlerAccumulator
    memo::Dict{String,Union{Nothing,String}}
    work::PullCost
    remaining::Int
    coverage::Union{Nothing,NamedTuple}
    suspension::Union{Nothing,NamedTuple}
    result::Union{Nothing,NamedTuple}
    consumer::Union{Nothing,String}
    invalid::Bool
end

function check_pull_node(run,node)
    kind=node.kind
    kind in PULL_KINDS || return false
    desc=node.layout
    if kind=="Atom"
        isempty(node.inputs) || error("Atom with relation inputs")
        return true
    end
    headers=[run.nodes[i].header for i in node.inputs]
    input=first(headers)
    if kind=="Join"
        length(headers)==2 && joined_columns(input,headers[2],desc["shared"],desc["output"],desc["distinct"])==node.header ||
            error("Invalid join interface")
    elseif kind=="CountDistinct"
        length(headers)==2 && distinct_count_columns(input,headers[2],desc["groups"],desc["distinct"])==node.header ||
            error("Invalid count interface")
    elseif kind=="Union"
        all(==(node.header),headers) || error("Incompatible union")
    elseif kind=="SelectEqual"
        l=desc["left"]+1
        r=get(desc,"right",nothing)
        length(headers)==1 && input==node.header && checkbounds(Bool,input,l) &&
            (isnothing(r) ? relation_value(input[l][1],desc["value"]) :
                checkbounds(Bool,input,r+1) && input[r+1]==input[l]) || error("Invalid selection")
    else
        cols=desc["columns"].+1
        length(headers)==1 && allunique(cols) && all(i->checkbounds(Bool,input,i),cols) &&
            input[cols]==node.header && (kind!="Rename" || length(input)==length(cols)) ||
            error("Invalid projection")
    end
    return true
end

# Dict mutation epochs are a supplemental rejection guard, not a durable
# row address. Without them a host cannot issue resumable dictionary reads.
pull_epoch(d::Dict)=hasfield(typeof(d),:age) ? getfield(d,:age) : nothing
pull_cut_epoch(e)=hasfield(typeof(e.withdrawn),:dict) ? pull_epoch(getfield(e.withdrawn,:dict)) : nothing

function pull_versions(e)
    get!(e.count_workspace,:demand_versions) do
        (;epoch=Ref(pull_cut_epoch(e)),counts=Dict{String,Int}())
    end
end

function atom_cut_name(e,id)
    p=get(e.witnesses,id,nothing)
    isnothing(p) && return nothing
    p["kind"] in ("atom","finite_domain") || return nothing
    detail=p["detail"]
    detail isa AbstractVector && !isempty(detail) && first(detail) isa String || return nothing
    return first(detail)
end

# Scope a cut by the atom named in its public witness. Unclassifiable
# parents (e.g. an entire event) conservatively wake every subscribed atom.
function retire_demand_inputs!(e,refs)
    versions=pull_versions(e)
    names=Set{String}()
    for id in refs
        name=atom_cut_name(e,id)
        if isnothing(name)
            union!(names,keys(versions.counts))
            break
        end
        haskey(versions.counts,name) && push!(names,name)
    end
    versions.epoch[]=pull_cut_epoch(e)
    for name in names
        versions.counts[name]+=1
    end
    return [(;kind=:range,space=((:demand_completion,name),scope_identity(e.scope)...),values=nothing)
        for name in sort!(collect(names))]
end

# Release only an explicit cut made on this host. A release changes
# reachable rows even for a reader that had no positive proof. Do not
# resurrect any existing result, completion or continuation.
function restore_relation_premises!(e,refs)
    all(id->id in e.withdrawn,refs) || throw(ArgumentError("No such active cut"))
    isempty(refs) && return
    isnothing(OPERATION_RECEIPTS[]) || error("A captured cut requires a fresh public evaluation")
    names=Set{String}()
    for id in refs
        name=atom_cut_name(e,id)
        if isnothing(name)
            union!(names,keys(e.atoms))
            break
        end
        push!(names,name)
    end
    setdiff!(e.withdrawn,refs)
    updates=retire_demand_inputs!(e,refs)
    ranges=[(;kind=:range,space=(name,scope_identity(e.scope)...),values=nothing) for name in sort!(collect(names))]
    apply_relation_impacts!(e;updates=Iterators.flatten((updates,ranges)))
    empty!(e.postings)
    return nothing
end

function pull_inputs(evaluation,rights)
    stamps=Dict{String,NamedTuple}()
    for name in rights
        t=get(evaluation.atoms,name,nothing)
        version=get!(pull_versions(evaluation).counts,name,0)
        stamps[name]=isnothing(t) ? (;table=nothing,version,epoch=nothing,header=()) :
            (;table=t,version,epoch=pull_epoch(t.rows),header=Tuple(t.columns))
    end
    return stamps
end

function pull_current(job,evaluation)
    evaluation===job.evaluation && !job.invalid &&
        Tuple(scope_identity(evaluation.scope))===job.context.scope && evaluation.cutoff==job.context.cutoff &&
        relation_slot_identity(evaluation)===job.context.binding.slot &&
        pull_epoch(evaluation.sequence_by_event)==job.context.binding.events &&
        job.condition===job.context.binding.condition &&
        job.handler.program.definition==job.context.binding.definition || return false
    if !isnothing(job.consumer) && (job.work.waits>0 || !isnothing(job.result))
        dep=evaluation.dependencies
        owner=get(dep.owners,job.consumer,nothing)
        (isnothing(owner) || job.consumer in dep.invalid ||
            get(owner.origin,:demand,nothing)!=job.run.identity ||
            get(owner.origin,:instance,nothing)!=job.context.version ||
            get(owner.origin,:definition,nothing)!=job.handler.program.definition ||
            get(owner.origin,:condition,nothing)!=job.condition) && return false
    end
    versions=pull_versions(evaluation)
    current=pull_cut_epoch(evaluation)
    (current==job.context.binding.cuts || current==versions.epoch[]) || return false
    issubset(job.run.withdrawn,evaluation.withdrawn) || return false
    for (name,s) in job.stamps
        get(versions.counts,name,-1)==s.version || return false
        t=get(evaluation.atoms,name,nothing)
        t===s.table && (isnothing(t) || s.epoch==pull_epoch(t.rows) && s.header===Tuple(t.columns)) || return false
    end
    return true
end

# Reducing alternatives before a join changes internal witness ids. A cut
# directed at a derived id must stay on the original full proof path.
function pull_applicable(evaluation)
    return !isnothing(pull_epoch(evaluation.sequence_by_event)) && !isnothing(pull_cut_epoch(evaluation)) &&
        all(id->haskey(evaluation.sequence_by_event,id) ||
            evaluation.witnesses[id]["kind"] in ("atom","finite_domain"),evaluation.withdrawn)
end

function pull_program(definition,rights)
    dim=DimensionDefinition(:advance,:range,"relation-read";uses=(:filter,))
    op=ComputationOperation(dim,(:name,),:unit;mode=:advance)
    host=computation_instance("row/"*definition,op)
    site=computation_site(op,(definition,);reads=rights)
    return lower_computation_requests((site,),(),(host,);purpose=:filter,phase=:before,allowed=rights)
end

function relation_demand(compiled,evaluation,handler::VerifiedRowHandler;
        pattern=nothing,condition=handler_condition(),consumer=nothing,version=1)
    check_handler_condition(condition) in handler.program.conditions || error("Unauthorized row use")
    evaluation.scope.phase=="before" && all(==("SceneBefore"),compiled.slots) ||
        error("No future reads in a demand")
    names=String[]
    authorize_relation_atom!(names,evaluation,compiled,compiled.wire,:filter)
    pull_applicable(evaluation) || return nothing
    run=prepared_relation_execution(compiled,evaluation;purpose=:observation,pattern)
    all(n->check_pull_node(run,n),run.nodes) || return nothing
    # Freeze just the reachable typed layouts. A mutable source signature
    # may be extended by the compiler while this activation is waiting.
    for (i,node) in pairs(run.nodes)
        run.nodes[i]=merge(node,(;layout=deepcopy(node.layout)))
    end
    definition=handler.program.definition
    binding=(;definition,request=run.identity,condition,slot=relation_slot_identity(evaluation),
        events=Int(pull_epoch(evaluation.sequence_by_event)),cuts=Int(pull_cut_epoch(evaluation)))
    context=computation_context(Tuple(run.scene),run.cutoff,binding,names;version)
    stamps=pull_inputs(evaluation,context.rights)
    filter!(run.withdrawn) do id
        name=atom_cut_name(evaluation,id)
        isnothing(name) || haskey(stamps,name)
    end
    root=PullPosition(length(run.nodes),last(run.nodes).range)
    return RelationDemand(evaluation,run,handler,condition,stamps,context,nothing,ComputationClaims(),
        root,Dict(),HandlerAccumulator(),Dict(),PullCost(),0,nothing,nothing,nothing,consumer,false)
end

function open_pull_atom!(job,position,table)
    if !any(isnothing,position.pattern)
        position.mode=:point
        return
    end
    index=get(job.evaluation.postings,table,nothing)
    if !isnothing(index) && isempty(job.run.withdrawn)
        best=nothing
        for (i,x) in enumerate(position.pattern)
            isnothing(x) && continue
            haskey(index.columns,i) || continue
            matches=get(index.columns[i],x,nothing)
            if isnothing(matches)
                position.mode=:absent
                return
            end
            (isnothing(best) || length(matches)<length(best)) && (best=matches)
        end
        if !isnothing(best)
            position.mode=:posting
            position.scan=(best,index.rows)
            return
        end
    end
    if position.repeated && any(!isnothing,position.pattern)
        name=job.run.nodes[position.index].layout["name"]
        columns=Tuple(findall(!isnothing,position.pattern))
        key=Tuple(position.pattern[i] for i in columns)
        index=get!(PullGroups,job.groups,(name,columns))
        position.mode=:incremental
        position.scan=(;columns,key,index)
        position.cursor=1
        return
    end
    position.mode=:scan
    position.scan=table.rows
end

pull_matches(pattern,key)=all(i->isnothing(pattern[i]) || pattern[i]==key[i],eachindex(pattern))

function pull_atom!(job,position,node)
    name=node.layout["name"]
    table=job.stamps[name].table
    while !position.done
        iszero(job.remaining) && return PULL_PAUSE
        job.remaining-=1
        c=job.work
        c.probes+=1
        isnothing(c.first) && (c.first=(;name,pattern=position.pattern))
        isnothing(table) && return PULL_STOP
        position.mode===:init && open_pull_atom!(job,position,table)
        cached=false
        if position.mode===:incremental
            (;columns,key,index)=position.scan
            bucket=get(index.rows,key,())
            if position.cursor<=length(bucket)
                row,ref=bucket[position.cursor]
                position.cursor+=1
                cached=true
                c.reused+=1
            elseif index.done
                return PULL_STOP
            else
                step=isnothing(index.cursor) ? iterate(table.rows) : iterate(table.rows,index.cursor)
                if isnothing(step)
                    index.done=true
                    return PULL_STOP
                end
                pair,index.cursor=step
                row,ref=pair
                values=Tuple(row[i] for i in columns)
                push!(get!(Vector{Pair{Tuple,String}},index.rows,values),pair)
                c.grouped+=1
                values==key && (position.cursor+=1)
            end
        elseif position.mode===:point
            c.lookups+=1
            position.done=true
            row=position.pattern
            ref=get(table.rows,row,nothing)
            isnothing(ref) && return PULL_STOP
        elseif position.mode===:absent
            c.postings+=1
            return PULL_STOP
        else
            posting=position.mode===:posting
            src=posting ? first(position.scan) : position.scan
            step=isnothing(position.cursor) ? iterate(src) : iterate(src,position.cursor)
            isnothing(step) && return PULL_STOP
            element,position.cursor=step
            posting && (c.postings+=1)
            row,ref=posting ? last(position.scan)[element] : element
        end
        cached || (c.examined+=1)
        pull_matches(position.pattern,row) || continue
        read_trial_premise!(job.evaluation,ref)
        live=isempty(job.run.withdrawn) ? ref : live_relation_witness!(job.evaluation,ref,job.memo)
        isnothing(live) && continue
        return (;key=row,ref=live)
    end
    return PULL_STOP
end

# Push a dynamic bound through projection and join, including the shared
# columns learned from the currently selected left proof.
function pull_child(job,pos,branch;left=nothing)
    node=job.run.nodes[pos.index]
    index=node.inputs[branch]
    child=job.run.nodes[index]
    pattern=if node.kind=="Union"
        pos.pattern
    else
        headers=[job.run.nodes[k].header for k in node.inputs]
        ranges=relation_input_ranges(node.kind,node.layout,pos.pattern,headers)
        ranges[branch]
    end
    if !isnothing(left)
        for (i,j) in node.layout["shared"]
            expected=left.key[i+1]
            bound=pattern[j+1]
            !isnothing(bound) && bound!=expected && return nothing
            pattern=Base.setindex(pattern,expected,j+1)
        end
    end
    length(pattern)==length(child.header) || error("Unexpected pull header")
    job.work.positions+=1
    return PullPosition(index,pattern,pos.repeated || !isnothing(left))
end

function open_pull_count!(job,pos)
    names=String[]
    visited=BitSet()
    pending=Int[pos.index]
    while !isempty(pending)
        i=pop!(pending)
        i in visited && continue
        push!(visited,i)
        node=job.run.nodes[i]
        node.kind=="Atom" ? push!(names,node.layout["name"]) : append!(pending,node.inputs)
    end
    pos.scan=PullCountState(sort!(unique!(names)),nothing,(;input=1,cursor=nothing,refs=String[]),
        nothing,Set{Tuple}(),Dict{Tuple,String}())
    pos.mode=:aggregate
    isnothing(job.work.counts) && (job.work.counts=PullCountWork())
end

function bind_count_group(job,node,part,repeat)
    index=first(node.inputs)
    width=length(job.run.nodes[index].header)
    source=ntuple(_->nothing,width)
    for (i,x) in zip(node.layout["groups"],part.key)
        source=Base.setindex(source,x,i+1)
    end
    job.work.positions+=1
    return PullPosition(index,source,repeat)
end

function next_pull_count!(job,pos,node)
    pos.done && return PULL_STOP
    pos.mode===:init && open_pull_count!(job,pos)
    data=pos.scan::PullCountState
    paid=job.work.counts::PullCountWork
    if isnothing(data.completion)
        proof,coverage=pull_coverage!(job,data.names,data.coverage;strict=true)
        data.coverage=coverage
        proof===PULL_PAUSE && return proof
        if isnothing(proof)
            paid.open+=1
            pos.done=true
            return PULL_STOP
        end
        data.completion=proof
        data.domain=pull_count_domain(job,node,Base.front(pos.pattern))
    end
    validate_pull_domain!(job,node,data.domain)===PULL_PAUSE && return PULL_PAUSE
    group=Base.front(pos.pattern)
    goal=last(pos.pattern)
    fixed=all(!isnothing,group)
    # A completed global check already visited this fixed key (or proved
    # it absent). Reuse that proof instead of opening the domain again.
    bound=!isnothing(data.domain.target)
    if !bound && isnothing(pos.child)
        job.work.positions+=1
        pos.child=PullPosition(last(node.inputs),group,pos.repeated)
    end
    while !pos.done
        if isnothing(pos.parent_row)
            part=bound ? something(data.domain.bound,PULL_STOP) : next_pull!(job,pos.child)
            part===PULL_PAUSE && return part
            if part===PULL_STOP
                pos.done=true
                return PULL_STOP
            end
            paid.domains+=1
            if part.key in data.groups
                paid.duplicates+=1
                continue
            end
            push!(data.groups,part.key)
            pos.parent_row=part
            pos.right=bind_count_group(job,node,part,pos.repeated || !fixed)
            empty!(data.members)
        end
        input=next_pull!(job,pos.right)
        input===PULL_PAUSE && return input
        if input!==PULL_STOP
            paid.inputs+=1
            key=Tuple(input.key[i+1] for i in node.layout["distinct"])
            if !haskey(data.members,key)
                paid.distinct+=1
                data.members[key]=input.ref
            end
            # No unseen extension can make a distinct count smaller.
            (isnothing(goal) || length(data.members)<=goal) && continue
        end
        target=pos.parent_row
        pos.parent_row=nothing
        pos.right=nothing
        pos.done=fixed
        n=length(data.members)
        parents=String[target.ref,data.completion]
        append!(parents,values(data.members))
        if input!==PULL_STOP
            paid.exceeded+=1
            push!(paid.certificates,relation_witness!(job.evaluation,"demand_count_above",parents;
                detail=[job.run.identity,pos.index,target.key,goal,n]))
            continue
        end
        proof=relation_witness!(job.evaluation,"demand_count",parents;
            detail=[job.run.identity,pos.index,target.key,n])
        if !isnothing(goal) && n!=goal
            push!(paid.certificates,proof)
            continue
        end
        paid.outputs+=1
        return (;key=(target.key...,n),ref=proof)
    end
    return PULL_STOP
end

function pull_count_cursor(pos)
    data=pos.scan::PullCountState
    d=data.domain
    checks=isnothing(d) ? nothing : (;phase=string(d.phase),d.target,d.bound,keys=Int(pull_epoch(getfield(d.keys,:dict))),
        read=pull_position_material(d.read),probe=pull_position_material(d.probe))
    return (;data.coverage,data.completion,checks,groups=Int(pull_epoch(getfield(data.groups,:dict))),
        members=Int(pull_epoch(data.members)),length=length(data.members))
end

function next_pull!(job,pos)
    node=job.run.nodes[pos.index]
    node.kind=="Atom" && return pull_atom!(job,pos,node)
    node.kind=="CountDistinct" && return next_pull_count!(job,pos,node)
    layout=node.layout
    while pos.branch<=length(node.inputs)
        isnothing(pos.child) && (pos.child=pull_child(job,pos,pos.branch))
        if node.kind=="Join"
            if isnothing(pos.parent_row)
                left=next_pull!(job,pos.child)
                left isa Symbol && return left
                pos.right=pull_child(job,pos,2;left)
                isnothing(pos.right) && continue
                pos.parent_row=left
            end
            right=next_pull!(job,pos.right)
            right===PULL_PAUSE && return right
            left=pos.parent_row
            if right===PULL_STOP
                pos.parent_row=nothing
                pos.right=nothing
                continue
            end
            job.work.pairs+=1
            row=(left.key...,right.key...)
            shared,distinct,output=(layout[k] for k in ("shared","distinct","output"))
            all(left.key[i+1]==right.key[j+1] for (i,j) in shared) &&
                all(row[i+1]!=row[j+1] for (i,j) in distinct) || continue
            key=Tuple(row[i+1] for i in output)
            pull_matches(pos.pattern,key) || continue
            ref=relation_witness!(job.evaluation,"and",[left.ref,right.ref];detail=[shared,output,distinct,row])
            return (;key,ref)
        end
        part=next_pull!(job,pos.child)
        part===PULL_PAUSE && return part
        if part===PULL_STOP
            pos.branch+=1
            pos.child=nothing
            continue
        end
        key=part.key
        if node.kind in ("Project","Rename")
            key=Tuple(key[i+1] for i in layout["columns"])
        elseif node.kind=="SelectEqual"
            r=get(layout,"right",nothing)
            key[layout["left"]+1]==(isnothing(r) ? layout["value"] : key[r+1]) || continue
        end
        pull_matches(pos.pattern,key) || continue
        return (;key,part.ref)
    end
    return PULL_STOP
end

# A positive existential needs no scan of unused rows. At exhaustion all
# relevant inputs must be closed. If a proof has been withdrawn, charge
# any additional traversal needed to re-establish that closure to the slice.
function pull_coverage!(job,names,coverage;strict=false)
    e=job.evaluation
    for i in coverage.input:length(names)
        t=job.stamps[names[i]].table
        if isnothing(t) || !t.domain_complete || !t.enumerated || isnothing(t.completion_ref) ||
                strict && !t.witnesses_complete
            return nothing,nothing
        end
        proof=t.completion_ref
        if !isempty(job.run.withdrawn)
            proof=live_relation_witness!(e,proof,job.memo)
            isnothing(proof) && return (nothing,nothing)
            position=i==coverage.input ? coverage.cursor : nothing
            while true
                if job.remaining==0
                    return PULL_PAUSE,(;input=i,cursor=position,coverage.refs)
                end
                job.remaining-=1
                job.work.probes+=1
                part=isnothing(position) ? iterate(t.rows) : iterate(t.rows,position)
                isnothing(part) && break
                row,position=part
                job.work.closure_rows+=1
                read_trial_premise!(e,last(row))
                isnothing(live_relation_witness!(e,last(row),job.memo)) && return (nothing,nothing)
            end
        end
        push!(coverage.refs,proof)
    end
    if !strict && !isnothing(job.work.counts)
        append!(coverage.refs,job.work.counts.certificates)
    end
    return relation_witness!(e,"demand_complete",coverage.refs;detail=[job.run.identity,job.condition]),nothing
end

function pull_completion!(job)
    !isnothing(job.work.counts) && job.work.counts.open>0 && return nothing
    value,coverage=pull_coverage!(job,job.context.rights,job.coverage)
    value===PULL_PAUSE && (job.coverage=coverage)
    return value
end

function watch_pull!(job,proofs,completion;waiting=false)
    isnothing(job.consumer) && return
    e=job.evaluation
    reads=Dict{Tuple{Any,Tuple},NamedTuple}()
    for node in job.run.nodes
        node.kind=="Atom" || continue
        name=node.layout["name"]
        reads[(name,node.range)]=(;name,scope=e.scope,pattern=node.range)
    end
    if waiting || !isnothing(completion) || !isempty(job.run.withdrawn) || !isnothing(job.work.counts)
        for name in job.context.rights
            reads[((:demand_completion,name),())]=(;name=(:demand_completion,name),scope=e.scope,pattern=())
        end
    end
    # Only the requested proposition escapes. This table is local to the
    # existing dependency registrar, never exposed as a full query result.
    table=RelationTable(last(job.run.nodes).header,e.scope,proofs,false,false,false,completion)
    origin=(;kind=:relation_query,scope=scope_identity(e.scope),demand=job.run.identity,
        definition=job.handler.program.definition,instance=job.context.version,job.condition,waiting)
    register_relation_consumer!(e,job.consumer,origin,table,reads)
    return nothing
end

function invalidate_pull!(job)
    job.invalid=true
    waiting=job.suspension
    isnothing(waiting) || revoke_computation!(job.account,waiting.request.resume.invocation)
    job.suspension=nothing
    job.result=nothing
    return (;status=:invalidated,result=nothing,ticket=nothing,work=pull_cost(job.work))
end

function finish_pull!(job,answer,completion)
    pull_current(job,job.evaluation) || return invalidate_pull!(job)
    proofs=Dict{Tuple,String}()
    for (k,paths) in job.summary.rows
        proofs[k]=length(paths)==1 ? only(keys(paths)) : relation_witness!(job.evaluation,"or",keys(paths))
    end
    watch_pull!(job,proofs,completion)
    !isnothing(job.consumer) && job.consumer in job.evaluation.dependencies.invalid && return invalidate_pull!(job)
    # No unvisited branch is entitled to issue a request after delivery.
    job.root=PullPosition(0,())
    job.root.done=true
    job.work.deliveries+=1
    result=(;answer...,proofs=Tuple(sort!(collect(proofs);by=p->canonical_bytes(first(p)))),
        completion,definition=job.handler.program.definition,exhausted=!isnothing(job.coverage))
    job.result=result
    return (;status=:completed,result,ticket=nothing,work=pull_cost(job.work))
end

function pull_position_material(pos)
    isnothing(pos) && return nothing
    state=(;pos.index,pos.pattern,pos.branch,mode=string(pos.mode),position=string(pos.cursor),pos.done,pos.parent_row,
        child=pull_position_material(pos.child),right=pull_position_material(pos.right))
    return pos.mode===:aggregate ? merge(state,(count=pull_count_cursor(pos),)) : state
end

function pull_checkpoint(job)
    local_state=(;job.work.probes,job.work.produced,cursor=pull_position_material(job.root),
        coverage=job.coverage,consumer=job.consumer)
    return merge(job.context,(binding=(;job.context.binding...,position=semantic_hash(local_state)),))
end

function suspend_pull!(job)
    if iszero(job.work.waits) && !isnothing(job.consumer)
        # Subscribe once to every reachable input, even before the first
        # match. Completion replaces these provisional dependencies.
        watch_pull!(job,Dict{Tuple,String}(),nothing;waiting=true)
        job.consumer in job.evaluation.dependencies.invalid && return invalidate_pull!(job)
    end
    job.work.waits+=1
    if isnothing(job.program)
        job.program=pull_program(job.handler.program.definition,job.context.rights)
    end
    step=begin_computation!(job.account,job.program,pull_checkpoint(job))
    job.suspension=wait_computation(step,"row-credit",("credit",job.work.probes,job.run.identity))
    return (;status=:waiting,result=nothing,ticket=job.suspension,work=pull_cost(job.work))
end

function advance_pull_owned!(job)
    p=job.handler.program
    while isnothing(job.coverage)
        answer=handler_answer(p,job.summary,job.condition,"read")
        answer.reply=="more" || return finish_pull!(job,answer,nothing)
        part=next_pull!(job,job.root)
        if part===PULL_PAUSE
            return suspend_pull!(job)
        elseif part===PULL_STOP
            job.coverage=(;input=1,cursor=nothing,refs=String[])
            break
        end
        job.work.produced+=1
        add_handler_proof!(job.summary,p.plan,handler_proof(part.key,part.ref))
    end
    completion=pull_completion!(job)
    completion===PULL_PAUSE && return suspend_pull!(job)
    job.summary.closed=!isnothing(completion)
    answer=handler_answer(p,job.summary,job.condition,job.summary.closed ? "end" : "gap")
    return finish_pull!(job,answer,completion)
end

"""Only the owning host may advance the current position. A slice that
ran out of row probes differs from an open domain or invalidated scope."""
function advance_relation_demand!(job,evaluation,credit;ticket=nothing,version=job.context.version,
        definition=job.handler.program.definition)
    credit isa Int && credit>0 || throw(ArgumentError("Missing row credit"))
    return lock(job.account.gate) do
        pull_current(job,evaluation) && version===job.context.version &&
            definition==job.handler.program.definition || return invalidate_pull!(job)
        if !isnothing(ticket) && haskey(job.account.delivered,ticket.request.key)
            r=ticket.request
            past=resume_computation!(job.account,job.program,r,r.resume.context,r.resume.receiver,nothing)
            past.status==:already_delivered || error("Missing prior delivery")
            return (;status=:already_delivered,result=job.result,ticket=nothing,work=pull_cost(job.work))
        end
        if !isnothing(job.result)
            isnothing(ticket) || throw(ArgumentError("Unknown completed activation"))
            return (;status=:already_delivered,result=job.result,ticket=nothing,work=pull_cost(job.work))
        end
        job.suspension===ticket || throw(ArgumentError("Wrong or missing row continuation"))
        if !isnothing(ticket)
            r=ticket.request
            claimed=resume_computation!(job.account,job.program,r,pull_checkpoint(job),r.resume.receiver,nothing)
            claimed.status==:delivered && claimed.step.kind=="done" || return invalidate_pull!(job)
            job.suspension=nothing
        end
        job.remaining=credit
        return advance_pull_owned!(job)
    end
end
