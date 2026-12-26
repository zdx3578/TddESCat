mutable struct RelationProductFrontier
    inputs::Vector{Vector{Pair{Tuple,String}}}
    positions::Vector{Int}
    rows::Dict{Tuple,Vector{String}}
    right_index::Dict{Tuple,Vector{Int}}
    build::Int
    left::Int
    right::Int
    done::Bool
end

"""A compiled finite request. Repeated subexpressions share one node at the same read range."""
mutable struct RelationExecution
    identity::String
    purpose::Symbol
    scene::Vector{String}
    cutoff::Int
    slot::Int
    nodes::Vector{NamedTuple}
    tables::Vector{RelationTable}
    position::Int
    frontier::Union{Nothing,RelationProductFrontier}
    reads::Dict{Tuple{String,Tuple},RelationRead}
    node_reads::Vector{Dict{Tuple{String,Tuple},RelationRead}}
    withdrawn::Set{String}
    reused::Int
    registry::Dict
    definitions::Dict
    role_slots::Int
end

function relation_input_ranges(kind,layout,pattern,headers)
    ranges=[Any[nothing for _ in header] for header in headers]
    link(i,col,value)=isnothing(ranges[i][col]) && (ranges[i][col]=value)
    if kind in ("Project","Rename")
        for (col,v) in zip(layout["columns"],pattern)
            link(1,col+1,v)
        end
    elseif kind=="SelectEqual"
        copyto!(ranges[1],collect(pattern))
        isnothing(get(layout,"right",nothing)) && (ranges[1][layout["left"]+1]=layout["value"])
    elseif kind=="Join"
        width=length(headers[1])
        for (j,v) in zip(layout["output"],pattern)
            j<width ? link(1,j+1,v) : link(2,j-width+1,v)
        end
        for (l,r) in layout["shared"]
            link(1,l+1,ranges[2][r+1])
            link(2,r+1,ranges[1][l+1])
        end
    elseif kind=="ExpectedRows" && layout["version"]==1
        cols=[(i,j) for (i,h) in enumerate(headers) for j in eachindex(h)]
        for (head,v) in zip(layout["head"],pattern)
            head["kind"]=="Param" || continue
            i,j=cols[head["index"]+1]
            link(i,j,v)
        end
    end
    return Tuple.(ranges)
end

function relation_execution(term,evaluation,signature;slots,library=[],purpose=:observation,pattern=nothing)
    purpose in (:observation,:prediction) || error("Invalid relation execution purpose")
    purpose==:prediction && evaluation.scope.phase!="before" && error("Prediction requires a before scene")
    prepared=prepare_relation_query(term,signature;slots,library)
    return prepared_relation_execution(prepared,evaluation;purpose,pattern)
end

function prepared_relation_execution(prepared,evaluation;purpose,pattern=nothing)
    purpose in (:observation,:prediction) || error("Invalid relation execution purpose")
    purpose==:prediction && evaluation.scope.phase!="before" && error("Prediction requires a before scene")
    (;signature,slots,registry,definitions,wire,sort)=prepared
    root=wire
    header=query_columns(signature,sort)
    range=isnothing(pattern) ? Tuple(nothing for _ in header) : Tuple(pattern)
    length(range)==length(header) || throw(ArgumentError("Requested range arity differs"))
    all(isnothing(v) || relation_value(c[1],v) for (v,c) in zip(range,header)) || error("Invalid range value")
    nodes=NamedTuple[]
    index=Dict{Tuple,Int}()
    request=relation_request(evaluation,slots,purpose,wire_text(root),range)
    function compile(w,r)
        w["kind"]=="Call" || error("Expected relation operator")
        name=w["operator"]
        if haskey(definitions,name)
            return compile(instantiate_wire(definitions[name]["body"],w["args"]),r)
        end
        key=(wire_text(w),r)
        haskey(index,key) && return index[key]
        op=registry[name]
        kind=op["descriptor"]["kind"]
        layout=op["descriptor"]["layout"]
        output=query_columns(signature,op["output"])
        if kind=="Atom"
            bound=bound_relation_atom(evaluation,layout,only(w["args"]))
            layout=merge(layout,Dict("name"=>bound))
            inputs=Int[]
        else
            kind=="ExpectedRows" && purpose!=:prediction && error("ExpectedRows requires a prediction consumer")
            headers=[query_columns(signature,t) for t in op["inputs"]]
            patterns=relation_input_ranges(kind,layout,r,headers)
            inputs=[compile(arg,rng) for (arg,rng) in zip(w["args"],patterns)]
        end
        cachekey=("ranged-"*string(purpose),semantic_hash([evaluation.cutoff,relation_slot_identity(evaluation),slots,wire_text(w),r]))
        node=(;name,kind,layout,header=output,range=r,inputs,cachekey)
        kind=="CountDistinct" && (node=merge(node,(count_query=relation_count_node(request,w,r,op),)))
        push!(nodes,node)
        return index[key]=length(nodes)
    end
    compile(root,range)
    return RelationExecution(request.ref,purpose,request.scope,evaluation.cutoff,evaluation.slot,nodes,RelationTable[],1,nothing,Dict(),Dict{Tuple{String,Tuple},RelationRead}[],copy(evaluation.withdrawn),0,registry,definitions,evaluation.role_slots)
