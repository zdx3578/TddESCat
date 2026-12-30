include("ActionTransport.jl")
include("QuotientDimensions.jl")
include("PartitionSearch.jl")

const QuotientScope=Tuple{Bool,Bool,Bool}
quotient_scope(input)=(input.count>0,input.previous[1]==6,input.command[1]==6)

struct QuotientRule
    reference::Symbol
    axes::Vector{QuotientAxis}
    proof::QuotientProof
    answers::Vector{Vector{Edit}}
    unresolved::BitSet
    dependencies::Vector{String}
    kinds::Vector{Int}
end

include("QuotientBlocks.jl")
include("QuotientMembers.jl")
include("ResponseIncidence.jl")
include("RoleBindings.jl")
include("OperationalRoles.jl")
include("NativeGoals.jl")
include("RoleProposals.jl")

mutable struct QuotientLearning
    worker::ActionKernel
    samples::Dict{QuotientScope,Vector{QuotientSample}}
    rules::Dict{QuotientScope,QuotientBank}
    trials::Dict{Any,Tuple{Int,Int}}
    predictions::Dict{Command,NamedTuple}
    counts::Dict{Symbol,Int}
    members::MemberQuotients
    responses::ResponseIndex
end
QuotientLearning(worker)=QuotientLearning(worker,Dict(),Dict(),Dict(),Dict(),Dict(),MemberQuotients(),ResponseIndex())
function count_quotient!(learning,name,amount=1)
    learning.counts[name]=Base.checked_add(get(learning.counts,name,0),amount)
end

function relative_quotient_answer(sample,reference)
    reference===:port && return sample.endpoint
    column,row=quotient_origin(sample.input,reference)
    Edit[(edit[1]-column,edit[2]-row,edit[3],edit[4]) for edit in sample.endpoint]
end

# A step is a proper quotient iff each current class has one image and at
# least two distinct classes have the same image. Test the CURRENT pair,
# irrespective of the joint answer, the label numbers or their order.
# Keep a conflicting pair of original rows for a non-function.
const QuotientSteps=Dict{Tuple{Vector{Int},Vector{Int}},
    NamedTuple{(:strict,:witness),Tuple{Bool,Tuple{Int,Int}}}}

function quotient_step!(steps,parent,child)
    length(parent)==length(child) || throw(DimensionMismatch("Unaligned quotient observations"))
    get!(steps,(parent,child)) do
        first_row=Dict{Int,Int}()
        images=Set{Int}()
        merged=false
        for i in eachindex(parent,child)
            earlier=get!(first_row,parent[i],i)
            if earlier==i
                merged |= in!(child[i],images)
            elseif child[earlier]!=child[i]
                return (strict=false,witness=(earlier,i))
            end
        end
        (strict=merged,witness=(0,0))
    end
end

# Send each observed column once. A family records its original program
# and possible replacements. A minimum still has all aliases factored.
# The native answer contains products of terminal choices only.
function quotient_roots(search)
    active=BitSet()
    for seed in search.solutions, alias in seed.aliases
        union!(active,alias)
    end
    active
end

