# The objects manipulated here are producers of candidate read programs.
# No public action, game label, expected output or user Julia code is a
# node. The only replaceable edge is upstream of the old search's fork.
const READ_GENERATOR_VERSION=1
const GENERATOR_SIGNALS=("earlier","cheaper","less_private","wider","same_degree",
    "shares","already_paid","same_inputs","mandatory","covers","no_extra","same_quote",
    "unshared_less","unshared_equal")
const GENERATOR_SELECTORS=("first","last","min_private","min_quote","max_reuse","max_degree","min_degree")

function generation_question(cuts,costs;reads=())
    n=length(costs)
    isempty(reads) || length(reads)==n || throw(DimensionMismatch("Missing read prices"))
    prices=section_dependencies(reads)
    all(p->strict_integer(p) && p>=0,costs) || throw(ArgumentError("Invalid port price"))
    sum(big,costs;init=big(0))+sum(values(prices);init=big(0))<=typemax(Int) ||
        throw(ArgumentError("Generator price outside machine range"))
    rows=Vector{Int}[]
    for row in cuts
        !isempty(row) && all(i->strict_integer(i) && 1<=i<=n,row) && allunique(row) ||
            throw(ArgumentError("Invalid or empty obligation"))
        push!(rows,sort!(Int[row...]))
    end
    # Intern resource identities by first occurrence. The graph depends
    # only on sharing and prices, never the original name of an index.
    keys=String[]
    resources=Vector{Int}[]
    for i in 1:n
        group=Int[]
        if !isempty(reads)
            for (key,_) in get(reads[i],:inputs,())
                key in keys || push!(keys,key)
                push!(group,findfirst(==(key),keys))
            end
        end
        push!(resources,sort!(unique!(group)))
    end
    return (;rows,costs=collect(Int,costs),resources,prices=Int[prices[k] for k in keys])
end

function read_generation_inputs(q)
    n=length(q.costs)
    length(q.resources)==n && all(v->v isa Int && v>=0,Iterators.flatten((q.costs,q.prices))) &&
        sum(big,q.costs;init=big(0))+sum(big,q.prices;init=big(0))<=typemax(Int) ||
        error("Unpriced generator ports")
    for (sets,limit) in ((q.rows,n),(q.resources,length(q.prices))), s in sets
        issorted(s) && allunique(s) && all(i->i isa Int && 0<i<=limit,s) ||
            error("Changed generator wiring")
    end
    any(isempty,q.rows) && error("Cannot solve an open or impossible read obligation")
    reads=[(;inputs=[(string(j),q.prices[j]) for j in r]) for r in q.resources]
    return (;cuts=BitSet.(q.rows),costs=q.costs,reads,prices=section_dependencies(reads))
end

# Open graph in topological order. The entry is the priced residual,
# the exit an ordered set of search children. A rule can use either
# boundary and any number of predicate arguments, never change a sink.
function generation_node(op,sort,args=Int[],value=0)
    return (;op,sort,args=Int[args...],value=Int(value))
end

function check_generation_graph(nodes)
    !isempty(nodes) && first(nodes)==generation_node("input","residual") &&
        last(nodes).op=="expand" || error("Wrong open generator boundary")
    live=BitSet([length(nodes)])
    for i in reverse(eachindex(nodes))
        n=nodes[i]
        i in live && all(j->j isa Int && 1<=j<i,n.args) && n.value isa Int ||
            error("Dangling or circular generator edit")
        union!(live,n.args)
        sorts=String[nodes[j].sort for j in n.args]
        correct=if n.op=="input"
            i==1
        elseif n.op=="pivot"
            sorts==["residual"] && n.sort=="ports" && n.value==0
        elseif n.op=="bind"
            sorts==["residual","ports"] && n.sort=="pair" && n.value in eachindex(GENERATOR_SELECTORS)
        elseif n.op=="test"
            sorts==["pair"] && n.sort=="bits" && 1<=abs(n.value)<=length(GENERATOR_SIGNALS)+2
        elseif n.op in ("rewrite","close")
            length(sorts)>=2 && sorts[1:2]==["ports","pair"] && all(==("bits"),sorts[3:end]) &&
                n.sort=="ports" && n.value==0 && nodes[n.args[2]].args==[1,n.args[1]] &&
                all(j->nodes[j].args==[n.args[2]] &&
                    (n.op=="close" || abs(nodes[j].value)<=length(GENERATOR_SIGNALS)),n.args[3:end])
        elseif n.op=="expand"
            i==length(nodes) && sorts==["ports"] && n.sort=="children" && n.value==0
        else
            false
        end
        correct || error("Ill-typed or unauthorized generator patch")
    end
    return true
end

function generator_rule(selector,tests)
    selector isa Int && selector in eachindex(GENERATOR_SELECTORS) &&
        all(i->i isa Int && abs(i) in eachindex(GENERATOR_SIGNALS),tests) &&
        issorted(abs.(tests)) && allunique(abs.(tests)) || throw(ArgumentError("Unknown predicate program"))
    return (;selector,tests=Int[tests...])
