# Ordered attributed hyperedges and their string diagram are views of one
# ordinary term. The external ports are keyed by the event *and* role.
# Occurrences are not hash-consed: a second read remains a second read.
function open_relation_program(terms,ports,registry;boundary=())
    inputs=Dict(p.index=>p for p in ports)
    length(inputs)==length(ports) || throw(ArgumentError("Aliased public slots"))
    allunique([(p.source,p.phase,p.ref) for p in ports]) || throw(ArgumentError("Split shared role"))
    wires=NamedTuple[]
    function emit(t)
        args=Int[]
        if t isa Slot
            p=inputs[t.index]
            kind,op,sort,reads="read",t.index,p.sort,Int[]
        elseif t isa Literal
            sort=infer_term(t,registry).sort
            kind,op,reads="literal",t.value,Int[]
        elseif t isa Call
            signature=registry[t.name]
            args=Int[emit(a) for a in t.children]
            signature.inputs==[wires[i].sort for i in args] || throw(ArgumentError("Ill-typed operation"))
            all(i->1<=i<=length(args),signature.reads) || throw(ArgumentError("Unbound operation reader"))
            kind=t.name in boundary ? "boundary" : "call"
            op,sort,reads=t.name,signature.output,copy(signature.reads)
        else
            throw(ArgumentError("Only grounded programs are admissible"))
        end
        push!(wires,(;kind,op,sort,args,reads))
        return length(wires)
    end
    outputs=Int[emit(term) for term in terms]
    return (;version=1,ports=sort!(collect(ports);by=p->p.index),wires,outputs)
end

function lower_relation_program(graph,registry;boundary=())
    graph.version==1 || throw(ArgumentError("Unknown program representation"))
    terms=ConceptTerm[]
    for (i,w) in enumerate(graph.wires)
        all(k->1<=k<i,w.args) || throw(ArgumentError("Cyclic or missing role edge"))
        t=w.kind=="read" ? Slot(w.op) : w.kind=="literal" ? Literal(w.sort,w.op) :
            w.kind in ("call","boundary") ? Call(w.op,terms[w.args]) : throw(ArgumentError("Unknown edge kind"))
        push!(terms,t)
    end
    outputs=terms[graph.outputs]
    # Reject smuggled dead operations, changed read order, branches and
    # multiplicity, including otherwise well-typed rewiring.
    open_relation_program(outputs,graph.ports,registry;boundary)==graph ||
        throw(ArgumentError("Relation program lost a port or occurrence"))
    return outputs
end

function read_role_port(p,binding,invalid)
    lost=p.source in invalid || (p.source,p.phase,p.ref) in invalid
    return lost ? nothing : get(binding,p.ref,nothing)
end

# Pure application never dispatches a command. Relations preserve the
# ordered argument values, even when two slot values happen to agree.
function relation_application(name,args)
    name in ("vec","coord") && return Tuple(args)
    name in ("link","count_shift","display_shift","pigment","selection","marked","pair") &&
        return (operation=name,arguments=Tuple(args))
    return evaluate_pure_scalar_operation(name,Tuple(args))
end

function relation_result(status,value,failed,reads,calls,branches)
    return (;status,value,failed,reads,calls,branches)
end

# Execute the expression tree in the original program order. In particular,
# choose is strict (the registered scalar wire uses ifelse).
function run_relation_terms(terms,ports,binding;invalid=(),boundary=())
    sources=Dict(p.index=>p for p in ports)
    reads=Int[]
    calls=String[]
    branches=Tuple{Int,Int}[]
    ordinal=Ref(0)
    function visit(t)
        args=t isa Call ? Any[visit(a) for a in t.children] : ()
        ordinal[]+=1
        if t isa Literal
            return t.value
        elseif t isa Slot
            push!(reads,t.index)
            value=read_role_port(sources[t.index],binding,invalid)
            isnothing(value) && throw(:unknown)
            return value
        end
        t.name in boundary && throw(:boundary)
        push!(calls,t.name)
        t.name=="choose" && push!(branches,(ordinal[],first(args) ? 2 : 3))
        return relation_application(t.name,args)
    end
    try
        return relation_result(:value,Any[visit(t) for t in terms],nothing,reads,calls,branches)
    catch ex
        ex isa InterruptException && rethrow()
        ex isa Symbol && ex in (:boundary,:unknown) || ex isa OverflowError || rethrow()
        return relation_result(ex isa Symbol ? ex : :overflow,nothing,ordinal[],reads,calls,branches)
    end
