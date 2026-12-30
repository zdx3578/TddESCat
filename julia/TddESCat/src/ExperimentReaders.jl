# Read-only clients for a command already chosen by the ordinary ballot.
# The inverse image was computed by discover, once per block and button.
# This temporary index is never part of a ticket or a checkpoint.
const PREDICTION="experiment-search/prediction/"
prediction_key(problem,command)=PREDICTION*T.semantic_hash((problem,command))

function reader_pool(d,book,offer,groups,invalid,knowledge,snapshot)
    (;d,book,offer,groups,invalid,knowledge,snapshot,gaps=Dict{Int,Vector{NamedTuple}}(),
        by_button=Dict{Int,Vector{NamedTuple}}(),tables=Dict{Command,Any}())
end

function record_readers!(pool,problem,indices,ports,answers,sources,sites,prior,conflict,mode,basis)
    isnothing(pool) && return
    mode==:no_discovery && return
    button=first(pool.d.samples[first(indices)].command)
    push!(get!(Vector{NamedTuple},pool.by_button,button),
          (;problem,indices,ports,answers,sources,sites,prior,conflict,basis))
end

# Use the actual typed operation of an independently confirmed program.
# The common inverse-image pass already validated every address on the
# entire prefix. Only the new examples need running through this graph.
function extend_program(d,choice,indices,old)
    k=only(choice.ports)
    n=old.checked
    0<n<length(indices) && choice.sources[n+1]==old.event && old.port==k &&
        old.support==T.semantic_hash((choice.sources[1:n],choice.answers[1:n])) ||
        error("Expired prediction prefix")
    program=old.program
    graph=A.ReadGraph(A.ReadPort(:surface,:image),A.ReadPort(:input,:site))
    ops=A.available_reads(graph,:colour)
    op=Symbol(program.operation)
    op in ops && program.inputs==(1,2) || error("Unbound prediction program")
    root=A.compose_read!(graph,op,program.inputs...)
    width=size(d.frame,2)
    command=A.ReadGraph(A.ReadPort(:command,:command))
    projection=if k==0
        !isnothing(program.projection) && Symbol(program.projection) in A.available_reads(command,:site) ||
            error("Missing retained address binding")
        A.compose_read!(command,Symbol(program.projection),1)
    else
        isnothing(program.projection) || error("Static address gained a projection")
        nothing
    end
    function execute(frame,c,source,expected)
        address=if isnothing(projection)
            D.point(width,k)
        else
            datum=Dict(:command=>A.ReadDatum(c,:before,source))
            at=A.evaluate_read(command,projection,datum)
            at.known && at.value==c[2:3] && at.reads==[source] || error("Detached projected input")
            at.value
        end
        values=Dict(:surface=>A.ReadDatum(frame,:before,source),:input=>A.ReadDatum(address,:before,source))
        r=A.evaluate_read(graph,root,values)
        r.known && r.value==expected && r.reads==[source] || error("Changed retained input")
        r.steps
    end
    executions=0
    for j in n+1:length(indices)
        sample=d.samples[indices[j]]
        executions+=execute(sample.frame,sample.command,sample.before,choice.answers[j])
    end
    execute(d.frame,choice.command,d.before,only(choice.values))
    (;nodes=length(graph.ops),executions,distinct=length(unique([only(choice.values),choice.reference])),
       weighted=false,complete=true,operations=String.(ops),program.projection,program,prefix=n)
end

function reader_rows(plan,c,pool)
    (;d,book,groups,offer)=pool
    d.before==plan.before && d.anchor==book.anchor==plan.anchor && D.source_ids(d)==plan.reads ||
        error("Detached selected-command reader")
    rows=NamedTuple[]
    matches=get(pool.by_button,first(c),())
    isempty(matches) && return rows
    # No alias of the paid proposal or the generated route may earn a
    # second independent payment. Exclude their entire member sets.
    used=isnothing(plan.choice) ? BitSet() : BitSet(plan.choice.sites)
    width=size(d.frame,2)
    isnothing(offer) || union!(used,(D.site(width,p...) for p in offer.effect.members))
    table=Dict(D.site(width,first(e.members)...)=>e.value for e in pool.tables[c] if e.phase==0)
    recent=findlast(s->s.command==c,d.samples)
    prior_frame=isnothing(recent) ? nothing :
        recent==length(d.samples) ? d.frame : d.samples[recent+1].frame
    for match in matches
        (;sites,prior,indices,sources,answers,conflict,problem)=match
        isdisjoint(used,sites) || continue
        key=prediction_key(problem,c)
        old=plan.mode=="no_retention" ? nothing : get(book.stats,key,nothing)
        isnothing(old) || old.event in sources || error("Unbound prior prediction")
        !isnothing(old) && old.binding in pool.invalid && continue
        preferred=isnothing(old) || !(old.port isa Int && old.port in match.ports) ? nothing : old.port
        candidate=ready_input(d,match.ports,c,preferred)
        k=first(sites)
        reference=get(table,k,prior)
        # A first commitment requires all fitting executions to agree and
        # a real difference from the existing answer. Recheck an existing
        # one even after agreement with the old answer has returned.
        if isnothing(old)
            length(candidate.values)==1 && only(candidate.values)!=reference || continue
        end
        mode=Symbol(plan.mode)
        cause=motivation(d,c,match.basis,match.ports,conflict,mode,problem)
        masked_trigger(mode,cause.trigger) && continue
        path=isnothing(old) ? "new" : !isnothing(old.retired) || isnothing(preferred) ? "reproof" : "reuse"
        choice=(;sites,prior,command=c,sources,answers,candidate.ports,candidate.values,reference)
        verified=if path=="reuse" && length(choice.ports)==1
            extend_program(d,choice,indices,old)
        else
            fit_program(d,choice,indices;recheck=!isnothing(old),transfer=true)
        end
        latest=isnothing(prior_frame) ? nothing : D.ink(prior_frame,k)
        cold=first(match.ports)
        fallback=cold==0 ? G.at(d.frame,c[2:3]...) : D.ink(d.frame,cold)
        origins=[T.confirmation_group(groups,s) for s in sources]
        # Equal outputs are one prediction. Preserve the emitting addresses
        # in the binding so later disagreement can test every surviving path.
        body=(;choice...,problem,cause...,conflict,explicit=haskey(table,k),latest,
              latest_event=isnothing(recent) ? nothing : d.samples[recent].event,
              fallback,aliases=collect(match.ports),origins,previous=old,path,verified)
        binding=T.semantic_hash((plan.before,body))
        binding in pool.invalid && continue
        push!(rows,(;body...,binding))
        union!(used,sites)
    end
    sort!(rows;by=p->first(p.sites))
