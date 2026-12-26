module V22Comparison
using Test,Random,TddESCat
const T=TddESCat
const N=T.NativeActionCategory

function read_certificate(rng,kind)
    kind==0 && return nothing
    kind==1 && return (;status=:branch_limit)
    census=string.(1:9)
    required=kind!=3 && (kind!=5 || rand(rng,Bool))
    size=rand(rng,5:9)
    readers=[(;reader=kind==4 ? rand(rng,("x","y")) : "x",family=:offset,window=:final,phase=-1,required)]
    branches=[(;members=census[1:size])]
    size<9 && push!(branches,(;members=census[size+1:end]))
    (;status=:compared,domain=(;census,view=kind==6 ? rand(rng,1:2) : 1),readers,branches,
        guaranteed=required ? 9-size : 0,conditional=9-size,unread_models=required ? String[] : census)
end

function review()
    w=N.CHANNEL[]
    rng=MersenneTwister(22036)
    units=Set{Symbol}()
    @testset "先按比较依据合并，未知、不可读、最坏分数和帕累托并列" begin
        for t in 1:3, goal in 0:3, kind in 0:6
            rows=NamedTuple[]
            for i in 1:15
                g=goal==0 ? nothing : (;domain=goal==3 ? rand(rng,1:2) : 1,
                    guaranteed=goal==2 && i==4 ? nothing : rand(rng,1:6))
                s=read_certificate(rng,kind)
                push!(rows,(;goal=g,science=s))
            end
            append!(rows,rows)
            merits=rand(rng,length(rows))
            for finite_route in (true,false), tradeoffs in (true,false), compact in (true,false)
                bounds=finite_route ? [T.joint_read_bound(r.science) for r in rows] : nothing
                expected=T.frozen_scores(rows,merits;finite_route,tradeoffs,compact)
                q=T.comparison_classes(rows,bounds,compact)
                @test length(q.classes)<=length(rows)÷2
                observed=T.native_scores(w,rows,merits,bounds;tradeoffs,compact)
                @test isequal(expected,observed)
                push!(units,observed.unit)
            end
        end
        @test units==Set(T.COMPARISON_UNITS)
    end
end
N.with_backend(review,N.contract())
end
