# A CAP product describes independent choices of readers. Keep each original
# program and its licensed path, but only one support index for the product.
const QuotientOption=Tuple{Int,Int,QuotientAxis}
const QuotientChoices=Vector{Vector{QuotientOption}}
struct QuotientBlock
    reference::Symbol
    choices::QuotientChoices
    proof::QuotientProof
    answers::Vector{Vector{Edit}}
    unresolved::BitSet
    dependencies::Vector{String}
    kinds::Vector{Int}
    # One original row and its witnessed command kinds per reusable class.
    rows::Vector{Tuple{Int,BitSet}}
end

mutable struct QuotientCatalog
    blocks::Vector{QuotientBlock}
    logical::Int
end
QuotientCatalog()=QuotientCatalog(QuotientBlock[],0)
Base.length(book::QuotientCatalog)=book.logical
Base.isempty(book::QuotientCatalog)=isempty(book.blocks)
const QuotientBank=Union{Vector{QuotientRule},QuotientCatalog}

function product_count(choices)
    foldl(Base.checked_mul,(length(a) for a in choices);init=1)
end
# Fit-local indexes. A vector is fully decoded and has its paths attached
# before insertion. No cache survives a change of samples or reference.
struct QuotientBlockIndex
    sources::IdDict{Vector{QuotientOption},Tuple{Vector{Int},Int}}
    supports::IdDict{Vector{Int},Vector{Tuple{Int,BitSet}}}
end
QuotientBlockIndex()=QuotientBlockIndex(IdDict(),IdDict())

function quotient_sources(options)
    isempty(options) && error("Empty quotient coordinate")
    column=first(options)[3].column
    allunique((i,rank) for (i,rank,_) in options) || error("Repeated quotient program")
    all(q->q[3].column==column,options) || error("Unequal quotient alternatives")
    (unique!(Int[q[1] for q in options]),count(q->!is_invented_read(q[3]),options))
end

function quotient_support(proof,unresolved,kinds)
    reps=Tuple{Int,BitSet}[]
    counts=zeros(Int,length(proof.table))
    owners_by_row=Dict{Int,BitSet}()
    for (row,group) in pairs(proof.classes)
        counts[group]+=1
        push!(get!(BitSet,owners_by_row,group),kinds[row])
    end
    for (i,g) in pairs(proof.classes)
        counts[g]>=2 && i ∉ unresolved && push!(reps,(i,owners_by_row[g]))
        counts[g]=0
    end
    reps
end

function keep_quotient_block!(book,reference,choices,proof,answers,unresolved,dependencies,kinds,
                              index=QuotientBlockIndex())
    # A root cannot occur in two distinct coordinates of the same product.
    seen=Set{Int}()
    plain=logical=1
    for options in choices
        roots,simple=get!(index.sources,options) do
            quotient_sources(options)
        end
        for i in roots
            in!(i,seen) && error("Reused quotient root")
        end
        plain=Base.checked_mul(plain,simple)
        logical=Base.checked_mul(logical,length(options))
    end
    reps=get!(index.supports,proof.classes) do
        quotient_support(proof,unresolved,kinds)
    end
    book.logical=Base.checked_add(book.logical,logical)
    push!(book.blocks,QuotientBlock(reference,choices,proof,answers,unresolved,dependencies,kinds,reps))
    logical,logical-plain
end

# Use exactly the historical ordering, including interleaved axis origins
# and same-root alternatives. A surviving binding belongs to one class.
const OrderedReading=Tuple{Tuple{Int,Int,Vector{Int},Vector{Int}},QuotientRule}
function push_ordered_reading!(out,block,order,reference_index)
    key=(reference_index,length(order),Int[a[1] for a in order],Int[a[2] for a in order])
    rule=QuotientRule(block.reference,QuotientAxis[a[3] for a in order],block.proof,
        block.answers,block.unresolved,block.dependencies,block.kinds)
    push!(out,(key,rule))
