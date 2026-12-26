constraint_term(op,args...) = Dict("op"=>op,"args"=>collect(args))
constraint_value(value::Bool) = Dict("sort"=>"Bool","value"=>value)
constraint_value(value::Integer) = Dict("sort"=>"Int","value"=>value)
constraint_variable(name) = Dict("var"=>name)

function boolean_connective(values,decisive::Bool)
    all(value->value isa Union{Bool,Nothing},values) ||
        throw(ArgumentError("Boolean constraint needs Boolean operands"))
    any(value->value === decisive,values) && return decisive
    return any(isnothing,values) ? nothing : !decisive
end

function evaluate_constraint(expr,variables)
    haskey(expr,"var") && return variables[expr["var"]]
    if haskey(expr,"value")
        value = expr["value"]
        sort = expr["sort"]
        valid = sort == "Bool" ? value isa Bool : sort == "Int" ? strict_integer(value) : false
        valid && return value
        sort == "Real" && value isa String || throw(ArgumentError("Invalid constraint constant"))
        parts = split(value,'/';limit=2)
        return parse(BigInt,first(parts)) // (length(parts) == 1 ? 1 : parse(BigInt,last(parts)))
    end
    args = [evaluate_constraint(child,variables) for child in expr["args"]]
    op = expr["op"]
    op == "and" && return boolean_connective(args,false)
    op == "or" && return boolean_connective(args,true)
    any(isnothing,args) && return nothing
    op == "not" && return !only(args)
    op == "eq" && return allequal(args)
    op == "distinct" && return allunique(args)
    op == "ite" && return args[1] ? args[2] : args[3]
    func = get(Dict("lt"=>(<),"le"=>(<=),"gt"=>(>),"ge"=>(>=),
        "add"=>(+),"subtract"=>(-),"multiply"=>(*)),op,nothing)
    isnothing(func) && throw(ArgumentError("Unsupported typed constraint"))
    return func(args...)
end

function checked_constraint_query!(worker,snapshot,variables,assertions)
    input = (;variables,assertions)
    result = merge(compute_request!(worker,snapshot,"solve",input),(;input))
    compute_has_value(result) || return result
    status = result.value["status"]
    if status == "sat"
        model = result.value["model"]
        Set(keys(model)) == Set(keys(variables)) || error("Constraint solver omitted model variables")
        assignment = Dict{String,Any}(name => evaluate_constraint(Dict("sort"=>sort,
            "value"=>sort == "Int" ? parse(BigInt,model[name]) : model[name]),Dict())
            for (name,sort) in variables)
        all(evaluate_constraint(assertion,assignment) === true for assertion in assertions) ||
            error("Constraint solver supplied an invalid witness")
    elseif status != "unsat"
        error("Constraint solver supplied an invalid answer")
    end
    return result
end

constraint_bind(name,value) = constraint_term("eq",constraint_variable(name),constraint_value(value))
function pending_constraint(stage,result)
    reason = result.value isa AbstractDict ? get(result.value,"reason",result.semantic_status) : result.execution_status
    return (;status="pending",stage,reason)
end

decided_constraint_rows(samples,width) = all(s->s.expected isa Bool && length(s.features)==width &&
    all(v->v isa Bool,s.features),samples)

"""Two copies of a nonempty, frozen relation, sharing only their complete readable view."""
function constraint_determinacy!(worker,snapshot,samples)
    isempty(samples) && return (;status="empty_domain")
    width = length(first(samples).features)
    decided_constraint_rows(samples,width) || return (;status="unreadable")
    # Exact tuple equality, including the empty tuple. Compress the view only,
    # never the rows or their answers, so both original witnesses survive.
    representatives = Dict{Tuple,Int}()
    classes = [get!(representatives,Tuple(row.features),i) for (i,row) in enumerate(samples)]
    side(prefix) = constraint_term("or",[constraint_term("and",
        constraint_bind(prefix*"_row",i),constraint_bind("view",classes[i]),
        constraint_bind(prefix*"_answer",row.expected)) for (i,row) in enumerate(samples)]...)
    variables = Dict("left_row"=>"Int","view"=>"Int","left_answer"=>"Bool")
    left = side("left")
    feasible = checked_constraint_query!(worker,snapshot,variables,[left])
    compute_has_value(feasible) || return pending_constraint("domain",feasible)
    feasible.value["status"]=="sat" || error("Nonempty policy rows have no model")
    pair = checked_constraint_query!(worker,snapshot,merge(variables,Dict("right_row"=>"Int","right_answer"=>"Bool")),
        [left,side("right"),constraint_term("distinct",constraint_variable("left_answer"),constraint_variable("right_answer"))])
    compute_has_value(pair) || return pending_constraint("pair",pair)
    if pair.value["status"]=="unsat"
        all(samples[c].expected==samples[i].expected for (i,c) in enumerate(classes)) ||
            error("A policy conflict was omitted by the solver")
        return (;status="determined")
    end
    model = pair.value["model"]
    i,j = parse(Int,model["left_row"]),parse(Int,model["right_row"])
    samples[i].features==samples[j].features && samples[i].expected!=samples[j].expected ||
        error("Policy conflict cannot be replayed on the source rows")
    return (;status="insufficient",left=i,right=j)
