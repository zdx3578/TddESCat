# A method's program ID is stable. Evidence for a second derivation must
# remain independently recoverable and cannot change a prior application.
const CONSTRUCTION_PATH_FIELDS = ("sources","reads","questions","bindings","repair")

construction_path_id(id,path) = semantic_hash([id,path["sources"]])

function construction_paths(method)
    return Iterators.flatten(((method,),get(method,"support_paths",())))
end

function independent_construction_path(method,candidate)
    method["id"]==candidate["id"] && !isempty(candidate["reads"]) &&
        haskey(method,"repair")==haskey(candidate,"repair") || return false
    return all(path->isdisjoint(path["reads"],candidate["reads"]) &&
                     isdisjoint(path["questions"],candidate["questions"]),construction_paths(method))
end

function add_construction_path(method,candidate)
    independent_construction_path(method,candidate) || error("Dependent construction method support")
    extra=Dict{String,Any}(key=>candidate[key] for key in CONSTRUCTION_PATH_FIELDS if haskey(candidate,key))
    # Never mutate methods still held by old readers or their catalog entries.
    paths=Dict{String,Any}[get(method,"support_paths",())...]
    push!(paths,extra)
    return merge(method,Dict("support_paths"=>paths))
end

# Replay each derivation only after both of its actual sources have appeared.
# The original description-length check applies to the pair that generated
# this method, without charging later evidence to the original pair.
function construction_derivations(method)
    haskey(method,"support_paths") || return (method,)
    paths=method["support_paths"]
    paths isa AbstractVector && !isempty(paths) || error("Empty construction method supports")
    initial=copy(method)
    delete!(initial,"support_paths")
    common=Dict{String,Any}(k=>v for (k,v) in initial if k ∉ CONSTRUCTION_PATH_FIELDS)
    result=Dict{String,Any}[initial]
    for path in paths
        path isa AbstractDict && all(in(CONSTRUCTION_PATH_FIELDS),keys(path)) ||
            error("A construction proof changed the program")
        push!(result,merge(common,path))
    end
    return result
end

function construction_support(method,selected)
    id=method["id"]
    isempty(selected) && return method
    haskey(selected,id) || return method
    for path in get(method,"support_paths",())
        construction_path_id(id,path)==selected[id] && return path
    end
    error("Unpublished construction method support")
end

function construction_parent_supports(left,lport,right,rport,parents,methods)
    paths=Any[]
    for (source,port) in ((left,lport),(right,rport))
        selected=haskey(source,:supports) ? get(source.supports,port,()) : ()
        for id in parents
            push!(paths,construction_support(methods[id],selected))
        end
    end
    return paths
end

function construction_lineage!(lineage,id,methods)
    id in lineage && return
    push!(lineage,id)
    for parent in construction_method_calls(methods[id]["body"])
        construction_lineage!(lineage,parent,methods)
    end
end

"""Choose one complete live derivation per invocation, never union alternative proofs."""
function bind_construction_supports(uses,methods,question,reads,withdrawn)
    applications=NamedTuple[]
    training=String[]
    dependencies=String[]
    lineage=Set{String}()
    for use in uses
        selected=Dict{String,String}()
        for id in construction_method_calls(use.term)
            construction_lineage!(lineage,id,methods)
            isdisjoint(lineage,withdrawn) || return nothing
            method=methods[id]
            # A new proof is not permission to relabel a training problem as a holdout.
            all(path->question ∉ path["questions"] && isdisjoint(reads,path["reads"]),
                construction_paths(method)) || return nothing
            chosen=false
            for path in construction_paths(method)
                deps=String[origin["row"] for origin in path["sources"]]
                key=construction_path_id(id,path)
                push!(deps,key)
                append!(deps,path["questions"])
                append!(deps,path["reads"])
                isdisjoint(deps,withdrawn) || continue
                path===method || (selected[id]=key)
                append!(training,path["reads"])
                append!(dependencies,deps)
                chosen=true
                break
            end
            chosen || return nothing
        end
        push!(applications,isempty(selected) ? use : merge(use,(supports=selected,)))
    end
    append!(dependencies,lineage)
    return (;applications,reads=sort!(unique!(training)),dependencies=sort!(unique!(dependencies)))
end
