# A stage reads a single immutable input. All its local rules vote in
# parallel. A later stage sees the resolved result, within the same window.
struct LocalChange
    name::Symbol
    guard::Int
    relation::Int
    value::Int
    where::Union{Nothing,Int}
end
LocalChange(name,guard,relation,value)=LocalChange(name,guard,relation,value,nothing)

const ProcessBindings=(
    start=(:image,:before), current=(:image,:projected), phase=(:phase,:projected),
    source=(:site,:projected), target=(:site,:projected),
    source_value=(:colour,:projected), target_value=(:colour,:projected))
const MemberVariables=(:source,:target,:source_value,:target_value)

struct ChangeProgram
    graph::ReadGraph
    stages::Vector{Vector{LocalChange}}
    stop::Int
    closed::Bool
    local_nodes::Vector{Int}
    function ChangeProgram(graph,stages,stop;closed=false)
        all(!isempty,stages) && !isempty(stages) || throw(ArgumentError("no update"))
        labels=[rule.name for stage in stages for rule in stage]
        allunique(labels) || throw(ArgumentError("repeated local definition"))
        dependent=BitVector()
        for p in graph.ports
            p.phase!=:after || throw(ArgumentError("receipt in a prediction program"))
            if haskey(ProcessBindings,p.name)
                (p.kind,p.phase)==ProcessBindings[p.name] || throw(ArgumentError("bad process port"))
            end
            push!(dependent,p.name in MemberVariables)
        end
        for (_,args) in graph.ops
            push!(dependent,any(i->dependent[i],args))
        end
        function require(id,kind;member=false)
            checkbounds(Bool,graph.kinds,id) && graph.kinds[id]==kind &&
                (member || !dependent[id]) || throw(ArgumentError("ill-typed process root"))
        end
        for stage in stages, rule in stage
            require(rule.guard,:truth)
            require(rule.relation,:links)
            require(rule.value,:colour;member=true)
            isnothing(rule.where) || require(rule.where,:truth;member=true)
        end
        require(stop,:truth)
        new(graph,stages,stop,closed,findall(dependent))
    end
end

function process_context(program,initial,current,k,values,limit)
    ports=copy(values)
    ports[:start]=ReadDatum(initial,:before,"start")
    ports[:current]=ReadDatum(all(current.known) ? current.pixels : nothing,:projected,"current")
    ports[:phase]=ReadDatum(k,:projected,"phase")
    ReadEvaluation(program.graph,ports;limit)
end

function process_value(frame,site)
    x,y=site
    frame.known[y+1,x+1] ? Int(frame.pixels[y+1,x+1]) : nothing
end
inside_process(image,p)=0<=p[1]<size(image,2) && 0<=p[2]<size(image,1)

function bind_member!(state,local_nodes,frame,src,dst)
    for id in local_nodes
        delete!(state.table,id)
    end
    pairs=((:source,src),(:target,dst),(:source_value,process_value(frame,src)),
        (:target_value,process_value(frame,dst)))
    for (key,val) in pairs
        state.values[key]=ReadDatum(val,:projected,String(key))
    end
end

# Each incoming edge is retained, including repeated colours from distinct
# sources. Unknown is different from a disagreement between known values.
struct MemberVote
    rule::Symbol
    source::Address
    target::Address
    value::Union{Nothing,Int}
end

function apply_votes(current,votes,closed)
    pixels=closed ? copy(current.pixels) : zeros(UInt8,size(current.pixels))
    known=closed ? copy(current.known) : falses(size(pixels))
    conflict=closed ? copy(current.conflict) : falses(size(pixels))
    values=Dict{Address,Int}()
    unresolved=Set{Address}()
    for vote in votes
        p,v=vote.target,vote.value
        i=CartesianIndex(p[2]+1,p[1]+1)
        if isnothing(v)
            push!(unresolved,p)
        elseif !haskey(values,p)
            values[p]=v
            conflict[i]=false
        elseif values[p]!=v
            conflict[i]=true
        end
    end
    for (p,v) in values
        i=CartesianIndex(p[2]+1,p[1]+1)
        known[i]=!conflict[i]
        pixels[i]=known[i] ? v : 0
    end
    for p in unresolved
        i=CartesianIndex(p[2]+1,p[1]+1)
        known[i]=false
        pixels[i]=0
    end
    PhaseImage(pixels,known,conflict)
end

function execute_stage!(program,stage,state,current,votes,remaining)
    for rule in stage
        active=eval_node!(state,rule.guard)
        isnothing(active) && return :unknown_guard
        active || continue
        links=eval_node!(state,rule.relation)
        isnothing(links) && return :unknown_domain
        length(links)<=remaining[] || return :incomplete
        remaining[]-=length(links)
        for (src,dst) in sort!(collect(links))
            inside_process(current.pixels,src) && inside_process(current.pixels,dst) ||
                return :outside
            bind_member!(state,program.local_nodes,current,src,dst)
            take=isnothing(rule.where) ? true : eval_node!(state,rule.where)
            take===false && continue
            v=isnothing(take) ? nothing : eval_node!(state,rule.value)
            push!(votes,MemberVote(rule.name,src,dst,v))
        end
    end
    :ok
end

