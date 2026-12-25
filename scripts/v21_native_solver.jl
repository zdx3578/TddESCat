# A wrong or missing GAP answer fails the experiment. Only the GAP answer
# enters the evaluated learner. The independent Julia result is an assertion.
mutable struct Computations
    batches::Int
    diagrams::Int
    questions::Int
    pairs::Int
    unresolved::Int
    elapsed::Float64
    reference::Float64
end
function native_cover(worker,stats,decisions,location,problems)
    input=IOBuffer()
    println(input,length(problems))
    for problem in problems, population in (problem.accepted,problem.rejected)
        println(input,length(population))
        for row in sort!(collect(population))
            println(input,join(row," "))
        end
    end
    started=time_ns()
    write(worker,take!(input))
    flush(worker)
    header=split(readline(worker))
    length(header)==3 && header[1]=="covers" && parse(Int,header[2])==length(problems) ||
        error("missing native answer $header")
    answers=AdjacentEffects.Distinctions[Tuple(parse.(Int,split(readline(worker)))) for _ in problems]
    stats.elapsed+=(time_ns()-started)*1e-9
    started=time_ns()
    reference=AdjacentEffects.julia_cover(problems)
    stats.reference+=(time_ns()-started)*1e-9
    answers==reference || error("Julia / CAP disagreement at $(location[])")
    stats.batches+=1
    stats.diagrams+=parse(Int,header[3])
    stats.questions+=length(problems)
    for (index,answer) in enumerate(answers)
        mask,pairs,unresolved=answer
        stats.pairs+=pairs
        stats.unresolved+=unresolved
        problem=problems[index]
        println(decisions,join((location[]...,index,length(problem.accepted),
            length(problem.rejected),mask,pairs,unresolved),'\t'))
    end
    answers
end

function overlap(worker,pairs)
    request=IOBuffer()
    println(request,"-2 ",length(pairs))
    for block in Iterators.partition(pairs,64)
        println(request,join(first.(block)," "))
        println(request,join(last.(block)," "))
    end
    write(worker,take!(request))
    flush(worker)
    tokens=split(readline(worker))
    first(tokens)=="same" || error("CAP overlap missing")
    result=falses(length(pairs))
    result[parse.(Int,tokens[2:end])].=true
    result==[left==right for (left,right) in pairs] || error("overlap mismatch")
    result
end

function with_native_solver(action,gap,root,out;dispatch=false)
    stats=Computations(0,0,0,0,0,0.0,0.0)
    program=joinpath(@__DIR__,"../tests/bench/v21_cap_fibers.g")
    worker=open(`$gap -l $root -b -q -r -A --quitonbreak --alwaystrace $program`,"r+")
    try
        versions=readline(worker)
        startswith(versions,"ready ") || error("native CAP startup failed: $versions")
        println(stderr,versions)
        open(joinpath(out,"conflicts.tsv"),"w") do decisions
            println(decisions,"capture\tstep\tquestion\tpositive\tnegative\tmask\tpairs\tunresolved")
            location=Ref(("",0))
            solve=problems->native_cover(worker,stats,decisions,location,problems)
            dispatch ? action(solve,location,pairs->overlap(worker,pairs)) : action(solve,location)
        end
        close(worker.in)
        readline(worker)=="finished" || error("CAP missing completion")
        wait(worker)
        success(worker) || error("native CAP failed")
        stats.diagrams>0 && stats.pairs>0 || error("no actual conflict reached CAP")
        open(joinpath(out,"native.txt"),"w") do result
            println(result,versions)
            for field in fieldnames(Computations)
                println(result,field," ",getfield(stats,field))
            end
        end
        println(stderr,stats)
    finally
        process_running(worker) && kill(worker)
        close(worker)
    end
end