# Version 2 of the family reply gives direct numerical edges in parent-first
# order. A column may be shared across families, the set of executable
# readers at either end belongs to exactly one family.
function quotient_paths!(learning,roots,columns,ids,data)
    length(data)>=7 || error("Missing quotient parent relation")
    count=data[7]
    0<=count<=(length(data)-7)÷3 || error("Incomplete quotient parent relation")
    parents=Dict{Tuple{Int,Int},Vector{Int}}()
    names=Dict{Tuple{Int,Int},Vector{Tuple}}()
    for (i,row) in pairs(roots),axis in row
        push!(get!(Vector{Tuple},names,(i,ids[axis.column])),axis.program)
    end
    for offset in 8:3:7+3count
        i,p,q=data[offset],data[offset+1],data[offset+2]
        haskey(names,(i,p)) && haskey(names,(i,q)) && p!=q ||
            error("Edge from a different quotient family")
        root=ids[roots[i][1].column]
        q!=root && (p==root || haskey(parents,(i,p))) || error("Disconnected quotient path")
        existing=get!(Vector{Int},parents,(i,q))
        p in existing && error("Repeated parent edge")
        push!(existing,p)
    end
    count_quotient!(learning,:family_edges,count)
    proofs=Dict{Tuple{Int,Int},Vector{Int}}()
    cache=Dict{Tuple{Int,Int},Vector{QuotientProjection}}()
    function path(i,q)
        key=(i,q)
        haskey(cache,key) && return cache[key]
        root=ids[roots[i][1].column]
        steps=QuotientProjection[]
        seen=Set{Int}()
        function traverse(child)
            (child==root || in!(child,seen)) && return
            haskey(parents,(i,child)) || error("Missing quotient predecessor")
            for parent in parents[(i,child)]
                traverse(parent)
                table=get!(proofs,(parent,child)) do
                    p=columns[parent]
                    target=columns[child]
                    factor=quotient_factor!(learning.worker,[p],target)
                    factor.witness==(0,0) && maximum(target)<maximum(p) &&
                        factor.classes==p && factor.table[p]==target || error("Uncertified quotient map")
                    count_quotient!(learning,:edge_diagrams)
                    factor.table
                end
                push!(steps,QuotientProjection(names[(i,parent)],names[(i,child)],
                    columns[parent],columns[child],table))
            end
        end
        traverse(q)
        if !isempty(steps)
            depth=Dict(root=>0)
            for step in steps
                from,to=ids[step.parent],ids[step.child]
                depth[to]=max(get(depth,to,0),depth[from]+1)
            end
            learning.counts[:maximum_quotient_depth]=max(get(learning.counts,:maximum_quotient_depth,0),depth[q])
            count_quotient!(learning,:verified_family_edges,length(steps))
        end
        cache[key]=steps
    end
    function attach(option)
        i,rank,axis=option
        steps=path(i,ids[axis.column])
        isempty(steps) && return option
        (i,rank,QuotientAxis(axis.program,axis.values,axis.column,steps))
    end
    8+3count,attach
end