end

"""Cover all opposite-answer pairs indistinguishable in the original vocabulary.

An equality test on either command separates a pair with different commands.
Equal commands give an empty clause, blocking the entire refinement. Sources
are one-based positions in the frozen incidence, including repeated pairs.
"""
function constraint_command_cover(samples,commands)
    length(samples)==length(commands) || throw(DimensionMismatch("One command per training row required"))
    any(isnothing,commands) && return nothing
    isempty(samples) || decided_constraint_rows(samples,length(first(samples).features)) || return nothing
    domain = sort!(unique(commands))
    column = Dict(command=>j for (j,command) in enumerate(domain))
    prior = Dict{Tuple,Vector{Int}}()
    clauses = Vector{Int}[]
    sources = Tuple{Int,Int}[]
    for (j,row) in enumerate(samples)
        view = Tuple(row.features)
        for i in get(prior,(view,!row.expected),())
            a,b = column[commands[i]],column[commands[j]]
            push!(clauses,a==b ? Int[] : [a,b])
            push!(sources,(i,j))
        end
        push!(get!(Vector{Int},prior,(view,row.expected)),j)
    end
    return (;domain,cover=minimal_distinction_cover(clauses;sources))
end

"""Challenge a proposed guard on the same observed relation using only its read set."""
function constraint_guard_rewrite!(worker,snapshot,samples,names,used,guard)
    isempty(samples) && return (;status="empty_domain")
    decided_constraint_rows(samples,length(names)) || return (;status="unreadable")
    reads = findall(in(used),names)
    variables = Dict("row"=>"Int","answer"=>"Bool")
    for j in reads
        variables[names[j]] = "Bool"
    end
    domain = constraint_term("or",[constraint_term("and",constraint_bind("row",i),
        constraint_bind("answer",s.expected),[constraint_bind(names[j],s.features[j]) for j in reads]...)
        for (i,s) in enumerate(samples)]...)
    result = checked_constraint_query!(worker,snapshot,variables,
        [domain,constraint_term("distinct",constraint_variable("answer"),guard)])
    compute_has_value(result) || return pending_constraint("rewrite",result)
    mismatches = findall(s->evaluate_constraint(guard,Dict(zip(names,s.features))) !== s.expected,samples)
    if result.value["status"] == "sat"
        row = parse(Int,result.value["model"]["row"])
        row in mismatches || error("Guard counterexample failed replay")
        return (;status="counterexample",row)
    end
    isempty(mismatches) || error("Synthesized policy guard failed replay")
    return (;status="verified")
end

function constraint_implication!(worker,snapshot,variables,domain,premise,consequence)
    assumptions = [domain,premise]
    feasible = checked_constraint_query!(worker,snapshot,variables,assumptions)
    compute_has_value(feasible) ||
        return (;status=:unknown,feasible,counterexample=nothing)
    feasible.value["status"] == "unsat" && return (;status=:empty_premise,feasible,counterexample=nothing)
    checked = checked_constraint_query!(worker,snapshot,variables,[assumptions;[constraint_term("not",consequence)]])
    compute_has_value(checked) ||
        return (;status=:unknown,feasible,counterexample=checked)
    return (;status=checked.value["status"] == "unsat" ? :proven : :refuted,feasible,counterexample=checked)
end

function resource_constraint_proof!(worker,proposal,snapshot)
    length(proposal.tests) == 1 || return nothing
    test = only(proposal.tests)
    test.scope in (:bound,:replicated) || return nothing
    constraints = Dict{String,Any}[]
    bindings = Dict{String,Any}[]
    consequences = Dict{String,Any}[]
    variables = Dict{String,String}()
    for (index,fragment) in enumerate(test.fragments)
        isnothing(fragment) && return (;status=:unknown,feasible=nothing,counterexample=nothing)
        fragment.family == :measurement || continue
        isnothing(fragment.expected) && return (;status=:unknown,feasible=nothing,counterexample=nothing)
        name = "resource_" * string(index)
        variables[name] = "Int"
        variable = constraint_variable(name)
        limit = constraint_value(meter_length(fragment.binding.face.box))
        nonnegative = constraint_value(0)
        within(value) = constraint_term("and",constraint_term("ge",value,nonnegative),
            constraint_term("le",value,limit))
        push!(constraints,within(variable))
        push!(bindings,constraint_term("eq",variable,constraint_value(fragment.value)))
        push!(consequences,within(constraint_term("add",variable,
            constraint_value(fragment.expected-fragment.value))))
    end
    isempty(variables) && return nothing
    return constraint_implication!(worker,snapshot,variables,constraint_term("and",constraints...),
        constraint_term("and",bindings...),constraint_term("and",consequences...))
end
