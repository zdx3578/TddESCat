# The small language below has no evaluation of user text, backward jumps,
# hidden factors or example identifiers. A node either tests one visible
# primitive or hands its result to the existing host.
const HANDLER_TESTS=("closed","numeric","unbounded","lower_met","past_limit","unread","can_wake")
const HANDLER_LEAVES=("yes","no","number","more","wait","unknown")
const HANDLER_SCHEDULES=("end","read","wake","gap")

function handler_features(c,n,phase)
    return (phase=="end",c.numeric,iszero(c.past),n>=c.lower,!iszero(c.past) && n>=c.past,
        phase=="read",phase=="wake")
end

# The unbounded suffix admits every larger finite number. Check only the
# points at which the interval formula can change. No sample horizon is
# substituted for closure.
function handler_oracle(c,n,phase)
    unresolved=phase=="read" ? "more" : phase=="wake" ? "wait" : "unknown"
    if c.numeric
        return phase=="end" ? "number" : unresolved
    end
    accepts(k)=k>=c.lower && (iszero(c.past) || k<c.past)
    here=accepts(n)
    if phase!="end"
        for k in (c.lower,c.past)
            k>n && accepts(k)!=here && return unresolved
        end
    end
    return here ? "yes" : "no"
end

function handler_breakpoints(c)
    return sort!(unique(Int[0,max(0,c.lower-1),c.lower,max(0,c.past-1),c.past]))
end

function handler_cells(conditions)
    cells=Dict{NTuple{7,Bool},NamedTuple}()
    for c in conditions, n in handler_breakpoints(c), phase in HANDLER_SCHEDULES
        args=handler_features(c,n,phase)
        reply=handler_oracle(c,n,phase)
        row=(;c,n,phase,args,reply)
        get!(cells,args,row).reply==reply || error("A handler primitive is missing")
    end
    return sort!(collect(values(cells));by=r->r.args)
end

# Merge observations by their predicate vector before splitting. Dynamic
# programming over reachable subsets, not over syntactic program products.
function fit_handler_decision(samples,work;tests=HANDLER_TESTS)
    isempty(samples) && return (;status=:empty_domain)
    allunique(tests) && issubset(tests,HANDLER_TESTS) || throw(ArgumentError("Unknown handler test"))
    fields=findall(in(tests),collect(HANDLER_TESTS))
    answers=Dict{NTuple{7,Bool},String}()
    for row in samples
        get!(answers,row.args,row.reply)==row.reply || return (;status=:conflict)
    end
    cells=sort!(collect(keys(answers)))
    memo=Dict{BitSet,NamedTuple}()
    function solve(group)
        haskey(memo,group) && return memo[group]
        discovery_step!(work) || return (;status=:work_limit)
        answer=answers[cells[first(group)]]
        if all(i->answers[cells[i]]==answer,group)
            return memo[group]=(;status=:solved,cost=0,node=answer,left=nothing,right=nothing)
        end
        best=(;status=:insufficient_reads,)
        for k in fields
            positive=BitSet(i for i in group if cells[i][k])
            (isempty(positive) || length(positive)==length(group)) && continue
            left=solve(positive)
            left.status==:work_limit && return left
            left.status==:solved || continue
            best.status==:solved && left.cost+1>=best.cost && continue
            right=solve(setdiff(group,positive))
            right.status==:work_limit && return right
            right.status==:solved || continue
            cost=1+left.cost+right.cost
            if best.status!=:solved || cost<best.cost
                best=(;status=:solved,cost,node=HANDLER_TESTS[k],left,right)
            end
            cost==1 && break
        end
        return memo[group]=best
    end
    tree=solve(BitSet(eachindex(cells)))
    tree.status==:solved || return tree
    code=NamedTuple[]
    function emit(branch)
        left,right=isnothing(branch.left) ? (0,0) : (emit(branch.left),emit(branch.right))
        clause=(;test=branch.node,left,right)
        i=findfirst(==(clause),code)
        !isnothing(i) && return i
        push!(code,clause)
        return length(code)
    end
    emit(tree)==length(code) || error("Unreachable root")
    return (;status=:solved,code=Tuple(code),tree.cost,states=length(memo))
end

function interpret_handler_decision(code,args)
    i=length(code)
    while i>0
        clause=code[i]
        k=findfirst(==(clause.test),HANDLER_TESTS)
        if isnothing(k)
            iszero(clause.left) && iszero(clause.right) && clause.test in HANDLER_LEAVES ||
                error("Untrusted handler exit")
            return clause.test
        end
        next=args[k] ? clause.left : clause.right
        1<=next<i || error("Handler did not make progress")
        i=next
    end
    error("Missing handler root")