end

# Independent linear execution of the string diagram. Each wire is fed
# by an already executed occurrence and each consumer keeps argument order.
function run_relation_diagram(graph,binding;invalid=())
    sources=Dict(p.index=>p for p in graph.ports)
    values=Any[]
    reads=Int[]
    calls=String[]
    branches=Tuple{Int,Int}[]
    for (i,w) in enumerate(graph.wires)
        fail(reason)=relation_result(reason,nothing,i,reads,calls,branches)
        if w.kind=="read"
            push!(reads,w.op)
            value=read_role_port(sources[w.op],binding,invalid)
            isnothing(value) && return fail(:unknown)
        elseif w.kind=="literal"
            value=w.op
        elseif w.kind=="boundary"
            return fail(:boundary)
        else
            w.kind=="call" || throw(ArgumentError("Unregistered operation"))
            push!(calls,w.op)
            args=values[w.args]
            w.op=="choose" && push!(branches,(i,first(args) ? 2 : 3))
            value=try
                relation_application(w.op,args)
            catch ex
                ex isa OverflowError || rethrow()
                return fail(:overflow)
            end
        end
        push!(values,value)
    end
    return relation_result(:value,values[graph.outputs],nothing,reads,calls,branches)
end

function bound_effect_program(output,interfaces,joined,roles,terms)
    joined.status==:bound && joined.resolution==:closed_single && joined.binding.complete &&
        length(joined.binding.rows)==1 && isnothing(joined.binding.cursor) ||
        throw(ArgumentError("Unresolved joint role assignment"))
    length(terms)==length(interfaces)==length(roles) || throw(ArgumentError("Lost an effect port"))
    inputs=Dict{Int,NamedTuple}()
    binding=only(joined.binding.rows)
    root="event-"*output.event_id
    get(binding,root,nothing)==output.event_id &&
        get(binding,"action-"*output.event_id,nothing)==semantic_hash(output.action) &&
        get(binding,"state-"*output.before_id,nothing)==(output.before_id,output.frame_before) &&
        get(binding,"state-"*output.event_id,nothing)==(output.event_id,output.frame_after) &&
        get(binding,"public-prefix-through-"*output.before_id,nothing)==output.before_id ||
        throw(ArgumentError("Substituted effect source"))
    for (c,(before,after)) in zip(interfaces,roles)
        c.event==root && c.complete && any(row->all(k->haskey(binding,k) &&
            order_binding_equal(row[k],binding[k]),keys(row)),c.rows) ||
            throw(ArgumentError("Mixed effect roots or stale assignment"))
        for (index,ref) in ((before,c.before),(after,c.after))
            sort,phase=joined.types[ref]
            source=phase=="before" ? output.before_id : output.event_id
            p=(;index,ref,sort,phase,source)
            get!(inputs,index,p)==p || throw(ArgumentError("Distinct roles assigned to the same slot"))
        end
    end
    registry=evidence_signature()
    graph=open_relation_program(terms,values(inputs),registry)
    lowered=lower_relation_program(graph,registry)
    render_term.(lowered)==render_term.(terms) || error("Changed ordered effect program")
    original=run_relation_terms(terms,graph.ports,binding)
    diagram=run_relation_diagram(graph,binding)
    original.status==:value && original==diagram || error("Unfaithful effect diagram")
    proof=(;graph,result=response_digest(original),inputs=length(inputs),calls=length(original.calls))
    return (;terms=lowered,proof)
end

"""Keep every ordered read, including two visits to the same free slot.
The lowered graph has already been checked against the ordinary grammar."""
function lower_open_reads(graph,registry,operation,frames,host;purpose,phase,boundary=())
    lower_relation_program(graph,registry;boundary)
    sources=Dict(p.index=>p for p in graph.ports)
    sites=NamedTuple[]
    for (ordinal,w) in pairs(graph.wires)
        w.kind=="read" || continue
        port=sources[w.op]
        string(phase)==string(port.phase) || error("Inaccessible open-program phase")
        push!(sites,computation_site(operation,(port.ref,);port=ordinal,reads=(port.source,)))
    end
    return lower_computation_requests(sites,frames,host;purpose,phase,
        allowed=Tuple(unique(p.source for p in graph.ports)))
end
