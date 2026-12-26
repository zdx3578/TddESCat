# Only for joins with repeated operands; the exact backend owns the pairs.
# Build invariant fields once per call. A position is encoded
# only when it survives the exact backend and the distinctness test.
struct JoinOperands
    prefix::String
    suffix::String
    scope::Vector{String}
    left::Vector{Tuple{String,String}}
    right::Vector{Tuple{String,String}}
end

function JoinOperands(evaluation,shared,output,distinct,n,m)
    scope=scope_identity(evaluation.scope)
    prefix=string("{\"detail\":[",canonical_bytes(shared),',',canonical_bytes(output),',',
        canonical_bytes(distinct),",[")
    suffix=string("],\"scope\":",canonical_bytes(scope),"}")
    JoinOperands(prefix,suffix,scope,Vector{Tuple{String,String}}(undef,n),Vector{Tuple{String,String}}(undef,m))
end

function join_operand!(evaluation,cache,index,row,ref)
    if !isassigned(cache,index)
        haskey(evaluation.witnesses,ref) || error("Unknown relation witness parent")
        data=canonical_bytes(row)
        cache[index]=(chop(data;head=1,tail=1),canonical_bytes(ref))
    end
    cache[index]
end

function join_conjunction_address(w,lt,rt,lref,rref)
    a,b=lt
    c,d=rt
    gap=isempty(a) || isempty(c) ? "" : ","
    low,high=lref<=rref ? (b,d) : (d,b)
    extra=lref==rref ? "" : high
    # Identical field order and escaping to canonical_write, including
    # tuples decoded as arrays and equal parents in self joins.
    material=string(w.prefix,a,gap,c,"]],\"event_reads\":[],\"kind\":\"and\",\"parents\":[",
                    low,lref==rref ? "" : ",",extra,w.suffix)
    "witness-" * native_content_hash(codeunits(material))
end

function join_conjunction!(evaluation,w,l,r,left,right,detail)
    lrow,lref=left
    rrow,rref=right
    lt=join_operand!(evaluation,w.left,l,lrow,lref)
    rt=join_operand!(evaluation,w.right,r,rrow,rref)
    id=join_conjunction_address(w,lt,rt,lref,rref)
    parents=lref==rref ? [lref] : lref<rref ? [lref,rref] : [rref,lref]
    prior=get(evaluation.witnesses,id,nothing)
    if !isnothing(prior)
        check_join_node(prior,w.scope,parents,detail)
    else
        evaluation.witnesses[id]=Dict("kind"=>"and","parents"=>parents,"detail"=>detail,
                                      "event_reads"=>String[],"scope"=>copy(w.scope))
    end
    id
end

# All parents are witness ids produced above. The delimiter and quoted
# string are therefore fixed. Keep the general path for other producers.
function emit_join_outputs!(evaluation,rows,scope)
    result=Dict{Tuple,String}()
    suffix=string("],\"scope\":",canonical_bytes(scope),"}")
    for (key,parents) in rows
        unique!(parents)
        if length(parents)==1
            result[key]=only(parents)
            continue
        end
        sort!(parents)
        material=string("{\"detail\":null,\"event_reads\":[],\"kind\":\"or\",\"parents\":[\"",
                        Base.join(parents,"\",\""),"\"",suffix)
        id="witness-" * native_content_hash(codeunits(material))
        prior=get(evaluation.witnesses,id,nothing)
        if isnothing(prior)
            evaluation.witnesses[id]=Dict("kind"=>"or","parents"=>parents,"detail"=>nothing,
                                          "event_reads"=>String[],"scope"=>copy(scope))
        else
            check_join_node(prior,scope,parents,nothing)
        end
        result[key]=id
    end
    result
end