end

mutable struct HandlerAccumulator
    rows::Dict{Tuple,Dict{String,Tuple}}
    sources::Dict{String,Set{Tuple{Tuple,String}}}
    closed::Bool
    occurrences::Int
end
HandlerAccumulator()=HandlerAccumulator(Dict(),Dict(),false,0)

function forget_handler_proof!(state,key,ref)
    paths=state.rows[key]
    roots=pop!(paths,ref)
    isempty(paths) && delete!(state.rows,key)
    for source in (ref,roots...)
        uses=get(state.sources,source,nothing)
        isnothing(uses) && continue
        delete!(uses,(key,ref))
        isempty(uses) && delete!(state.sources,source)
    end
    return nothing
end

function add_handler_proof!(state,plan,p)
    state.closed && error("Evidence was appended to a closed read")
    old=get(state.rows,p.key,nothing)
    if !isnothing(old) && haskey(old,p.ref)
        old[p.ref]==p.roots || error("Changed proof")
        return nothing
    end
    state.occurrences+=1
    if !isnothing(old)
        plan.insert=="first" && return nothing
        plan.insert=="replace" && foreach(r->forget_handler_proof!(state,p.key,r),collect(keys(old)))
    end
    target=get!(Dict{String,Tuple},state.rows,p.key)
    target[p.ref]=p.roots
    for source in (p.ref,p.roots...)
        push!(get!(Set{Tuple{Tuple,String}},state.sources,source),(p.key,p.ref))
    end
    return nothing
end

function withdraw_handler_source!(state,plan,source)
    affected=get(state.sources,source,nothing)
    isnothing(affected) && return false
    if plan.remove=="all"
        empty!(state.rows)
        empty!(state.sources)
    elseif plan.remove=="dependent"
        for (key,ref) in collect(affected)
            forget_handler_proof!(state,key,ref)
        end
    end
    plan.close=="reopen" && (state.closed=false)
    return true
end

function handler_count(state,measure)
    measure=="occurrences" && return state.occurrences
    measure=="proof_count" && return sum(length,values(state.rows);init=0)
    measure=="distinct" && return length(state.rows)
    error("Unknown handler projection")
end

function handler_answer(program,state,c,phase;feasible=true)
    c in program.conditions || error("Unverified handler use")
    phase in HANDLER_SCHEDULES && (phase=="end")==state.closed || error("Inconsistent completion")
    feasible isa Bool || throw(ArgumentError("A missing consistency proof cannot be used"))
    feasible || return (;reply="conflict",number=nothing)
    n=handler_count(state,program.plan.measure)
    reply=interpret_handler_decision(program.code,handler_features(c,n,phase))
    return (;reply,number=reply=="number" ? n : nothing)
end

# Basis of local obligations for this update language. Include both a
# repeated key with independent proofs and a source shared across keys.
function handler_obligation_basis()
    a=handler_proof((0,),"a",("shared","left"))
    b=handler_proof((0,),"b",("right",))
    c=handler_proof((1,),"c",("shared",))
    return [handler_snapshot([a,b,c];closed=true),handler_snapshot([a]),handler_snapshot([];closed=true)]
end

function handler_from_snapshot(snapshot,plan)
    a=HandlerAccumulator()
    for p in snapshot.proofs
        add_handler_proof!(a,plan,p)
    end
    a.closed=snapshot.closed
    return a
end

function handler_projection(a)
    return Set((key,id,roots) for (key,paths) in a.rows for (id,roots) in paths)
end

# All candidate updates are equivariant in keys and sources. Their only
# observable deletion cases are emptying all proofs, losing some keys and
# removing a redundant proof. Choose a representative for each shape in
# one pass over the incidence edges, before copying or replaying a state.
function handler_change_shapes(a)
    chosen=Dict{NTuple{3,Bool},String}()
    total=sum(length,values(a.rows);init=0)
    for (source,uses) in a.sources
        counts=Dict{Tuple,Int}()
        for (row,_) in uses
            counts[row]=get(counts,row,0)+1
        end
        lost=count(k->counts[k]==length(a.rows[k]),keys(counts))
        shape=(length(uses)==total,lost>0,lost<length(counts))
        chosen[shape]=min(get(chosen,shape,source),source)
    end
    return sort!(collect(values(chosen)))
end

