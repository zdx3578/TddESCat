# Loaded only for a declared construction task. Each application has
# already verified the immutable package overlay and the common worker.
ACPurePath := function(cat,first,second)
    return PreCompose(cat,first,second);
end;

ACPrepareConstructions := function(state,names,compiled)
    local value,text,start,payload,context;
    if IsBound(state.constructions) then Error("construction task already open"); fi;
    context:=rec(lazy:=LazyCategory(SkeletalFinSets1:primitive_operations:=true),compiled:=fail);
    start:=NanosecondsSinceEpoch();
    if compiled then
        context.compiled:=CapJitCompiledFunction(ACPurePath,SkeletalFinSets1,
            ["category","morphism","morphism"],"morphism");
    fi;
    payload:=[NanosecondsSinceEpoch()-start];
    for value in Concatenation(List(names,name->GAPInfo.PackagesLoaded.(LowercaseString(name))[2]),
                               [ACPurePath,context.compiled]) do
        if IsString(value) then text:=value; else text:=String(value); fi;
        Add(payload,Length(text)); Append(payload,List(text,IntChar));
    od;
    state.constructions:=context;
    return payload;
end;

# X --f--> Y, X --u--> X', Y --v--> Y', X' --g--> Y'.
# The same question applies at the level of a method or its product.
ACSquare := function(wire)
    local sizes,objects,edges,i,j,k;
    sizes:=wire[1]; objects:=List(sizes,FinSet1); edges:=[];
    for k in [1..4] do
        i:=[1,1,2,3][k]; j:=[2,3,4,4][k];
        if Length(wire[k+1])<>sizes[i] or Minimum(wire[k+1])<1 or Maximum(wire[k+1])>sizes[j]
        then Error("out-of-domain square morphism"); fi;
        Add(edges,MapOfFinSets(objects[i],wire[k+1],objects[j]));
    od;
    return edges;
end;

ACSquareBatch := function(context,wire,mode)
    local maps,k,edges,paths,layer,x,y,common,left,right,witness,used,compared,
          start,elapsed,before,after,images,iso,calls;
    if not mode in [0,1,2] or (mode=2 and context.compiled=fail) then Error("unavailable composition"); fi;
    maps:=List(wire,ACSquare);
    layer:=context.lazy; paths:=[];
    before:=0; after:=0; start:=NanosecondsSinceEpoch();
    if mode=1 then
        for edges in maps do
            Add(paths,[PreCompose(edges[1]/layer,edges[3]/layer),
                       PreCompose(edges[2]/layer,edges[4]/layer)]);
        od;
        before:=Sum(paths,p->Number(p,HasEvaluatedCell));
    fi;
    witness:=[]; compared:=[]; used:=0; calls:=0;
    for k in [1..Length(maps)] do
        edges:=maps[k];
        if mode=1 then
            left:=EvaluatedCell(paths[k][1]); right:=EvaluatedCell(paths[k][2]);
        elif mode=0 then
            left:=ACPurePath(SkeletalFinSets1,edges[1],edges[3]);
            right:=ACPurePath(SkeletalFinSets1,edges[2],edges[4]);
        else
            left:=context.compiled(SkeletalFinSets1,edges[1],edges[3]);
            right:=context.compiled(SkeletalFinSets1,edges[2],edges[4]);
        fi;
        calls:=calls+2;
        if not IsEmpty(witness) then continue; fi;
        used:=k;
        x:=AsList(left); y:=AsList(right);
        images:=List([edges[2],edges[3]],e->Cardinality(Source(Subobject(e))));
        iso:=List([edges[2],edges[3]],e->Position([false,true],IsIsomorphism(e))-1);
        Add(compared,Concatenation(images,iso,[Length(x)],x,y));
        common:=PositionProperty([1..Length(x)],i->x[i]<>y[i]);
        if common<>fail then
            witness:=[k,common,x[common],y[common]];
            if mode=1 then break; fi;
        fi;
    od;
    if mode=1 then after:=Sum(paths,p->Number(p,HasEvaluatedCell)); fi;
    elapsed:=NanosecondsSinceEpoch()-start;
    return Concatenation([used,calls,before,after,elapsed,Length(witness)],witness,Flat(compared));
end;

# Zero denotes an unmeasured answer. No value is assigned on a hole.
# Pull the two local maps back along the overlap before joining them.
ACGlue := function(left,right)
    local n,world,r,domains,inclusions,values,joint,overlap,cover,mask,restrictions,
          conflicts,i,shared,result,images,k;
    n:=Length(left);
    if n<>Length(right) or Minimum(left)<0 or Minimum(right)<0 then Error("invalid partial observation"); fi;
    world:=FinSet1(n); r:=FinSet1(Maximum(1,Maximum(left),Maximum(right)));
    domains:=List([left,right],xs->PositionsProperty(xs,x->x>0));
    inclusions:=List(domains,xs->MapOfFinSets(FinSet1(Length(xs)),xs,world));
    values:=List([1,2],k->MapOfFinSets(Source(inclusions[k]),[left,right][k]{domains[k]},r));
    overlap:=EmbeddingOfIntersectionSubobject(inclusions[1],inclusions[2]);
    cover:=EmbeddingOfUnionSubobject(inclusions[1],inclusions[2]);
    mask:=AsList(ClassifyingMorphismOfSubobject(cover));
    restrictions:=List([1,2],k->PreCompose(Lift(overlap,inclusions[k]),values[k]));
    shared:=AsList(overlap);
    conflicts:=Filtered([1..Length(shared)],i->AsList(restrictions[1])[i]<>AsList(restrictions[2])[i]);
    images:=AsList(cover);
    result:=List([1..n],i->0);
    for i in images do
        if left[i]=0 then result[i]:=right[i];
        elif right[i]=0 or left[i]=right[i] then result[i]:=left[i]; fi;
    od;
    if IsEmpty(conflicts) then
        joint:=MapOfFinSets(Source(cover),result{images},r);
        for k in [1,2] do
            if PreCompose(Lift(inclusions[k],cover),joint)<>values[k] then Error("invalid gluing"); fi;
        od;
    fi;
    return Concatenation([Length(shared),Length(images),Length(conflicts)],Set(shared),Set(images),
                         Set(shared{conflicts}),mask,result);
end;
