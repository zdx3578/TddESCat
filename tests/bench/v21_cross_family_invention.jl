# Read only the public prefix. The three consumers describe different
# problems and never hand their schema, labels or raw frames to a generator.
include("../julia/audit_partial_public_queries.jl")

const FAMILY_STAGES=("discover","admit","next-discover","next-audit","third-audit")
const FAMILY_SEAL="75523a338c3962ea3b66a4a959f98af5151c3d50e9a0eaffaa90c76f11ccff78"
const FAMILY_ARMS=("old","library","expanded","ordered","learned","masked","restored")
const FAMILY_LIMIT=100000
include("v21_fresh_family.jl")

function typed_obligations(kind,key,ports,features,observations;binary=false)
    !isempty(features) && length(features)==length(observations) || error("Incomplete input")
    hashes=Dict{Tuple,Int}()
    outcomes=BitSet[]
    unique_values=Tuple[]
    for (v,y) in zip(features,observations)
        k=get!(hashes,v,length(outcomes)+1)
        if k>length(outcomes)
            push!(outcomes,BitSet())
            push!(unique_values,v)
        end
        push!(outcomes[k],y)
    end
    # Keep the whole feasible set. A non-singleton is never consumed
    # as an identified answer. For writes only a proven positive emits.
    rows=map(unique_values,outcomes) do values,ys
        answer=binary ? length(ys)==1 && only(ys)==last(key) : Tuple(ys)
        (;summary=0,public_key=values,values,answer)
    end
    interface=T.semantic_hash((;kind,ports))
    return (;kind,key,interface,ports,features,observations,rows,ambiguous=count(y->length(y)>1,outcomes))
end

function family_columns(before,old,ports)
    data=T.compiled_effect_columns(before,old,getproperty.(ports,:p))
    return data.points,[Tuple(col[i] for col in data.columns) for i in eachindex(data.points)]
end

function write_obligations(before,after,ports)
    size(before)==size(after) || return NamedTuple[]
    edits=sort!(unique([(Int(before[i]),Int(after[i])) for i in eachindex(before) if before[i]!=after[i]]))
    tasks=NamedTuple[]
    for old in unique(first.(edits))
        sites,features=family_columns(before,old,ports)
        outcomes=Int[after[y+1,x+1] for (x,y) in sites]
        for key in edits
            first(key)==old || continue
            push!(tasks,typed_obligations("writes",key,ports,features,outcomes;binary=true))
        end
    end
    return tasks
end

function region_obligations(frame)
    r=T.frame_regions(frame)
    colors=Int[first(g)[3] for g in r.groups]
    areas=length.(r.groups)
    adjacent=[BitSet() for _ in r.groups]
    shared=zeros(Int,length(r.groups))
    for ((i,j),n) in r.boundaries
        push!(adjacent[i],j)
        push!(adjacent[j],i)
        shared[i]+=n
        shared[j]+=n
    end
    features=Tuple[]
    answers=Int[]
    for (i,g) in pairs(r.groups)
        neighbours=adjacent[i]
        x=extrema(first,g)
        y=extrema(p->p[2],g)
        push!(features,(colors[i],areas[i],last(x)-first(x)+1,last(y)-first(y)+1,
            r.exterior[i],shared[i],length(neighbours),length(unique(colors[collect(neighbours)])),
            sum(j->areas[j],neighbours;init=0),maximum(j->areas[j],neighbours;init=0)))
        endpoints=BitSet()
        for j in neighbours
            union!(endpoints,adjacent[j])
        end
        push!(answers,length(unique(colors[collect(endpoints)])))
    end
    # Neither endpoint identities nor a two-hop aggregation are ports.
    ports=[(;cost=1,inputs=i<=4 ? () : (("edges",1),)) for i in 1:10]
    return typed_obligations("regions",(),ports,features,answers)
end

function temporal_obligations(history)
    frames=getproperty.(history,:frame)
    length(frames)>=2 && all(f->size(f)==size(first(frames)),frames) || return nothing
    features=Tuple[]
    answers=Int[]
    for x in axes(first(frames),2), y in axes(first(frames),1)
        seq=Int[f[y,x] for f in frames]
        push!(features,Tuple([seq;[T.effect_read(f,x-1,y-1,k) for f in (first(frames),last(frames)) for k in 1:4]]))
        j=findfirst(!=(first(seq)),seq)
        push!(answers,isnothing(j) ? 0 : j-1)
    end
    ports=[(;cost=1,inputs=()) for _ in eachindex(first(features))]
    return typed_obligations("temporal",(length(frames),),ports,features,answers)