end

function conclusion_rule(selector,tests)
    selector isa Int && selector in eachindex(GENERATOR_SELECTORS) &&
        all(i->i isa Int && 1<=abs(i)<=length(GENERATOR_SIGNALS)+2,tests) &&
        issorted(abs.(tests)) && allunique(abs.(tests)) || throw(ArgumentError("Unknown residual predicate"))
    return (;selector,tests=Int[tests...],op="close")
end

closes_residual(rule)=get(rule,:op,nothing)=="close"
canonical_generator_rule(rule)=(closes_residual(rule) ? conclusion_rule : generator_rule)(rule.selector,rule.tests)

function build_generator(rules=())
    nodes=NamedTuple[generation_node("input","residual"),generation_node("pivot","ports",[1])]
    for rule in rules
        canonical_generator_rule(rule)==rule || error("Unbound generator rule")
        base=length(nodes)
        push!(nodes,generation_node("bind","pair",[1,base],rule.selector))
        pair=length(nodes)
        for t in rule.tests
            push!(nodes,generation_node("test","bits",[pair],t))
        end
        push!(nodes,generation_node(get(rule,:op,"rewrite"),"ports",base:length(nodes)))
    end
    push!(nodes,generation_node("expand","children",[length(nodes)]))
    check_generation_graph(nodes)
    data=(;version=READ_GENERATOR_VERSION,nodes)
    return (;data...,definition=semantic_hash(data))
end

function generation_rules(generator)
    check_generation_graph(generator.nodes)
    rules=NamedTuple[]
    for node in generator.nodes
        node.op in ("rewrite","close") || continue
        bind=generator.nodes[node.args[2]]
        constructor=node.op=="close" ? conclusion_rule : generator_rule
        push!(rules,constructor(bind.value,[generator.nodes[i].value for i in node.args[3:end]]))
    end
    allunique(rules) && generator==build_generator(rules) || error("Irreproducible generator")
    return rules
end

function splice_generator(parent,rule)
    old=generation_rules(parent)
    rule in old && error("Repeated generator edit")
    canonical_generator_rule(rule)==rule || error("Unexpected edit payload")
    child=build_generator([old;NamedTuple[rule]])
    cut=length(parent.nodes)
    parent.nodes[1:cut-1]==child.nodes[1:cut-1] || error("Altered shared generator prefix")
    patch=(;parent=parent.definition,child=child.definition,entry=1,boundary=cut-1,
        removed=last(parent.nodes),inserted=child.nodes[cut:end-1],exit=last(child.nodes))
    return (;child,patch)
end

function apply_generator_patch(parent,patch)
    patch.parent==parent.definition && patch.entry==1 && patch.boundary==length(parent.nodes)-1 &&
        patch.removed==last(parent.nodes) || error("Different generator boundary")
    generation_rules(parent)
    nodes=[parent.nodes[1:patch.boundary];patch.inserted;NamedTuple[patch.exit]]
    candidate=(;parent.version,nodes,definition=patch.child)
    rules=generation_rules(candidate)
    length(rules)==length(generation_rules(parent))+1 && splice_generator(parent,last(rules)).patch==patch ||
        error("An edit may not alter the verifier or existing generator program")
    return candidate
end

# Measure only adjacent alternatives of the actual unsatisfied clause.
# No candidate tuple is formed across other clauses or their Cartesian
# product. Sources paid by the fixed prefix are free on both branches.
# A search uses one temporary price table. Its branch is consumed before
# descent and no proof may keep references into the scratch arrays.
struct GenerationScratch
    paid::BitSet
    degree::Vector{Int}
    quote_cost::Vector{Int}
    reuse::Vector{Int}
end
GenerationScratch(n)=GenerationScratch(BitSet(),zeros(Int,n),zeros(Int,n),zeros(Int,n))

function generation_context(q,selected,missing,branch,buffer=GenerationScratch(length(q.costs)))
    paid=empty!(buffer.paid)
    for p in selected
        union!(paid,q.resources[p])
    end
    degree=fill!(buffer.degree,0)
    for row in missing, i in row
        degree[i]+=1
    end
    quote_cost=copyto!(buffer.quote_cost,q.costs)
    reuse=fill!(buffer.reuse,0)
    for i in branch, s in q.resources[i]
        if s in paid
            reuse[i]+=q.prices[s]
        else
            quote_cost[i]+=q.prices[s]
        end
    end
    return (;q,paid,missing,degree,quote_cost,reuse)
end

function generation_target(ctx,branch,selector)
    # Ties use the incumbent's port order, independent of source names.
    selector==1 && return first(branch)
    selector==2 && return last(branch)
    measure=selector==3 ? ctx.q.costs : selector==4 ? ctx.quote_cost :
        selector==5 ? ctx.reuse : ctx.degree
    return selector in (5,6) ? argmax(i->measure[i],branch) : argmin(i->measure[i],branch)
end

