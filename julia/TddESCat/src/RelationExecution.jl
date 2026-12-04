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
    registry,definitions=registry_from(signature,library)
    root=decode_program(term isa AbstractString ? term : render_term(term),registry)
    sort=wire_sort(root,registry;slots)
    header=query_columns(signature,sort)
    range=isnothing(pattern) ? Tuple(nothing for _ in header) : Tuple(pattern)
    length(range)==length(header) || throw(ArgumentError("Requested range arity differs"))
    all(isnothing(v) || relation_value(c[1],v) for (v,c) in zip(range,header)) || error("Invalid range value")
    nodes=NamedTuple[]
    index=Dict{Tuple,Int}()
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
            binding=only(w["args"])
            binding["kind"]=="Slot" && binding["index"]==evaluation.slot &&
                layout["phase"]==evaluation.scope.phase || error("Atom has a different scene or phase")
            layout["phase"]=="transition" && evaluation.scope.view!="receipt-source" && error("A receipt transition requires its public source")
            inputs=Int[]
        else
            kind=="ExpectedRows" && purpose!=:prediction && error("ExpectedRows requires a prediction consumer")
            headers=[query_columns(signature,t) for t in op["inputs"]]
            patterns=relation_input_ranges(kind,layout,r,headers)
            inputs=[compile(arg,rng) for (arg,rng) in zip(w["args"],patterns)]
        end
        cachekey=("ranged-"*string(purpose),semantic_hash([evaluation.cutoff,evaluation.slot,slots,wire_text(w),r]))
        push!(nodes,(;name,kind,layout,header=output,range=r,inputs,cachekey))
        return index[key]=length(nodes)
    end
    compile(root,range)
    id=semantic_hash([scope_identity(evaluation.scope),evaluation.cutoff,evaluation.slot,slots,String(purpose),wire_text(root),range])
    return RelationExecution(id,purpose,scope_identity(evaluation.scope),evaluation.cutoff,evaluation.slot,nodes,RelationTable[],1,nothing,Dict(),Dict{Tuple{String,Tuple},RelationRead}[],copy(evaluation.withdrawn),0,registry,definitions)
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

function advance_relation_execution!(run,evaluation,limit)
    positive_integer(limit) || throw(ArgumentError("Invalid relation execution slice"))
    run.scene==scope_identity(evaluation.scope) && run.cutoff==evaluation.cutoff && run.slot==evaluation.slot && run.withdrawn==evaluation.withdrawn ||
        return (;status=:invalidated,table=nothing,work=0)
    all(r->relation_read_current(r,evaluation;preserve_proof=true),values(run.reads)) ||
        return (;status=:invalidated,table=nothing,work=0)
    work=0
    for _ in 1:limit
        run.position>length(run.nodes) && break
        work+=1
        node=run.nodes[run.position]
        args=run.tables[node.inputs]
        reads=Dict{Tuple{String,Tuple},RelationRead}()
        foreach(child->merge!(reads,run.node_reads[child]),node.inputs)
        cached=get(evaluation.expressions,node.cachekey,nothing)
        reusable=isnothing(run.frontier) && !isnothing(cached) && cached.reads==reads &&
            (isempty(evaluation.withdrawn) || same_relation(live_relation_table(evaluation,cached.table),cached.table))
        if reusable
            push!(run.tables,cached.table)
            push!(run.node_reads,reads)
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
        elseif node.kind in ("Join","ExpectedRows")
            t=node.kind=="ExpectedRows" ? joint_prediction_unresolved(evaluation,args,node.header,node.layout) : nothing
            if isnothing(t)
                isnothing(run.frontier) && (run.frontier=begin_relation_product(args))
                f=run.frontier
                advance_relation_product!(run,evaluation,node,f)
                f.done || continue
                t=if node.kind=="Join"
                    result=finite_relation_result(evaluation,"join",node.header,f.rows,args;detail=node.layout)
                    record_relation_operation!(evaluation,"Join",args,node.layout,result,"resumable-index")
                else
                    finite_relation_result(evaluation,"expected_rows",node.header,f.rows,args;detail=node.name,role=:prediction)
                end
            end
            run.frontier=nothing
        else
            t=apply_relation_operator(evaluation,node.kind,args,node.layout)
        end
        t.columns==node.header || error("Execution returned an incompatible relation")
        result=restrict_relation(evaluation,live_relation_table(evaluation,t),node.range)
        push!(run.tables,result)
        push!(run.node_reads,reads)
        if node.kind!="Atom"
            origin=(kind=:relation_expression,key=node.cachekey,scope=scope_identity(evaluation.scope))
            register_relation_consumer!(evaluation,"slice/"*last(node.cachekey),origin,result,reads)
            evaluation.expressions[node.cachekey]=(;table=result,reads)
        end

        run.position+=1
    end
    done=run.position>length(run.nodes)
    return (;status=done ? :completed : :incomplete,table=done ? last(run.tables) : nothing,work)
end

function relation_execution_position(run)
    f=run.frontier
    product=isnothing(f) ? nothing : (;f.build,f.left,f.right,positions=copy(f.positions),rows=length(f.rows))
    return (;run.identity,run.position,run.reused,product)
end