end

function restrict_relation(evaluation,table,pattern)
    all(isnothing,pattern) && return table
    rows=Dict{Tuple,String}(relation_matching_rows(evaluation,table,pattern))
    return RelationTable(table.columns,table.scope,rows,table.enumerated,table.domain_complete,
        table.witnesses_complete,table.completion_ref,table.role)
end

function begin_relation_product(tables)
    # Use this evaluation's immutable input rows. A resumable task owns the actual
    # mixed-radix coordinates; no Cartesian product is materialized.
    inputs=[sort!(collect(t.rows);by=p->first(p)) for t in tables]
    return RelationProductFrontier(inputs,ones(Int,length(tables)),Dict(),Dict(),1,1,1,any(isempty,inputs))
end

function advance_relation_product!(run,evaluation,node,f)
    f.done && return
    if node.kind=="Join"
        shared,output,distinct=(node.layout[k] for k in ("shared","output","distinct"))
        key(row,side)=Tuple(row[p[side]+1] for p in shared)
        if f.build<=length(f.inputs[2])
            i=f.build
            push!(get!(Vector{Int},f.right_index,key(first(f.inputs[2][i]),2)),i)
            f.build+=1
            if f.build>length(f.inputs[2])
                worker=NativeActionCategory.CHANNEL[]
                if isnothing(worker)
                    isnothing(LIVE_AUTHORITY[]) || error("Missing native join support")
                else
                    restrict_join_support!(worker,f,key)
                end
            end
            return
        end
        lrow,lref=f.inputs[1][f.left]
        matches=get(f.right_index,key(lrow,1),())
        if f.right<=length(matches)
            rrow,rref=f.inputs[2][matches[f.right]]
            row=(lrow...,rrow...)
            if all(row[a+1]!=row[b+1] for (a,b) in distinct)
                out=Tuple(row[col+1] for col in output)
                ref=relation_witness!(evaluation,"and",[lref,rref];detail=[shared,output,distinct,row])
                push!(get!(Vector{String},f.rows,out),ref)
            end
            f.right+=1
        end
        if f.right>length(matches)
            f.right=1
            f.left+=1
            f.done=f.left>length(f.inputs[1])
        end
    else
        rows=[arg[i] for (arg,i) in zip(f.inputs,f.positions)]
        params=Tuple(Iterators.flatten(first.(rows)))
        scalar(w)=evaluate_pure_scalar_wire(w,params,run.registry,run.definitions)
        if scalar(node.layout["constraint"])
            out=Tuple(scalar(w) for w in node.layout["head"])
            all(relation_value(c[1],v) for (c,v) in zip(node.header,out)) || error("Invalid predicted row")
            ref=relation_witness!(evaluation,"predicted_row",last.(rows);detail=[node.name,params,out])
            push!(get!(Vector{String},f.rows,out),ref)
        end
        for i in eachindex(f.positions)
            f.positions[i]+=1
            f.positions[i]<=length(f.inputs[i]) && return
            f.positions[i]=1
        end
        f.done=true
    end
end

function resumable_join_workload(args,layout)
    shared=layout["shared"]
    return (consumer="relation-execution",left=length(args[1].rows),right=length(args[2].rows),columns=length(shared),
        types=(left=Tuple(args[1].columns[i+1][1] for (i,_) in shared),
               right=Tuple(args[2].columns[j+1][1] for (_,j) in shared)),first=false)
end

function resumable_join_key(run)
    return (run.identity,objectid(run),run.position)
end

function invalidate_join_measurement!(run)
    ledger=COMPRESSION_RUN[]
    isnothing(ledger) && return
    key=resumable_join_key(run)
    row=lock(() -> pop!(ledger.exact_joins.resumable,key,nothing),ledger.lock)
    isnothing(row) || charge_join!(ledger,row.workload,"resumable-index",row.lane;invalidations=1)
end