function generation_signal(ctx,x,y,signal)
    q=ctx.q
    signal==1 && return y<x
    signal==2 && return ctx.quote_cost[y]<ctx.quote_cost[x]
    signal==3 && return q.costs[y]<q.costs[x]
    signal==4 && return ctx.degree[y]>ctx.degree[x]
    signal==5 && return ctx.degree[y]==ctx.degree[x]
    signal==6 && return !isdisjoint(q.resources[x],q.resources[y])
    signal==7 && return ctx.reuse[y]>0
    signal==8 && return q.resources[x]==q.resources[y]
    signal==9 && return ctx.degree[y]==length(ctx.missing)
    signal==10 && return all(r->!(x in r) || y in r,ctx.missing)
    signal==11 && return all(r->r in ctx.paid || r in q.resources[x],q.resources[y])
    signal==12 && return ctx.quote_cost[y]==ctx.quote_cost[x]
    if signal in (13,14)
        amount=q.costs[y]+sum((q.prices[i] for i in q.resources[y]
            if !(i in ctx.paid || i in q.resources[x]));init=0)
        return signal==13 ? amount<q.costs[x] : amount==q.costs[x]
    end
    error("Unreadable generator feature")
end

# This check is outside the editable graph. For ANY continuation of x,
# the same continuation with x replaced by y hits all obligations. Count
# the entire possible increment for y, and assume only x's private cost
# can be reclaimed. If y was present already, cardinality strictly drops.
function checked_exchange(ctx,x,y)
    q=ctx.q
    x!=y && ctx.degree[x]<=ctx.degree[y] || return nothing
    extra=q.costs[y]
    for s in q.resources[y]
        if s ∉ ctx.paid && s ∉ q.resources[x]
            extra+=q.prices[s]
        end
    end
    (extra,y)<(q.costs[x],x) || return nothing
    for r in ctx.missing
        x in r && y ∉ r && return nothing
    end
    return (;from=x,to=y,cover=ctx.degree[x],bound=extra,private=q.costs[x])
end

# A solved child can replace recursion only with a lower bound for the
# entire residual. Every extension must hit this pivot or be replaceable
# by an earlier exchange proof. Its first pivot member costs at least
# the cheapest standalone increment, even with shared resources. More
# ports lose a tie on cardinality. The final tie is the original ordinal.
struct ClosedReadExtension
    port::Int
    charge::Int
end

function cheapest_extension(ctx,active,y)
    bill=(ctx.quote_cost[y],y)
    return all(i->bill<=(ctx.quote_cost[i],i),active)
end

function conclusion_signal(ctx,active,y,k)
    k==15 && return length(active)==1
    k==16 && return cheapest_extension(ctx,active,y)
    return generation_signal(ctx,first(active),y,k)
end

function checked_conclusion(ctx,active,y)
    y in active && ctx.degree[y]==length(ctx.missing) && cheapest_extension(ctx,active,y) || return nothing
    return (;port=y,charge=ctx.quote_cost[y],covered=length(ctx.missing),alternatives=length(active))
end

# Keep the priced question concrete through the recursive search. The
# generator definition and its tests remain runtime data, so a new edit
# does not compile a fresh search implementation.
mutable struct ReadGenerationRun{Q<:NamedTuple}
    question::Q
    input::NamedTuple
    rules::Vector{NamedTuple}
    scratch::Union{Nothing,GenerationScratch}
    trace::Bool
    forks::Vector{NamedTuple}
    calls::Int
    created::Int
    removed::Int
    probes::Int
    refused::Int
    reads::Int
end

function check_generation_run(run::ReadGenerationRun,cuts,costs,reads,prices)
    input=run.input
    input.cuts===cuts && input.costs===costs && input.reads===reads && input.prices===prices &&
        run.question.costs===costs && run.calls==0 || error("Generator run does not own this problem")
    return nothing
end

function generate_read_extensions!(run::ReadGenerationRun,selected,missing,branches)
    run.calls+=1
    run.created+=length(branches)
    singleton=length(branches)==1
    may_close=singleton && any(closes_residual,run.rules)
    if !run.trace && (isempty(run.rules) || singleton && !may_close)
        return branches
    end
    active=branches
    proof=NamedTuple[]
    if !isempty(run.rules) && (!singleton || may_close)
        isnothing(run.scratch) && (run.scratch=GenerationScratch(length(run.question.costs)))
        ctx=generation_context(run.question,selected,missing,branches,run.scratch)
        for (k,entry) in pairs(run.rules)
            # Both shapes are validated by generation_rules before a pass.
            rule=entry::Union{@NamedTuple{selector::Int,tests::Vector{Int}},
                              @NamedTuple{selector::Int,tests::Vector{Int},op::String}}
            selector=rule.selector
            tests=rule.tests
            if closes_residual(rule)
                y=generation_target(ctx,active,selector)
                matched=true
                for test in tests
                    run.reads+=1
                    if conclusion_signal(ctx,active,y,abs(test))!=(test>0)
                        matched=false
                        break
                    end
                end
                matched || continue
                run.probes+=1
                solved=checked_conclusion(ctx,active,y)
                if isnothing(solved)
                    run.refused+=1
                    continue
                end
                run.removed+=length(active)
                run.trace && push!(run.forks,(;selected=collect(selected),pivot=collect(branches),
                    remaining=Int[],proof,conclusion=(;rule=k,solved...)))
                return ClosedReadExtension(y,solved.charge)
            end
            length(active)>1 || continue
            target=generation_target(ctx,active,selector)
            original=active
            for x in original
                x==target && continue
                matched=true
                for test in tests
                    run.reads+=1
                    if generation_signal(ctx,x,target,abs(test))!=(test>0)
                        matched=false
                        break
                    end
                end
                matched || continue
                run.probes+=1
                link=checked_exchange(ctx,x,target)
                if isnothing(link)
                    run.refused+=1
                    continue
                end
                if active===original
                    active=copy(original)
                end
                delete!(active,x)
                run.removed+=1
                run.trace && push!(proof,(;rule=k,link...))
            end
        end
    end
    if run.trace
        push!(run.forks,(;selected=collect(selected),pivot=collect(branches),remaining=collect(active),proof))
    end
    return active
