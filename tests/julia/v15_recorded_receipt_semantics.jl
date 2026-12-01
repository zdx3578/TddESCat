# Compile and query source semantics on immutable original receipts.
include("v14_recorded_click_programs.jl")
using Test

function record_source_semantics(output,paths,limit)
    catalog = T.read_json(normpath(joinpath(@__DIR__,"../../config/official-public25-sources.json")))
    ispath(output) && error("Choose a fresh evidence path")
    open(output,"w") do report
        for public in paths
            game,entries = confirmed_prefix(public,limit,catalog)
            prior,prior_regions = nothing,nothing
            @testset "Source semantics $game" begin
                for entry in entries
                    grounded = @timed T.receipt_regions(entry;previous=prior,previous_regions=prior_regions)
                    view = grounded.value
                    if !isnothing(prior) && entry.observation.action["id"]!=0
                        effects = T.observed_effects(prior,entry;before_regions=prior_regions,after_regions=view)
                        @test effects.pattern === view.pattern
                        before = last(prior.observation.frames)
                        for (edits,after) in zip(T.receipt_endpoint_edits(view.pattern),entry.observation.frames)
                            isnothing(edits) && continue
                            endpoint = T.receipt_window(before,after,:aligned)
                            @test edits == endpoint.edits
                        end
                    end
                    consumed = @timed T.consume_receipt_pattern(view.pattern,prior,entry)
                    @test consumed.value.event == entry.event["event_id"]
                    @test length(consumed.value.windows) == entry.event["frame_count"]
                    println(report,T.JSON.json((;public,game,event=entry.event["event_id"],source=consumed.value,
                        grounding_seconds=grounded.time,grounding_bytes=grounded.bytes,
                        query_seconds=consumed.time,query_bytes=consumed.bytes)))
                    prior,prior_regions = entry,view
                end
            end
        end
    end
end

record_source_semantics(abspath(ARGS[1]),abspath.(ARGS[3:end]),parse(Int,ARGS[2]))
