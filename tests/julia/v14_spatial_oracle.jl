using Test, Random
import TddESCat
const V14Regions = TddESCat

# Independent reference labels by disjoint sets on undirected pixel edges.
function oracle_components(frame)
    labels = collect(1:length(frame))
    positions = LinearIndices(frame)
    function representative(i)
        while labels[i] != i
            labels[i] = labels[labels[i]]
            i = labels[i]
        end
        return i
    end
    for p in CartesianIndices(frame), dis in (CartesianIndex(1,0),CartesianIndex(0,1))
        q=p+dis
        checkbounds(Bool,frame,q) && frame[p]==frame[q] || continue
        labels[representative(positions[p])] = representative(positions[q])
    end
    groups=Dict{Int,Set{Tuple{Int,Int,UInt8}}}()
    for p in CartesianIndices(frame)
        group=get!(Set{Tuple{Int,Int,UInt8}},groups,representative(positions[p]))
        push!(group,(p[2]-1,p[1]-1,frame[p]))
    end
    return Set(values(groups))
end

@testset "Lossless public regions, boundaries, and ordered split/merge witnesses" begin
    rng=Xoshiro(313)
    bridge=zeros(UInt8,5,9)
    bridge[2:4,1:3].=3
    bridge[2:4,7:9].=3
    bridge[3,4:6].=3
    cut=copy(bridge)
    cut[3,5]=0
    frames=[fill(UInt8(0),64,64),UInt8[mod(x+y,2) for y in 1:64,x in 1:64],
        rand(rng,UInt8(0):UInt8(15),64,64),rand(rng,UInt8(0):UInt8(3),7,39),fill(UInt8(9),1,1),
        bridge,cut]
    for frame in frames
        regions=V14Regions.frame_regions(frame)
        @test Set(Set(g) for g in regions.groups)==oracle_components(frame)
        recreated=similar(frame)
        for g in regions.groups,(x,y,color) in g
            recreated[y+1,x+1]=color
        end
        @test recreated==frame
        @test sum(length,regions.groups)==length(frame)
        @test sum(regions.exterior)==2*sum(size(frame))
    end
    function entry(ref,previous,images)
        return (;event=Dict("event_id"=>ref,"before_ref"=>previous,"completion"=>"confirmed","frame_count"=>length(images)),
            observation=(;frames=images,))
    end
    a=entry("origin",nothing,[bridge])
    b=entry("reply","origin",[cut,bridge])
    result=V14Regions.receipt_regions(b;previous=a,previous_regions=V14Regions.receipt_regions(a))
    @test result.differences == [1,1]
    @test any(row->row.lost==1,result.topology[1].splits)
    @test any(row->row.gained==1,result.topology[2].merges)
    c=entry("reshaped","reply",[copy(bridge[:,1:5])])
    @test isnothing(only(V14Regions.receipt_regions(c;previous=b,previous_regions=result).differences))
end