function program_claim(initial,image,k)
    rows=Edit[]
    retained=Address[]
    conflicts=Address[]
    partial=!all(image.known)
    for i in CartesianIndices(initial)
        x,y=i[2]-1,i[1]-1
        image.conflict[i] && push!(conflicts,(x,y))
        image.known[i] || continue
        a,b=Int(initial[i]),Int(image.pixels[i])
        if a!=b
            push!(rows,(x,y,a,b))
        elseif partial
            push!(retained,(x,y))
        end
    end
    partial || return full_phase(k,:cumulative,rows)
    mode=isempty(rows) && isempty(retained) && isempty(conflicts) ? :unknown : :partial
    phase_claim(k,:cumulative,mode;changes=rows,retained,conflicts)
end

"""Produce an ordered commitment without any receipts. A cap is never an end."""
function execute_changes(program::ChangeProgram,initial::PublicImage,values;
        max_windows=256,limit=65536)
    max_windows>0 && limit>0 && !isempty(initial) || throw(ArgumentError("invalid process scope"))
    any(k->haskey(ProcessBindings,k),keys(values)) && throw(ArgumentError("shadowed process port"))
    current=PhaseImage(initial)
    remaining=Ref(limit)
    claims=PhaseClaim[]
    paths=NamedTuple[]
    function report(status)
        (;status,claims,paths,edges=limit-remaining[],summary=walk_claims(initial,claims))
    end
    for k in 1:max_windows
        for (j,stage) in pairs(program.stages)
            state=process_context(program,initial,current,k,values,limit)
            votes=MemberVote[]
            status=execute_stage!(program,stage,state,current,votes,remaining)
            push!(paths,(;window=k,stage=j,status,votes,reads=sort!(collect(state.sources)),
                failures=unique(state.failures)))
            status==:ok || return report(status)
            current=apply_votes(current,votes,program.closed)
        end
        push!(claims,program_claim(initial,current,k))
        state=process_context(program,initial,current,k,values,limit)
        done=eval_node!(state,program.stop)
        push!(paths,(;window=k,stage=0,status=:stop,done,reads=sort!(collect(state.sources)),
            failures=unique(state.failures)))
        isnothing(done) && return report(:unknown_stop)
        if done
            push!(claims,end_claim(k+1))
            return report(:stopped)
        end
    end
    report(:incomplete)
end

function process_goal(image::PhaseImage,requirements)
    known=true
    for (p,v) in requirements
        x,y=p
        if !image.known[y+1,x+1]
            known=false
        elseif image.pixels[y+1,x+1]!=v
            return :failed
        end
    end
    known ? :met : :unknown
end

function process_meet(a,b)
    :failed in (a,b) ? :failed : :unknown in (a,b) ? :unknown : :met
end

# Quantify only over commands supplied by the public menu and alternatives
# still compatible with the evidence. No inverse actuator is assumed.
function process_preimages(programs,initial,menu,bind,goals;hold=Dict{Address,Int}(),kwargs...)
    !isempty(goals) && !isempty(programs) && allunique(menu) ||
        throw(ArgumentError("missing goal, model, or unique menu"))
    for (p,v) in Iterators.flatten((pairs(goals),pairs(hold)))
        read_value_ok(:site,p) && inside_process(initial,p) && read_value_ok(:colour,v) ||
            throw(ArgumentError("invalid target"))
    end
    first_hold=process_goal(PhaseImage(initial),hold)
    rows=NamedTuple[]
    possible=Command[]
    guaranteed=Command[]
    unknown=Command[]
    for command in menu
        read_value_ok(:command,command) &&
            (first(command)!=6 || inside_process(initial,command[2:3])) ||
            throw(ArgumentError("illegal command"))
        results=map(programs) do program
            prediction=execute_changes(program,initial,bind(program,command);kwargs...)
            last_goal=:unknown
            kept=first_hold
            first_met=nothing
            uncertain=false
            function check(k,_,image)
                last_goal=process_goal(image,goals)
                kept=process_meet(kept,process_goal(image,hold))
                if isnothing(first_met)
                    last_goal==:unknown && (uncertain=true)
                    last_goal==:met && (first_met=k)
                end
            end
            summary=walk_claims(initial,prediction.claims;visit=check)
            if isnothing(summary.duration)
                last_goal=:unknown
                kept=process_meet(kept,:unknown)
            end
            (;status=prediction.status,first_met,uncertain,summary.duration,last_goal,kept,
                joint=process_meet(last_goal,kept))
        end
        any(r->r.joint==:met,results) && push!(possible,command)
        all(r->r.joint==:met,results) && push!(guaranteed,command)
        any(r->r.joint==:unknown,results) && push!(unknown,command)
        push!(rows,(;command,results))
    end
    (;possible,guaranteed,unknown,rows)
end

# Bind a subprogram to a new instance by role. Two formal inputs may be
# identified explicitly, but matching values alone never change the wiring.
function bind_read!(dest::ReadGraph,src::ReadGraph,root,bindings)
    slice,roots=read_slice(src,(root,))
    ids=Int[]
    for p in slice.ports
        i=get(bindings,p.name,nothing)
        i isa Int && checkbounds(Bool,dest.kinds,i) && dest.kinds[i]==p.kind ||
            throw(ArgumentError("missing or incompatible parameter"))
        sub,_=read_slice(dest,(i,))
        p.phase!=:after && all(q->q.phase==:before || q.phase==p.phase,sub.ports) ||
            throw(ArgumentError("parameter cannot advance visibility"))
        push!(ids,i)
    end
    for (op,args) in slice.ops
        push!(ids,compose_read!(dest,op,map(i->ids[i],args)...))
    end
    ids[only(roots)]
end
