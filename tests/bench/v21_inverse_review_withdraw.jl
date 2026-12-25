# Load the exact production relation operations without loading a solver or SDK.
include(only(ARGS))

review_numbers(line) = parse.(Int, split(line))
review_field(values) = print(join(values, ' '), "|")

function review_revisions()
    n, m = review_numbers(readline(stdin))
    rows = [review_numbers(readline(stdin)) for _ in 1:n]
    attributes = NamedTuple[]
    for _ in 1:n*m
        a, b, c, d = review_numbers(readline(stdin))
        push!(attributes, (;fixed=a==1, other=b==1, covered=c==1, changed=d==1))
    end
    g = continuations(rows)
    println(VERSION)
    for (number, line) in enumerate(eachline(stdin))
        i, k, to = review_numbers(line)
        update = replace_edge!(g, i, k, to)
        missing = uncertain_sources(g)
        part = continuation_classes(g)
        concept = hold_concepts(g, attributes)
        masks = [sum(big(1) << (j-1) for j in keys; init=big(0)) for keys in g.tight]
        review_field((number, i, k, to, update.examined, concept.known, concept.unknown, concept.positive))
        review_field(g.distances)
        review_field(masks)
        review_field(collect(missing))
        review_field(part.labels)
        review_field(part.rounds)
        review_field(collect(update.changed))
        review_field(concept.support)
        review_field(concept.raw_support)
        println(concept.status)
    end
end

review_revisions()
