# Each occurrence is a separate slot, even for coincident equal colours.
struct RegisteredReading
    role::NTuple{3,Int}  # role, ordinal window, occurrence
    site::Address
    value::Int
end
registration_key(r::RegisteredReading)=(r.role,r.site)

function feature_classes(values)
    levels=Dict{eltype(values),Int}()
    Int[get!(levels,v,length(levels)+1) for v in values]
end

function section_columns(left,right,li,ri)
    rows=vcat(left[li],right[ri])
    (;n=length(li),roles=feature_classes([r.role for r in rows]),
        sites=feature_classes([r.site for r in rows]),readings=feature_classes([r.value for r in rows]))
end

function check_section_block(question,answer)
    (;n,roles,sites,readings)=question
    size=length(roles)
    0<=n<=size && length(sites)==length(readings)==size && size>0 ||
        throw(ArgumentError("invalid visibility operands"))
    keys=collect(zip(roles,sites))
    allunique(@view(keys[1:n])) && allunique(@view(keys[n+1:end])) ||
        throw(ArgumentError("duplicate registration key"))
    feature_classes(answer.feature)==feature_classes(keys) || error("changed joint image")
    positions=Dict(keys[j]=>j-n for j in n+1:size)
    common=Address[(i,positions[keys[i]]) for i in 1:n if haskey(positions,keys[i])]
    answer.cover==length(answer.common)==length(common) && sort(answer.common)==common ||
        error("incomplete pullback")
    equal=Address[(i,j) for (i,j) in common if readings[i]==readings[n+j]]
    sort(answer.equal)==equal || error("incomplete visible agreement")
    quotient=collect(1:size)
    for (i,j) in equal
        quotient[n+j]=i
    end
    feature_classes(answer.classes)==feature_classes(quotient) || error("wrong visibility quotient")
    true
end

# A common address never straddles two blocks. The pullback, equality
# and quotient on the summands recover the full answer by disjoint union.
function registered_section(left::Vector{RegisteredReading},right::Vector{RegisteredReading},
                            diagram=nothing;block=16)
    1<=block<=32 || throw(ArgumentError("invalid registration block"))
    a=registration_key.(left)
    b=registration_key.(right)
    allunique(a) && allunique(b) || throw(ArgumentError("ambiguous member occurrence"))
    # Check independently on the original addresses, not the worker's labels.
    postings=Dict(v=>j for (j,v) in pairs(b))
    expected=Address[(i,postings[v]) for (i,v) in pairs(a) if haskey(postings,v)]
    accepted=Address[(i,j) for (i,j) in expected if left[i].value==right[j].value]
    if isnothing(diagram)
        common=expected
        equal=accepted
        blocks=0
    else
        ranks=feature_classes(vcat(a,b))
        blocks=cld(maximum(ranks;init=0),block)
        function positions(ids)
            groups=[Int[] for _ in 1:blocks]
            for (index,id) in pairs(ids)
                push!(groups[cld(id,block)],index)
            end
            groups
        end
        common=Address[]
        equal=Address[]
        for (li,ri) in zip(positions(ranks[1:length(a)]),positions(ranks[length(a)+1:end]))
            question=section_columns(left,right,li,ri)
            result=diagram(question)
            check_section_block(question,result)
            append!(common,((li[i],ri[j]) for (i,j) in result.common))
            append!(equal,((li[i],ri[j]) for (i,j) in result.equal))
        end
        sort!(common)==expected && sort!(equal)==accepted || error("noncommuting registration")
    end
    lost=setdiff(collect(eachindex(left)),first.(common))
    entered=setdiff(collect(eachindex(right)),last.(common))
    residual=setdiff(common,equal)
    classes=collect(1:length(left)+length(right))
    for (i,j) in equal
        classes[length(left)+j]=i
    end
    (;common,equal,residual,lost,entered,classes=feature_classes(classes),blocks)
end

function register_screen(frame,shift;role=(1,0,1))
    RegisteredReading[RegisteredReading(role,(x-1+shift[1],y-1+shift[2]),Int(frame[y,x]))
                      for x in axes(frame,2) for y in axes(frame,1)]
end

function aligned_section(initial,observed,shift,diagram=nothing;block=16)
    registered_section(register_screen(initial,shift),register_screen(observed,(0,0)),diagram;block)
end

include("ReferenceMotion.jl")
