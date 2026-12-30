module DecisionJSON

import JSON

# Different combinations of present/absent evidence change the concrete type
# of every enclosing NamedTuple. StructUtils normally generates a writer with
# one call per field for each such type. Keep the data and traverse those
# records with a common writer, without first expanding them into dictionaries.
struct Style <: JSON.JSONStyle end

struct Fields
    record::NamedTuple
    Fields(@nospecialize(record::NamedTuple))=new(record)
end

const NumericRow=NamedTuple{K,V} where {K,V<:Tuple{Vararg{Real}}}

Base.@nospecializeinfer function JSON.StructUtils.lower(::Style,@nospecialize(record::NamedTuple))
    record isa NumericRow ? record : Fields(record)
end

function JSON.StructUtils.applyeach(style::Style,emit,fields::Fields)
    record=fields.record
    for i in 1:nfields(record)
        key=JSON.StructUtils.lowerkey(style,fieldname(typeof(record),i))
        result=JSON.applyany(style,emit,key,getfield(record,i))
        result isa JSON.StructUtils.EarlyReturn && return result
    end
    JSON.StructUtils.defaultstate(style)
end

write(io,record)=JSON.json(io,record;style=Style())

# The storage-prefix variant passes one value at a time to JSON.json. Erase
# the type *before* that call so the outer writer also shares its method.
Base.@nospecializeinfer function write_field(io,@nospecialize(value))
    if value isa NamedTuple && !(value isa NumericRow)
        return write(io,Fields(value))
    end
    JSON.json(io,value)
end

# Only the heterogeneous public decision uses this style. Arrays, ordinary
# tuples and numeric rows keep JSON.jl's existing iteration and encoding.
function writer(record)
    record isa Dict{String,Any} &&
        any(v->v isa NamedTuple && !(v isa NumericRow),values(record)) ? write : JSON.json
end

end
