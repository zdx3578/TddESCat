# Compute both offset sets from pixels, without reading the Python proof
# or the current payment before the new prediction has been emitted.
module InverseRoots
include("v22_inverse_reads.jl")
import CodecZlib, JSON
const I=InverseReads

function solve(source,paid,sink)
    history=Dict{I.Command,Vector{I.Receipt}}()
    teachers=Set{String}()
    seen=Set{String}()
    picture=pending=nothing
    step=0
    for line in eachline(source)
        src=JSON.parse(line)
        op=src["op"]
        if op=="start"
            isnothing(pending) || error("Unclosed interval")
            empty!(history)
            empty!(teachers)
            picture=I.snapshot(src["frame"])
        elseif op=="issue"
            !isnothing(picture) && isnothing(pending) || error("Missing frame or duplicate order")
            all(I.realint,src["command"]) || error("Invalid command")
            pending=Tuple(Int.(src["command"]))
            pending isa I.Command || error("Missing command component")
            targets=src["targets"]
            1<=pending[1]<=7 && (pending[1]!=7 || isempty(targets)) &&
                (pending[1]==6 ? all(i->0<=i<64,pending[2:3]) : pending[2:3]==(-1,-1)) ||
                error("Bad command or click")
            rows=get(history,pending,I.Receipt[])
            original=I.freeze(rows,picture,targets)
            subset=filter(r->r.event in teachers,rows)
            test=[(a.site,a.target) for a in original.answers if a.reason=="restore" && a.rechecked]
            verdict=isempty(test) ? nothing : I.freeze(subset,picture,test)
            step+=1
            answer=(;step,command=pending,verdict)
            println(sink,JSON.json((;teachers=[x.event for x in subset],answer)))
        elseif op=="close"
            isnothing(pending) && error("Missing order")
            row=JSON.parse(readline(paid))
            id=src["event"]
            !isempty(id) && id==row["event"] && id ∉ seen && Tuple(row["command"])==pending &&
                src["continuous"]===(row["boundary"]=="continuous") || error("Stale or unbound payment")
            push!(seen,id)
            actual=I.snapshot(src["frame"])
            if src["continuous"]
                pending[1]!=7 && size(picture.frame)==size(actual.frame) || error("Invalid boundary")
                push!(get!(Vector{I.Receipt},history,pending),I.Receipt(id,picture,actual))
                row["group"]==id && push!(teachers,id)
            else
                empty!(history)
                empty!(teachers)
            end
            pending=nothing
            picture=actual
        else
            error("Unknown operation")
        end
    end
    isnothing(pending) && eof(paid) || error("Trailing or missing evidence")
    step
end

function run(directory,path)
    ispath(path) && error("Use a fresh destination")
    open(joinpath(directory,"native.jsonl.gz")) do native
        open(joinpath(directory,"rows.jsonl.gz")) do paid
            open(path,"w") do sink
                n=solve(CodecZlib.GzipDecompressorStream(native),CodecZlib.GzipDecompressorStream(paid),sink)
                println("checked first-root reconstruction on ",n," orders")
            end
        end
    end
end
end

if abspath(PROGRAM_FILE)==@__FILE__
    InverseRoots.run(ARGS...)
end
