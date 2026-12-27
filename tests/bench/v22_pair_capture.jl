using SHA
include(joinpath(@__DIR__,"v22_gain_receipt.jl"))
include(abspath(ARGS[1],"julia/TddESCat/src/AdjacentEffects.jl"))
const Effects=AdjacentEffects
const E=Effects
include(abspath(ARGS[1],"tests/bench/v22_test_kernel.jl"))
const trace_game=Ref("")
const trace_step=Ref(0)
ispath(ARGS[3]) && error("capture already exists")
const stream=open(ARGS[3],"w")
const action_records=Ref(0)
const uses=Dict{Int,Int}()
# Record the host-side numerical question independently of the compressed
# wire body. The alias list and source references are sealed before GAP.
const trace_revision=Ref{Any}(nothing)
length(ARGS)>3 && ispath(ARGS[4]) && error("revision series already exists")
const series=length(ARGS)>3 ? open(ARGS[4],"w") : nothing
const traces=Dict{Tuple,Int}()
function capture_question(request)
    (;groups,answers,columns,origins)=request
    [string(length(groups)),string(length(origins)),join(groups,' '),join(answers,' '),string(length(columns)),
        join(Iterators.flatten(columns),' '),join(origins,' ')]
end
function E.gain_revision!(learning::E.QuotientLearning,scope,samples,groups,answers,columns,origins)
    trace_revision[]=(;groups,answers,columns,origins)
    try
        if !isnothing(series)
            id=get!(traces,scope,length(traces)+1)
            println(series,id,',',join(scope[2:end],','),' ',length(groups),' ',length(origins),' ',length(columns),
                ' ',join(groups,' '),' ',join(answers,' '),' ',join(origins,' '),
                ' ',join(Iterators.flatten(columns),' '),' ',join((s.event for s in samples),' '))
        end
        paid=E.action_number("gain_select")
        before=learning.worker.traffic[paid][1]
        result=invoke(E.gain_revision!,Tuple{Any,Any,Any,Any,Any,Any,Any},
            learning,scope,samples,groups,answers,columns,origins)
        if !isnothing(result) && learning.worker.traffic[paid][1]==before
            state=learning.worker.gain_windows[scope]
            logical=capture_gain_transport(trace_revision[],state.best,result)
            println(stream,trace_game[],'\t',trace_step[],'\t',join(capture_question(trace_revision[]),'\t'),
                '\t',join(logical,' '))
            uses[5]=get(uses,5,0)+1
        end
        result
    finally
        trace_revision[]=nothing
    end
end

function E.action_exchange(w::E.ActionKernel,request::IOBuffer,tag::String)
    raw=tag=="gain_select" ? String(copy(request.data[1:position(request)])) : nothing
    answer=E.action_exchange(w,request,tag,Int)
    if !isnothing(raw)
        fields=String.(split(strip(raw),'\n'))
        count=parse(Int,fields[2])
        reply=answer
        answer==[0] && return answer
        if count==0 && parse(Int,fields[3])<0
            flags=parse(Int,last(split(fields[4])))
            fields=capture_question(trace_revision[])
            reply=capture_gain_revision(trace_revision[],flags,answer)
            uses[4]=get(uses,4,0)+1
        elseif count==0
            deleteat!(fields,2)
            uses[answer[4]]=get(uses,answer[4],0)+1
            reply=vcat(answer[1:3],answer[13:end])
        elseif count<0
            fields[2]=string(-count)
            uses[answer[4]]=get(uses,answer[4],0)+1
            reply=vcat(answer[1:3],answer[8:end])
        end
        println(stream,trace_game[],'\t',trace_step[],'\t',join(fields,'\t'),'\t',join(reply,' '))
    end
    answer
end
function program(axis)
    name,op,arg=axis.program
    op==:class && (arg=sort!(collect(arg);by=first))
    chain=Tuple(sort!(collect(extra);by=first) for extra in axis.program[4:end])
    (name,op,arg,chain...)
end
ruleid(rule)=(rule.reference,program.(rule.axes))
token(x)=bytes2hex(sha256(repr(x)))
function run(worker)
    game=""
    m=E.Memory(;quotient=worker)
    frame=zeros(UInt8,0,0);menu=Int[]
    pending=nothing
    for line in eachline(stdin)
        f=split(line)
        if f[1]=="reset"
            m=E.Memory(;quotient=worker)
            game=f[2]
            trace_game[]=game;trace_step[]=0
        elseif f[1]=="issue"
            trace_step[]=parse(Int,f[2]);action_records[]+=1
            pending=Tuple(parse.(Int,f[3:5]))
            @assert pending[1] in menu
            report=E.quotient_forecast(m,frame,pending)
            c=m.quotient.counts
            rules=collect(Iterators.flatten(values(m.quotient.rules)))
            candidates=isnothing(report) ? [] : report.candidates
            @assert all(r->r.proof.witness==(0,0),rules)
            marks=identity(token.([(ruleid(r),r.proof.classes,r.proof.table) for r in rules]))
            produced=identity(token.([(ruleid(a.rule),a.result,a.support) for a in candidates]))
            answered=isnothing(report) ? [] : report.edits
            print(game," ",f[2]," ",length(marks)," ",length(produced)," ",Int(!isnothing(report)&&report.conflict)," ",
                  Int(!isnothing(report)&&report.admitted)," ",token(answered)," ",get(c,:projection_checks,0)," ",
                  get(c,:nonfunctional_projections,0)," ",get(c,:relaxation_checks,0)," ",get(c,:proof_diagrams,0)," ",
                  join(marks,",")," ",join(produced,","),"\n")
        else
            @assert f[1]=="receipt"
            h,w=parse.(Int,f[4:5])
            frames=[permutedims(part) for part in eachslice(reshape(hex2bytes(f[7]),w,h,:),dims=3)]
            if f[3]=="1"
                event=parse(Int,f[2])
                change=E.concrete(string(event),string(event-1),pending,frame,frames)
                E.learn_quotient!(m,change,frame;menu,index_response=false)
                m.previous=change
            else
                E.boundary!(m)
            end
            pending=nothing
            menu=parse.(Int,f[8:end])
            frame=last(frames)
        end
    end
end
with_test_kernel(run,ARGS[2])
close(stream)
isnothing(series) || close(series)
@assert action_records[]==1250
println(stderr,"Pair work modes ",sort!(collect(uses)))