end

function execute_generator(generator,q;limit=100000,trace=true)
    input=read_generation_inputs(q)
    rules=generation_rules(generator)
    return run_read_generator(q,input,rules,limit,trace)
end

function run_read_generator(q,input,rules,limit,trace)
    run=ReadGenerationRun(q,input,rules,nothing,trace,NamedTuple[],0,0,0,0,0,0)
    work=DiscoveryWork(limit)
    selected=minimum_read_cover(input.cuts,input.costs,work;input.reads,input.prices,execution=run)
    return (;status=isnothing(selected) ? "work_limit" : "solved",selected,states=work.used,
        run.calls,run.created,run.removed,run.probes,run.refused,run.reads,run.forks)
end

function compare_generation_decisions(before,after)
    complete=before.status=="solved" && after.status=="solved"
    complete && before.selected!=after.selected && error("Rewriting changed the least-cost reading")
    n=min(length(before.forks),length(after.forks))
    first=findfirst(i->before.forks[i]!=after.forks[i],1:n)
    if isnothing(first) && length(before.forks)!=length(after.forks)
        first=n+1
    end
    return (;complete,first,states=before.states-after.states,
        extensions=(before.created-before.removed)-(after.created-after.removed))
end

# A training root is opaque to the rule language. It is an independently
# checked connected component of sources, not a vote per materialized row.
function generation_example(parent,q,root,order;limit=100000)
    root isa String && !isempty(root) && positive_integer(order) || error("Unbound generator example")
    trace=execute_generator(parent,q;limit)
    material=(;parent=parent.definition,q,root,order,limit,trace)
    return (;material...,id=semantic_hash(material))
end

function check_generation_example(parent,example)
    example.parent==parent.definition && example==generation_example(parent,example.q,example.root,example.order;
        example.limit) || error("Changed or foreign generator example")
    return nothing
end

function edit_context(example,fork)
    residual=filter(row->isdisjoint(row,fork.selected),example.q.rows)
    argmin(length,residual)==fork.pivot && issubset(fork.remaining,fork.pivot) ||
        error("Unknown origin of the branch")
    return generation_context(example.q,fork.selected,residual,fork.remaining)
end

# Anti-unify at the boundary of the old fork. Its number of children,
# resource names and prior choices need not coincide. Repeated references
# to a target in one patch must instantiate to exactly the same child.
function collect_generation_repairs(parent,examples)
    tables=[Dict{Tuple,NamedTuple}() for _ in GENERATOR_SELECTORS]
    probes=avoided=0
    for (i,example) in pairs(examples)
        check_generation_example(parent,example)
        example.trace.status=="solved" || continue
        for (j,fork) in pairs(example.trace.forks)
            active=fork.remaining
            length(active)>1 || continue
            ctx=edit_context(example,fork)
            # Instantiate each distinct binder only once, regardless of
            # the number of syntactic descriptions of that same child.
            bindings=Dict{Int,Vector{Int}}()
            for s in eachindex(GENERATOR_SELECTORS)
                y=generation_target(ctx,active,s)
                push!(get!(Vector{Int},bindings,y),s)
            end
            avoided+=(length(GENERATOR_SELECTORS)-length(bindings))*(length(active)-1)
            for y in sort!(collect(keys(bindings))), x in active
                x==y && continue
                probes+=1
                proof=checked_exchange(ctx,x,y)
                answer=!isnothing(proof)
                fields=ntuple(k->generation_signal(ctx,x,y,k),length(GENERATOR_SIGNALS))
                for selector in bindings[y]
                    row=get!(tables[selector],fields) do
                        (;answer,fields,examples=NamedTuple[])
                    end
                    row.answer==answer || error("Missing distinction in repair observations")
                    push!(row.examples,(;i,j,x,y))
                end
            end
        end
    end
    return (;tables,probes,avoided)
end

