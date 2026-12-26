include("Registration.jl")

# The dense process is an independent clocked region. A local activation
# cannot bind the rest of a screen by itself. Ask whether the remaining
# public readings put us nearer the input or the result of an older map.
function section_distances(frame,source,domain,equalize)
    frequencies=Dict{Tuple{Int,Int,Int},Int}()
    for i in domain
        key=(Int(frame[i]),Int(source.original[i]),Int(source.result[i]))
        frequencies[key]=get(frequencies,key,0)+1
    end
    pairs=Tuple{Int,Int}[]
    weights=Int[]
    for (x,a,b) in sort!(collect(keys(frequencies)))
        push!(pairs,(x,a),(x,b))
        push!(weights,frequencies[x,a,b])
    end
    isempty(pairs) && return (0,0,0)
    same=equalize(pairs)
    length(same)==length(pairs) || error("incomplete section equalizer")
    costs=ntuple(j->sum(weights[i] for i in eachindex(weights) if !same[2i-2+j];init=0),2)
    costs...,length(weights)
end

function section_witness(st,frame,history,candidates,source,distance,equalize)
    h=size(frame,1)
    domain=Int[i for i in eachindex(frame) if i ∉ st.clock &&
        !(st.lo<=section_line(i,h,st.axis)<=st.hi)]
    support=[source.event]
    origin,result,groups=section_distances(frame,source,domain,equalize)
    distance==origin || error("inconsistent distance to the source section")
    status=if origin==0
        :same
    elseif result<=origin
        :near_result
    else
        # Generalize only an input-output restriction shared across
        # different public receipts of this command.
        for i in candidates
            t=history[i]
            t.event==source.event && continue
            all(j->t.original[j]==source.original[j] && t.result[j]==source.result[j],domain) || continue
            push!(support,t.event)
            break
        end
        length(support)>1 ? :repeated : :unconfirmed
    end
    (;version=1,status,support,band=(st.lo-1,st.hi-1),size=length(domain),groups,origin,result)
end