end

carrier_read(v,selected)=Tuple(v[i] for i in selected)

# Reuse only the learned projections, never old answers, coverage proofs
# or search caches. Every candidate needs its own fresh consistency check.
function bind_carrier(rows,selected)
    values=Dict{Tuple,Any}()
    for row in rows
        k=carrier_read(row.values,selected)
        get!(values,k,row.answer)==row.answer || return nothing
    end
    return values
end

function evaluate_carrier(task,solution)
    solution.status===:solved || return nothing
    table=bind_carrier(task.rows,solution.selected)
    isnothing(table) && error("Invalid projected answer")
    for i in solution.selected
        isnothing(bind_carrier(task.rows,filter(!=(i),solution.selected))) || error("Unnecessary projection")
    end
    return (;task.interface,task.kind,task.key,solution.selected,table)
end

function test_carrier(program,features,answers)
    known=right=0
    for (v,y) in zip(features,answers)
        a=get(program.table,carrier_read(v,program.selected),nothing)
        isnothing(a) && continue
        if program.kind=="writes"
            a || continue
            expected=last(program.key)
        else
            length(a)==1 || continue
            expected=only(a)
        end
        known+=1
        right+=(expected==y)
    end
    return (;program.key,tests=length(features),known,right)
end

function compare_programs(book,root,order;extended=false)
    old=T.build_generator()
    current=T.eligible_generator(book,root,order)
    mask=T.eligible_generator(book,root,order;masked=[current.program.definition])
    restored=T.eligible_generator(book,root,order)
    restored==current || error("Unstable generator eligibility")
    selectors=collect(eachindex(T.GENERATOR_SELECTORS))
    extended && append!(selectors,-selectors)
    firsts=Int[T.closes_residual(r) ? -r.selector : r.selector for r in T.generation_rules(current.program)]
    all_rules(ids)=T.build_generator([i<0 ? T.conclusion_rule(-i,Int[]) :
        T.generator_rule(i,Int[]) for i in unique(ids)])
    return (;old,library=old,expanded=all_rules(selectors),ordered=all_rules([firsts;selectors]),
        learned=current.program,masked=mask.program,restored=restored.program)
end

function generate_carrier(task,program,library)
    available=get(library,task.interface,Vector{Int}[])
    reusable=findfirst(p->!isnothing(bind_carrier(task.rows,p)),available)
    pass=T.ReadGenerationPass(program;trace=true)
    proof=T.separate_readings(task.rows,task.ports;generator=pass,work=T.DiscoveryWork(FAMILY_LIMIT))
    # Even a compatible projection has to meet the same exact optimality
    # requirement as a new one. A merely valid carrier is insufficient.
    index=proof.status===:solved ? findfirst(==(proof.selected),available) : nothing
    actual=isnothing(index) ? proof : merge(proof,(;selected=copy(available[index])))
    output=evaluate_carrier(task,actual)
    return (;pass,actual,output,reusable,index)
end

function compare_carriers(task,programs,library,order)
    attempts=Dict{String,Any}()
    programs_out=Any[]
    passes=Dict{String,Any}()
    for label in circshift(collect(FAMILY_ARMS),mod(order-1,length(FAMILY_ARMS)))
        p=getproperty(programs,Symbol(label))
        catalog=label=="old" ? empty(library) : library
        trial=@timed generate_carrier(task,p,catalog)
        (;pass,actual,output,reusable,index)=trial.value
        status=string(actual.status)
        ns=T.compression_ns(trial)
        attempts[label]=(;program=p.definition,status,actual.selected,actual.work,rounds=length(pass.records),
            pass.counters,reusable,index,ns,trial.bytes,gc_ns=round(Int,trial.gctime*1e9),
            compilation_ns=round(Int,trial.compile_time*1e9))
        passes[label]=pass
        isnothing(output) || push!(programs_out,output)
    end
    isempty(programs_out) || allequal(programs_out) || error("Cross-arm disagreement")
    passes["learned"].records==passes["restored"].records || error("Restoration changed results")
    active=passes["learned"]
    prior=passes["masked"]
    change=nothing
    for (k,(a,b)) in enumerate(zip(prior.records,active.records))
        delta=T.compare_generation_decisions(a.result,b.result)
        isnothing(delta.first) && continue
        j=delta.first
        change=(;round=k,j,original=get(a.result.forks,j,nothing),replacement=get(b.result.forks,j,nothing))
        break
    end
    packet=(;order,task.kind,task.key,task.interface,count=length(task.features),distinct=length(task.rows),
        task.ambiguous,attempts,change)
    return (;packet,active,program=attempts["learned"].status=="solved" ? first(programs_out) : nothing)