function quotient_products!(emit,learning,axes,alternatives,answers,search,active;fit=false)
    if isempty(alternatives) || isempty(active)
        # A seed already describes a product of independently rebindable
        # programs. Pass that product on without enumerating tuples.
        for seed in search.solutions
            emit([QuotientOption[(i,1,axes[i]) for i in alias] for alias in seed.aliases],identity)
        end
        return
    end
    roots=Vector{Vector{QuotientAxis}}()
    columns=Vector{Int}[]
    ids=Dict{Vector{Int},Int}()
    for index in active
        axis=axes[index]
        options=QuotientAxis[axis]
        haskey(alternatives,index) && append!(options,alternatives[index])
        push!(roots,options)
        for child in options
            get!(ids,child.column) do
                length(child.column)==length(answers) || error("Unaligned quotient observations")
                push!(columns,child.column)
                length(columns)
            end
        end
    end
    function sendrow(request,row)
        println(request,length(row))
        println(request,join(row,' '))
    end
    request=IOBuffer()
    println(request,length(answers))
    println(request,fit ? -2 : -1)
    println(request,length(columns)," ",length(roots)," ",length(search.solutions))
    println(request,join(answers,' '))
    for col in columns
        println(request,join(col,' '))
    end
    for family in roots
        sendrow(request,[ids[a.column] for a in family])
    end
    for seed in search.solutions
        sendrow(request,[ids[axes[first(alias)].column] for alias in seed.aliases])
    end
    data=action_exchange(learning.worker,request,"partitions")
    length(data)>=6 || error("Incomplete native quotient frontier")
    checks,split,coarse,branching,tested,blocks=data[1:6]
    0<=split<=checks<=length(columns)^2 && 0<=coarse<=sum(length,roots)-length(roots) &&
        0<=branching<=length(axes) && tested>=0 && 0<=blocks<=length(data)-6 ||
        error("Invalid native quotient counts")
    count_quotient!(learning,:projection_checks,checks)
    count_quotient!(learning,:nonfunctional_projections,split)
    count_quotient!(learning,:coarsenings,coarse)
    count_quotient!(learning,:branching_axes,branching)
    count_quotient!(learning,:relaxation_checks,tested)
    count_quotient!(learning,:terminal_products,blocks)
    # Only decode here. Check the returned membership against the source
    # family and its original rows before applying a CAP action diagram.
    cursor,attach=fit ? quotient_paths!(learning,roots,columns,ids,data) : (7,identity)
    steps=QuotientSteps()
    minima=Set(Tuple(ids[axes[first(alias)].column] for alias in seed.aliases) for seed in search.solutions)
    images=Set{Tuple{Tuple,Tuple}}()
    ranks=Dict{Tuple{Int,Int},Int}()
    for _ in 1:blocks
        width=data[cursor]
        cursor+=1
        0<=width<=length(axes) || error("Invalid quotient width")
        product=Vector{QuotientOption}[]
        base=Int[]
        targets=Int[]
        for _ in 1:width
            count=data[cursor]
            cursor+=1
            1<=count<=(length(data)+1-cursor)÷3 || error("Invalid quotient alternatives")
            options=NTuple{3,Int}[]
            origin=target=0
            for _ in 1:count
                i,j,rank=data[cursor],data[cursor+1],data[cursor+2]
                cursor+=3
                1<=i<=length(roots) && 1<=j<=length(roots[i]) && 1<=rank<=length(roots[i]) ||
                    error("Unknown quotient program")
                get!(ranks,(i,rank),j)==j || error("Ambiguous quotient rank")
                a,b=first(roots[i]).column,roots[i][j].column
                if isempty(options)
                    origin,target=ids[a],ids[b]
                end
                ids[a]==origin && ids[b]==target || error("Unequal quotient alternatives")
                j==1 || fit || quotient_step!(steps,a,b).strict || error("Nonquotient replacement")
                push!(options,(i,j,rank))
            end
            allunique(options) || error("Repeated quotient program")
            push!(base,origin)
            push!(targets,target)
            push!(product,QuotientOption[(i,rank,roots[i][j]) for (i,j,rank) in options])
        end
        Tuple(base) in minima || error("Unknown quotient ancestor")
        # The native walk visits (minimum, image) once. With an injective
        # rank per root, separate blocks cannot yield the same recipe.
        in!((Tuple(base),Tuple(targets)),images) && error("Repeated quotient block")
        emit(product,attach)
    end
    cursor==length(data)+1 || error("Broken quotient frontier")
    nothing
end

# Every choice along a coordinate of a block has the same observed
# partition. Establish the joint image once, before the alias product.
# Even with a shared diagram, keep all program definitions, order,
# evidence and trial identities distinct.
function quotient_blocks!(emit,learning,axes,alternatives,answers,search,active;fit)
    proofs=Dict{Vector{Int},QuotientProof}()
    quotient_products!(learning,axes,alternatives,answers,search,active;fit) do product,attach
        if fit
            n=length(answers)
            joint=joint_column((first(options)[3].column for options in product),n)
            count_quotient!(learning,:joint_blocks)
            size=product_count(product)
            if maximum(joint)==n
                # No support can reach two observations for any alias.
                count_quotient!(learning,:unsupported_programs,size)
                return
            end
            proof=get!(proofs,joint) do
                count_quotient!(learning,:proof_diagrams)
                quotient_factor!(learning.worker,[joint],answers)
            end
            proof.witness==(0,0) || error("invalid sufficient reading")
            count_quotient!(learning,:shared_programs,size-1)
            # Do not construct authority or projections for unsupported products.
            if attach!==identity
                for options in product
                    map!(attach,options,options)
                end
            end
        end
        emit(product,fit ? proof : nothing)
    end
end

# Explicit traversal for consumers requesting the entire finite frontier.
function quotient_frontier!(learning,axes,alternatives,answers,search,active=quotient_roots(search);fit=false)
    order=Tuple{Vector{Int},Vector{Int}}[]
    solutions=Vector{QuotientAxis}[]
    diagrams=QuotientProof[]
    quotient_blocks!(learning,axes,alternatives,answers,search,active;fit) do product,proof
        for recipe in Iterators.product(product...)
            choices=sort!(collect(QuotientOption,recipe);by=first)
            push!(order,([a[1] for a in choices],[a[2] for a in choices]))
            push!(solutions,QuotientAxis[a[3] for a in choices])
            fit && push!(diagrams,proof)
        end
    end
    allunique(order) || error("Repeated quotient program")
    permutation=sortperm(order;by=item->(length(item[1]),item))
    fit ? zip(solutions[permutation],diagrams[permutation]) : solutions[permutation]
