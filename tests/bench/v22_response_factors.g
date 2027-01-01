# One member for each distinct set of (binary input, exact output)
# observations. Test existence and recover the full observed output.
if LoadPackage("FinSetsForCAP", false) <> true then Error("FinSetsForCAP required"); fi;
SetPrintFormattingStatus("*stdout*", false);
Print("gap ",GAPInfo.Version," CAP ",PackageInfo("CAP")[1].Version,
    " FinSetsForCAP ",PackageInfo("FinSetsForCAP")[1].Version,"\n");

ResponseFactor := function(d, rows, values)
    local target, projection, p, f;
    target:=FinSet(Set(values));
    projection:=MapOfFinSets(d,List([1..Length(values)],i->[i,values[i]]),target);
    p:=CoastrictionToImage(projection);
    if PreCompose(p, ImageEmbedding(projection))<>projection then Error("wrong image"); fi;
    if not IsColiftable(p,rows) then return 0; fi;
    f:=Colift(p,rows);
    if PreCompose(p,f)<>rows or Set(List(AsList(d),i->p(i)))<>Set(AsList(Range(p))) then
        Error("not a unique response on the image");
    fi;
    return 1;
end;

ResponseCheck := function(id, signatures)
    local rows,indices,src,tgt,charge,fixed,read,full,labels,i,pair,u,v,required,us,vs,
        left,right,palette,edges,j,out,chosen,k,byClass;
    rows:=Concatenation(List([1..Length(signatures)],i->List(signatures[i],s->[i,s[1],s[2]])));
    indices:=[1..Length(rows)];
    src:=FinSet(indices);
    palette:=Set(List(rows,r->r[3]));
    tgt:=FinSet(palette);
    charge:=MapOfFinSets(src,List(indices,i->[i,rows[i][3]]),tgt);
    fixed:=ResponseFactor(src,charge,List(rows,r->r[1]));
    read:=ResponseFactor(src,charge,List(rows,r->r[2]));
    full:=ResponseFactor(src,charge,List(rows,r->2*r[1]+r[2]));
    if full=0 then
        Print(id," ",fixed," ",read," 0 -1\n");
        return;
    fi;
    required:=[];
    us:=[];
    vs:=[];
    for pair in signatures do
        if Length(pair)=2 then
            if pair[1][1]<>0 or pair[2][1]<>1 then Error("unsorted response"); fi;
            AddSet(required,[pair[1][2],pair[2][2]]);
        elif pair[1][1]=0 then AddSet(us,pair[1][2]);
        else AddSet(vs,pair[1][2]); fi;
    od;
    left:=Difference(us,List(required,z->z[1]));
    right:=Difference(vs,List(required,z->z[2]));
    edges:=ShallowCopy(required);
    for i in [1..Maximum(Length(left),Length(right))] do
        u:=palette[1]; v:=palette[1];
        if i<=Length(left) then u:=left[i]; fi;
        if i<=Length(right) then v:=right[i]; fi;
        Add(edges,[u,v]);
    od;
    labels:=[];
    for pair in signatures do
        chosen:=PositionProperty(edges,e->ForAll(pair,z->e[z[1]+1]=z[2]));
        if chosen=fail then Error("unassigned class"); fi;
        Add(labels,chosen);
    od;
    if Set(labels)<>[1..Length(edges)] then Error("redundant class"); fi;
    out:=[];
    for j in indices do
        k:=labels[rows[j][1]];
        if edges[k][1+rows[j][2]]<>charge(j) then Error("wrong observed color"); fi;
        Add(out,2*k+rows[j][2]);
    od;
    byClass:=ResponseFactor(src,charge,out);
    if byClass<>1 then Error("class and read do not determine response"); fi;
    Print(id," ",fixed," ",read," ",full," ",Length(edges),"\n");
end;
