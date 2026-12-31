# SPDX-License-Identifier: GPL-2.0-or-later
# Independent oracle: the complete set of Boolean cocones separates the blocks.
if LoadPackage("FinSetsForCAP",false)<>true then Error("FinSetsForCAP unavailable"); fi;
SetPrintFormattingStatus("*stdout*",false);

CheckParallelFamily := function(n, m, maps, subsets, native)
    local allowed, partition, signatures, expected, i, category, base, carrier,
          src, tgt, legs, projection, signatures2, factor, pick, observations, f, value;
    allowed := Filtered(subsets, subset -> ForAll([1..m], k ->
        ForAll(maps, g -> (g[k] in subset) = (maps[1][k] in subset))));
    signatures := List([0..n-1], r -> List(allowed, subset -> r in subset));
    expected := [];
    for i in [1..n] do
        if Position(signatures,signatures[i]) = i then
            Add(expected, Filtered([0..n-1], r -> signatures[r+1] = signatures[i]));
        fi;
    od;
    partition := SKELETAL_FIN_SETS_ExplicitCoequalizer(n,maps);
    if expected <> partition then Error("wrong least partition ",n," ",m," ",maps); fi;
    if not native then return 0; fi;
    observations := 0;
    for base in [0,1] do
        category := [FinSet,FinSet1][base+1];
        src := category(m);
        carrier := category(n);
        tgt := category(2);
        legs := List(maps, g -> MapOfFinSets(src,g+base,carrier));
        projection := ProjectionOntoCoequalizer(legs);
        if Cardinality(Range(projection)) <> Length(expected) or
            not ForAll(legs,h -> PreCompose(h,projection)=PreCompose(legs[1],projection)) then
            Error("wrong cardinality or arrow equation ",maps);
        fi;
        signatures2 := List([0..n-1],r -> PositionProperty(expected,b -> r in b) - 1 + base);
        if AsList(projection) <> signatures2 then Error("wrong order ",maps); fi;
        for pick in allowed do
            value := List([0..n-1], r -> Position([false,true],r in pick)-1+base);
            f := MapOfFinSets(carrier,value,tgt);
            factor := UniversalMorphismFromCoequalizer(legs,f);
            if Source(factor)<>Range(projection) or Range(factor)<>tgt or PreCompose(projection,factor)<>f or
               AsList(factor)<>List(expected,b -> Position([false,true],b[1] in pick)-1+base) then
                Error("wrong induced arrow ",maps," ",pick);
            fi;
            observations := observations + 1;
        od;
    od;
    return observations;
end;

CheckAllArrows := function()
    local n, m, k, subsets, maps, D, native, calls, total, factors, start, large, partition, other;
    start := Runtime();
    total := 0;
    calls := 0;
    factors := 0;
    for n in [0..4] do
        subsets := Combinations([0..n-1]);
        for m in [0..3] do
            maps := Tuples([0..n-1],m);
            for k in [2,3] do
                native := n<=3 and m<=2;
                for D in IteratorOfTuples(maps,k) do
                    factors := factors + CheckParallelFamily(n,m,D,subsets,native);
                    total := total + 1;
                    if native then calls := calls + 2; fi;
                od;
            od;
        od;
        Print("through n=",n," families=",total," native=",calls," induced=",factors," ms=",Runtime()-start,"\n");
    od;
    large := 100000;
    partition := SKELETAL_FIN_SETS_ExplicitCoequalizer(large,[[0..large-2],[1..large-1]]);
    if partition <> [[0..large-1]] then Error("long chain"); fi;
    other := SKELETAL_FIN_SETS_ExplicitCoequalizer(large,[[0..large-1],[0..large-1]]);
    if Length(other)<>large or not ForAll([1..large], i->other[i]=[i-1]) then Error("identity"); fi;
    Print("chain and identity ",large," OK\n");
end;
CheckAllArrows();
QUIT_GAP(0);
