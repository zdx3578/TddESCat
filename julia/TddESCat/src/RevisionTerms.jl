# Revisions share syntax only. A witness, permission or refutation must never
# transfer merely because two ports use the same arithmetic expression.
const REVISION_TERM_FORMAT="mechanism-numeric-terms/v1"
const REVISION_SIDES=("parent","replacement")

function pack_revision_terms(check)
    revisions=get(check,"revisions",())
    isempty(revisions) && return check
    n=sum(length(col) for r in revisions for side in REVISION_SIDES
        for col in r[side*"_meaning"].numeric;init=0)
    n>EFFECT_DECLARATIONS_CHUNK_ROWS || return check
    terms=ScalarEffectExpression[]
    indices=Dict{ScalarEffectExpression,Int}()
    packed=Any[]
    for row in revisions
        output=copy(row)
        for side in REVISION_SIDES
            field=side*"_meaning"
            meaning=row[field]
            slots=Vector{Int}[]
            for group in meaning.numeric
                column=Int[]
                for term in group
                    term isa ScalarEffectExpression || return check
                    slot=get!(indices,term) do
                        push!(terms,term)
                        length(terms)
                    end
                    2length(terms)>n && return check
                    push!(column,slot)
                end
                push!(slots,column)
            end
            output[field]=merge(meaning,(numeric=(;slots),))
        end
        push!(packed,output)
    end
    catalog=(format=REVISION_TERM_FORMAT,count=n,terms=terms)
    return merge(check,Dict("revisions"=>packed,"revision_terms"=>catalog))
end

function expand_revision_terms!(check)
    if !haskey(check,"revision_terms")
        for r in get(check,"revisions",()), side in REVISION_SIDES
            meaning=get(r,side*"_meaning",nothing)
            meaning isa AbstractDict && get(meaning,"numeric",nothing) isa AbstractDict &&
                error("Missing numeric revision catalog")
        end
        return check
    end
    table=check["revision_terms"]
    table isa AbstractDict && length(table)==3 && get(table,"format",nothing)==REVISION_TERM_FORMAT &&
        get(table,"count",nothing) isa Int && table["count"]>EFFECT_DECLARATIONS_CHUNK_ROWS &&
        get(table,"terms",nothing) isa AbstractVector || error("Invalid numeric revision catalog")
    terms=table["terms"]
    0<2length(terms)<=table["count"] && allunique(terms) &&
        all(t->t isa AbstractDict && keys(t)==Set(("code","ports","guard")),terms) ||
        error("Invalid or duplicate numeric revision term")
    used=total=0
    revisions=Any[]
    for row in check["revisions"]
        restored=copy(row)
        for side in REVISION_SIDES
            field=side*"_meaning"
            meaning=row[field]
            ref=meaning["numeric"]
            ref isa AbstractDict && length(ref)==1 && get(ref,"slots",nothing) isa AbstractVector ||
                error("Missing numeric revision slots")
            numeric=Any[]
            for slots in ref["slots"]
                slots isa AbstractVector || error("Expected an ordered revision column")
                column=Any[]
                for slot in slots
                    slot isa Int && 1<=slot<=min(used+1,length(terms)) || error("Invalid numeric revision ordinal")
                    used=max(used,slot)
                    total+=1
                    push!(column,deepcopy(terms[slot]))
                end
                push!(numeric,column)
            end
            restored[field]=merge(meaning,Dict("numeric"=>numeric))
            semantic_hash(restored[field])==row[side*"_semantics"] || error("Numeric revision meaning changed")
        end
        push!(revisions,restored)
    end
    total==table["count"] && used==length(terms) || error("Unreferenced or missing numeric revision term")
    delete!(check,"revision_terms")
    check["revisions"]=revisions
    return check
end
