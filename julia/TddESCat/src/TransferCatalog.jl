# A supplier identity only excludes its own family. No identity, time,
# colour or coordinate from a training instance reaches the evaluator.
const TRANSPORT_LIBRARY_PATH=joinpath(@__DIR__,"TransportLibrary.json")
Base.include_dependency(TRANSPORT_LIBRARY_PATH)

struct TransferPolicy
    digest::String
    guard::String
    slots::Dict{Tuple{Int,Int},Tuple{Int,String}}
end

function transfer_policies(library)
    library["version"]==1 || error("Unknown transport language")
    policies=Dict{String,TransferPolicy}()
    for (excluded,plan) in library["exclusions"]
        # Only the first-encounter projection is deployable in version 1.
        # A less restrictive guard would also need segment refutation state.
        rule=plan["guard"]
        rule["when"]==Dict("experienced"=>false) && !isempty(rule["suppliers"]) &&
            excluded ∉ rule["suppliers"] || error("Unusable transport condition")
        slots=Dict{Tuple{Int,Int},Tuple{Int,String}}()
        for item in plan["operators"]
            pair=Tuple(Int.(item["ports"]))
            power=item["power"]
            length(pair)==2 && all(k->0<=k<5,pair) && power isa Int && power in 0:3 &&
                !haskey(slots,pair) && length(unique(item["suppliers"]))>=2 &&
                excluded ∉ item["suppliers"] || error("Invalid reciprocal program")
            slots[pair]=(power,item["proof"])
        end
        policies[excluded]=TransferPolicy(plan["digest"],rule["proof"],slots)
    end
    haskey(policies,"*") || error("Missing policy for unobserved games")
    policies
end

const TRANSPORT_CATALOG=let data=read(TRANSPORT_LIBRARY_PATH)
    (;id=content_hash(data),policies=transfer_policies(parse_json(String(data))))
end

function applicable_transfers(game)
    key=content_hash(first(split(game,'-')))
    p=TRANSPORT_CATALOG.policies
    get(p,key,p["*"])
end

function transfer_contract(frozen=false)
    frozen && return nothing
    content_hash(read(TRANSPORT_LIBRARY_PATH))==TRANSPORT_CATALOG.id || error("Changed transport library")
    Dict("version"=>1,"library"=>TRANSPORT_CATALOG.id)
end