end

function before_writes(carriers,frame,ports)
    offered=Dict{Tuple{Int,Int},BitSet}()
    for old in unique([first(c.key) for c in carriers])
        points,features=family_columns(frame,old,ports)
        for c in carriers
            first(c.key)==old || continue
            for (p,v) in zip(points,features)
                get(c.table,carrier_read(v,c.selected),false) || continue
                push!(get!(BitSet,offered,p),last(c.key))
            end
        end
    end
    writes=sort!([(x,y,only(s)) for ((x,y),s) in offered if length(s)==1])
    return (;writes,conflicts=length(offered)-length(writes))
end

function check_family_source(dir,entry)
    pinned_source(dir)==entry["game"] && T.content_hash_file(joinpath(dir,"arc-source.json"))==entry["source"] ||
        error("Changed original public game")
    ids=sort!(filter(f->endswith(f,".json"),readdir(joinpath(dir,"events");join=true)))
    length(ids)==entry["receipts"] && T.content_hash(codeunits(join(T.content_hash_file.(ids))))==entry["events"] ||
        error("Changed original responses")
    return nothing
end

function family_group(dir,event)
    path=joinpath(dir,"checks",event["command_ref"]*".json")
    check=T.read_json(path)
    check["event_ref"]==event["event_id"] && check["action"]==event["action"] || error("Changed check")
    receipt=get(check,"repeat_confirmation",nothing)
    return isnothing(receipt) ? nothing : receipt["group"]
end

