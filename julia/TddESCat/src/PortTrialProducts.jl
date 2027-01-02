# A matched product already agrees on the supported training class.
# Keep its original identities until the chosen command is actually paid.
struct PortProduct
    block::QuotientBlock
    choices::QuotientChoices
    row::Int
    header::Tuple
    value::Int
    size::Int
    invented::Int
end
function port_product(block,choices,row,scope,observed,relative,input)
    answer=block.answers[block.proof.table[block.proof.classes[row]]]
    header=(scope,observed,relative,quotient_scope(input),block.reference,only(answer))
    output=only(answer)[4]
    size=product_count(choices)
    plain=foldl(Base.checked_mul,(count(x->!is_invented_read(x[3]),c) for c in choices);init=1)
    PortProduct(block,choices,row,header,output==256 ? observed : output,size,size-plain)
end

# Choosing one reader from each coordinate and then sorting by origin is
# equivalent to walking unused coordinates in strictly increasing origin
# order. Beyond the smallest remaining last origin, completion is impossible.
const PortLetters=Vector{Vector{Tuple{Int,QuotientOption}}}
function port_letters(db,product,paid)
    axes=PortLetters()
    for choices in product.choices
        items=Tuple{Int,QuotientOption}[]
        for item in choices
            axis=item[3]
            atom=(axis.program,axis.values[product.row])
            id=paid ? get!(db.alphabet,atom,length(db.alphabet)+1) : get(db.alphabet,atom,0)
            id>0 && push!(items,(id,item))
        end
        isempty(items) && return nothing
        sort!(items;by=x->x[2][1])
        push!(axes,items)
    end
    axes
end

function port_limits(axes,slots,lower)
    ceiling=typemax(Int)
    start=typemax(Int)
    for slot in slots
        ceiling=min(ceiling,last(axes[slot])[2][1])
        start=min(start,first(axes[slot])[2][1])
    end
    max(start-1,lower),ceiling
end
function port_steps(emit,axes,slots,cut,ceiling)
    for slot in slots
        next=filter(!=(slot),slots)
        for (letter,option) in axes[slot]
            origin=first(option)
            origin<=cut && continue
            origin>ceiling && break
            emit(letter,option,next)
        end
    end
end

function product_trials!(work,axes,terminal)
    cache=Dict{Tuple{Tuple,Int},TrialNode}()
    function visit(slots,lower)
        isempty(slots) && return terminal
        cut,ceiling=port_limits(axes,slots,lower)
        get!(cache,(slots,cut)) do
            edges=TrialEdges()
            port_steps(axes,slots,cut,ceiling) do letter,option,next
                push!(edges,(letter,visit(next,first(option))))
            end
            sort!(edges;by=first)
            # The same program may occur in more than one construction.
            # Add those independent trials without counting extra identities.
            pos=0
            for (letter,child) in edges
                if pos>0 && edges[pos][1]==letter
                    edges[pos]=(letter,merge_trials!(work,edges[pos][2],child))
                else
                    pos+=1
                    edges[pos]=(letter,child)
                end
            end
            resize!(edges,pos)
            isempty(edges) && error("Broken port product")
            intern_trial!(work,no_trial,edges)
        end
    end
    visit(Tuple(eachindex(axes)),0)
end

function combine_trials!(work,roots,lo,hi)
    lo==hi && return roots[lo]
    mid=(lo+hi)÷2
    merge_trials!(work,combine_trials!(work,roots,lo,mid),combine_trials!(work,roots,mid+1,hi))
end
function settle_trial_products!(account,db,products,actual)
    batches=Dict{Tuple,Vector{TrialNode}}()
    work=TrialUnion()
    for product in products
        valid=product.value==actual
        terminal=intern_trial!(work,valid ? (1,0) : (0,1),TrialEdges())
        paid=product_trials!(work,port_letters(db,product,true),terminal)
        push!(get!(Vector{TrialNode},batches,product.header),paid)
        account(product,valid)
    end
    for (header,roots) in batches
        node=combine_trials!(work,roots,1,length(roots))
        prior=get(db.roots,header,nothing)
        replace_trials!(db,header,isnothing(prior) ? node : merge_trials!(work,prior,node))
    end
    work
end
function settle_port_trials!(learning,candidates,actual)
    isempty(candidates) && return
    work=settle_trial_products!(learning.trials,candidates.products,actual) do product,valid
        count_quotient!(learning,valid ? :member_confirmations : :member_refutations,product.size)
        if product.invented>0
            count_quotient!(learning,:invented_member_attempts,product.invented)
            count_quotient!(learning,:invented_member_correct,valid ? product.invented : 0)
        end
    end
    count_quotient!(learning,:port_products,length(candidates.products))
    count_quotient!(learning,:port_bindings,length(candidates))
    count_quotient!(learning,:port_previously_confirmed,candidates.approved)
    count_quotient!(learning,:port_witnesses,length(candidates.witnesses))
    count_quotient!(learning,:port_nodes_constructed,length(work.distinct))
    count_quotient!(learning,:port_edges_constructed,sum(length(n.edges) for n in values(work.distinct);init=0))
    nothing
end
