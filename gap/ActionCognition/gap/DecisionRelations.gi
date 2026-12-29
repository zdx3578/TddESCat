# Finite diagrams over the production FinSetsForCAP category. No optional
# compiler overlay, labels of the objects, or permissions enter these maps.
# Values are positive local ordinals. The caller independently restores the
# complete signature, including every unattested generator.
ACDecisionSquares := function(rows)
    local out,row,size,objects,arrows,i,j,k;
    out:=[];
    for row in rows do
        size:=row[1];
        objects:=List(size,FinSet1);
        arrows:=[];
        for k in [1..4] do
            i:=[1,1,2,3][k]; j:=[2,3,4,4][k];
            if Length(row[k+1])<>size[i] or Minimum(row[k+1])<1 or Maximum(row[k+1])>size[j]
            then Error("out-of-domain transport"); fi;
            Add(arrows,MapOfFinSets(objects[i],row[k+1],objects[j]));
        od;
        # The two composites use the same components for every occurrence
        # of an object in the diagram. Return failures as well as successes.
        Append(out,AsList(PreCompose(arrows[1],arrows[3])));
        Append(out,AsList(PreCompose(arrows[2],arrows[4])));
    od;
    return out;
end;

# Compose spans X <- A -> Y and Y <- B -> Z in finite relations. Pull
# back along actual middle values. Materialise only the reachable X,Z
# pairs and keep both occurrence indices before taking the image.
ACDecisionRelation := function(width,x,y,z,w)
    local a,b,m,first,second,p,q,l,r,labels,endpoint,image,n;
    if Length(x)<>Length(y) or Length(z)<>Length(w) or Minimum(x)<1 or Minimum(w)<1
        or Minimum(y)<1 or Minimum(z)<1 or Maximum(y)>width or Maximum(z)>width
        or Maximum(x)>Length(x) or Maximum(w)>Length(w) or width>Length(y)+Length(z)
    then Error("invalid finite relation"); fi;
    a:=FinSet1(Length(x)); b:=FinSet1(Length(w)); m:=FinSet1(width);
    first:=MapOfFinSets(a,y,m); second:=MapOfFinSets(b,z,m);
    p:=ProjectionInFactorOfFiberProduct([first,second],1);
    q:=ProjectionInFactorOfFiberProduct([first,second],2);
    if PreCompose(p,first)<>PreCompose(q,second) then Error("foreign middle object"); fi;
    n:=Cardinality(Source(p));
    if n=0 then return [0]; fi;
    l:=AsList(PreCompose(p,MapOfFinSets(a,x,FinSet1(Maximum(x)))));
    r:=AsList(PreCompose(q,MapOfFinSets(b,w,FinSet1(Maximum(w)))));
    labels:=ACCanonical(List([1..n],i->[l[i],r[i]]));
    endpoint:=MapOfFinSets(Source(p),labels,FinSet1(Maximum(labels)));
    image:=CoastrictionToImage(endpoint);
    if PreCompose(image,ImageEmbedding(endpoint))<>endpoint then Error("invalid relation image"); fi;
    return Concatenation([n],AsList(p),AsList(q),AsList(image));
end;
