# The current level owns these observations. The instantaneous query
# keeps the public menu, frame and all command parameters. Segment ids
# identify disjoint histories and never act as a predictive attribute.
function process_register(bank,index)
    rows=bank.cases
    prior=index>length(rows) ? bank.previous : rows[index].previous
    prior==0 && return (-1,-1,-1,-1,-1,-1,0)
    last_step=rows[index-1]
    second=last_step.previous!=0
    third=second && rows[index-2].previous!=0
    (length(last_step.endpoint),
        second ? length(rows[index-2].endpoint) : -1,
        third ? length(rows[index-3].endpoint) : -1,
        prior,length(last_step.windows),sum(length,last_step.windows),1-last_step.parity)
end

# Each different process has a stable local number, in evidence order.
# Separate each bit of that number, taking the union of the selected
# readings. Minimality of each cut does not imply joint minimality.
function process_cuts(bank,ids,labels,solve)
    cases=maximum(labels)
    cases==1 && return (0,Int[])
    rows=Readout[process_register(bank,i) for i in ids]
    problems=Revision[]
    for bit in 0:ndigits(cases-1;base=2)-1
        problem=Revision()
        for (row,label) in zip(rows,labels)
            push!(isodd((label-1)>>bit) ? problem.accepted : problem.rejected,row)
        end
        push!(problems,problem)
    end
    cuts=first.(solve(problems))
    length(cuts)==length(problems) || error("Incomplete process separation")
    foldl(|,cuts;init=0),cuts
end

const PROCESS_MODES=(:unseen,:ambiguous,:candidate,:repeated)

function observed_restriction(worker,action,mask,now,current,counts,rows)
    request=IOBuffer()
    println(request,1)
    println(request,"-2 ",length(rows),' ',mask,' ',now,' ',length(counts)," 2 0")
    println(request,action)
    println(request,join(current,' '))
    println(request,join(counts,' '))
    for row in rows
        println(request,join(row,' '))
    end
    raw=action_exchange(worker,request,"public_domain")
    length(raw)>=3 && raw[1] in eachindex(PROCESS_MODES) && raw[2] in (0,1) &&
        0<=raw[3]<=length(counts) || error("Invalid observed restriction")
    kept=raw[4:end]
    issorted(kept) && allunique(kept) && all(i->i in eachindex(rows),kept) ||
        error("Invalid process support")
    (kept,PROCESS_MODES[raw[1]],Bool(raw[2]),raw[3])
end

function process_query(state,prior,command,menu,solve,equalize;alternatives=nothing)
    1<=first(command)<=6 || return nothing
    bank=state.ordered
    rows=bank.cases
    allowed=sort!(unique!(collect(Int,menu)))
    group=get(bank.questions,(allowed,prior),nothing)
    isnothing(group) && return nothing
    ids=get(group,command,nothing)
    isnothing(ids) && return nothing
    signatures=Dict{Vector{Vector{Edit}},Int}()
    labels=Int[get!(signatures,map(sort,rows[i].windows),length(signatures)+1) for i in ids]
    mask,cuts=process_cuts(bank,ids,labels,solve)
    # Only conflicts pay for retaining history. A read never crosses a
    # reset, a withdrawn edge, a new domain or an isolated trial.
    seen=state.sweeps.history
    length(seen)==length(rows) || error("Unaligned ordered history")
    now=state.sweeps.segment
    fields(i)=iszero(mask) ? () : process_register(bank,i)
    register=fields(length(rows)+1)
    current=iszero(mask) ? nothing : project_readout(register,mask)
    worker=ACTIVE_QUOTIENT[]
    if isnothing(worker)
        isnothing(alternatives) || error("Live coverage requires the native controller")
        kept=findall(i->iszero(mask) || project_readout(fields(ids[i]),mask)==current,eachindex(ids))
    else
        counts=Int[]
        if !isnothing(alternatives) && iszero(mask)
            first(alternatives)==command || error("Different process incumbent")
            counts=Int[haskey(group,c) ? length(group[c]) : 0 for c in alternatives]
        end
        evidence=[(labels[k],seen[i].segment,fields(i)...) for (k,i) in pairs(ids)]
        kept,mode,separate,choice=observed_restriction(worker,first(command),mask,now,register,counts,evidence)
    end
    cell=ids[kept]
    # The original CAP equalizer is still accounted for and must witness
    # the same coherence. A rejected response cannot fall back to replay.
    coherent=!isempty(cell) && (length(cell)==1 ||
        all(equalize([(labels[first(kept)],labels[i]) for i in @view kept[2:end]])))
    if isnothing(worker)
        segments=unique([seen[i].segment for i in cell])
        mode=isempty(cell) ? :unseen : !coherent ? :ambiguous :
            length(segments)>1 ? :repeated : :candidate
        separate=!isempty(cell) && now ∉ segments
    else
        (mode==:unseen)==isempty(cell) && (mode in (:candidate,:repeated))==coherent ||
            error("Inconsistent process equalizer")
    end
    witness=coherent ? rows[first(cell)] : nothing
    query=(;version=1,sources=[rows[i].event for i in ids],labels,cuts,mask,current,
            support=[rows[i].event for i in cell],mode,separate)
    isnothing(alternatives) && return (;query,witness)
    iszero(choice) && return nothing
    sources=sort!([rows[i].event for c in alternatives if haskey(group,c) for i in group[c]])
    (;version=1,index=choice,alternative=alternatives[choice],query,sources)
end

function reuse_process(proposal,forecast,original)
    isnothing(proposal) && return original
    (;query,witness)=proposal
    query.mode==:repeated && !isnothing(witness) || return original
    net=sort!(Edit[Base.tail(e) for e in forecast.edits if iszero(first(e))])
    net==sort(witness.endpoint) || return original
    (;version=1,status=:process,count=length(witness.windows),windows=map(sort,witness.windows),
      sources=query.support,unknown=:none,counterexamples=String[])
end