function advance_resumable_join!(run,evaluation,node,args,budget)
    function execute()
        isnothing(run.frontier) && (run.frontier=begin_relation_product(args))
        f=run.frontier
        work=1
        advance_relation_product!(run,evaluation,node,f)
        while !f.done && work<budget
            advance_relation_product!(run,evaluation,node,f)
            work+=1
        end
        result=f.done ? finite_relation_result(evaluation,"join",node.header,f.rows,args;detail=node.layout) : nothing
        return (;work,result)
    end
    ledger=COMPRESSION_RUN[]
    if isnothing(ledger)
        value=execute()
        return (;value...,request=nothing)
    end
    key=resumable_join_key(run)
    workload=resumable_join_workload(args,node.layout)
    lane=isnothing(COMPRESSION_TRIAL[]) ? "resumable" : "outer_trial_resumable"
    started=time_ns()
    info,first=lock(ledger.lock) do
        old=get(ledger.exact_joins.resumable,key,nothing)
        isnothing(old) || return (old,false)
        request=lane=="resumable" ? next_join_request!(ledger,nothing).id : nothing
        id=something(request,string(ledger.exact_joins.generation,"/trial/",key[2],"/",key[3]))
        entry=(;id,request,execution=run.identity,node=run.position,workload,lane,status="open",
            resumed=!isnothing(run.frontier),fragments=0)
        ledger.exact_joins.resumable[key]=entry
        (entry,true)
    end
    measured=try
        measure_physical(execute)
    catch
        lock(() -> delete!(ledger.exact_joins.resumable,key),ledger.lock)
        elapsed=Int(time_ns()-started)
        charge_join!(ledger,workload,"resumable-index",lane;requests=Int(first && lane=="resumable"),
            attempts=Int(first),fragments=1,failures=1,wall_ns=elapsed,exclusive_ns=elapsed)
        rethrow()
    end
    done=!isnothing(measured.value.result)
    lock(ledger.lock) do
        if done
            delete!(ledger.exact_joins.resumable,key)
        else
            ledger.exact_joins.resumable[key]=merge(info,(fragments=info.fragments+1,))
        end
    end
    count=0
    if done
        shared=node.layout["shared"]
        frontier=run.frontier
        count=sum((length(get(frontier.right_index,Tuple(row[i+1] for (i,_) in shared),()))
            for (row,_) in frontier.inputs[1]);init=0)
    end
    charge_join!(ledger,workload,"resumable-index",lane;requests=Int(first && lane=="resumable"),
        attempts=Int(first),fragments=1,deliveries=Int(done && lane=="resumable"),pairs=count,
        wall_ns=Int(time_ns()-started),allocated=measured.bytes,exclusive_ns=measured.exclusive,
        bridge_ns=measured.bridge,nested_ns=measured.nested)
    return (;measured.value...,info.request)
end

