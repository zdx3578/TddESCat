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

function process_query(state,prior,command,menu,solve,equalize)
    1<=first(command)<=6 || return nothing
    bank=state.ordered
    rows=bank.cases
    allowed=sort!(unique!(collect(Int,menu)))
    ids=findall(r->r.command==command && r.menu==allowed && r.prior==prior,rows)
    isempty(ids) && return nothing
    signatures=Dict{Vector{Vector{Edit}},Int}()
    labels=Int[get!(signatures,map(sort,rows[i].windows),length(signatures)+1) for i in ids]
    mask,cuts=process_cuts(bank,ids,labels,solve)
    # Only conflicts pay for retaining history. A read never crosses a
    # reset, a withdrawn edge, a new domain or an isolated trial.
    key(i)=project_readout(process_register(bank,i),mask)
    current=iszero(mask) ? nothing : key(length(rows)+1)
    kept=findall(i->iszero(mask) || key(ids[i])==current,eachindex(ids))
    cell=ids[kept]
    seen=state.sweeps.history
    length(seen)==length(rows) || error("Unaligned ordered history")
    segments=unique([seen[i].segment for i in cell])
    # Compare only against the first witness. This gives the same
    # equalizer test for a constant restriction as every pair would.
    coherent=!isempty(cell) && (length(cell)==1 ||
        all(equalize([(labels[first(kept)],labels[i]) for i in @view kept[2:end]])))
    mode=isempty(cell) ? :unseen : !coherent ? :ambiguous :
        length(segments)>1 ? :repeated : :candidate
    witness=coherent ? rows[first(cell)] : nothing
    query=(;version=1,sources=[rows[i].event for i in ids],labels,cuts,mask,current,
            support=[rows[i].event for i in cell],mode,
            separate=!isempty(cell) && state.sweeps.segment ∉ segments)
    (;query,witness)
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
