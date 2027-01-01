# Run from the repository root, in addition to the regular package suite.
SetPackagePath("ActionCognition",Filename(DirectoryCurrent(),"gap/ActionCognition/"));
if LoadPackage("ActionCognition",false)<>true then Error("missing ActionCognition"); fi;
ReadPackage("ActionCognition","tst/predicate_regions.g");
# Reconstruct the same proof from fresh input lists in a different order.
# The full partition, negative witnesses and both lift maps are checked again.
ACCheckedRegionCache:=function()
    local images,forward,i,codes,item,first,second;
    images:=Combinations([1..9]);
    first:=Runtime();
    forward:=List(images,ACPredicateRegions);
    first:=Runtime()-first;
    second:=Runtime();
    for i in Reversed([1..Length(images)]) do
        codes:=ShallowCopy(images[i]);
        item:=ACPredicateRegions(codes);
        if not IsIdenticalObj(item,forward[i]) or IsMutable(item) then
            Error("mutable or unshared proof table");
        fi;
    od;
    second:=Runtime()-second;
    if Length(Set(forward))<>Length(images) then Error("alias between distinct images"); fi;
    Print("images ",Length(images)," first_ms ",first," repeat_ms ",second,"\n");
end;
ACCheckedRegionCache();
ACTestPredicateImages(Combinations([1..9]));
QUIT_GAP(0);