# Infer both the child selector and the guard from actual parent forks.
# One positive obligation says which selectors recover that concrete
# proof. No successor program, local answer or game label is a feature.
function collect_conclusions(parent,examples;limit)
    tables=[Dict{Tuple,NamedTuple}() for _ in GENERATOR_SELECTORS]
    obligations=Vector{Int}[]
    seen=Set{Tuple}()
    probes=avoided=0
    for (i,example) in pairs(examples)
        # The exchange pass has already authenticated these same traces.
        example.parent==parent.definition || error("Foreign edit evidence")
        example.trace.status=="solved" || continue
        for (j,fork) in pairs(example.trace.forks)
            active=fork.remaining
            isempty(active) && continue
            ctx=edit_context(example,fork)
            bindings=Dict{Int,Vector{Int}}()
            for s in eachindex(GENERATOR_SELECTORS)
                y=generation_target(ctx,active,s)
                push!(get!(Vector{Int},bindings,y),s)
            end
            avoided+=length(GENERATOR_SELECTORS)-length(bindings)
            for y in sort!(collect(keys(bindings)))
                probes+=1
                answer=!isnothing(checked_conclusion(ctx,active,y))
                if answer && Tuple(bindings[y]) ∉ seen
                    push!(obligations,bindings[y])
                    push!(seen,Tuple(bindings[y]))
                end
                fields=ntuple(k->conclusion_signal(ctx,active,y,k),length(GENERATOR_SIGNALS)+2)
                for selector in bindings[y]
                    row=get!(tables[selector],fields) do
                        (;answer,fields,examples=NamedTuple[])
                    end
                    row.answer==answer || error("Missing distinction in closure observations")
                    push!(row.examples,(;i,j,x=first(active),y))
                end
            end
        end
    end
    # Even if every observed child is positive there is an actual
    # meta-level search. Equal-cost selector ports have no family priors.
    attempt=if !isempty(obligations) && limit>0
        q=generation_question(obligations,ones(Int,length(GENERATOR_SELECTORS)))
        execute_generator(parent,q;limit)
    end
    selection=(;plan=parent.definition,obligations,attempt)
    ok=isempty(obligations) || !isnothing(attempt) && attempt.status=="solved"
    enabled=ok && !isempty(obligations) ? attempt.selected : Int[]
    states=isnothing(attempt) ? 0 : attempt.states
    return (;tables,probes,avoided,selection,ok,enabled,states)
end

# Start with one concrete successful substitution. Keep adding a constraint
# only when a demonstrated failure is still indistinguishable. Solving this
# smaller learning problem is itself a real invocation of the PARENT.
const EDIT_READ_COSTS=(1,1,1,1,1,2,1,2,1,4,2,1,3,3)
function abstract_generation_repair(parent,selector,point,negatives;limit=100000,conclude=false)
    work=DiscoveryWork(limit)
    clauses=Vector{Int}[]
    history=NamedTuple[]
    tests=Int[]
    while true
        bad=findfirst(v->all(k->v[k]==point[k],tests),negatives)
        isnothing(bad) && break
        other=negatives[bad]
        push!(clauses,[k for k in eachindex(point) if point[k]!=other[k]])
        work.remaining>0 || return (;status=:work_limit,history,work=work.used)
        q=generation_question(clauses,conclude ? (EDIT_READ_COSTS...,1,3) : EDIT_READ_COSTS)
        attempt=execute_generator(parent,q;limit=work.remaining)
        work.remaining-=attempt.states
        work.used+=attempt.states
        push!(history,(;other,plan=parent.definition,attempt))
        attempt.status=="solved" || return (;status=:work_limit,history,work=work.used)
        tests=attempt.selected
    end
    # With no counterexample there is no learned predicate. The uneditable
    # exchange proof is still mandatory on every actual substitution.
    constructor=conclude ? conclusion_rule : generator_rule
    rule=constructor(selector,[point[k] ? k : -k for k in tests])
    deletions=NamedTuple[]
    for k in tests
        witness=findfirst(v->all(j->k==j || v[j]==point[j],tests),negatives)
        isnothing(witness) && error("A retained generator condition is redundant")
        push!(deletions,(;k,other=negatives[witness]))
    end
    return (;status=:proposal,rule,point,history,deletions,work=work.used)
end

function concrete_generator_repair(example,binding,rule)
    fork=example.trace.forks[binding.j]
    ctx=edit_context(example,fork)
    x,y=binding.x,binding.y
    signal(k)=closes_residual(rule) ? conclusion_signal(ctx,fork.remaining,y,k) : generation_signal(ctx,x,y,k)
    x in fork.remaining && generation_target(ctx,fork.remaining,rule.selector)==y &&
        all(t->signal(abs(t))==(t>0),rule.tests) ||
        error("The abstraction does not reconstruct its original bindings")
    proof=closes_residual(rule) ? checked_conclusion(ctx,fork.remaining,y) : checked_exchange(ctx,x,y)
    isnothing(proof) && error("No preservation proof for the proposed rewrite")
    return (;example.id,fork=binding.j,proof)
end

