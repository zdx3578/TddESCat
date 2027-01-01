# Re-solve every relative proposal from its native public stream, then
# challenge it using fixed membership of the original observation sites.
module InverseSites
include("v22_inverse_reads.jl")
import CodecZlib, JSON
const I=InverseReads

function supports(rows,prior,target)
    yes,no=BitSet(),BitSet()
    for r in rows, p in I.positions(r.before,prior)
        value=I.readat(r.after,p)
        value in (prior,target) || error("Third response in a strict restoration")
        push!(value==target ? yes : no,I.site(r.before,p))
    end
    (;yes,no)
end

function basis(yes,no)
    overlap=intersect(yes,no)
    (;yes=collect(yes),no=collect(no),shared=isempty(overlap) ? nothing : first(overlap))
end

# Sorted supports are shared across all sites of a proposed change.
# Check only the new membership constraint at n.
function challenge(b,n)
    conflict=insorted(n,b.no) ? (isnothing(b.shared) ? n : min(n,b.shared)) : b.shared
    possible=isnothing(conflict)
    count=length(b.yes)+!insorted(n,b.yes)
    (;site=n,possible,singleton=possible && count==1,minimum=possible ? count : nothing,conflict)
end

function freeze(rows,frame,targets)
    relative=I.freeze(rows,frame,targets)
    keys=Dict{I.Point,Int}()
    bases=NamedTuple[]
    supportsByKey=NamedTuple[]
    proposals=NamedTuple[]
    for a in relative.answers
        a.rechecked && a.reason=="restore" || continue
        i=get!(keys,(a.prior,a.target)) do
            support=supports(rows,a.prior,a.target)
            isempty(support.yes) && error("Missing positive")
            isempty(support.no) && error("Missing negative")
            b=basis(support.yes,support.no)
            push!(supportsByKey,b)
            push!(bases,(;prior=a.prior,target=a.target,b.yes,b.no))
            length(bases)
        end
        push!(proposals,(;basis=i,challenge(supportsByKey[i],a.site)...))
    end
    (;bases,proposals,teachers=isempty(bases) ? String[] : [r.event for r in rows])
end

function solve(source,sink)
    history=Dict{I.Command,Vector{I.Receipt}}()
    seen=Set{String}()
    picture=pending=nothing
    step=0
    for line in eachline(source)
        msg=JSON.parse(line)
        op=msg["op"]
        if op=="start"
            isnothing(pending) || error("Unclosed interval")
            empty!(history)
            picture=I.snapshot(msg["frame"])
        elseif op=="issue"
            isnothing(pending) && !isnothing(picture) || error("Unbound issuance")
            all(I.realint,msg["command"]) || error("Invalid command")
            pending=Tuple(Int.(msg["command"]))
            pending isa I.Command || error("Invalid command arity")
            targets=msg["targets"]
            1<=pending[1]<=7 && (pending[1]!=7 || isempty(targets)) &&
                (pending[1]==6 ? all(i->0<=i<64,pending[2:3]) : pending[2:3]==(-1,-1)) ||
                error("Bad command or click")
            plan=freeze(get(history,pending,I.Receipt[]),picture,targets)
            step+=1
            println(sink,JSON.json((;step,command=pending,plan...)))
        elseif op=="close"
            isnothing(pending) && error("Missing order")
            id=msg["event"]
            id isa AbstractString && !isempty(id) && id ∉ seen || error("Invalid or repeated event")
            push!(seen,id)
            actual=I.snapshot(msg["frame"])
            if msg["continuous"]
                pending[1]!=7 && size(picture.frame)==size(actual.frame) || error("Invalid boundary")
                push!(get!(Vector{I.Receipt},history,pending),I.Receipt(id,picture,actual))
            else
                empty!(history)
            end
            pending=nothing
            picture=actual
        else
            error("Unknown operation")
        end
    end
    isnothing(pending) || error("Missing payment")
    step
end

function run(input,output)
    ispath(output) && error("Output exists")
    open(input) do stream
        open(output,"w") do sink
            n=solve(CodecZlib.GzipDecompressorStream(stream),sink)
            println("verified site alternatives on ",n," orders")
        end
    end
end
end
if abspath(PROGRAM_FILE)==@__FILE__
    InverseSites.run(ARGS...)
end
