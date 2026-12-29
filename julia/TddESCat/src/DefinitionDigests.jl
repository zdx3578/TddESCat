# A single guard may have hundreds of expressions. Build the common bytes
# once and keep three native SHA-256 contexts only for this synchronous
# call. Qualifications, frozen receipts and cache keys remain independent.
mutable struct DefinitionDigest
    prefix::Ptr{Cvoid}
    expression::Ptr{Cvoid}
    result::Ptr{Cvoid}
    output::Vector{UInt8}
end

function new_definition_context()
    ctx=ccall((:EVP_MD_CTX_new,libcrypto),Ptr{Cvoid},())
    ctx==C_NULL && error("Could not allocate a declaration digest")
    ctx
end

function update_definition!(ctx,bytes::Union{Vector{UInt8},Base.CodeUnits{UInt8,String}})
    GC.@preserve bytes ccall((:EVP_DigestUpdate,libcrypto),Cint,(Ptr{Cvoid},Ptr{UInt8},Csize_t),
        ctx,pointer(bytes),length(bytes))==1 || error("Could not update a declaration digest")
end
update_definition!(ctx,text::String)=update_definition!(ctx,codeunits(text))

function copy_definition_context!(to,from)
    ccall((:EVP_MD_CTX_copy_ex,libcrypto),Cint,(Ptr{Cvoid},Ptr{Cvoid}),to,from)==1 ||
        error("Could not copy a declaration digest")
end

function finish_definition!(ctx,output)
    n=Ref{Cuint}(0)
    GC.@preserve output ccall((:EVP_DigestFinal_ex,libcrypto),Cint,
        (Ptr{Cvoid},Ptr{UInt8},Ref{Cuint}),ctx,pointer(output),n)==1 &&
        n[]==length(output) || error("Could not complete a declaration digest")
    bytes2hex(output)
end

function with_definition_prefix(f,head::String,guard::Vector{UInt8})
    work=DefinitionDigest(C_NULL,C_NULL,C_NULL,Vector{UInt8}(undef,32))
    try
        work.prefix=new_definition_context()
        work.expression=new_definition_context()
        work.result=new_definition_context()
        method=ccall((:EVP_sha256,libcrypto),Ptr{Cvoid},())
        method!=C_NULL && ccall((:EVP_DigestInit_ex,libcrypto),Cint,
            (Ptr{Cvoid},Ptr{Cvoid},Ptr{Cvoid}),work.prefix,method,C_NULL)==1 ||
            error("Could not start a declaration digest")
        update_definition!(work.prefix,head)
        update_definition!(work.prefix,guard)
        update_definition!(work.prefix,",")
        f(work)
    finally
        for ctx in (work.prefix,work.expression,work.result)
            ctx==C_NULL || ccall((:EVP_MD_CTX_free,libcrypto),Cvoid,(Ptr{Cvoid},),ctx)
        end
        work.prefix=work.expression=work.result=C_NULL
    end
end

function effect_definition_pair(work::DefinitionDigest,encoded::Vector{UInt8})
    work.prefix==C_NULL && error("Expired declaration digest")
    copy_definition_context!(work.expression,work.prefix)
    update_definition!(work.expression,encoded)
    copy_definition_context!(work.result,work.expression)
    update_definition!(work.result,",\"sufficient\"]")
    sufficient=finish_definition!(work.result,work.output)
    update_definition!(work.expression,",\"total\"]")
    (sufficient,finish_definition!(work.expression,work.output))
end
