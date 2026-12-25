# Verify adjacent, cumulative and endpoint views independently of the scorer.
include(joinpath(abspath(ARGS[1]),"julia/TddESCat/src/AdjacentEffects.jl"))
const A=AdjacentEffects

function issue(initial,words)
    words=="-" && return nothing
    windows=Vector{A.Edit}[]
    for part in split(words,'|';keepempty=true)
        isempty(strip(part)) && error("absent window")
        rows=part=="." ? A.Edit[] : A.Edit[Tuple(parse.(Int,split(r,','))) for r in split(part)]
        push!(windows,rows)
    end
    A.process_views(initial,A.order_claims(windows))
end

function counts(actual,proposal,k,domain)
    fact=k<=length(actual) ? actual[k].changes : A.Edit[]
    issued=k<=length(proposal)
    present=k<=length(actual)
    proposed=issued ? proposal[k].changes : A.Edit[]
    hits=length(intersect(fact,proposed))
    held=issued ? domain-length(proposed) : 0
    stable=issued && present ? domain-length(union(Set(t[1:2] for t in fact),
                                                Set(t[1:2] for t in proposed))) : 0
    (length(fact),length(proposed),hits,held,stable)
end

function grade(initial,frames,actual,predicted)
    n=length(frames)
    p=isnothing(predicted) ? 0 : predicted.duration
    for k in 1:max(n,p)
        a=counts(actual.adjacent,p==0 ? () : predicted.adjacent,k,length(initial))
        b=counts(actual.cumulative,p==0 ? () : predicted.cumulative,k,length(initial))
        full=k<=min(n,p) && frames[k]==predicted.images[k].pixels
        split=k<=n && actual.adjacent[k].changes!=actual.cumulative[k].changes
        println(join((k,Int(full),Int(split),a...,b...),' '))
    end
end

function stream()
    initial=nothing
    number=0
    active=false
    command=before=predicted=nothing
    for line in eachline()
        f=split(line,'\t')
        if first(f)=="begin"
            active && error("missing reply")
            initial=before=nothing
        elseif first(f)=="issue"
            active && error("outstanding issue")
            number=parse(Int,f[2])
            command=Tuple(parse.(Int,f[3:5]))
            predicted=issue(initial,f[6])
            active=true
        elseif first(f)=="receipt"
            active && parse(Int,f[2])==number || error("unbound receipt")
            aligned,h,w=parse.(Int,f[3:5])
            raw=reshape(hex2bytes(f[6]),w,h,:)
            frames=[permutedims(view(raw,:,:,k)) for k in axes(raw,3)]
            boundary=aligned==1 ? :continuous : :boundary
            pattern=A.action_frame_diff(string(number),before,command,initial,frames;boundary)
            actual=A.verify_public_views(pattern,frames)
            (aligned==1)==!isnothing(actual) || error("wrong alignment")
            println("checked ",number," ",length(frames))
            aligned==1 && grade(initial,frames,actual,predicted)
            flush(stdout)
            initial=last(frames)
            before=string(number)
            active=false
        else
            error("unknown record")
        end
    end
    active && error("truncated input")
end
stream()
