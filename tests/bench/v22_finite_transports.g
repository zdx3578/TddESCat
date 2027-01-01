# A residue of an absolute coordinate does not depend on a particular
# admissible origin. Verify the induced permutation and its inverse on
# the image, with every origin in the input range represented.
if LoadPackage("FinSetsForCAP", false) <> true then Error("FinSetsForCAP required"); fi;
SetPrintFormattingStatus("*stdout*", false);
Print("gap ",GAPInfo.Version," CAP ",PackageInfo("CAP")[1].Version,
    " FinSetsForCAP ",PackageInfo("FinSetsForCAP")[1].Version,"\n");

OrbitCheck := function(m, step, lo, hi)
    local full, residues, n, u, v, cell, projection, image, direct, inverse, behind, ahead,
          original, target, p, f, g, x, id;
    if not (m>=2 and 0<step and step<m and lo<=hi) then Error("invalid carrier"); fi;
    n:=m*(hi-lo+1);
    full:=FinSet([0..n-1]);
    residues:=FinSet([0..m-1]);
    cell:=k->lo+QuoInt(k,m)+k mod m;
    u:=k->k-k mod m+(k+step) mod m;
    v:=k->k-k mod m+(k-step) mod m;
    projection:=MapOfFinSets(full,List([0..n-1],k->[k,cell(k) mod m]),residues);
    direct:=MapOfFinSets(full,List([0..n-1],k->[k,u(k)]),full);
    inverse:=MapOfFinSets(full,List([0..n-1],k->[k,v(k)]),full);
    if PreCompose(direct,inverse)<>IdentityMorphism(full) or
       PreCompose(inverse,direct)<>IdentityMorphism(full) then Error("wrong interval permutation"); fi;
    p:=CoastrictionToImage(projection);
    image:=Range(p);
    if PreCompose(p,ImageEmbedding(projection))<>projection or
       Set(List(AsList(full),k->p(k)))<>Set(AsList(image)) then Error("wrong residue image"); fi;
    ahead:=PreCompose(direct,p);
    behind:=PreCompose(inverse,p);
    # Supply both witnesses explicitly. The two factor equations and
    # surjectivity prove existence and uniqueness without enumerating maps.
    f:=MapOfFinSets(image,List(AsList(image),i->[i,(i+step) mod m]),image);
    g:=MapOfFinSets(image,List(AsList(image),i->[i,(i-step) mod m]),image);
    id:=IdentityMorphism(image);
    if PreCompose(p,f)<>ahead or PreCompose(p,g)<>behind
        or PreCompose(f,g)<>id or PreCompose(g,f)<>id then Error("wrong residue action"); fi;
    for x in [0..n-1] do
        original:=cell(x);
        target:=cell(direct(x));
        if not (target-original in [step,step-m]) or
           projection(direct(x))<>(original+step) mod m or
           projection(inverse(x))<>(original-step) mod m then Error("coordinate mismatch"); fi;
    od;
    Print(m," ",step," ",lo," ",hi," ",n,"\n");
end;