function compare_family!(state,dir,entry,stage,examples,new_library,seen)
    check_family_source(dir,entry)
    root=entry["source"]
    first_order=state.order[]+1
    programs=compare_programs(state.book,root,first_order;extended=state.extended)
    d=T.derive_effect_decompositions()
    history=NamedTuple[]
    opportunities=NamedTuple[]
    learned=Dict{Tuple,Vector{NamedTuple}}()
    frame=nothing
    pending=nothing
    previous=nothing
    ordinary=0
    resets=0
    policy=get(state,:policy,nothing)
    fresh=!isnothing(policy)
    function issue(input)
        action=T.action_key(input.action)
        first(action)==0 && return
        pending===nothing && input.before==previous.event || error("Unexpected request")
        rows=NamedTuple[]
        program_set=NamedTuple[]
        consumed=NamedTuple[]
        writes=nothing
        sources=NamedTuple[]
        first(action) in 1:6 && (ordinary+=1)
        gate=fresh ? fresh_issue(first(action),ordinary,history,policy.exclude) :
            first(action)==7 ? "isolated" : nothing
        if !isnothing(gate)
            status=gate
        elseif stage<=2
            status="receipt_required"
            push!(sources,previous)
            active=get(learned,(action,size(frame)),NamedTuple[])
            writes=before_writes(active,frame,d.ports)
        elseif stage<=4
            status="regions"
            push!(sources,previous)
            push!(rows,region_obligations(frame))
        else
            append!(sources,[h.source for h in history])
            task=temporal_obligations(history)
            status=isnothing(task) ? "insufficient_history" : "temporal"
            isnothing(task) || push!(rows,task)
        end
        if !isempty(rows)
            for task in rows
                for p in get(learned,(task.interface,size(frame)),NamedTuple[])
                    push!(consumed,test_carrier(p,task.features,task.observations))
                end
            end
        end
        pending=(;input,action,status,rows,program_set,writes,consumed,sources,packets=NamedTuple[])
        # The next two families finish before the requested response
        # exists. In particular this call cannot use its confirmation.
        stage>2 && solve_pending!()
        return nothing
    end
    function solve_pending!()
        eligible=all(s->!isnothing(s.group),pending.sources)
        for task in pending.rows
            state.order[]+=1
            k=state.order[]
            trial=compare_carriers(task,programs,state.library,k)
            evidence=String[]
            if !isnothing(trial.program)
                push!(pending.program_set,trial.program)
                if eligible
                    # Every actual prefix, including the failed choices
                    # preceding the final solution. Repeated obligations
                    # still cost work but do not furnish new evidence.
                    for record in trial.active.records
                        key=(root,T.semantic_hash(record.q))
                        key in seen && continue
                        push!(seen,key)
                        e=T.captured_generation_example(trial.active,root,k;record)
                        push!(examples,e)
                        push!(evidence,e.id)
                    end
                    if stage==1
                        # The library contains no guard values or source labels.
                        projections=get!(new_library,task.interface,Vector{Int}[])
                        trial.program.selected in projections || push!(projections,copy(trial.program.selected))
                    end
                end
            end
            push!(pending.packets,(;trial.packet...,evidence))
        end
        return nothing
    end
    each_receipt(dir,typemax(Int);before_action=issue) do row
        event=row.event
        after=last(row.observation.frames)
        action=T.action_key(event["action"])
        group=first(action)==0 ? nothing : family_group(dir,event)
        current=(;event=event["event_id"],group)
        for id in (current.event,current.group,event["response_blob"])
            isnothing(id) && continue
            get!(state.owners,id,root)==root || error("Shared source across sealed groups")
        end
        boundary=fresh ? fresh_endpoint(row.observation.frames,ordinary,first(action),policy,root) : nothing
        if first(action)==0
            resets+=1
            isnothing(pending) || error("Reset during pending computation")
            empty!(learned)
            empty!(history)
        else
            pending.action==action && pending.input.id==event["command_ref"] || error("Command mismatch")
            status=pending.status
            score=nothing
            if status in ("isolated","prefix","needs_start")
                empty!(learned)
                empty!(history)
            else
                if stage<=2
                    if size(frame)==size(after)
                        issued=pending.writes
                        right=count(w->after[w[2]+1,w[1]+1]==w[3],issued.writes)
                        score=(;offered=length(issued.writes),issued.conflicts,seal=T.semantic_hash(issued.writes),
                            right,changes=count(i->frame[i]!=after[i],eachindex(frame)))
                        if fresh && boundary.endpoint!="fresh"
                            status="excluded_response"
                        else
                            append!(pending.rows,write_obligations(frame,after,d.ports))
                            status=isempty(pending.rows) ? "unchanged" : "writes"
                        end
                    else
                        status="unaligned"
                    end
                    # The fresh contract also requires independent support
                    # for the preceding end point. A reset never qualifies.
                    fresh || empty!(pending.sources)
                    push!(pending.sources,current)
                    solve_pending!()
                    learned[(action,size(frame))]=pending.program_set
                else
                    for p in pending.program_set
                        learned[(p.interface,size(frame))]=NamedTuple[p]
                    end
                end
            end
            if fresh ? boundary.endpoint=="fresh" : first(action)!=7
                push!(history,(;source=current,frame=after))
                length(history)>4 && popfirst!(history)
            else
                empty!(learned)
                empty!(history)
            end
            record=(;pending.input.sequence,pending.input.before,action,current,status,
                pending.sources,pending.consumed,score,pending.packets)
            push!(opportunities,fresh ? merge(record,(;boundary)) : record)
            pending=nothing
        end
        previous=current
        frame=after
    end
    isnothing(pending) && length(opportunities)+resets==entry["receipts"] &&
        (fresh ? ordinary<=entry["budget"] : resets==1) || error("Missing opportunities")
    if fresh
        resets==entry["resets"] && ordinary==entry["ordinary"] && length(opportunities)==ordinary+entry["isolated"] ||
            error("Changed registered action counts")
    end
    check_family_source(dir,entry)
    return (;entry,first_order,programs,opportunities)
end

