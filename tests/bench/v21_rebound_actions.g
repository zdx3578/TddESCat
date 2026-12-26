# Find transport programs supported by a second, inverse command relation.
# Input rows are distinct observed (prior slot, current slot, rotation) atoms.
if LoadPackage("FinSetsForCAP",false) <> true then Error("missing FinSetsForCAP"); fi;
SetPrintFormattingStatus("*stdout*",false);

ReboundDiagram := function(xs, ys, turns)
    local n, objects, roles, phase, start, finish, turn, inverse, paths, left,
          right, rev, p, q, support, arrows, projection, selected,
          summary, x, y, product, kernel, quotient, observed;

    n := Length(xs);
    if n=0 or n<>Length(ys) or n<>Length(turns) or n>256 or
       Minimum(Concatenation(xs,ys,turns))<1 or Maximum(Concatenation(xs,ys))>16
       or Maximum(turns)>4 then Error("invalid role transitions"); fi;
    objects := FinSet1(n);
    roles := FinSet1(Maximum(Concatenation(xs,ys)));
    phase := FinSet1(4);
    start := MapOfFinSets(objects,xs,roles);
    finish := MapOfFinSets(objects,ys,roles);
    turn := MapOfFinSets(objects,turns,phase);
    inverse := MapOfFinSets(phase,[1,4,3,2],phase);
    # Image labels are used only within the joint domain. A separately
    # computed rank for a reversed pair need not denote the same pair.
    product := [roles,roles];
    left := UniversalMorphismIntoDirectProduct(product,[start,finish]);
    right := UniversalMorphismIntoDirectProduct(product,[finish,start]);
    support := CoastrictionToImage(left);
    if PreCompose(support,ImageEmbedding(left))<>left then Error("support square"); fi;
    paths := [left,right];
    p := ProjectionInFactorOfFiberProduct(paths,1);
    q := ProjectionInFactorOfFiberProduct(paths,2);
    if PreCompose(p,left)<>PreCompose(q,right) then Error("binding square"); fi;
    rev := EmbeddingOfEqualizer([PreCompose(p,turn),PreCompose(q,PreCompose(turn,inverse))]);
    arrows := PreCompose(rev,p);
    projection := PreCompose(rev,q);
    if PreCompose(arrows,turn)<>PreCompose(projection,PreCompose(turn,inverse)) then
        Error("inverse square");
    fi;
    selected := Set(AsList(ImageEmbedding(arrows)));

    # Group supported programs by role pair. A non-singleton fibre exposes
    # all of its conflicting answers, for subsequent condition discovery.
    observed := PreCompose(ImageEmbedding(arrows),support);
    kernel := [observed,observed];
    x := ProjectionInFactorOfFiberProduct(kernel,1);
    y := ProjectionInFactorOfFiberProduct(kernel,2);
    quotient := ProjectionOntoCoequalizer([x,y]);
    if PreCompose(x,quotient)<>PreCompose(y,quotient) then Error("quotient square"); fi;
    summary := [Length(AsList(p)),Length(AsList(rev)),Length(selected)];
    Append(summary,AsList(support));
    Append(summary,AsList(arrows));
    Append(summary,AsList(projection));
    Append(summary,AsList(ImageEmbedding(arrows)));
    Append(summary,AsList(quotient));
    Print("arrows ",JoinStringsWithSeparator(List(summary,String)," "),"\n");
end;

ReboundMain := function()
    local stream, line, fields, i, data;
    stream := InputTextUser();
    Print("versions ",GAPInfo.Version," ",PackageInfo("CAP")[1].Version," ",
          PackageInfo("FinSetsForCAP")[1].Version,"\n");
    while true do
        line := ReadLine(stream);
        if line=fail then Error("truncated problem"); fi;
        fields := List(SplitString(line,""," \n\t\r"),Int);
        if fields=[0] then break; fi;
        if IsEmpty(fields) or fail in fields or Length(fields) mod 3<>0 then Error("bad relation"); fi;
        data := List([1..3],i->fields{[i,i+3..Length(fields)-3+i]});
        ReboundDiagram(data[1],data[2],data[3]);
    od;
    Print("done\n");
end;
ReboundMain();
QUIT;
