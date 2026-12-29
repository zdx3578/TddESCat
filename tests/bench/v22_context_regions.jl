"""Retain a command's ordered effects across an independently observed common edit."""
module ContextRegions
include("v22_command_regions.jl")
include("v22_whole_role.jl")
const C=CommandRegions
const W=WholeRoles
const T=C.T
const N=C.N
const G=C.G
const A=C.A
const Edit=A.Edit
const Command=C.Command

function axis_proof(commands,labels,events)
    columns=[Int[c[j] for c in commands] for j in (2,3)]
    choices=[Set([x]) for x in labels]
    result=G.joint_reads(columns,choices,events)
    result.status=="complete" || error("Incomplete command proof")
    keys=sort!(result.minimal)
    deletions=Vector{G.Guard}[]
    for key in keys
        isnothing(W.S.collision(columns,labels,key)) || error("Insufficient address")
        push!(deletions,G.Guard[(k,W.S.collision(columns,labels,key,k)...) for k in key])
    end
    (;keys,deletions)
end

function transport(first,second,old,new,role)
    !isempty(old) && length(new)==length(old) && A.write_edits!(copy(first),old)==second ||
        error("Different or missing predecessor")
    pairs=Dict{Edit,Edit}()
    for e in old
        hits=filter(other->other[3:4]==e[3:4],new)
        length(hits)==1 || error("Ambiguous common transition")
        pairs[e]=only(hits)
    end
    allunique(values(pairs)) || error("Lost correspondence")
    protected=Set(t[1:2] for t in [old;new])
    applied=Edit[]
    current=copy(first)
    later=copy(second)
    windows=Vector{Edit}[]
    for window in role.windows
        A.write_edits!(current,window)
        next=Edit[]
        for t in window
            if haskey(pairs,t)
                push!(applied,t)
                push!(next,pairs[t])
            else
                t[1:2] ∉ protected || error("Overlapping external effect")
                push!(next,t)
            end
        end
        A.write_edits!(later,next)
        push!(windows,C.ordered(next))
    end
    C.ordered(applied)==old && C.ordered(A.edits(first,current))==role.endpoint ||
        error("Unreplayable source program")
    (;id=role.id,endpoint=C.ordered(A.edits(second,later)),windows)
end

function crossing(plan,row)
    x,y=row.command[2:3]
    _,u,v=plan.commands[only(row.witness)]
    dx,dy=x-u,y-v
    abs(dx)+abs(dy)==1 || error("Nonadjacent probe")
    (row.program,dx,dy,x*dx+y*dy)
end

function choose(past,now)
    by_command=Dict(c=>i for (i,c) in pairs(now.commands))
    labels=Dict(i=>r.id for r in now.classes for i in r.members)
    boundary=Dict{Tuple{String,Int,Int,Int},Vector{Int}}()
    for row in past.proposals
        row.kind=="neighbor" && haskey(by_command,row.command) || continue
        push!(get!(boundary,crossing(past,row),Int[]),by_command[row.command])
    end
    order=sort(now.proposals;by=r->(r.kind=="neighbor",T.semantic_hash(r.command)))
    rows=Dict{Command,NamedTuple}()
    questions=Command[]
    covered=Set{Vector{String}}()
    for row in sort(now.disputed;by=r->T.semantic_hash(r.command))
        expected=sort!(unique(String[z.program for z in row.options]))
        length(expected)>1 && expected ∉ covered || continue
        push!(covered,expected)
        push!(questions,row.command)
        rows[row.command]=(;command=row.command,kind="disputed",expected,prior=String[],teachers=Int[])
    end
    corrections=Command[]
    confirmations=Command[]
    for row in order
        c=row.command
        expected=String[row.program]
        prior=String[row.program]
        kind=row.kind
        teachers=Int[]
        if kind=="neighbor"
            seen=get(boundary,crossing(now,row),Int[])
            answers=unique(String[labels[i] for i in seen])
            if length(seen)>=2 && length(answers)==1 && answers!=prior
                expected=answers
                teachers=sort!(copy(seen))
                kind="revised"
                push!(corrections,c)
            end
        else
            push!(confirmations,c)
        end
        rows[c]=(;command=c,kind,expected,prior,teachers)
    end
    targets=[questions;corrections;confirmations]
    n=min(length(targets),length(order))
    selected=targets[1:n]
    without=Command[z.command for z in order[1:n]]
    commands=unique([selected;without])
    (;selected,without,rows=[rows[c] for c in commands])
end

function discover(training,request)
    Set(keys(training))==Set(["panel","history","count"]) &&
        Set(keys(request))==Set(["frame","following","menu","exclude"]) || error("Unexpected target")
    panel=training["panel"]
    n=Int(training["count"])
    arms=panel["arms"]
    0<n<length(arms) || error("Missing paid feedback")
    query=Dict(k=>request[k] for k in ("frame","menu","exclude"))
    old=C.discover(Dict("frame"=>panel["frame"],"arms"=>arms[1:n]),query)
    query["exclude"]=[query["exclude"];[a["command"] for a in arms[n+1:end]]]
    current=C.discover(panel,query)
    policy=choose(old,current)
    proof=axis_proof(current.commands,current.quotient.representative,current.events)
    invariants=W.shared(W.P.observations(training["history"]))
    first=T.matrix_frame(request["frame"])
    second=T.matrix_frame(request["following"])
    a=W.project(invariants,first)
    b=W.project(invariants,second)
    a.edits==current.common && isempty(a.missing) && isempty(b.missing) || error("Missing common effect")
    advanced=[transport(first,second,a.edits,b.edits,r) for r in current.classes]
    (;original=T.semantic_hash(old),current,policy,proof,source=[r.id for r in invariants],
        before=a.edits,after=b.edits,advanced)
end

function run(input,target,output)
    !ispath(output) || error("Reissued policy")
    training=T.content_hash_file(input)
    application=T.content_hash_file(target)
    backend=N.contract()
    result=N.with_backend(backend) do
        discover(T.parse_json(read(input,String)),T.parse_json(read(target,String)))
    end
    T.content_hash_file(input)==training && T.content_hash_file(target)==application || error("Changed input")
    T.atomic_json(output,(;training,application,backend,result...))
end

if abspath(PROGRAM_FILE)==@__FILE__
    if ARGS==["--stream"]
        for line in eachline(stdin)
            paths=T.parse_json(line)
            length(paths)==3 && all(p->p isa String,paths) || error("Invalid request")
            run(paths...)
            println("ISSUED ",T.content_hash_file(last(paths)))
            flush(stdout)
        end
    else
        run(ARGS...)
    end
end
end
