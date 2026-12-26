# 仅核验旧协议边界，不载入完整求解器，也不请求任何游戏动作。
using TOML, SHA
const SOURCE = abspath(ARGS[1])
const CONFIG = TOML.parsefile(ARGS[2])
const EXPECTED = [CONFIG["versions"][key] for key in ("gap","cap","finsets_for_cap")]
for (name,digest) in [
    ("NativeProjection.jl","79683261a047cd88d2ae0481afa3944553dd5b59e2a70dec19b1ecdf9a0dc034"),
    ("QuotientNative.jl","3bddd16c7ba64d9ad9d2ee4d311c68a0995a0d1bd56da1c221d2e0efbaad7752"),
    ("ActionCategories.g","e129bc55c4ffa3bb071b547a694b62cf5be04593f596d0893b955be2fc382f88"),
    ("ActionQuotients.g","c76390c56604deeb49404ab99557fd8eeeb2e39f3add03fc6046917259c46416")]
    @assert bytes2hex(sha256(read(joinpath(SOURCE,name))))==digest
end
include(joinpath(SOURCE,"NativeProjection.jl"))
include(joinpath(SOURCE,"QuotientNative.jl"))

function verify_diagrams(process,worker)
    @assert worker.versions == EXPECTED
    header=split(readline(process))
    @assert header==["ready"; EXPECTED]
    cases=parse(Int,readline(stdin))
    conflicts=0
    for index in 1:cases
        count=parse(Int,readline(stdin))
        columns=[parse.(Int,split(readline(stdin))) for position in 1:4]
        @assert all(column->length(column)==count,columns)
        keys,reads,successors,answers=columns
        @assert labels(collect(zip(reads,successors)))==labels(answers)
        request=IOBuffer()
        println(request,"6 ",count)
        for column in (keys,reads,successors)
            println(request,join(column," "))
        end
        write(process,take!(request))
        flush(process)
        parts=split(readline(process))
        @assert first(parts)=="projection"
        projection_result=check_projection(keys,reads,successors,parse.(Int,parts[2:end]))
        proof=quotient_factor!(worker,[keys],answers)
        @assert (proof.witness==(0,0))==(projection_result.conflicts==0)
        @assert projection_result.blocks==maximum(proof.classes)
        conflicts+=Int(projection_result.conflicts>0)
        oldhits=worker.cache_hits
        repeated=quotient_factor!(worker,[keys],answers)
        @assert repeated==proof && worker.cache_hits==oldhits+1
        @assert repeated.classes !== proof.classes && repeated.table !== proof.table
    end
    write(process,"0 0\n")
    close(process.in)
    @assert startswith(readline(process),"finished ")
    wait(process)
    @assert success(process)
    println("Julia ", VERSION, " / ",join(EXPECTED," "))
    println("cases=",cases," cases_with_conflicts=",conflicts,
        " requests=",2*cases," native_factor_calls=",worker.native_calls,
        " cache_hits=",worker.cache_hits," native_conflicts=",worker.failures)
end

function review()
    binary=CONFIG["executable"]
    roots=join(CONFIG["package_roots"],";")
    program=joinpath(SOURCE,"ActionCategories.g")
    mktempdir() do folder
        sidecar=joinpath(folder,"quotient.toml")
        open(sidecar,"w") do file
            TOML.print(file,Dict("runtime"=>Dict("gap"=>binary,"gap_roots"=>CONFIG["package_roots"])))
        end
        with_quotient_backend(sidecar) do worker
            open(`$binary -l $roots -b -q -r -A --quitonbreak --alwaystrace $program`,"r+") do process
                verify_diagrams(process,worker)
            end
        end
    end
end
review()