function propose_generator_rules(parent,examples;limit=100000,language=:exchange)
    language in (:exchange,:open) || error("Unknown edit language")
    old=generation_rules(parent)
    evidence=collect_generation_repairs(parent,examples)
    candidates=NamedTuple[]
    attempted=Set{Tuple}()
    tail=language===:open ? collect_conclusions(parent,examples;limit) : nothing
    states=isnothing(tail) ? 0 : tail.states
    probes=evidence.probes+(isnothing(tail) ? 0 : tail.probes)
    avoided=evidence.avoided+(isnothing(tail) ? 0 : tail.avoided)
    selection=isnothing(tail) ? nothing : tail.selection
    output(status)=(;status,states,candidates,probes,avoided,selection)
    !isnothing(tail) && !tail.ok && return output(:work_limit)
    choices=[(false,i) for i in eachindex(evidence.tables)]
    isnothing(tail) || append!(choices,[(true,i) for i in tail.enabled])
    for (conclude,selector) in choices
        table=(conclude ? tail : evidence).tables[selector]
        positives=sort!([k for (k,r) in table if r.answer])
        negatives=sort!([k for (k,r) in table if !r.answer])
        for point in positives
            states>=limit && return output(:work_limit)
            edit=abstract_generation_repair(parent,selector,point,negatives;limit=limit-states,conclude)
            states+=edit.work
            edit.status===:proposal || return output(edit.status)
            rule=edit.rule
            key=(conclude,rule.selector,Tuple(rule.tests))
            (rule in old || key in attempted) && continue
            push!(attempted,key)
            roots=Set{String}()
            witnesses=NamedTuple[]
            hits=0
            for fields in positives
                all(t->fields[abs(t)]==(t>0),rule.tests) || continue
                for binding in table[fields].examples
                    source=examples[binding.i]
                    hits+=1
                    source.root in roots && continue
                    push!(roots,source.root)
                    push!(witnesses,concrete_generator_repair(source,binding,rule))
                end
            end
            isempty(witnesses) && error("No positive reconstruction")
            # Prefer agreement across roots to repeated rewrites of one
            # branch. No observation of the later evaluation enters this order.
            rank=(-length(roots),-hits,length(rule.tests),selector,Tuple(rule.tests),conclude)
            push!(candidates,(;edit,witnesses,hits,rank))
        end
    end
    sort!(candidates;by=r->r.rank)
    return output(:enumerated)
end

function audit_generator_edit(parent,child,examples)
    changes=NamedTuple[]
    summary=Dict{String,NamedTuple}()
    for e in examples
        check_generation_example(parent,e)
        challenger=execute_generator(child,e.q;limit=e.limit)
        delta=compare_generation_decisions(e.trace,challenger)
        push!(changes,(;e.id,delta,challenger))
        prev=get(summary,e.root,(;complete=true,states=0,extensions=0))
        summary[e.root]=(;complete=prev.complete && delta.complete,states=prev.states+delta.states,
            extensions=prev.extensions+delta.extensions)
    end
    support=sort!([k for (k,s) in summary if s.complete && s.states>0 && s.extensions>0])
    safe=all(s->s.complete && s.states>=0 && s.extensions>=0,values(summary))
    return (;changes,summary,support,safe)
end

function derive_generator_edit(parent,examples;limit=100000,language=:exchange)
    isempty(examples) && return (;status=:no_examples)
    allunique(e.id for e in examples) || error("Repeated generation episode")
    issorted([e.order for e in examples]) || error("Reordered generation history")
    proposals=propose_generator_rules(parent,examples;limit,language)
    (;states,probes,avoided)=proposals
    work=(;states,probes,avoided,candidates=length(proposals.candidates))
    language===:open && (work=merge(work,(;language="open",proposals.selection)))
    proposals.status===:enumerated || return (;proposals.status,work)
    rejected=NamedTuple[]
    for choice in proposals.candidates
        next=splice_generator(parent,choice.edit.rule)
        apply_generator_patch(parent,next.patch)==next.child || error("Irreproducible edit")
        comparison=audit_generator_edit(parent,next.child,examples)
        if !comparison.safe || isempty(comparison.support)
            push!(rejected,(;choice.edit.rule,comparison.summary))
            continue
        end
        edit=Base.structdiff(choice.edit,(;status=nothing))
        data=(;next.patch,edit,choice.witnesses,choice.hits,comparison.support,
            through=maximum(e.order for e in examples),roots=sort!(unique([e.root for e in examples])),
            sources=[e.id for e in examples])
        language===:open && (data=merge(data,(;language="open",proposals.selection)))
        return (;status=:candidate,next.child,proposal=(;data...,definition=semantic_hash(data)),
            comparison,work,rejected)
    end
    return (;status=:no_improvement,work,rejected)
end

