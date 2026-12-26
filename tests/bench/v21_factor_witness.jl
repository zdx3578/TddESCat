"""Two independent historical instances compiled to one executable open term."""
module WitnessExpansion
using TddESCat,JSON
const T=TddESCat
const A=T.AdjacentEffects
const N=T.NativeActionCategory

function load_case(row,role)
    h,w=row["dimensions"]
    image(key)=permutedims(reshape(hex2bytes(row[key]),w,h))
    before=image("before")
    cmd=Tuple(Int.(row["command"]))
    change=A.concrete(string(role),"base",cmd,before,[image("after")])
    diagram=A.effect_diagram(change.endpoint)
    anchor=Tuple(Int.(row["anchor"]))
    lhs=Set{A.Address}(reverse(Tuple(Int.(v)).+anchor) for v in row["members"])
    rhs=Set{A.Address}(p.+reverse(Tuple(Int.(row["shift"]))) for p in lhs)
    target=union(lhs,rhs)
    selection=only(path for path in A.closed_factors(diagram)
        if Set{A.Address}(p for k in path for p in diagram.arrows[k].members)==target)
    (;before,change,diagram,selection)
end

function main(path)
    rows=JSON.parse(read(path,String))
    left,right=load_case.(rows,[1,2])
    joint=T.shared_effect(left,right)
    isnothing(joint) && error("no reusable program")
    isnothing(N.contract()) && error("native category required")
    N.with_backend(N.contract()) do
        memo=N.SectionMemo()
        summary=NamedTuple[]
        for (parts,original,row) in zip((joint.left,joint.right),(left,right),rows)
            generated=A.effect_expansion((;program=joint.program,bindings=parts.instance.bindings),original.before)
            actual=original.change.endpoint
            sort([generated;parts.residual])==actual || error("incorrect expansion")
            readings(edits)=[A.RegisteredReading((v,0,1),(x,y),out) for (x,y,v,out) in edits]
            proof=A.registered_section(readings(generated),readings(actual),memo)
            length(proof.equal)==row["common"] && isempty(proof.residual) && isempty(proof.lost) &&
                sort(actual[proof.entered])==parts.residual || error("incorrect support")
            push!(summary,(;game=row["game"],step=row["step"],parts.command,generated,residual=parts.residual,
                           common=length(proof.equal),remaining=length(proof.entered),proof.blocks))
        end
        println(JSON.json((;term=T.render_term(joint.term.pattern),summary,bridge=N.section_cost(memo))))
    end
end
main(only(ARGS))
end
