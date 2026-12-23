# Locally defined one-layer functor. No ChuiCore packages on the solver LOAD_PATH.
import ChuiCore as C
include("layers.jl")

struct EvidenceTag end
struct Tip end
struct Step
    key::String
    child::Any
end
C.constructorclass(::Type{<:Union{Step,Tip}})=EvidenceTag()
C.FunctorStyle(::EvidenceTag)=C.IsFunctor()
C.TraversableStyle(::EvidenceTag)=C.IsTraversable()
C.fmap(::C.IsFunctor,f,x::Tip)=x
C.fmap(::C.IsFunctor,f,x::Step)=Step(x.key,f(x.child))
C.traverse(::C.IsTraversable,tag,f,x::Tip)=C.pure(tag,x)
C.traverse(::C.IsTraversable,tag,f,x::Step)=C.fmap(t->Step(x.key,t),f(x.child))

struct Expand
    i::Int
end
struct Combine
    layer::Union{Tip,Step}
end
function check_layer(rows,deliver)
    n=length(rows)
    events=String[]
    function combine(x)
        push!(events,x isa Tip ? "F." : "F"*x.key)
        x isa Tip && return Set{String}()
        x.key=="-" && return x.child
        return union(x.child,(x.key,))
    end
    function expand(i)
        push!(events,i>n ? "U." : "U"*rows[i])
        return i>n ? Tip() : Step(rows[i],i+1)
    end
    function output(scheme,keys)
        deliver(scheme,keys,events)
        empty!(events)
    end
    tree=C.ana(expand,1)
    output("ana",C.cata(combine,tree))
    output("cata",C.cata(combine,tree))
    output("hylo",C.hylo(combine,expand,1))
    function with_suffix(x)
        x isa Tip && return (combine(x),0)
        suffix,(keys,width)=x.child
        @assert (C.project(suffix) isa Tip)==iszero(width)
        return (combine(Step(x.key,keys)),width+1)
    end
    result,width=C.para(with_suffix,tree)
    @assert width==n
    output("para",result)
    # Reuse an existing complete suffix by identity. Do not register
    # fictitious expansion of the tail.
    function reuse(node)
        layer=C.project(node)
        layer isa Tip && return Tip()
        Step(layer.key,C.Done(layer.child))
    end
    copied=C.apo(reuse,tree)
    n>0 && @assert C.project(copied).child===C.project(tree).child
    output("apo",C.cata(combine,copied))
    function history(x)
        x isa Tip && return combine(x)
        tail=x.child
        if tail.layer isa Step
            @assert tail.layer.key=="-" || tail.layer.key in tail.value
            @assert issubset(tail.layer.child.value,tail.value)
        end
        if tail.layer isa Step && tail.layer.key==x.key
            # An immediately repeated row already has a proof in the
            # child's layer. Return the same set without another union.
            push!(events,"F"*x.key)
            return tail.value
        end
        return combine(Step(x.key,tail.value))
    end
    output("histo",C.histo(history,tree))
    function two(i)
        first=expand(i)
        first isa Tip && return Tip()
        second=expand(first.child)
        extra=second isa Tip ? Tip() : Step(second.key,C.More(second.child))
        return Step(first.key,C.Emit(extra))
    end
    output("futu",C.cata(combine,C.futu(two,1)))
    output("chrono",C.histo(history,C.futu(two,1)))
    function paired(x)
        x isa Tip && return (0,combine(x))
        width,keys=x.child
        @assert width>=length(keys)
        # Reuse the auxiliary number of live occurrences. An empty live
        # suffix cannot contain any duplicate or retired proof.
        current=iszero(width) ? Set{String}() : keys
        return (width+Int(x.key!="-"),combine(Step(x.key,current)))
    end
    width,result=C.cata(paired,tree)
    @assert width==count(!=("-"),rows)
    output("zygo",result)
    handle(op)=op isa Expand ? expand(op.i) : combine(op.layer)
    grow(i)=C.liftF(Expand(i))
    fold(x)=C.liftF(Combine(x))
    m=C.FreeTag()
    output("cataM",C.interpret(handle,C.cataM(m,fold,tree)))
    output("anaM",C.cata(combine,C.interpret(handle,C.anaM(m,grow,1))))
    pending=C.hyloM(m,fold,grow,1)
    @assert isempty(events)
    output("hyloM",C.interpret(handle,pending))
end

each_layer(check_layer,ARGS)

# Evaluate the boundary between algebraic failure and actual demand. The
# applicative traversal builds both arguments before calling ap.
struct Fork
    left::Any
    right::Any
end
C.constructorclass(::Type{Fork})=EvidenceTag()
function C.traverse(::C.IsTraversable,tag,f,x::Fork)
    left=f(x.left)
    right=f(x.right)
    return C.ap(C.fmap(a->b->Fork(a,b),left),right)
end
function strict_branch()
    visits=String[]
    function check(x)
        if x isa Fork
            push!(visits,"merge")
            return x.right==0 ? nothing : Some(div(x.left,x.right))
        end
        push!(visits,x.key)
        return Some(parse(Int,x.key))
    end
    # Leaf values with no recursive positions.
    leaf(i)=C.Fix(Leaf(string(i)))
    tree=C.Fix(Fork(C.Fix(Fork(leaf(1),leaf(0))),leaf(2)))
    @assert isnothing(C.cataM(C.MaybeTag(),check,tree))
    @assert visits==["1","0","merge","2"]
    println("strict traversal ",join(visits,","))
end
struct Leaf
    key::String
end
C.constructorclass(::Type{Leaf})=EvidenceTag()
C.traverse(::C.IsTraversable,tag,f,x::Leaf)=C.pure(tag,x)
strict_branch()