# An admission attests to semantic preservation and fewer search states
# only. It cannot authorize an action, a faster wall clock or a new sensor.
# A source-specific activation lives strictly after the validation set.
function validate_generation_edit(parent,proposal,training,validation;previous=nothing,limit=100000)
    base=build_generator()
    ancestors=String[]
    prior=nothing
    if isnothing(previous)
        parent==base || error("No proof for an edited parent")
    else
        check_generation_grant(previous)
        previous.program==parent || error("Wrong approved generator parent")
        prior=previous.definition
        append!(ancestors,previous.roots)
        all(e->e.order>previous.through && e.root ∉ ancestors,training) ||
            return (;status=:dependent_training)
    end
    language=get(proposal,:language,nothing)=="open" ? :open : :exchange
    replay=derive_generator_edit(parent,training;limit,language)
    replay.status===:candidate && replay.proposal==proposal || error("Unreproducible generator proposal")
    length(proposal.support)>=2 || return (;status=:isolated)
    isempty(validation) && return (;status=:no_validation)
    allunique(e.id for e in validation) && issorted([e.order for e in validation]) ||
        error("Duplicate or reordered validation receipt")
    append!(ancestors,proposal.roots)
    all(e->e.order>proposal.through && e.root ∉ ancestors,validation) ||
        return (;status=:dependent_validation)
    program=apply_generator_patch(parent,proposal.patch)
    proof=audit_generator_edit(parent,program,validation)
    proof.safe && length(proof.support)>=2 || return (;status=:not_established,proof)
    roots=sort!(unique([ancestors;[e.root for e in validation]]))
    data=(;version=READ_GENERATOR_VERSION,prior,parent=parent.definition,program,proposal=proposal.definition,
        roots,training=proposal.sources,sources=[e.id for e in validation],proof.support,
        through=maximum(e.order for e in validation),
        purpose="read_generation",epoch=length(generation_rules(program)))
    grant=(;data...,definition=semantic_hash(data))
    return (;status=:verified,grant,proof)
end

function check_generation_grant(grant)
    grant.version===READ_GENERATOR_VERSION && grant.purpose=="read_generation" &&
        length(grant.support)>=2 && allunique(grant.support) && issubset(grant.support,grant.roots) &&
        grant.epoch==length(generation_rules(grant.program)) && grant.epoch>0 &&
        semantic_hash(Base.structdiff(grant,(;definition=nothing)))==grant.definition ||
        error("Changed generator grant")
    return nothing
end

# Only a locally reconstructed evidence chain can populate this table.
# Checkpoint loading must go through the same reconstruction as installation.
struct VerifiedGenerationLineage
    grants::Vector{NamedTuple}
    VerifiedGenerationLineage()=new(NamedTuple[])
end

function admit_generator_edit!(book::VerifiedGenerationLineage,parent,proposal,training,validation;
        prior=nothing,limit=100000)
    previous=isnothing(prior) ? nothing : only(g for g in book.grants if g.definition==prior)
    result=validate_generation_edit(parent,proposal,training,validation;previous,limit)
    result.status===:verified || return result
    grant=result.grant
    any(g->g.definition==grant.definition,book.grants) || push!(book.grants,deepcopy(grant))
    return result
end

function eligible_generator(book::VerifiedGenerationLineage,root,order;invalid=(),masked=())
    root isa String && !isempty(root) && positive_integer(order) || error("Missing generator use site")
    current=build_generator()
    proof=nothing
    lineage=Set{String}()
    epoch=0
    for grant in book.grants
        check_generation_grant(grant)
        grant.through<order && grant.definition ∉ invalid && grant.program.definition ∉ masked &&
            grant.program.definition ∉ invalid && grant.proposal ∉ invalid && root ∉ grant.roots &&
            isdisjoint(invalid,grant.roots) && isdisjoint(invalid,grant.training) &&
            isdisjoint(invalid,grant.sources) || continue
        isnothing(grant.prior) || grant.prior in lineage || continue
        push!(lineage,grant.definition)
        grant.epoch>epoch || continue
        current=grant.program
        proof=grant.definition
        epoch=grant.epoch
    end
    return (;program=deepcopy(current),proof,epoch)
end

# One pass is already scoped to a single owner, active generator and trace
# policy. A question includes every ordered cut, private price and resource
# incidence, numbered by first use. The remaining search budget is part of
# its key. A renamed port may therefore share a proof but never a receipt.
const ReadCoverQuestion = @NamedTuple{rows::Vector{Vector{Int}},costs::Vector{Int},
                                     resources::Vector{Vector{Int}},prices::Vector{Int}}
const ReadCoverAnswer=@NamedTuple{status::String,selected::Union{Nothing,Vector{Int}},states::Int,
    calls::Int,created::Int,removed::Int,probes::Int,refused::Int,reads::Int,forks::Vector{NamedTuple}}
const ReadCoverReport=@NamedTuple{number::Int,q::ReadCoverQuestion,limit::Int,result::ReadCoverAnswer}
const ReadCoverImage=Dict{Tuple{Int,ReadCoverQuestion},Int}
const READ_WORK_FIELDS=(:states,:calls,:created,:removed,:probes,:refused,:reads)

const READ_WORK_KEYS=string.(READ_WORK_FIELDS)