# Test one edit at a time in the direction of its data dependencies.
# Deletion never expands a Cartesian product of update strategies.
function handler_update_counterexample(s,plan,edit,work)
    discovery_step!(work) || return :work_limit
    a=handler_from_snapshot(s,plan)
    if edit===:insert
        expected=Set((p.key,p.ref,p.roots) for p in s.proofs)
        return handler_projection(a)==expected ? nothing : (;event="add",size=length(expected))
    elseif edit===:measure
        count=length(Set(p.key for p in s.proofs))
        handler_count(a,plan.measure)==count || return (;event="read",count)
    end
    # Only sources that can affect this sample, plus a separate no-op.
    sources=handler_change_shapes(a)
    for source in sources
        discovery_step!(work) || return :work_limit
        b=deepcopy(a)
        withdraw_handler_source!(b,plan,source)
        live=Set((p.key,p.ref,p.roots) for p in s.proofs if p.ref!=source && !(source in p.roots))
        if edit===:remove
            handler_projection(b)==live || return (;event="withdraw",source)
        elseif edit===:close
            b.closed && return (;event="withdraw",source)
        elseif edit===:measure
            count=length(Set(first(row) for row in live))
            handler_count(b,plan.measure)==count || return (;event="withdraw",source,count)
        end
    end
    withdraw_handler_source!(a,plan,"") && error("Unrelated source was consumed")
    return nothing
end

const HANDLER_EDITS=((:insert,("first","replace","union")),(:remove,("ignore","all","dependent")),
    (:close,("keep","reopen")),(:measure,("occurrences","proof_count","distinct")))

function generate_handler_updates(samples,work)
    failures=NamedTuple[]
    plan=(;insert="first",remove="ignore",close="keep",measure="occurrences")
    for (field,choices) in HANDLER_EDITS
        selected=false
        for name in choices
            candidate=merge(plan,NamedTuple{(field,)}((name,)))
            valid=true
            for (phase,instances) in (("prefix",samples),("contract",handler_obligation_basis()))
                for (i,s) in enumerate(instances)
                    counter=handler_update_counterexample(s,candidate,field,work)
                    isnothing(counter) && continue
                    counter===:work_limit && return (;status=:work_limit,failures)
                    push!(failures,(;field=string(field),name,phase,index=i,counter))
                    valid=false
                    break
                end
                valid || break
            end
            valid || continue
            selected=true
            plan=candidate
            break
        end
        selected || return (;status=:missing_update,failures)
    end
    return (;status=:solved,plan,failures)
end

function validate_row_handler(program)
    keys(program)==(:version,:conditions,:plan,:code,:definition) &&
        program.code isa Tuple && program.conditions isa Tuple &&
        keys(program.plan)==first.(HANDLER_EDITS) || error("Not a closed handler program")
    program.version===HANDLER_DSL_VERSION &&
        semantic_hash(Base.structdiff(program,(;definition=nothing)))==program.definition ||
        error("Changed handler definition")
    !isempty(program.conditions) && allunique(program.conditions) || error("Empty or aliased handler domain")
    foreach(check_handler_condition,program.conditions)
    all(getproperty(program.plan,k) in choices for (k,choices) in HANDLER_EDITS) ||
        error("Unknown handler update")
    reachable=BitSet([length(program.code)])
    for i in length(program.code):-1:1
        i in reachable || error("Unreachable handler instruction")
        clause=program.code[i]
        keys(clause)==(:test,:left,:right) && clause.left isa Int && clause.right isa Int &&
            clause.test isa String || error("Malformed decision node")
        if clause.test in HANDLER_TESTS
            1<=clause.left<i && 1<=clause.right<i && clause.left!=clause.right ||
                error("Invalid decision edge")
            push!(reachable,clause.left,clause.right)
        else
            clause.test in HANDLER_LEAVES && clause.left===clause.right===0 || error("Invalid handler exit")
        end
    end
    work=DiscoveryWork(1000)
    for (field,_) in HANDLER_EDITS, snapshot in handler_obligation_basis()
        isnothing(handler_update_counterexample(snapshot,program.plan,field,work)) ||
            error("Unsafe proof or completion update")
    end
    for cell in handler_cells(program.conditions)
        interpret_handler_decision(program.code,cell.args)==cell.reply || error("Uncertified decision")
    end
    return true
end

