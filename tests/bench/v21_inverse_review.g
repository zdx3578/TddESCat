# One finite domain per process. Rows are decimal integers. All arrows are
# the observed FORWARD commands. No execution of an inverse is requested.
if LoadPackage("FinSetsForCAP", false) <> true then
    Error("FinSetsForCAP required");
fi;
SetPrintFormattingStatus("*stdout*", false);

InverseNumbers := function(input)
    local line, values;
    line := ReadLine(input);
    if line = fail then Error("truncated finite model"); fi;
    values := List(SplitString(line, "", " \n\t\r"), Int);
    if fail in values then Error("expected decimal integers"); fi;
    return values;
end;

InverseProjection := function(label, indices)
    local i;
    Print(label);
    for i in indices do Print(" ", i); od;
    Print("\n");
end;

InverseMeet := function(space, first, second)
    local legs, f, g, left, right;
    legs := List([first, second], xs -> MapOfFinSets(FinSet1(Length(xs)), xs, space));
    left := ProjectionInFactorOfFiberProduct(legs, 1);
    right := ProjectionInFactorOfFiberProduct(legs, 2);
    f := PreCompose(left, legs[1]);
    g := PreCompose(right, legs[2]);
    InverseProjection("left", AsList(left));
    InverseProjection("right", AsList(right));
    if f <> g then Error("pullback projections disagree"); fi;
    return Set(AsList(f));
end;

InverseLayers := function(name, space, arrows, scope, goals, count)
    local yes, unseen, depths, layer, d, flags, inLayer, next, key, embedding, members, s, calls;
    yes := MapOfFinSets(space, List([1..count], i -> 2), FinSet1(2));
    depths := List([1..count], i -> -1);
    unseen := ShallowCopy(scope);
    layer := Intersection(goals, scope);
    d := 0;
    calls := 0;
    while Length(layer) > 0 do
        SubtractSet(unseen, layer);
        flags := List([1..count], i -> 1);
        for s in layer do
            depths[s] := d;
            flags[s] := 2;
        od;
        inLayer := MapOfFinSets(space, flags, FinSet1(2));
        next := [];
        for key in [1..Length(arrows)] do
            embedding := EmbeddingOfEqualizer([PreCompose(arrows[key], inLayer), yes]);
            members := Set(AsList(embedding));
            Print("inverse ", d, " ", key);
            InverseProjection("", members);
            UniteSet(next, members);
            calls := calls + 1;
        od;
        layer := Intersection(unseen, next);
        d := d + 1;
    od;
    Print(name, " ", calls);
    for d in depths do Print(" ", d); od;
    Print("\n");
end;

InverseRun := function(input)
    local params, n, space, all, arrows, targets, k, selected, joint, column;
    Print("native ", GAPInfo.Version);
    for k in ["CAP", "FinSetsForCAP", "MonoidalCategories", "CartesianCategories", "Toposes", "ToolsForHomalg"] do
        Print(" ", PackageInfo(k)[1].Version);
    od;
    Print("\n");
    params := InverseNumbers(input);
    if Length(params) <> 3 or Minimum(params) <= 0 then Error("empty domain"); fi;
    n := params[1];
    space := FinSet1(n);
    all := [1..n];
    arrows := [];
    for k in [1..params[2]] do
        column := InverseNumbers(input);
        if Length(column) <> n or Set(column) <> all then Error("not a permutation"); fi;
        Add(arrows, MapOfFinSets(space, column, space));
    od;
    targets := [];
    for k in [1..params[3]] do
        selected := Set(InverseNumbers(input));
        if not IsSubset(all, selected) then Error("foreign target"); fi;
        Add(targets, selected);
    od;
    joint := targets[1];
    for k in [2..Length(targets)] do joint := InverseMeet(space, joint, targets[k]); od;
    Print("joint_ids ", Length(targets)-1);
    for k in joint do Print(" ", k); od;
    Print("\n");
    InverseLayers("joint", space, arrows, all, joint, n);
    for selected in targets do
        InverseLayers("reach", space, arrows, all, selected, n);
        InverseLayers("keep", space, arrows, selected, joint, n);
    od;
end;
InverseRun(InputTextUser());
QUIT;