function family_run(base,manifest,dest;development=false,reanalysis=nothing,fresh=false)
    fresh && (development || !isnothing(reanalysis)) && error("Cannot pool evaluation protocols")
    policy=fresh ? fresh_experiment(base,manifest) : nothing
    isnothing(reanalysis) || !development && reanalysis in ("extend","open") || error("Unknown language comparison")
    digest=T.content_hash_file(manifest)
    fresh || development || (digest==FAMILY_SEAL && basename(base)=="82-matchedforms-10") || error("Unsealed sources")
    groups=T.read_json(manifest)["groups"]
    allunique(e["source"] for e in groups) && allunique(e["events"] for e in groups) &&
        allunique(e["game"] for e in groups) || error("Overlapping archives")
    !ispath(dest) || error("Output exists")
    mkdir(dest)
    book=T.VerifiedGenerationLineage()
    library=Dict{String,Vector{Vector{Int}}}()
    ledger=(;book,order=Ref(0),library,owners=Dict{String,String}())
    parent=T.build_generator()
    previous=nothing
    training=NamedTuple[]
    edit=nothing
    for (stage,name) in pairs(FAMILY_STAGES)
        extended=fresh || reanalysis=="open" || reanalysis=="extend" && stage>=3
        state=(;ledger...,extended,policy)
        examples=NamedTuple[]
        seen=Set{Tuple{String,String}}()
        batches=NamedTuple[]
        added=empty(library)
        for e in groups
            e["stage"]==name || continue
            game=e["game"]
            dir=joinpath(base,game,game,"public")
            trial=@timed compare_family!(state,dir,e,stage,examples,added,seen)
            charge=family_charge(trial,fresh)
            push!(batches,(;trial.value...,charge...))
            println((;stage,game,order=state.order[],examples=length(examples),ns=T.compression_ns(trial)))
            flush(stdout)
        end
        isempty(batches) && development && continue
        (development || length(batches)==(fresh ? 3 : 4)) || error("Incomplete sealed batch")
        decision=cost=nothing
        if fresh && stage==3 && isnothing(previous)
            decision=edit=(;status=:no_parent)
        elseif stage in (1,3)
            stage==1 && merge!(library,added)
            training=examples
            language=extended ? :open : :exchange
            trial=@timed T.derive_generator_edit(parent,training;limit=FAMILY_LIMIT,language)
            edit=decision=trial.value
            cost=family_charge(trial,fresh)
        elseif stage in (2,4)
            if isnothing(edit) || edit.status!==:candidate
                decision=(;status=:no_proposal)
            else
                trial=@timed T.admit_generator_edit!(book,parent,edit.proposal,training,examples;
                    prior=previous,limit=FAMILY_LIMIT)
                decision=trial.value
                cost=family_charge(trial,fresh)
                if decision.status===:verified
                    parent=decision.grant.program
                    previous=decision.grant.definition
                end
            end
        end
        println((;stage,name,decision=isnothing(decision) ? nothing : decision.status,cost,epoch=length(book.grants)))
        flush(stdout)
        output=(;digest,development,stage,batches,examples,decision,cost)
        if fresh
            output=merge(output,(;registration=FRESH_REGISTRATION,extended))
        elseif !isnothing(reanalysis)
            output=merge(output,(;reanalysis,extended))
        end
        T.atomic_json(joinpath(dest,"$stage.json"),output)
    end
end

if abspath(PROGRAM_FILE)==abspath(@__FILE__)
    if length(ARGS)==4 && first(ARGS)=="--fresh"
        Base.cumulative_compile_timing(true)
        for out in ARGS[3:4]
            # Only the process stays warm. The generator, authority table,
            # prior programs, carriers and source indices all start empty.
            family_run(joinpath(ARGS[2],"cases"),joinpath(ARGS[2],"sources.json"),out;fresh=true)
        end
        Base.cumulative_compile_timing(false)
    end
    length(ARGS)==2 && family_run(ARGS[1],joinpath(@__DIR__,"v21_cross_family_sources.json"),ARGS[2])
    length(ARGS)==4 && first(ARGS)=="--development" && family_run(ARGS[2:4]...;development=true)
    if length(ARGS)==4 && first(ARGS)=="--reanalysis"
        family_run(ARGS[3],joinpath(@__DIR__,"v21_cross_family_sources.json"),ARGS[4];reanalysis=ARGS[2])
    end
    length(ARGS)==2 || (length(ARGS)==4 && first(ARGS) in ("--development","--reanalysis","--fresh")) ||
        error("Unexpected arguments")
end
