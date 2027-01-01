# Input is the observed image of a pair of partial predicates. Codes
# 0 and 1 mean false and true, 2 means unknown. Keep occurrence indices,
# including the distinction between missing left and missing right.
# These tiny diagrams change on every image. Long-lived weak CAP caches
# otherwise rescan unrelated arrows from previous requests. Keep the
# default FinSets category and the member quotient service untouched.
BindGlobal("ACPredicateCategory",CategoryOfFiniteSets());
if IsIdenticalObj(ACPredicateCategory,CapCategory(FinSet([]))) then
    Error("expected a private finite sets category");
fi;
DeactivateCachingOfCategory(ACPredicateCategory);

BindGlobal("ACPredicateRegions",function(codes)
    local points,d,t,arrow,c,y,constant,include,intersection,i,j,x,part,composite,
          cells,monos,answer,check,positions,ys;
    if Length(codes)>9 or not IsSet(codes) or not IsSubset([1..9],codes) then
        Error("invalid predicate image");
    fi;
    points:=[1..Length(codes)];
    d:=FinSet(ACPredicateCategory,points);
    t:=FinSet(ACPredicateCategory,[0,1,2]);
    arrow:=f->MapOfFinSets(d,List(points,i->[i,f(codes[i]-1)]),t);
    c:=arrow(i->QuoInt(i,3));
    y:=arrow(i->i mod 3);
    constant:=List([0..2],v->arrow(i->v));
    include:=function(a,v)
        return EmbeddingOfEqualizer([a,constant[v+1]]);
    end;
    # The equalizer in the first subobject gives their pullback over d.
    intersection:=function(left,b,v)
        local right;
        right:=EmbeddingOfEqualizer([PreCompose(left,b),PreCompose(left,constant[v+1])]);
        return PreCompose(right,left);
    end;
    positions:=m->SortedList(List(AsList(Source(m)),a->m(a)));
    cells:=[];
    ys:=List([0..2],j->include(y,j));
    for i in [0..2] do
        x:=include(c,i);
        for j in [0..2] do
            part:=intersection(x,y,j);
            composite:=intersection(ys[j+1],c,i);
            if positions(part)<>positions(composite) then Error("asymmetric intersection"); fi;
            Add(cells,positions(part));
        od;
    od;
    if SortedList(Concatenation(cells))<>points then Error("non-partition of observations"); fi;
    answer:=[Length(points)];
    for x in cells do Append(answer,[Length(x)]); Append(answer,x); od;
    # Check both inclusions on comparable occurrences only. Use explicit
    # maps between their subobjects and return the full factor or obstruction.
    monos:=List([[4,5],[2,5]],function(ids)
        local support;
        support:=SortedList(Concatenation(cells{ids}));
        return MapOfFinSets(FinSet(ACPredicateCategory,support),List(support,a->[a,a]),d);
    end);
    check:=function(f,g)
        local bad,h,values;
        bad:=Difference(positions(f),positions(g));
        if IsLiftable(f,g)<>(Length(bad)=0) then Error("wrong subobject inclusion"); fi;
        if not IsEmpty(bad) then
            Append(answer,[-Length(bad)]); Append(answer,bad);
            return;
        fi;
        h:=Lift(f,g);
        if PreCompose(h,g)<>f then Error("noncommuting subobject triangle"); fi;
        values:=List(positions(f),a->h(a));
        Append(answer,[Length(values)]); Append(answer,values);
    end;
    check(monos[2],monos[1]);
    check(monos[1],monos[2]);
    return answer;
end);
