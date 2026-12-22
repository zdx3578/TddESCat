# A comparison scope is evidence identity. Its digest may name the session
# or a receipt. Rotating directly over those names changes *other* actions
# when only the source ledger is renamed. Keep the exact groups and their
# multiplicities, and interleave groups offering the same public choices.
const PublicServiceKey=Tuple{Int,Int,Int,String,String,String}

function rotate_scopes!(scopes,offers,version;eligible=_->true)
    version===0 && return scopes
    version===1 || error("Unsupported comparison scope rotation")
    length(scopes)<=1 && return scopes
    domains=Dict(s=>PublicServiceKey[] for s in scopes)
    for p in offers
        keys=get(domains,p.comparison_scope,nothing)
        (isnothing(keys) || !eligible(p)) && continue
        push!(keys,(action_key(p.action)...,string(p.source),string(p.reason),string(p.unit)))
    end
    # Use the old scoped ordering only within an identical public choice.
    # No question is combined, no service credit or evidence is transferred.
    seen=Dict{Vector{PublicServiceKey},Int}()
    ranks=Dict{String,Int}()
    for s in scopes
        keys=domains[s]
        isempty(keys) && error("Scope rotation lacks a serviceable candidate")
        unique!(sort!(keys))
        ranks[s]=seen[keys]=get(seen,keys,0)+1
    end
    sort!(scopes;by=s->(ranks[s],domains[s],s))
end
