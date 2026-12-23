# A first-order, read-only boundary for V21's existing programs. An instance
# is a lexical receiver, not a function name, event id or dispatch grant.
const COMPUTATION_REQUEST_VERSION=1
const COMPUTATION_SORTS=(:flag,:natural,:name,:range,:unit,:truth,:table,:row,:proof)

struct ComputationOperation
    dimension::DimensionDefinition
    arguments::Tuple{Vararg{Symbol}}
    answer::Symbol
    exit::Symbol
    mode::Symbol
    function ComputationOperation(d,arguments,answer;exit=answer,mode=:read)
        d isa DimensionDefinition && d.phase in (:before,:indexed,:final,:recovery) &&
            all(t->t in COMPUTATION_SORTS,(arguments...,answer,exit)) && mode in (:read,:advance) ||
            throw(ArgumentError("Illegal request signature"))
        new(d,Tuple(arguments),answer,exit,mode)
    end
end

function computation_material(op::ComputationOperation)
    return (;dimension=dimension_material(op.dimension),arguments=string.(op.arguments),
        answer=string(op.answer),exit=string(op.exit),mode=string(op.mode))
end

function immutable_computation_value(x)
    x isa String || x isa Bool || x isa Int || isnothing(x) ||
        (x isa NamedTuple || x isa Tuple) && all(immutable_computation_value,x)
end

function computation_matches(t,x)
    t==:flag && return x isa Bool
    t==:natural && return x isa Int && x>=0
    t==:unit && return isnothing(x)
    t in (:name,:proof,:table) && return x isa String && !isempty(x)
    t==:truth && return x isa String && x in ("yes","no","unknown")
    return t in (:range,:row) && x isa Tuple && immutable_computation_value(x)
end

function computation_instance(id,op;requires=())
    id isa String && !isempty(id) && op isa ComputationOperation && allunique(requires) &&
        all(x->x isa String && !isempty(x),requires) || throw(ArgumentError("Invalid capability instance"))
    return (;id,op,requires=Tuple(requires))
end

function computation_site(op,args;instance=nothing,port=1,reads=(),accept=op.answer,exit=op.exit)
    (isnothing(instance) || instance isa String && !isempty(instance)) &&
        positive_integer(port) && args isa Tuple && length(args)==length(op.arguments) &&
        all(computation_matches(t,v) for (t,v) in zip(op.arguments,args)) &&
        all(x->x isa String && !isempty(x),reads) && accept===op.answer && exit===op.exit ||
        throw(ArgumentError("Mismatched operation or resume port"))
    return (;op,args,instance,port,reads=Tuple(reads),accept,exit)
end

"""Finite higher-order use. Only already checked request sites may be
spliced. Captures are read names and cannot extend a caller's authority."""
function computation_block(sites,captures)
    all(x->x isa String && !isempty(x),captures) && allunique(captures) ||
        throw(ArgumentError("Illegal computation capture"))
    return (;body=Tuple(sites),captures=Tuple(captures))
end

function expand_computation_sites!(out,sites,allowed)
    for site in sites
        if hasproperty(site,:body)
            issubset(site.captures,allowed) || error("Computation escaped its declared reads")
            expand_computation_sites!(out,site.body,site.captures)
        else
            op=site.op
            checked=computation_site(op,site.args;instance=site.instance,port=site.port,reads=site.reads,
                accept=site.accept,exit=site.exit)
            site===checked && issubset(site.reads,allowed) || error("Unauthorized read occurrence")
            push!(out,site)
        end
    end
end

function resolve_computation_instance(site,frames)
    for frame in frames
        chosen=nothing
        for c in frame
            c.op==site.op && (isnothing(site.instance) || site.instance==c.id) || continue
            isnothing(chosen) || error("Ambiguous computation capability")
            chosen=c
        end
        isnothing(chosen) || return chosen
    end
    error("Unbound computation capability")
end

"""Frames are supplied innermost first. Clause dependencies are free in
the enclosing context, including when the protected body has no free call.
A local instance can never be returned to an older context."""
function lower_computation_requests(sites,frames,host;purpose,phase,allowed,returns=())
    scopes=(Tuple(frames)...,host)
    for frame in scopes, c in frame
        c===computation_instance(c.id,c.op;requires=c.requires) || error("Malformed capability")
    end
    names=String[c.id for frame in scopes for c in frame]
    allunique(names) || error("Aliased computation instances")
    offered=Tuple(c.id for c in host)
    all(c->isempty(c.requires),host) && issubset(returns,offered) || error("Escaping capability")
    expanded=NamedTuple[]
    expand_computation_sites!(expanded,sites,allowed)
    operations=NamedTuple[]
    needed=Set{String}()
    for (i,s) in pairs(expanded)
        purpose in s.op.dimension.uses && phase==s.op.dimension.phase ||
            error("Wrong dimension purpose or phase")
        c=resolve_computation_instance(s,scopes)
        push!(needed,c.id)
        push!(operations,(;occurrence=i,s.port,receiver=c.id,s.args,s.reads,
            signature=canonical_bytes(computation_material(s.op)),answer=string(s.accept),exit=string(s.exit)))
    end
    for frame in frames
        setdiff!(needed,(c.id for c in frame))
        for c in frame
            union!(needed,c.requires)
        end
    end
    issubset(needed,offered) || error("Undischarged handler requirement")
    code=(;version=COMPUTATION_REQUEST_VERSION,purpose=string(purpose),phase=string(phase),
        steps=Tuple(operations),residual=Tuple(sort!(collect(needed))),
        boundary=Tuple(Tuple((;c.id,signature=canonical_bytes(computation_material(c.op)),c.requires) for c in f) for f in scopes))
    return (;code...,definition=semantic_hash(code))
