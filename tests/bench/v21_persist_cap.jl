# Labels on a finite diagram are canonicalized before dispatch. The cache
# contains no image, command, event ID or speculative example.
mutable struct ConditionCAP
    worker::IO
    answers::Dict{String,Vector{Int}}
    logical::Vector{Int}
    physical::Vector{Int}
    elapsed::UInt64
end

function with_condition_cap(action,gap,root)
    program=joinpath(@__DIR__,"v21_persist_cap.g")
    worker=open(`$gap -l $root -b -q -r -A --quitonbreak --alwaystrace $program`,"r+")
    try
        versions=readline(worker)
        startswith(versions,"ready ") || error("missing branch CAP startup")
        println(stderr,"conditions ",versions)
        cap=ConditionCAP(worker,Dict{String,Vector{Int}}(),zeros(Int,6),zeros(Int,6),0)
        action(cap)
        println(worker,"0")
        flush(worker)
        close(worker.in)
        readline(worker)=="finished" || error("missing branch CAP completion")
        wait(worker)
        success(worker) || error("branch CAP failed")
        println(stderr,"condition_work ",join(cap.logical,' ')," ",join(cap.physical,' ')," ",cap.elapsed)
    finally
        process_running(worker) && kill(worker)
        close(worker)
    end
end

function label!(map,value)
    get!(map,value,length(map)+1)
end

function prefix_labels(entries)
    codes=Dict{Int,Int}()
    Int[label!(codes,x) for x in entries]
end

function checked_diagram(cap,a,x,b,y;quotient=false)
    length(a)==length(x)<=32 && length(b)==length(y)<=32 && length(a)+length(b)>0 ||
        error("invalid diagram")
    quotient && !(a==b && x==y) && error("different quotient domains")
    request=IOBuffer()
    println(request,quotient ? 2 : 1," ",length(a)," ",length(b))
    for v in (quotient ? (a,x) : (a,x,b,y))
        println(request,join(v," "))
    end
    key=String(take!(request))
    answer=get(cap.answers,key,nothing)
    physical=isnothing(answer)
    if physical
        start=time_ns()
        write(cap.worker,key)
        flush(cap.worker)
        words=split(readline(cap.worker))
        cap.elapsed+=time_ns()-start
        length(words)==3+(quotient ? length(a) : 0) && first(words)=="result" ||
            error("missing finite-set result")
        answer=parse.(Int,words[2:end])
        # This direct calculation is a fail-closed check on the actual
        # native response. The decision below consumes the native values.
        right=Dict{Int,Int}()
        joint=Dict{Tuple{Int,Int},Int}()
        for i in eachindex(b)
            right[b[i]]=get(right,b[i],0)+1
            joint[(b[i],y[i])]=get(joint,(b[i],y[i]),0)+1
        end
        support=agreement=0
        for i in eachindex(a)
            support+=get(right,a[i],0)
            agreement+=get(joint,(a[i],x[i]),0)
        end
        answer[1:2]==[support,agreement] || error("branch CAP projection mismatch")
        if quotient
            classes=Dict{Tuple{Int,Int},Int}()
            expected=Int[label!(classes,(a[i],x[i])) for i in eachindex(a)]
            prefix_labels(answer[3:end])==expected || error("branch CAP quotient mismatch")
        end
        length(cap.answers)<4096 && (cap.answers[key]=answer)
    end
    amount=(1,Int(quotient),length(a)*length(b),answer[1],answer[2],ncodeunits(key))
    cap.logical.+=amount
    physical && (cap.physical.+=amount)
    answer
end

# Restrict to the union of the two finite supports. Each site occurs in
# exactly one tile on both sides, so no matching pair can cross a boundary.
function bound_by_cap!(c,kind,expected,actual)
    isempty(expected) && return false
    locations=sort!(collect(union(keys(expected),keys(actual))))
    decisions=String[]
    accepted=true
    for cells in Iterators.partition(locations,32)
        pigments=Dict{UInt8,Int}()
        a,x,b,y=Int[],Int[],Int[],Int[]
        for (i,p) in enumerate(cells)
            if haskey(expected,p)
                push!(a,i)
                push!(x,label!(pigments,expected[p]))
            end
            if haskey(actual,p)
                push!(b,i)
                push!(y,label!(pigments,actual[p]))
            end
        end
        pulled,equal=checked_diagram(c.cap,a,x,b,y)
        accepted &= pulled==equal==length(a)==length(b)
        push!(decisions,join((length(a),length(b),pulled,equal),':'))
    end
    push!(c.diagrams,join((kind,members(expected),members(actual),join(decisions,';')),','))
    accepted
end

# A receipt is (positive public ID, applicable condition, response).
# Count identical classes once when constructing the diagram, retaining
# their full ordered provenance. No unobserved query is inserted as a row.
function determined_by_cap!(c,kind,receipts,proposal)
    isempty(receipts) && return false
    atoms=unique([(g,r) for (_,g,r) in receipts])
    # Only agreement versus the proposed class matters for multiple
    # bounded periods. Other questions have a finite response alphabet.
    length(atoms)<=32 || error("unbounded response alphabet")
    keys=first.(atoms)
    coarse=ones(Int,length(atoms))
    values=prefix_labels(last.(atoms))
    whole=checked_diagram(c.cap,coarse,values,coarse,values;quotient=true)
    narrow=checked_diagram(c.cap,keys,values,keys,values;quotient=true)
    selected=findall(==(1),keys)
    classes=unique(narrow[i+2] for i in selected)
    distinct=length(classes)
    verdict=distinct==1 && atoms[first(selected)][2]==proposal
    answer=join((whole[1],whole[2],length(unique(whole[3:end])),narrow[1],narrow[2],
        length(unique(narrow[3:end])),distinct,Int(verdict)),':')
    items=join((join(r,':') for r in receipts),';')
    push!(c.diagrams,join((kind,items,proposal,answer),','))
    verdict
end

# Period hypotheses are predictions, never public event IDs. Do they all
# induce the same visible result at this query?
function period_by_cap!(c,kind,periods,forecasts)
    length(periods)==length(forecasts)>0 || error("missing period hypotheses")
    cases=[(p,1,1+Int(image!=first(forecasts))) for (p,image) in zip(periods,forecasts)]
    determined_by_cap!(c,kind,cases,1)
end