end

function extra_predictions(plan,selected,pool;recorded=nothing)
    (isnothing(pool) || selected ∉ plan.proposal_inventory || !haskey(pool.tables,selected) ||
     !haskey(pool.by_button,first(selected))) && return nothing
    charge=@timed reader_rows(plan,selected,pool)
    isempty(charge.value) && return nothing
    cost=isnothing(recorded) ? T.search_charge(charge,nothing,"predictions") : recorded
    keys(cost)==(:elapsed_ns,:allocated,:compile_ns) && all(n->n isa Int && n>=0,cost) ||
        error("Invalid signed prediction cost")
    (;version=1,control=false,rows=charge.value,cost)
end

function observed_predictions(order,groups,ref,after,boundary)
    sealed=order.predictions
    sealed.version===1 && sealed.control===false && !isempty(sealed.rows) &&
        allunique(p.problem for p in sealed.rows) && ref ∉ order.reads || error("Invalid prediction use")
    group=T.confirmation_group(groups,ref)
    related=!isnothing(group) && any(r->T.confirmation_group(groups,r)==group,order.reads)
    uses=NamedTuple[]
    for p in sealed.rows
        p.command==order.selected && issubset(p.sources,order.reads) &&
            p.origins==[T.confirmation_group(groups,r) for r in p.sources] &&
            p.binding==T.semantic_hash((order.before,Base.structdiff(p,(;binding=nothing)))) ||
            error("Changed prediction binding or origins")
        status="unknown"
        separation=comparison=withdrawn=retained=nothing
        actual=Int[]
        errors=Int[]
        if boundary=="continuous"
            basis=T.assess_source_independence(groups,ref,p.sources)
            separation=related ? "overlap" : string(basis.status)
            actual=Int[D.ink(last(after.frames),j) for j in p.sites]
            misses(v)=count(!=(v),actual)
            errors=misses.(p.values)
            if separation=="separate" && order.mode!="shadow"
                err=first(errors)
                status=iszero(err) ? "supported" : "refuted"
                status=="refuted" && (withdrawn=p.binding)
                win=findfirst(iszero,errors)
                isnothing(win) || (retained=p.ports[win])
                comparison=(;original=misses(p.reference)-err,unchanged=misses(p.prior)-err,
                    latest=isnothing(p.latest) ? nothing : misses(p.latest)-err,
                    constant=allequal(p.answers) ? misses(first(p.answers))-err : nothing,
                    domain_last=misses(last(p.answers))-err,cold=misses(p.fallback)-err)
            end
        end
        push!(uses,(;p.binding,status,separation,group,actual,errors,comparison,withdrawn,retained))
    end
    uses
end

function permitted_predictions(order,measured,live,invalid)
    uses=NamedTuple[]
    for (p,r) in zip(order.predictions.rows,measured.predictions)
        previous=p.previous
        allowed=live && p.binding ∉ invalid && (isnothing(previous) || previous.binding ∉ invalid)
        push!(uses,allowed ? r : merge(r,(;status="withdrawn",comparison=nothing,withdrawn=nothing,retained=nothing)))
    end
    uses
end

function retained_predictions(book,order,paid,event)
    updates=Pair{String,NamedTuple}[]
    hasproperty(order,:predictions) || return updates
    for (p,r) in zip(order.predictions.rows,paid.predictions)
        r.status in ("supported","refuted") || continue
        key=prediction_key(p.problem,order.selected)
        get(book.stats,key,nothing)==p.previous || error("Stale prediction receipt")
        program=isnothing(r.retained) ? nothing :
            merge(p.verified.program,(;projection=r.retained==0 ? p.verified.projection : nothing))
        item=(;event,p.binding,port=r.retained,status=r.status,retired=r.withdrawn,
            checked=length(p.sources),support=T.semantic_hash((p.sources,p.answers)),program)
        push!(updates,key=>item)
    end
    updates
end
