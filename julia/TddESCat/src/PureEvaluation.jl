# This finite interpreter does not call the source-language adapters.
# Table storage is column-major as in the public relation interface.
function resolve(n,args,domain)
    n.op=="read" && return only(args)
    n.op=="join" && return (args[1],args[2])
    height,width=domain
    rows(s)=isodd(mask(s)) ? height : 1
    columns(s)=mask(s)>=2 ? width : 1
    function at(j,x,y)
        a,b=rows(n.inputs[j]),columns(n.inputs[j])
        args[j][(a==1 ? 1 : x)+(b==1 ? 0 : (y-1)*a)]
    end
    out=BitVector()
    for y in 1:columns(n.result), x in 1:rows(n.result)
        value=if n.op=="complement"
            !at(1,x,y)
        elseif n.op=="image"
            n.axis==1 ? any(i->at(1,i,y),1:height) : any(i->at(1,x,i),1:width)
        elseif n.op=="meet"
            at(1,x,y) && at(2,x,y)
        elseif n.op=="union"
            at(1,x,y) || at(2,x,y)
        elseif n.op=="difference"
            at(1,x,y) && !at(2,x,y)
        else
            error("Primitive has no independent interpretation")
        end
        push!(out,value)
    end
    out
end

function run(body,inputs,domain=nothing)
    values=Any[]
    for n in body.nodes
        push!(values,iszero(n.port) ? resolve(n,values[n.args],domain) : inputs[n.port])
    end
    values[body.root]
end

function apply(proof,inputs;phase,origin,roots,roles,build,domain=nothing,invalid=String[])
    proof.status=="verified" || return proof
    body=proof.body
    certify(body)==proof || return state("certificate")
    body.phase==phase || return state("phase")
    [p.role for p in body.ports]==roles || return state("roles")
    !isempty(roots) && all(x->x isa String && !isempty(x),(roots...,origin,build)) ||
        return state("source")
    isdisjoint([roots;origin;build;proof.definition],invalid) || return state("withdrawn")
    length(inputs)==length(body.ports) || return state("arity")
    live=findall(!isempty,proof.reads)
    if body.handler==REL
        !isnothing(domain) && length(domain)==2 && all(x->x isa Int && x>0,domain) ||
            return state("domain")
        for (p,column) in zip(body.ports,inputs)
            column isa AbstractVector{Bool} || return state("column")
            bits=mask(p.sort)
            length(column)==Base.checked_mul(isodd(bits) ? domain[1] : 1,bits>=2 ? domain[2] : 1) ||
                return state("domain")
        end
    else
        isnothing(domain) && all(i->inputs[i] isa Int && inputs[i]!=-1,live) ||
            return state("visibility")
    end
    operands=[(i,inputs[i]) for i in live]
    identity=(;proof.definition,origin,roots,build,phase,domain,operands)
    value=run(body,inputs,domain)
    (;status="checked",value,authority=false,application=T.semantic_hash(identity),
        output=T.semantic_hash(value))
end

# The input-to-output relation is exactly equality of (predecessor,
# latest readout). This provides the bijection to a renamed partition.
# A later readout must keep the very same site as its key.
function refinement(blocks,readings,groups)
    n=sum(b->length(b.sites),blocks;init=0)
    parents=T.search_parents(blocks,n)
    all(i->i isa Int && 1<=i<=n,keys(readings)) || error("Reading outside original partition")
    indices=T.search_parents(groups,n)
    inverse=Dict{Tuple{Int,Int},Int}()
    pairs=Tuple{Int,Int}[]
    for g in groups
        i=first(g.sites)
        p=parents[i]
        key=(p,get(readings,i,0))
        length(g.answers)==length(blocks[p].answers)+1 &&
            last(g.answers)==last(key) &&
            all(j->g.answers[j]==blocks[p].answers[j],eachindex(blocks[p].answers)) ||
            error("Changed predecessor or value")
        haskey(inverse,key) && error("Lost equality of two supported occurrences")
        inverse[key]=length(pairs)+1
        push!(pairs,key)
    end
    all(i->pairs[indices[i]]==(parents[i],get(readings,i,0)),eachindex(indices)) ||
        error("A group changed its site-dependent observations")
    (;indices,pairs)
end
