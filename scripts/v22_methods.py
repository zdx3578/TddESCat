"""Typed generation and measurement of separating-read programs via the native channel."""
from collections import Counter
from itertools import chain
from time import perf_counter_ns

from scripts.v22_operational import digest, require

ROOT_GRAPH = [[1, 0, 0], [2, 1, 0], [3, 2, 0], [4, 3, 0]]


def flat(rows):
    return list(chain.from_iterable(rows))


def matrix(values, width):
    require(len(values) % width == 0, "truncated matrix")
    return [values[i:i+width] for i in range(0, len(values), width)]


def definition(graph):
    """A nonzero prefix preserves leading zeroes. GAP still type-checks the graph."""
    require(0 < len(graph) <= 10, "invalid gain definition size")
    key = 1
    for row in graph:
        require(len(row) == 3, "invalid gain instruction")
        for operand in row:
            require(type(operand) is int and 0 <= operand < 16, "invalid gain operand")
            key = (key << 4) | operand
    return key


def issue(ask, graph, q, *, proof):
    start = perf_counter_ns()
    cols, aliases, n = q["columns"], q["origin"], len(q["group"])
    body = [[len(aliases), 2+int(proof)], [definition(graph)], q["group"], q["answer"],
            [len(cols)], flat(cols), aliases]
    result = ask(41, n, "gain_program", body)
    width, terms, generation, execution = result[:4]
    end = 4+len(aliases)
    gains = result[4:end]
    require(len(gains) == len(aliases) and 0 < width <= len(aliases) and 0 < terms <= width*4 and
            all(0 <= g <= n*(n-1)//2 for g in gains), "invalid distinction reply")
    row = dict(gains=gains, work=dict(reads=width, nodes=terms, visits=n*terms, generation_ns=generation,
                                    execution_ns=execution))
    if proof:
        row["profile"] = result[end:end+5]
        end += 5
        for key in ("read_map", "term_map"):
            count = result[end]
            row[key] = result[end+1:end+count+1]
            end += count+1
        row["terms"] = matrix(result[end:end+terms*2], 2)
        end += terms*2
        row["counts"] = result[end:end+terms]
        end += terms
    require(len(result) == end, "unbound gain output")
    row["work"]["wall_ns"] = perf_counter_ns()-start
    return row


def modify(ask, graph, closed):
    profile = [r["profile"] for r in closed]
    require(profile, "missing closed tasks")
    body = [[len(graph)], flat(graph), flat(profile)]
    result = ask(42, len(profile), "modify_generator", body)
    site, count, length = result[:3]
    require(len(result) == 3+3*(count+length), "incomplete modification")
    return dict(parent=digest(graph), evidence=digest(profile), site=site, candidates=matrix(result[3:3+3*count], 3),
                graph=matrix(result[3+3*count:], 3))


def benchmark(ask, metrics, graph, problems, answers):
    """Measure the usable service without timing instrumentation in the answer.

    Include encoding, pipe roundtrip, decoding and the consumer's output
    check. The independent exhaustive review and its proof are timed apart.
    """
    start = perf_counter_ns()
    sent, received = metrics["sent"], metrics["received"]
    totals = Counter()
    for problem, expected in zip(problems, answers, strict=True):
        result = issue(ask, graph, problem, proof=False)
        require(result["gains"] == expected, "unprofiled generation changed decision")
        totals.update(result["work"])
    totals["sent"] = metrics["sent"]-sent
    totals["received"] = metrics["received"]-received
    totals["elapsed_ns"] = perf_counter_ns()-start
    return dict(totals)