end
function collect_readings!(out,block,choices,reference_index)
    for recipe in Iterators.product(choices...)
        order=sort!(collect(QuotientOption,recipe);by=first)
        push_ordered_reading!(out,block,order,reference_index)
    end
end
function ordered_readings(rows)
    sort!(rows;by=first)
    for i in 2:length(rows)
        rows[i-1][1]==rows[i][1] && error("Repeated quotient program")
    end
    QuotientRule[row[2] for row in rows]
end

# Every alternative of one coordinate has exactly the same partition
# on the training rows. Its value on a NEW input still has to be read.
# Intersect the postings before forming any tuple of definitions.
function quotient_output_fits(input,reference,answer)
    col,row=quotient_origin(input,reference)
    for (horizontal,vertical,prior,_) in answer
        x,y=col+horizontal+1,row+vertical+1
        checkbounds(Bool,input.frame,y,x) && input.frame[y,x]==prior || return false
    end
    true
end

function filter_quotient!(emit,book,scan,mode=:bind)
    mode in (:endpoint,:member,:bind) || throw(ArgumentError("Unknown quotient consumer"))
    # Keep this guard local to the current command, frame and origin.
    guards=IdDict{Vector{Edit},Bool}()
    previous=nothing
    reference_index=0
    for block in book.blocks
        if block.reference!==previous
            reference_index+=1
            previous=block.reference
            empty!(guards)
        end
        for (i,kinds) in block.rows
            scan.input.command[1] in kinds || continue
            answer=block.answers[block.proof.table[block.proof.classes[i]]]
            if mode===:endpoint
                valid_output=get!(guards,answer) do
                    quotient_output_fits(scan.input,block.reference,answer)
                end
                valid_output || continue
            elseif mode===:member
                only(answer)[4]>=0 || continue
            end
            surviving=QuotientChoices()
            for options in block.choices
                valid=QuotientOption[]
                for option in options
                    _,value,rows=quotient_matching_rows(scan,option[3])
                    !isnothing(value) && rows[i] && push!(valid,option)
                end
                isempty(valid) && break
                push!(surviving,valid)
            end
            length(surviving)==length(block.choices) || continue
            emit(block,surviving,reference_index,i)
        end
    end
end
bound_quotients(rules::Vector{QuotientRule},scan,mode=:bind)=rules
function bound_quotients(book::QuotientCatalog,scan,mode=:bind)
    out=OrderedReading[]
    filter_quotient!(book,scan,mode) do block,choices,reference_index,_
        collect_readings!(out,block,choices,reference_index)
    end
    ordered_readings(out)
end

# Inverse click lookup is evidence driven: a profile with no independent
# positive trial cannot be a source of proposals. Join on the full ordered
# program, and leave the value, proof and withdrawal checks to the caller.
confirmed_point_rules(rules::Vector{QuotientRule},scope,trials)=rules
function confirmed_point_rules(book::QuotientCatalog,scope,trials)
    names=Dict{Int,Vector{Tuple}}()
    seen=Set{Tuple}()
    for (key,(yes,no)) in point_trials(trials)
        yes>0 && no==0 && length(key)==3 && first(key)==scope || continue
        programs=key[3][3]
        in!(programs,seen) && continue
        push!(get!(Vector{Tuple},names,length(programs)),programs)
    end
    isempty(names) && return QuotientRule[]
    out=OrderedReading[]
    for block in book.blocks
        options=get(names,length(block.choices),nothing)
        isnothing(options) && continue
        byprogram=Dict{Tuple,Tuple{Int,QuotientOption}}()
        for (slot,items) in pairs(block.choices),item in items
            p=item[3].program
            haskey(byprogram,p) && error("Ambiguous point program")
            byprogram[p]=(slot,item)
        end
        for programs in options
            isempty(programs) && continue
            all(p->haskey(byprogram,p),programs) || continue
            chosen=[byprogram[p] for p in programs]
            allunique(first,chosen) && issorted(chosen;by=a->a[2][1]) || continue
            collect_readings!(out,block,[QuotientOption[z[2]] for z in chosen],1)
        end
    end
    ordered_readings(out)
end