end

function computation_context(scope,cutoff,binding,rights;version=1)
    positive_integer(cutoff) && positive_integer(version) && immutable_computation_value(scope) &&
        immutable_computation_value(binding) && all(x->x isa String && !isempty(x),rights) ||
        throw(ArgumentError("Invalid computation frame"))
    return (;scope,cutoff,binding,rights=Tuple(sort!(unique(String[rights...]))),version)
end

function step_computation(program,context,position,locals=();invocation=1)
    program.definition==semantic_hash(Base.structdiff(program,(;definition=nothing))) &&
        program.version===COMPUTATION_REQUEST_VERSION && positive_integer(position) &&
        positive_integer(invocation) && position<=length(program.steps)+1 &&
        length(locals)==position-1 && immutable_computation_value((context,locals)) ||
        throw(ArgumentError("Changed continuation program or counter"))
    if position>length(program.steps)
        return (;kind="done",answers=locals)
    end
    s=program.steps[position]
    issubset(s.reads,context.rights) || error("Unavailable computation reads")
    resume=(;program.definition,invocation,position=position+1,locals,context,program.boundary,
        s.receiver,s.answer,s.exit,program.purpose,program.phase)
    return (;kind="request",site=s,resume)
end

# The host owns the capability to claim a position. The immutable frame
# alone, even when copied, is never authority to submit an external action.
mutable struct ComputationClaims
    owner::String
    gate::ReentrantLock
    issued::Int
    open::Dict{String,NamedTuple}
    delivered::Dict{String,NamedTuple}
    revoked::Set{String}
end
ComputationClaims()=ComputationClaims(string(gensym(:claims)),ReentrantLock(),0,Dict(),Dict(),Set())

function register_computation_step!(ledger,step,dependencies)
    step.kind=="done" && return step
    proof=Tuple(sort!(unique(String[dependencies...])))
    key=semantic_hash((;ledger.owner,step,proof))
    haskey(ledger.open,key) && error("Duplicate outstanding request")
    ledger.open[key]=(;step,proof)
    return (;step...,key)
end

function begin_computation!(ledger,program,context;dependencies=())
    lock(ledger.gate) do
        isempty(program.steps) && return (;kind="done",answers=())
        ledger.issued+=1
        register_computation_step!(ledger,step_computation(program,context,1;invocation=ledger.issued),dependencies)
    end
end

function wait_computation(request,gap,wake)
    request.kind=="request" && gap isa String && !isempty(gap) && immutable_computation_value(wake) &&
        !isnothing(wake) || throw(ArgumentError("A wait must name a wakeup"))
    return (;kind="wait",request,gap,wake)
end

# A stale activation cannot be reached through a previously delivered
# predecessor, nor can a still-pending descendant escape the revocation.
function revoke_computation!(ledger,invocation)
    lock(ledger.gate) do
        for index in (ledger.open,ledger.delivered)
            stale=String[k for (k,v) in index if v.step.resume.invocation==invocation]
            union!(ledger.revoked,stale)
            foreach(k->delete!(index,k),stale)
        end
    end
    return nothing
end

function resume_computation!(ledger,program,request,context,receiver,answer;invalid=(),proof=())
    lock(ledger.gate) do
        k=request.key
        k in ledger.revoked && return (;status=:invalidated,step=nothing)
        delivered=get(ledger.delivered,k,nothing)
        saved=isnothing(delivered) ? get(ledger.open,k,nothing) : delivered
        isnothing(saved) && throw(ArgumentError("Unknown continuation"))
        saved.step===Base.structdiff(request,(;key=nothing)) || error("Changed continuation ticket")
        r=request.resume
        r.receiver==receiver || error("Only the bound handler can resume")
        if r.definition!=program.definition || r.context!==context || !isdisjoint(saved.proof,invalid) ||
                !isdisjoint(proof,invalid)
            revoke_computation!(ledger,r.invocation)
            return (;status=:invalidated,step=nothing)
        end
        computation_matches(Symbol(r.answer),answer) || throw(ArgumentError("Unexpected handler reply"))
        additions=Tuple(sort!(unique(String[proof...])))
        if !isnothing(delivered)
            answer===saved.reply && additions==saved.additions || error("Conflicting second delivery")
            return (;status=:already_delivered,step=saved.next)
        end
        next=step_computation(program,context,r.position,(r.locals...,answer);invocation=r.invocation)
        deps=Tuple(sort!(unique(String[saved.proof...;additions...])))
        target=register_computation_step!(ledger,next,deps)
        ledger.delivered[k]=(;saved.step,proof=deps,reply=answer,additions,next=target)
        delete!(ledger.open,k)
        return (;status=:delivered,step=target)
    end
end