read_work_values(r)=(r.states,r.calls,r.created,r.removed,r.probes,r.refused,r.reads)

function charge_read_search!(counters,result)
    for (k,n) in zip(READ_WORK_KEYS,read_work_values(result))
        counters[k]=get(counters,k,0)+n
    end
end

mutable struct ReadGenerationPass
    owner::Task
    program::String
    rules::Vector{NamedTuple}
    trace::Bool
    questions::Int
    counters::Dict{String,Int}
    records::Vector{ReadCoverReport}
    local_runs::Vector{ReadCoverReport}
    depths::Vector{Int}
    image::Union{Nothing,ReadCoverImage}
    reused::Vector{Tuple{Int,Int}}
    sealed::Bool
end

function ReadGenerationPass(program;trace=false)
    rules=generation_rules(program)
    return ReadGenerationPass(current_task(),program.definition,rules,trace,0,Dict{String,Int}(),
        ReadCoverReport[],ReadCoverReport[],Int[],nothing,Tuple{Int,Int}[],false)
end

function read_factorization(pass)
    pass.owner===current_task() && !pass.sealed || error("Stale read execution")
    executed=copy(pass.counters)
    table=pass.trace ? pass.records : pass.local_runs
    for (_,prior) in pass.reused
        r=table[prior].result
        for (k,n) in zip(READ_WORK_KEYS,read_work_values(r))
            executed[k]-=n
        end
    end
    return (;version=1,rounds=length(table),reused=copy(pass.reused),executed)
end

# Each extra conflict adds exactly one ordered row. A depth with a
# single question only needs its first occurrence. If a second version
# occurs, build the full index only on a later query of that depth.
function read_cover_owner!(pass,table,q,limit)
    depth=length(q.rows)+1
    index=pass.image
    next=length(table)+1
    if isnothing(index)
        while length(pass.depths)<depth
            push!(pass.depths,0)
        end
        pos=pass.depths[depth]
        if pos==0
            pass.depths[depth]=next
            return next
        elseif pos>0
            old=table[pos]
            old.limit==limit && old.q==q && return pos
            pass.depths[depth]=-1
            return next
        end
        index=ReadCoverImage()
        for (i,r) in pairs(table)
            get!(index,(r.limit,r.q),i)
        end
        pass.image=index
    end
    return get!(index,(limit,q),next)
end

function prepare_generation_pass(pass::ReadGenerationPass,ports,costs)
    pass.owner===current_task() && !pass.sealed || error("Generator crossed tasks")
    pass.questions+=1
    return (;pass,number=pass.questions,base=generation_question((),costs;reads=ports))
end

# On the next conflict, share immutable snapshots of the old rows when
# they still have exactly the same members. Neither a changed early row
# nor a different order can be smuggled through by an equal final row.
function read_cover_question(base,table,number,cuts)
    isempty(cuts) && return base
    rows=Vector{Vector{Int}}(undef,length(cuts))
    prior=isempty(table) || last(table).number!=number ? base.rows : last(table).q.rows
    for (i,cut) in pairs(cuts)
        if i<=length(prior) && length(prior[i])==length(cut) && all(x->x in cut,prior[i])
            rows[i]=prior[i]
        else
            rows[i]=collect(cut)
        end
    end
    return merge(base,(;rows))
end

function generated_read_cover!(plan,cuts,work)
    (;pass,base)=plan
    pass.owner===current_task() && !pass.sealed && plan.number==pass.questions ||
        error("Stale read generator")
    work.remaining>0 || return nothing
    limit=work.remaining
    table=pass.trace ? pass.records : pass.local_runs
    q=read_cover_question(base,table,plan.number,cuts)
    round=length(table)+1
    owner=read_cover_owner!(pass,table,q,limit)
    if owner!=round
        result=table[owner].result
        push!(pass.reused,(round,owner))
    elseif isempty(cuts)
        # The empty cover is a terminal search state under every rule.
        result=(;status="solved",selected=Int[],states=1,calls=0,created=0,
                removed=0,probes=0,refused=0,reads=0,forks=NamedTuple[])
    else
        # No caller-owned price or port table can diverge from the key.
        input=(;cuts,costs=base.costs,reads=base.resources,prices=base.prices)
        result=run_read_generator(q,input,pass.rules,limit,pass.trace)
    end
    # Logical budgets are per caller. The separate execution proof counts
    # one search per observed input and retains every consumer in order.
    work.remaining-=result.states
    work.used+=result.states
    charge_read_search!(pass.counters,result)
    push!(table,(;plan.number,q,limit,result))
    return isnothing(result.selected) ? nothing : copy(result.selected)
end

function captured_generation_example(pass,root,order;record=last(pass.records))
    pass.owner===current_task() && pass.trace && record in pass.records ||
        error("No generation recorded for this owner")
    root isa String && !isempty(root) && positive_integer(order) || error("Missing actual source")
    data=deepcopy((;parent=pass.program,record.q,root,order,record.limit,trace=record.result))
    return (;data...,id=semantic_hash(data))
end