end

function fit_quotient!(learning,samples,reference,rules)
    inputs=[sample.input for sample in samples]
    outputs=[relative_quotient_answer(sample,reference) for sample in samples]
    answers=quotient_codes(outputs)
    # No repeated output program has yet been witnessed.
    maximum(answers)==length(samples) && return
    worker=learning.worker
    primary=primitive_quotient_axes(inputs)
    axes=copy(primary)
    # First ask whether the command pair is sufficient. The witness is
    # from real earlier receipts. Position itself is deliberately absent.
    coarse=quotient_factor!(worker,[primary[1].column,primary[2].column],answers)
    if coarse.witness!=(0,0) && (first(inputs).count>0 || first(inputs).command[1]==6)
        anchor=first(inputs).command[1]==6 ? :click : :member
        candidates=relative_distinction(inputs,coarse.witness,anchor)
        # Keep the least distinguishing reads covering the most actual
        # disagreements. Multiple tied programs can define the same column.
        if !isempty(candidates)
            winners=separating_reads(learning,coarse.classes,(axis.column for axis in candidates),answers;
                scope=(objectid(samples),reference,:relative,0),samples)
            for k in winners
                push!(axes,candidates[k])
                count_quotient!(learning,:relative_inventions)
            end
        end
    end
    primitive=[axis.column for axis in axes]
    initial=quotient_factor!(worker,primitive,answers)
    if initial.witness!=(0,0)
        count_quotient!(learning,:counterexamples)
        invented=invent_quotient_axes!(axes,inputs,answers,learning;samples,reference)
        count_quotient!(learning,:invented_reads,invented)
    end
    # Equal observable inputs with different endpoints remain undecided.
    # Preserve the ambiguous class, never erase its negative examples.
    groups=Dict{Vector{Int},Vector{Int}}()
    for position in eachindex(inputs)
        key=[axis.column[position] for axis in axes]
        push!(get!(Vector{Int},groups,key),position)
    end
    unresolved=BitSet()
    for group in values(groups)
        allequal(answers[group]) || union!(unresolved,group)
    end
    if !isempty(unresolved)
        answers=quotient_codes([position in unresolved ? 0 : answer for (position,answer) in pairs(answers)])
    end
    representatives=Vector{Edit}[outputs[findfirst(==(label),answers)] for label in 1:maximum(answers)]
    purposes=[answers,quotient_codes(length.(outputs)),
        quotient_codes([sort!(unique!([edit[4] for edit in output])) for output in outputs]),
        quotient_codes([isempty(output) for output in outputs])]
    columns=[axis.column for axis in axes]
    search=partition_search(worker,columns,answers;scope=(objectid(samples),reference))
    for k in (:columns,:unique_columns,:queued,:pruned,:nodes,:asks,:constructed,:tested,:transmitted,:delta)
        count_quotient!(learning,Symbol("search_",k),getproperty(search,k))
    end
    nmin=foldl(Base.checked_add,(product_count(s.aliases) for s in search.solutions);init=0)
    count_quotient!(learning,:minimal_readings,nmin)
    nmin>1 && count_quotient!(learning,:antichains)
    # Constructors are lazy in the native minimum. Preserve all aliases
    # of each selected partition, even if one has no descendants.
    active=quotient_roots(search)
    alternatives=Dict{Int,Vector{QuotientAxis}}()
    images=Dict{Vector{Int},Vector{Vector{Int}}}()
    for index in active
        axis=axes[index]
        children=coarsen_quotient_axis(axis,inputs,purposes,images)
        isempty(children) && continue
        alternatives[index]=children
        is_invented_read(axis) && count_quotient!(learning,:invented_coarsenings,length(children))
    end
    dependencies=sort!(unique!(vcat([sample.before for sample in samples],[sample.event for sample in samples])))
    kinds=[input.command[1] for input in inputs]
    if rules isa QuotientCatalog
        quotient_blocks!(learning,axes,alternatives,answers,search,active;fit=true) do choices,proof
            keep_quotient_block!(rules,reference,choices,proof,representatives,unresolved,dependencies,kinds)
            logical=product_count(choices)
            count_quotient!(learning,:retained_blocks)
            count_quotient!(learning,:retained_options,sum(length,choices;init=0))
            count_quotient!(learning,:operator_fits,logical)
            invented=count_including(choices,is_invented_read)
            invented>0 && count_quotient!(learning,:invented_fits,invented)
            length(primary)-length(choices)>=2 && count_quotient!(learning,:recursive_fits,logical)
        end
        return
    end
    solutions=quotient_frontier!(learning,axes,alternatives,answers,search,active;fit=true)
    for (selection,proof) in solutions
        push!(rules,QuotientRule(reference,selection,proof,representatives,unresolved,dependencies,kinds))
        count_quotient!(learning,:operator_fits)
        any(is_invented_read,selection) && count_quotient!(learning,:invented_fits)
        length(primary)-length(selection)>=2 && count_quotient!(learning,:recursive_fits)
    end
