# Compile the same reading graph both as an executable and as a term of
# the established anti-unification language. Instance bindings are slots.
function process_signature()
    Dict(String(key)=>primitive(String.(spec.inputs),String(spec.result))
        for (key,spec) in AdjacentEffects.ReadCatalog)
end

function process_term(graph::AdjacentEffects.ReadGraph,root;limit=65536)
    seen=Dict{Int,ConceptTerm}()
    sizes=Dict{Int,Int}()
    width=length(graph.ports)
    function visit(id)::ConceptTerm
        get!(seen,id) do
            sizes[id]=1
            id<=width && return Slot(id-1)
            op,inputs=graph.ops[id-width]
            children=ConceptTerm[visit(i) for i in inputs]
            sizes[id]+=sum(i->sizes[i],inputs)
            sizes[id]<=limit || throw(ArgumentError("term expansion limit"))
            Call(String(op),children)
        end
    end
    checkbounds(Bool,graph.kinds,root) || throw(ArgumentError("invalid reading root"))
    term=visit(root)
    signature=process_signature()
    slots=String.(graph.kinds[1:width])
    info=infer_term(term,signature;slots)
    info.sort==String(graph.kinds[root]) || error("different read type")
    (;term,slots,info)
end

function process_abstraction(left,i,right,j)
    a=process_term(left,i)
    b=process_term(right,j)
    common=anti_unify(a.term,b.term,process_signature();left_slots=a.slots,right_slots=b.slots)
    isnothing(common) && return nothing
    render_term(instantiate_term(common.pattern,common.left_args))==render_term(a.term) &&
        render_term(instantiate_term(common.pattern,common.right_args))==render_term(b.term) ||
        error("irreversible reading generalization")
    common
end

function process_dimension(name,graph,id)
    g,roots=AdjacentEffects.read_slice(graph,(id,))
    kind=g.kinds[only(roots)]
    unit,frame=AdjacentEffects.ReadTypes[kind]
    phase=any(p->p.phase==:after,g.ports) ? :after :
        any(p->p.phase==:projected,g.ports) ? :indexed : :before
    uses=phase==:after ? (:verify,) : (:predict,:plan,:verify)
    ports=[(;role=String(p.name),sort=String(p.kind),phase=String(p.phase)) for p in g.ports]
    ops=[(;op=String(op),args=collect(args)) for (op,args) in g.ops]
    program=(;language="public-process",version=1,ports,ops)
    DimensionDefinition(name,kind,String(unit);clock=:window,frame,phase,uses,program)
end

"""Recompile a dimension only if it has precisely the stored contract."""
function compile_process_dimension(d::DimensionDefinition)
    isnothing(d.program) && throw(ArgumentError("missing public reading"))
    code=parse_json(d.program)
    code["language"]=="public-process" && code["version"]==1 ||
        throw(ArgumentError("unsupported public reading"))
    ports=[AdjacentEffects.ReadPort(Symbol(p["role"]),Symbol(p["sort"]),Symbol(p["phase"]))
        for p in code["ports"]]
    graph=AdjacentEffects.ReadGraph(ports...)
    for op in code["ops"]
        args=op["args"]
        all(positive_integer,args) || throw(ArgumentError("invalid operand"))
        AdjacentEffects.compose_read!(graph,Symbol(op["op"]),Int.(args)...)
    end
    root=length(graph.kinds)
    root>0 && dimension_material(process_dimension(d.name,graph,root))==dimension_material(d) ||
        throw(ArgumentError("different public reading contract"))
    (;graph,root)
end

"""Generalize the executable relations after checking both expansions."""
function shared_effect(left,right)
    function compile(row)
        (;before,change,diagram,selection)=row
        instance=AdjacentEffects.effect_program(diagram,selection)
        isnothing(instance) && throw(ArgumentError("missing effect"))
        parts=AdjacentEffects.factor_edits(diagram,before,change.endpoint;selection)
        AdjacentEffects.effect_expansion(instance,before)==parts.common ||
            error("compiled effect differs")
        (;instance,parts...,event=change.event,command=change.command)
    end
    a=compile(left)
    b=compile(right)
    function generalize(x,y)
        process_abstraction(x.program.graph,x.root,y.program.graph,y.root)
    end
    term=generalize(a.instance,b.instance)
    (isnothing(term) || term.pattern isa Slot) && return nothing
    # The same local-rule body reads its value from the source member.
    # Use the compiled left body on the other side as an extra check.
    graph=a.instance.program.graph
    other=b.instance
    graph.kinds==other.program.graph.kinds && graph.ops==other.program.graph.ops ||
        return nothing
    AdjacentEffects.effect_expansion(a.instance,right.before;bindings=other.bindings)==b.common ||
        error("shared effect fails rebinding")
    (;term,program=a.instance.program,left=a,right=b)
end
