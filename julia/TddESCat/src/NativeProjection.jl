# A quotient is local to one use. The GAP worker sees atom numbers only.
# Equal diagrams from different commands may share the arrow, never a binding.
function labels(rows)
    seen=Dict{eltype(rows),Int}()
    Int[get!(seen,x,length(seen)+1) for x in rows]
end

function check_projection(key,readout,successor,answer)
    n=length(key)
    n>0 && length(readout)==length(successor)==n && length(answer)==4+2n ||
        error("Incomplete native CAP projection")
    blocks,classes,common,conflicts=answer[1:4]
    representative=answer[5:4+n]
    failed=answer[5+n:end]
    # Verify the factorization, including maximal sharing. Do not assume a
    # particular numbering of the objects constructed inside CAP.
    seen=Dict{NTuple{3,Int},Int}()
    pairs=Set{NTuple{2,Int}}()
    initial=Dict{Int,Int}()
    split=BitSet()
    for i in eachindex(key)
        k,v,t=key[i],readout[i],successor[i]
        push!(pairs,(k,v))
        r=representative[i]
        1<=r<=i && get!(seen,(k,v,t),i)==r || error("Invalid native CAP quotient")
        get!(initial,k,r)==r || push!(split,k)
    end
    blocks==length(initial) && classes==length(seen) && common==n-length(pairs) &&
        conflicts==length(split) && all(i->failed[i]==Int(key[i] in split),eachindex(key)) ||
        error("Invalid native CAP sufficiency witness")
    (;blocks,classes,common,conflicts,representative,failed)
end

function projection(key::Vector{Int},readout::Vector{Int},successor::Vector{Int})
    w=CHANNEL[]
    isnothing(w) && error("Abstraction verification requires native CAP")
    n=length(key)
    diagram=(key,readout,successor)
    n>0 && all(c->length(c)==n && all(x->1<=x<=n,c),diagram) ||
        error("Invalid finite abstraction domain")
    w.counts[7]+=1
    get!(w.ledger.projections,diagram) do
        request=IOBuffer()
        println(request,"6 ",n)
        for values in diagram
            println(request,join(values,' '))
        end
        w.counts[8]+=1
        check_projection(diagram...,exchange(w,request,"projection"))
    end
end
