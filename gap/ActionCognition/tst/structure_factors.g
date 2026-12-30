# Directly check the structure proof, independently of the service wire.
ACTestStructureFactors:=function()
    local x,y,order,points;
    x:=ACStructureFactor([[9,9,8,8,9],[-1,2,-1,2,-1]],[4,5,5,4,4],[9,-1]);
    if x.projection<>[1,2,3,4,1] or x.representatives<>[1,2,3,4] or x.factor<>[4,5,5,4] or
       x.index<>1 or x.support<>[1,5] or x.local_value<>4 or x.conflict<>fail or
       x.deletions<>[[1,3],[1,2]] then Error("lost a joint factor or its witnesses"); fi;
    y:=ACStructureFactor([[5,5,4],[9,9,7]],[8,6,-2],[4,7]);
    if y.conflict<>[1,2] or y.factor<>[] or y.local_value<>-2 or y.support<>[3] or
       y.deletions<>[[1,2],[1,2]] then Error("a single answered fibre hid a conflict"); fi;
    x:=ACStructureFactor([[0,0,1],[8,8,9]],[2,2,6],[0,9]);
    if x.index<>0 or x.support<>[] or x.local_value<>fail or x.deletions<>[fail,fail] or
       x.factor<>[2,6] then Error("an unseen tuple was filled"); fi;
    y:=ACStructureFactor([],[-3,-3],[]);
    if y.factor<>[-3] or y.support<>[1,2] or y.local_value<>-3 then Error("lost terminal object"); fi;
    if ACStructureFactor([[]],[],[8]).support<>[] then Error("empty history gained support"); fi;
    points:=[[1,4],[1,3],[2,4],[1,2],[3,4]];
    order:=ACRelationCovers(5,points);
    if order.direct<>[[1,2],[1,3],[2,4],[3,4]] or order.composite<>[[1,4]] then
        Error("lost incomparable predecessors");
    fi;
    order:=ACRelationCovers(4,[[4,2],[3,1],[2,3]]);
    if order.direct<>[[2,3],[3,1],[4,2]] or order.composite<>[[2,1],[4,3]] then
        Error("expanded a sparse generator");
    fi;
    if ACOrderedCovers(0)<>[] or ACOrderedCovers(1)<>[] or ACOrderedCovers(4)<>[[1,2],[2,3],[3,4]] then
        Error("wrong finite successor skeleton");
    fi;
    Print("native structure factors and order covers checked\n");
end;
ACTestStructureFactors();