end

quotient_identity(scope,rule,values,answer) =
    (scope,rule.reference,Tuple(axis.program for axis in rule.axes),Tuple(values),answer)

# Binding is local to one pre-action input. A program appearing in many
# products reads the frame and projects on its source rows just once.
# Equal observed columns do not license reuse of a different reader.
struct QuotientBindingScan
    input::QuotientInput
    reads::IdDict{Vector{Any},Tuple{Tuple,Any,BitVector}}
    rows::BitVector
    values::Vector{Any}
end
QuotientBindingScan(input)=QuotientBindingScan(input,IdDict(),BitVector(),Any[])

function quotient_matching_rows(scan,axis)
    cached=get(scan.reads,axis.values,nothing)
    !isnothing(cached) && cached[1]===axis.program && return cached
    value=quotient_read(scan.input,axis.program)
    rows=BitVector(undef,isnothing(value) ? 0 : length(axis.values))
    # values is heterogeneous. Split both operands here so the common
    # integer and offset comparisons inline instead of boxing each result.
    for index in eachindex(rows)
        observed=axis.values[index]
        rows[index]=if observed isa Int && value isa Int
            observed==value
        elseif observed isa QuotientPoint && value isa QuotientPoint
            observed==value
        else
            observed==value
        end
    end
    scan.reads[axis.values]=(axis.program,value,rows)
end

bind_quotient(rule,input::QuotientInput)=bind_quotient(rule,QuotientBindingScan(input))
function bind_quotient(rule,scan::QuotientBindingScan)
    input=scan.input
    n=length(rule.proof.classes)
    indices=resize!(scan.rows,n)
    values=empty!(scan.values)
    for axis in rule.axes
        _,value,rows=quotient_matching_rows(scan,axis)
        isnothing(value) && return nothing
        length(rows)==n || error("Unaligned quotient binding rows")
        if isempty(values)
            copyto!(indices,rows)
        else
            indices .&= rows
        end
        count(indices)>=2 || return nothing
        push!(values,value)
    end
    isempty(values) && fill!(indices,true)
    support=count(indices)
    support>=2 || return nothing
    index=findfirst(indices)
    index in rule.unresolved && return nothing
    # Authorization and output are per rule, even when the row set agrees.
    position=index
    while rule.kinds[position]!=input.command[1]
        position=findnext(indices,position+1)
        isnothing(position) && return nothing
    end
    group=rule.proof.classes[index]
    answer=rule.answers[rule.proof.table[group]]
    identity=quotient_identity(quotient_scope(input),rule,values,answer)
    (;identity,answer,support,representative=index)
end

