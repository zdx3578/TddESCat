# Archive-only oracle. Learning receives an ordered prefix, never a goal,
# command, picture, length or placement chosen by this evaluation.
include(joinpath(@__DIR__,"../../julia/TddESCat/src/AdjacentEffects.jl"))
const A=AdjacentEffects
include("v21_common_history.jl")

function freeze_example(file,cutoff,key,horizon)
    prefix=load_history(file,cutoff)
    (;history,frame,model)=prefix
    f=evaluate_repetition(prefix,key,horizon)
    residual=A.residual_series(history,model)
    (;cutoff,key,horizon,sites=model.sites,members=model.members,
        rules=[A.motion_record(history,r) for r in model.rules],residual,
        f.digest,f.changed,f.net,f.steps)
end

function check_frozen(file,issued)
    (;cutoff,key,horizon,sites,members,rules,steps)=issued
    trace=read_prefix(file,cutoff+horizon)
    images=trace[end-horizon+1:end]
    origin=last(trace[end-horizon].frames)
    screen=copy(origin)
    results=NamedTuple[]
    actual=0
    previous=origin
    for (i,row) in pairs(images)
        step=steps[i]
        @assert step.command==row.command
        A.write_edits!(screen,step.writes)
        actual+=length(A.edits(previous,first(row.frames)))
        previous=first(row.frames)
        windows=[(;members=sum(group->count(p->A.pixel(screen,p)!=A.pixel(image,p),group),members),
                    screen=count(image .!= screen)) for image in row.frames]
        push!(results,(;distance=i,row.number,windows,row.level))
    end
    net=length(A.edits(origin,previous))
    truncated=map(unique([0,1,horizon])) do i
        mktempdir() do tmp
            path=joinpath(tmp,"prefix.gz")
            source=GzipDecompressorStream(open(file))
            part=GzipCompressorStream(open(path,"w"))
            try
                for line in eachline(source)
                    println(part,line)
                    item=JSON.parse(line)
                    item.kind=="receipt" && item.number==cutoff+i && break
                end
            finally
                close(source)
                close(part)
            end
            (i,freeze_example(path,cutoff,key,horizon).digest)
        end
    end
    @assert all(pair->last(pair)==issued.digest,truncated)
    (;cutoff,actual,net,truncated,results)
end

function main(file,output)
    mkdir(output)
    reports=NamedTuple[]
    for args in ((4,1,3),(36,3,13))
        issued=freeze_example(file,args...)
        path=joinpath(output,"frozen-$(issued.cutoff).json")
        write(path,JSON.json(issued))
        fingerprint=bytes2hex(open(sha256,path))
        result=check_frozen(file,issued)
        @assert fingerprint==bytes2hex(open(sha256,path))
        @assert all(r->first(r.windows).members==0,result.results)
        if issued.cutoff==36
            @assert issued.changed==result.actual==1054 && issued.net==result.net==102
            @assert all(r->only(r.windows).screen==0,result.results)
        end
        push!(reports,(;fingerprint,result...,issued.digest))
    end
    report=(;source=bytes2hex(open(sha256,file)),reports)
    write(joinpath(output,"checked.json"),JSON.json(report))
    println(JSON.json(report))
end

main(ARGS...)