function advance_relation_execution!(run,evaluation,limit;count_reads=nothing)
    positive_integer(limit) || throw(ArgumentError("Invalid relation execution slice"))
    live=run.scene==scope_identity(evaluation.scope) && run.cutoff==evaluation.cutoff &&
        run.slot==evaluation.slot && run.role_slots==evaluation.role_slots && run.withdrawn==evaluation.withdrawn
    if !live || !all(r->relation_read_current(r,evaluation;preserve_proof=true),values(run.reads))
        invalidate_join_measurement!(run)
        return (;status=:invalidated,table=nothing,work=0)
    end
    work=0
    while work<limit
        run.position>length(run.nodes) && break
        work+=1
        node=run.nodes[run.position]
        args=run.tables[node.inputs]
        reads=Dict{Tuple{String,Tuple},RelationRead}()
        foreach(child->merge!(reads,run.node_reads[child]),node.inputs)
        cached=get(evaluation.expressions,node.cachekey,nothing)
        requested=node.kind=="CountDistinct" && !isnothing(count_reads)
        reusable=isnothing(run.frontier) && !isnothing(cached) && cached.reads==reads &&
            relation_cache_current(evaluation,cached) &&
            (!requested || get(cached,:count_request,nothing)==(run.identity,count_capture_key())) &&
            (isempty(evaluation.withdrawn) || same_relation(live_relation_table(evaluation,cached.table),cached.table))
        if reusable
            ledger=COMPRESSION_RUN[]
            if node.kind=="Join" && !isnothing(ledger) && isnothing(COMPRESSION_TRIAL[])
                next_join_request!(ledger,nothing)
                charge_join!(ledger,resumable_join_workload(args,node.layout),"result_cache","resumable";
                    requests=1,deliveries=1,cache_hits=1)
            end
            push!(run.tables,cached.table)
            push!(run.node_reads,reads)
            requested && (run.nodes[run.position]=merge(node,(;cached.count_reads)))
            run.position+=1
            run.reused+=1
            continue
        elseif node.kind=="Atom"
            name=node.layout["name"]
            k=(name,node.range)
            if haskey(evaluation.atoms,name)
                t=read_relation_range!(evaluation,name,node.range)
            else
                evaluation.reads[k]=RelationRead(name,evaluation.scope,node.range,nothing)
                t=RelationTable(node.header,evaluation.scope,Dict(),false,false,false,nothing)
            end
            (t.role==:observation || run.purpose==:prediction && t.role==:input) ||
                error("An observed atom requires public evidence")
            reads[k]=run.reads[k]=evaluation.reads[k]
        elseif node.kind=="Join"
            join=advance_resumable_join!(run,evaluation,node,args,limit-work+1)
            work+=join.work-1
            isnothing(join.result) && continue
            t=record_relation_operation!(evaluation,"Join",args,node.layout,join.result,"resumable-index";
                execution=join.request)
            run.frontier=nothing
        elseif node.kind=="ExpectedRows"
            t=joint_prediction_unresolved(evaluation,args,node.header,node.layout)
            if isnothing(t)
                isnothing(run.frontier) && (run.frontier=begin_relation_product(args))
                f=run.frontier
                advance_relation_product!(run,evaluation,node,f)
                f.done || continue
                t=finite_relation_result(evaluation,"expected_rows",node.header,f.rows,args;detail=node.name,role=:prediction)
            end
            run.frontier=nothing
        elseif node.kind=="CountDistinct"
            links=requested ? NamedTuple[] : nothing
            t=apply_relation_operator(evaluation,node.kind,args,node.layout;purpose=run.purpose,
                count_query=node.count_query,count_reads=links)
        else
            t=apply_relation_operator(evaluation,node.kind,args,node.layout;purpose=run.purpose)
        end
        t.columns==node.header || error("Execution returned an incompatible relation")
        result=restrict_relation(evaluation,live_relation_table(evaluation,t),node.range)
        push!(run.tables,result)
        push!(run.node_reads,reads)
        if node.kind!="Atom"
            origin=(kind=:relation_expression,key=node.cachekey,scope=scope_identity(evaluation.scope))
            owner="slice/"*last(node.cachekey)
            inputs=String["slice/"*last(run.nodes[i].cachekey) for i in node.inputs if run.nodes[i].kind!="Atom"]
            register_relation_consumer!(evaluation,owner,origin,result,reads;inputs)
            entry=(;table=result,reads,receipt=relation_cache_receipt(evaluation,reads,owner))
            if requested
                entry=merge(entry,(count_request=(run.identity,count_capture_key()),count_reads=Tuple(links)))
                run.nodes[run.position]=merge(node,(;entry.count_reads))
            end
            evaluation.expressions[node.cachekey]=entry
        end

        run.position+=1
    end
    done=run.position>length(run.nodes)
    # A suspended or invalidated request has not delivered a value. Release
    # only the dependencies of the completed execution, including cache hits.
    if done && !isnothing(count_reads)
        for node in run.nodes
            hasproperty(node,:count_reads) && append!(count_reads,node.count_reads)
        end
    end
    return (;status=done ? :completed : :incomplete,table=done ? last(run.tables) : nothing,work)
end

function relation_execution_position(run)
    f=run.frontier
    product=isnothing(f) ? nothing : (;f.build,f.left,f.right,positions=copy(f.positions),rows=length(f.rows))
    return (;run.identity,run.position,run.reused,product)
end

include("RelationRequests.jl")

function restrict_join_support!(worker,frontier,key)
    left=Tuple[]
    ids=Dict{Tuple,Int}()
    for (row,_) in frontier.inputs[1]
        k=key(row,1)
        if !haskey(ids,k)
            push!(left,k)
            ids[k]=length(left)
        end
    end
    right=collect(keys(frontier.right_index))
    isempty(left) || isempty(right) || begin
        # Send one label per distinct right key. Left keys are numbered
        # by first occurrence, independent of the original row identity.
        input=IOBuffer()
        println(input,"57 ",length(left))
        println(input,length(right))
        println(input,join((get(ids,k,length(left)+i) for (i,k) in pairs(right)),' '))
        raw=NativeActionCategory.exchange(worker,input,"join_support")
        width=length(raw)÷2
        length(raw)==2width && width<=min(length(left),length(right)) ||
            error("Invalid pullback projections")
        selected=Dict{Tuple,Vector{Int}}()
        for i in 1:width
            l=left[raw[i]]
            r=right[raw[width+i]]
            isequal(l,r) && !haskey(selected,l) || error("Wrong join correspondence")
            selected[l]=frontier.right_index[r]
        end
        frontier.right_index=selected
    end
end