instantiate_quotient(rule,input::QuotientInput)=instantiate_quotient(rule,QuotientBindingScan(input))
function instantiate_quotient(rule,scan::QuotientBindingScan)
    input=scan.input
    binding=bind_quotient(rule,scan)
    isnothing(binding) && return nothing
    answer=binding.answer
    col,row=quotient_origin(input,rule.reference)
    result=Edit[]
    for (horizontal,vertical,prior,observed) in answer
        column=col+horizontal
        line=row+vertical
        checkbounds(Bool,input.frame,line+1,column+1) && input.frame[line+1,column+1]==prior ||
            return nothing
        push!(result,(column,line,prior,observed))
    end
    # Approval follows the exact program, including its learned codebooks.
    # A new or refined program never inherits its parent's confirmations.
    (;binding.identity,result,binding.support,rule)
end

# A block of rules can share its input rows. Exact aliases of the
# dependency vector are traversed once, including non-matching rules.
read_quotient_sources!(reads,book::QuotientCatalog)=read_quotient_sources!(reads,book.blocks)
function read_quotient_sources!(reads,rules)
    seen=Base.IdSet{Vector{String}}()
    for rule in rules
        in!(rule.dependencies,seen) || append!(reads,rule.dependencies)
    end
    reads
end

function quotient_forecast(memory,frame,command)
    learning=memory.quotient
    previous=memory.previous
    if isnothing(learning) || isnothing(previous) || command[1]==7
        return nothing
    end
    get!(learning.predictions,command) do
        input=quotient_input(previous,frame,command)
        candidates=NamedTuple[]
        reads=String[previous.before,previous.event]
        rules=get(learning.rules,quotient_scope(input),nothing)
        if !isnothing(rules) && !isempty(rules)
            scan=QuotientBindingScan(input)
            read_quotient_sources!(reads,rules)
            for rule in bound_quotients(rules,scan,:endpoint)
                candidate=instantiate_quotient(rule,scan)
                isnothing(candidate) || push!(candidates,candidate)
            end
        end
        confirmed=NamedTuple[]
        for candidate in candidates
            correct,wrong=get(learning.trials,candidate.identity,(0,0))
            correct>0 && wrong==0 && push!(confirmed,candidate)
        end
        # Different answers are competition, not evidence for the first.
        conflict=!isempty(candidates) && !allequal(candidate.result for candidate in candidates)
        admitted=!conflict && !isempty(confirmed)
        edits=admitted ? first(confirmed).result : Edit[]
        members=member_predictions(learning,input,reads)
        (;candidates,confirmed,edits,admitted,conflict,members,reads=sort!(unique!(reads)))
    end
end

function learn_quotient!(memory,change,frame;menu=Int[],response_roots=String[],index_response=true)
    learning=memory.quotient
    isnothing(learning) && return
    if !isnothing(memory.previous)
        # This lookup reads only the prior prefix, including on replay.
        report=quotient_forecast(memory,frame,change.command)
        count_quotient!(learning,:invented_candidates,
            count(item->any(is_invented_read,item.rule.axes),report.candidates))
        count_quotient!(learning,:trial_steps,Int(!isempty(report.candidates)))
        count_quotient!(learning,:disputes,Int(report.conflict))
        count_quotient!(learning,:admitted_steps,Int(report.admitted))
        count_quotient!(learning,:admitted_correct,Int(report.admitted && report.edits==change.endpoint))
        for candidate in report.candidates
            old=get(learning.trials,candidate.identity,(0,0))
            valid=candidate.result==change.endpoint
            learning.trials[candidate.identity]=(old[1]+Int(valid),old[2]+Int(!valid))
            count_quotient!(learning,valid ? :confirmations : :refutations)
        end
        input=quotient_input(memory.previous,copy(frame),change.command)
        learn_members!(learning,input,change,report)
        scope=quotient_scope(input)
        samples=get!(Vector{QuotientSample},learning.samples,scope)
        push!(samples,QuotientSample(input,copy(change.endpoint),change.before,change.event))
        rules=QuotientCatalog()
        for reference in (:screen,:member,:click)
            reference===:member && !scope[1] && continue
            reference===:click && !scope[3] && continue
            fit_quotient!(learning,samples,reference,rules)
        end
        learning.rules[scope]=rules
    end
    index_response && register_response!(learning.worker,learning.responses,change,frame;
        menu,dependencies=response_roots)
    learning.members.ports=effect_ports(change.endpoint)
    empty!(learning.predictions)
end