"""Synthesize from caller-visible counts and ordinary read/close events.
Add the first missed completion class on each pass. The proof is restricted
to this interval language and the listed, immutable use predicates."""
function synthesize_row_handler(samples,uses;tests=HANDLER_TESTS,max_work=100000)
    isempty(samples) && return (;status=:empty_domain)
    all(s->s==handler_snapshot(s.proofs;closed=s.closed),samples) ||
        throw(ArgumentError("Changed handler evidence"))
    conditions=Tuple(sort!(unique(collect(uses));by=canonical_bytes))
    isempty(conditions) && return (;status=:empty_domain)
    foreach(check_handler_condition,conditions)
    work=DiscoveryWork(max_work)
    updates=generate_handler_updates(samples,work)
    updates.status==:solved || return updates
    rows=NamedTuple[]
    for (n,closed) in unique([(length(Set(p.key for p in s.proofs)),s.closed) for s in samples]), c in conditions
        phase=closed ? "end" : "read"
        push!(rows,(;args=handler_features(c,n,phase),reply=handler_oracle(c,n,phase)))
    end
    pending=handler_cells(conditions)
    rejected=NamedTuple[]
    while true
        body=fit_handler_decision(rows,work;tests)
        body.status==:solved || return (;body.status,updates,rejected,work=work.used)
        bad=findfirst(x->interpret_handler_decision(body.code,x.args)!=x.reply,pending)
        if isnothing(bad)
            data=(;version=HANDLER_DSL_VERSION,conditions,updates.plan,body.code)
            program=(;data...,definition=semantic_hash(data))
            validate_row_handler(program)
            return (;status=:candidate,program,updates,rejected,cells=length(pending),body.states,work=work.used)
        end
        witness=pending[bad]
        push!(rejected,(;body.code,witness,actual=interpret_handler_decision(body.code,witness.args)))
        push!(rows,witness)
    end
end

# Deserialize only the grammar above. No data from a trace is executable
# by itself. Authorizing a particular use is a separate transaction.
struct VerifiedRowHandler
    program::NamedTuple
    function VerifiedRowHandler(program)
        validate_row_handler(program)
        new(program)
    end
end

function restore_row_handler(record)
    p=record["plan"]
    plan=(;insert=p["insert"],remove=p["remove"],close=p["close"],measure=p["measure"])
    conditions=Tuple((;lower=c["lower"],past=c["past"],numeric=c["numeric"]) for c in record["conditions"])
    code=Tuple((;test=i["test"],left=i["left"],right=i["right"]) for i in record["code"])
    program=(;version=record["version"],conditions,plan,code,definition=record["definition"])
    canonical_bytes(record)==canonical_bytes(program) || error("Unexpected handler capture")
    return VerifiedRowHandler(program)
end

"""Bind a verified program to a generated operation once. The callee
reconstructs its predicate using only the actual argument values and the
constants remaining in the abstracted consumer. No caller id or reference
answer crosses this boundary."""
struct HandlerBinding
    handler::VerifiedRowHandler
    operation::ComputationOperation
    layout::NTuple{3,Int}
    constants::Tuple
    function HandlerBinding(handler::VerifiedRowHandler,op::ComputationOperation)
        d=op.dimension
        d.name===:decide_rows && d.phase===:before && d.uses===(:filter,) && !isnothing(d.program) &&
            op.answer in (:truth,:row) && op.exit==op.answer && op.mode==:read || error("Not a row request")
        spec=parse_json(d.program)
        fields=Tuple(Symbol.(spec["fields"]))
        fixed=Tuple(Symbol.(spec["fixed"]))
        constants=Tuple(spec["values"])
        isempty(spec["unread"]) && length(fixed)==length(constants) &&
            allunique((fields...,fixed...)) && Set((fields...,fixed...))==Set(HANDLER_FIELDS) &&
            op.arguments==(:name,:range,(f===:numeric ? :flag : :natural for f in fields)...) &&
            all(computation_matches(f===:numeric ? :flag : :natural,v) for (f,v) in zip(fixed,constants)) ||
            error("Incomplete handler signature")
        layout=map(HANDLER_FIELDS) do f
            i=findfirst(==(f),fields)
            isnothing(i) ? -findfirst(==(f),fixed) : i+2
        end
        any(c->handler_values(c,fixed)===constants && (op.answer==:row || !c.numeric),
            handler.program.conditions) || error("No supported handler consumer")
        new(handler,op,layout,constants)
    end
end

function decode_handler_condition(binding::HandlerBinding,site)
    site.op===binding.operation &&
        site===computation_site(site.op,site.args;instance=site.instance,port=site.port,reads=site.reads) ||
        error("Changed row operation")
    args=map(i->i<0 ? binding.constants[-i] : site.args[i],binding.layout)
    c=check_handler_condition(NamedTuple{HANDLER_FIELDS}(args))
    c in binding.handler.program.conditions && (!c.numeric || site.op.answer===:row) ||
        error("Unproved requested predicate")
    return c
end
