# Generators for a pure subproblem. The input consists of observations
# in one closed scope, partitioned by the already known part of the key.
# A result is indexed by *every* original candidate, including aliases.
# A compiled program is a DAG of equality histograms, with a total map
# from the original four signed obligations per definition to its nodes.
#
# Types: ordered readings, histogram expressions, pair counts, gains,
# observed image of readings, observed image of expressions.
BindGlobal("ACGainTypes",[
    [1,0,0],[2,1,0],[3,2,0],[4,3,0],
    [5,1,0],[6,2,0],[1,5,0],[2,6,0],[4,4,5],[3,3,6]
]);
BindGlobal("ACGainRoot",[[1,0,0],[2,1,0],[3,2,0],[4,3,0]]);

# Type alone cannot show that a pullback reinstates the original index.
# Check the two pure maps and the scopes of their binders explicitly.
ACCheckGenerator := function(code)
    local base,binders,stack,i,r,k;
    ACTypeGraph(code,ACGainTypes);
    base:=[]; binders:=[]; stack:=[];
    for i in [1..Length(code)] do
        r:=code[i]; k:=r[1];
        if r[2]<>i-1 then Error("skipped generator dependency"); fi;
        if k<=4 then Add(base,k);
        elif k<=6 then
            if k in binders or Length(base)<>k-4 then Error("bad image domain"); fi;
            Add(binders,k); Add(stack,i);
        elif k<=8 then
            if code[i-1][1]<>k-2 then Error("unbound image"); fi;
        elif IsEmpty(stack) or Remove(stack)<>r[3] or code[r[3]][1]<>k-4 then
            Error("substituted inverse");
        fi;
    od;
    if base<>[1,2,3,4] or not IsEmpty(stack) then Error("incomplete generator"); fi;
end;

# One rewrite schema for a map A -> B. Factor its argument table through
# the observed image, run the map there, pull the result back along the
# saved surjection. Nested maps are allowed. No executable text is emitted.
ACMapFactor := function(code,site)
    local types,domain,range,first,last,i,r,child,stack,ref;
    ACCheckGenerator(code);
    if not site in [2,3] then Error("effectful or unknown map"); fi;
    types:=ACTypeGraph(code,ACGainTypes);
    first:=PositionProperty(code,r->r[1]=site);
    domain:=types[first-1];
    if code[first-1][1] in [7,8] then Error("map already factored"); fi;
    range:=5-domain;
    last:=First([first..Length(code)],i->types[i]=range);
    # Include any existing inner pullback in the body.
    while last<Length(code) and types[last+1]=range do last:=last+1; od;
    child:=[]; ref:=[];
    for i in [1..Length(code)] do
        if i=first then
            stack:=Length(child)+1;
            Add(child,[4+domain,Length(child),0]);
            Add(child,[6+domain,Length(child),0]);
        fi;
        r:=code[i]; ref[i]:=Length(child)+1;
        if r[3]=0 then Add(child,[r[1],Length(child),0]);
        else Add(child,[r[1],Length(child),ref[r[3]]]); fi;
        if i=last then Add(child,[8+domain,Length(child),stack]); fi;
    od;
    ACCheckGenerator(child);
    return child;
end;

# Replay the modifier from the parent's closed work trace. Rank candidate
# insertions by actually repeated row visits. The caller must still verify
# equality and cost on a later, disjoint task before publication.
ACModifyGenerator := function(code,profile)
    local sites,winner,gain,i,site,avoided;
    ACCheckGenerator(code);
    if IsEmpty(profile) or not ForAll(profile,p->Length(p)=5 and ForAll(p,IsPosInt)
        and p[2]>=p[3] and p[4]>=p[5]) then Error("bad closed profile"); fi;
    sites:=[]; winner:=0; gain:=0;
    for i in [2..Length(code)] do
        site:=code[i][1];
        if not site in [2,3] or code[i-1][1] in [7,8] then continue; fi;
        if site=2 then avoided:=Sum(profile,p->4*p[1]*(p[2]-p[3]));
        else avoided:=Sum(profile,p->p[1]*(p[4]-p[5])); fi;
        Add(sites,[i,site,avoided]);
        if avoided>gain then gain:=avoided; winner:=site; fi;
    od;
    if winner=0 then return rec(sites:=sites,site:=0,code:=code); fi;
    return rec(sites:=sites,site:=winner,code:=ACMapFactor(code,winner));
end;

# Densify by first occurrence. Positive dense labels on entry keep the
# array bounded. Never use the coloring of one candidate as another's.
ACGainKey := function(values)
    local labels,ids,next,k;
    labels:=[]; ids:=[]; next:=0;
    for k in values do
        if not IsBound(labels[k]) then next:=next+1; labels[k]:=next; fi;
        Add(ids,labels[k]);
    od;
    return ids;
end;

ACGainImage := function(table)
    local image;
    image:=Set(table);
    return rec(values:=image,projection:=List(table,x->PositionSorted(image,x)));
end;

# The image of the four histogram obligations is known from their
# producers. Construct it before expanding repeated (group) and
# (group,answer) nodes. Order exactly as Set([[1,0],[3,i],[5,0],[7,i]]).
ACGainTermImage := function(width)
    local values,projection,i;
    values:=[[1,0]]; projection:=[];
    for i in [1..width] do
        values[i+1]:=[3,i];
        values[width+2+i]:=[7,i];
        Append(projection,[1,i+1,width+2,width+2+i]);
    od;
    values[width+2]:=[5,0];
    return rec(values:=values,projection:=projection);
end;

# An injective encoding of all three operands, not an authority or a
# digest. Keep at most the last checked immutable definition per service.
# Columns, coefficients, costs and evidence are never cached here.
ACGainDefinition := function(state,key)
    local value,code;
    if not IsPosInt(key) or key>=2*16^30 then Error("oversized gain definition"); fi;
    if IsBound(state.gainKey) and state.gainKey=key then return state.gainCode; fi;
    value:=key; code:=[];
    while value>1 do
        Add(code,[QuoInt(value,256) mod 16,QuoInt(value,16) mod 16,value mod 16]);
        value:=QuoInt(value,4096);
    od;
    if value<>1 then Error("truncated gain definition"); fi;
    code:=Reversed(code);
    ACCheckGenerator(code);
    state.gainCode:=Immutable(code);
    state.gainKey:=key;
    return state.gainCode;
end;

# Read a partition only once when its labels already follow first-use
# order. A foreign labelling still needs the complete image. The check
# also validates every original cell on the fast path.
ACCheckedGainColumns := function(readings,n)
    local table,ordered,col,v,k,canonical;
    table:=[]; ordered:=0;
    for col in readings do
        if Length(col)<>n then Error("incomplete gain column"); fi;
        k:=0; canonical:=true;
        for v in col do
            if not IsPosInt(v) or v>n then Error("out-of-scope gain cell"); fi;
            if v>k then
                if v<>k+1 then canonical:=false; fi;
                k:=v;
            fi;
        od;
        if canonical then
            Add(table,col);
            ordered:=ordered+1;
        else Add(table,ACGainKey(col)); fi;
    od;
    return rec(values:=table,ordered:=ordered);
end;

# Run an ordered slice of the original graph. With no transformation the
# schedule is its complete topological order. The second slice consumes
# exactly the first one's maps, including the original alias projection.
ACGainSlice := function(program,code,ids,maps,table,aliases)
    local i,r,op,j,image;
    for i in ids do
        r:=code[i]; op:=r[1];
        if op=1 then
            # Image along an onto alias map has the very same values.
            if code[i+1][1]<>5 then table:=table{aliases}; fi;
        elif op=2 then
            program.readings:=table;
            if code[i+1][1]<>6 then
                table:=[];
                for j in [1..Length(program.readings)] do
                    Append(table,[[1,0],[3,j],[5,0],[7,j]]);
                od;
            fi;
        elif op=3 then program.terms:=table;
        elif op=4 then program.signs:=[1,-1,-1,1];
        elif op=5 then
            if Length(table)=1 then maps[i]:=rec(values:=table,projection:=aliases);
            elif IsBound(program.ordered) then
                image:=Set(table);
                if Length(table)=Length(image) then
                    # No alias can be lost by keeping this enumeration.
                    maps[i]:=rec(values:=table,projection:=aliases);
                else
                    maps[i]:=rec(values:=image,projection:=List(table,x->PositionSorted(image,x)){aliases});
                fi;
            else
                maps[i]:=ACGainImage(table);
                maps[i].projection:=maps[i].projection{aliases};
            fi;
        elif op=6 then maps[i]:=ACGainTermImage(Length(program.readings));
        elif op in [7,8] then table:=maps[r[2]].values;
        elif op=9 then program.readProjection:=maps[r[3]].projection;
        elif op=10 then program.termProjection:=maps[r[3]].projection;
        fi;
    od;
    return program;
end;

# Called only with a type-checked definition from the current request
# or the release proof. Inputs are checked anew even on a definition hit.
ACInstantiateGain := function(code,group,readings,aliases,answer,schedule...)
    local n,program,columns,plan;
    n:=Length(group);
    if n=0 or IsEmpty(readings) or not ForAll([group,answer],
       v->Length(v)=n and ForAll(v,x->IsInt(x) and x>0 and x<=n)) then
        Error("expected a total bounded categorical table");
    fi;
    if Set(aliases)<>[1..Length(readings)] then Error("missing gain definition"); fi;
    program:=rec(group:=group,answer:=answer,readProjection:=[],termProjection:=[]);
    if IsEmpty(schedule) or schedule[1]=fail then
        if not ForAll(readings,v->Length(v)=n and ForAll(v,x->IsPosInt(x) and x<=n)) then
            Error("incomplete gain readings");
        fi;
        return ACGainSlice(program,code,[1..Length(code)],[],List(readings,ACGainKey),aliases);
    fi;
    plan:=schedule[1];
    if plan.parent<>code then Error("different demand parent"); fi;
    columns:=ACCheckedGainColumns(readings,n);
    program.ordered:=columns.ordered;
    program.maps:=[];
    ACGainSlice(program,code,plan.eager,program.maps,columns.values,aliases);
    program.nodeCount:=plan.fixed+plan.varying*Length(program.readings);
    return program;
end;

ACGenerateGain := function(code,group,readings,aliases,answer)
    ACCheckGenerator(code);
    return ACInstantiateGain(code,group,readings,aliases,answer);
end;

# Mixed radix is injective on this scope. Each histogram contributes
# sum_f binom(f,2) without materializing a list of unordered pairs.
ACGainPairs := function(keys)
    return Sum(Collected(keys),p->QuoInt(p[2]*(p[2]-1),2));
end;

ACRunGain := function(p,algorithm...)
    local radix,base,terms,term,keys,counts,gains,i,multiplicity;
    if IsEmpty(algorithm) then multiplicity:=ACGainPairs; else multiplicity:=algorithm[1]; fi;
    radix:=Length(p.group)+1;
    base:=radix*p.group;
    counts:=[];
    for term in p.terms do
        if term[1]=1 then keys:=p.group;
        elif term[1]=3 then keys:=base+p.readings[term[2]];
        elif term[1]=5 then keys:=base+p.answer;
        elif term[1]=7 then keys:=radix*(base+p.readings[term[2]])+p.answer;
        else Error("unrecognized count projection"); fi;
        Add(counts,multiplicity(keys));
    od;
    gains:=[];
    if IsEmpty(p.termProjection) then
        for i in [1..Length(p.readings)] do Add(gains,p.signs*counts{[4*i-3..4*i]}); od;
    else
        # Pull back by index in place. The proof still exposes the whole
        # ordered surjection, including each repeated signed occurrence.
        terms:=p.termProjection;
        for i in [1..Length(p.readings)] do
            Add(gains,counts[terms[4*i-3]]-counts[terms[4*i-2]]
                      -counts[terms[4*i-1]]+counts[terms[4*i]]);
        od;
    fi;
    if not IsEmpty(p.readProjection) then gains:=gains{p.readProjection}; fi;
    return rec(counts:=counts,gains:=gains);
end;

ACGainReport := function(state,definition,group,readings,aliases,answer,verbose)
    local start,compiled,ended,program,result,header,stats,code;
    start:=NanosecondsSinceEpoch();
    if IsInt(definition) then
        code:=ACGainDefinition(state,definition);
        program:=ACInstantiateGain(code,group,readings,aliases,answer);
    else
        program:=ACGenerateGain(definition,group,readings,aliases,answer);
    fi;
    compiled:=NanosecondsSinceEpoch();
    result:=ACRunGain(program);
    ended:=NanosecondsSinceEpoch();
    header:=[Length(program.readings),Length(program.terms),compiled-start,ended-compiled];
    if not verbose then return Concatenation(header,result.gains); fi;
    # Discovery-only diagnostics. No speculative profiling in live calls.
    stats:=[Length(group),Length(program.readings),Length(Set(program.readings)),
            Length(program.terms),Length(Set(program.terms))];
    return Concatenation(header,result.gains,stats,
        [Length(program.readProjection)],program.readProjection,
        [Length(program.termProjection)],program.termProjection,
        Flat(program.terms),result.counts);
end;

ACPackedGain := function(state,code,group,keys,aliases,answer,verbose)
    if not verbose in [0,1] then
        Error("unknown gain mode");
    fi;
    return ACGainReport(state,code,group,keys,aliases,answer,verbose=1);
end;

ACModifierWire := function(code,profile)
    local edit;
    edit:=ACModifyGenerator(code,profile);
    return Concatenation([edit.site,Length(edit.sites),Length(edit.code)],Flat(edit.sites),Flat(edit.code));
end;

# Load only the two independently accepted sets of numeric profiles.
# Reapply the very same modifier to its own previous output. A missing
# ancestor, malformed record or different generated graph fails closed.
ACReleaseGain := function(payload)
    local lines,code,line,data,columns,edit;
    lines:=SplitString(payload,"","\n");
    if Length(lines)<3 or Int(lines[1])<>Length(lines)-2 then Error("missing method ancestor"); fi;
    code:=ACGainRoot;
    for line in lines{[2..Length(lines)-1]} do
        data:=List(SplitString(line,""," "),Int);
        if not ForAll(data,IsPosInt) or Length(data)<>5*data[1]+1 then Error("unsealed method"); fi;
        columns:=List([1..data[1]],i->data{[5*i-3..5*i+1]});
        edit:=ACModifyGenerator(code,columns);
        if edit.site=0 then Error("no closed improvement"); fi;
        code:=edit.code;
    od;
    if Concatenation([Length(code)],Flat(code))<>List(SplitString(Last(lines),""," "),Int) then
        Error("stale published method");
    fi;
    return code;
end;

BindGlobal("ACPublishedGain",Immutable(ACReleaseGain(StringFile(
    Filename(DirectoriesPackageLibrary("ActionCognition","gap"),"gain.proof")))));

# Evaluate a signed sum of equality histograms on the complete finite
# basis of two-row observations. Each mask identifies the axes read by
# one term. Find the least conjunction whose fibre carries its nonzero
# coefficient. Return fail for a genuinely non-conjunctive expression.
ACPairFibre := function(width,masks,signs)
    local size,domain,bit,values,coefficients,live,positive,negative,
          equal,different,read,i,j,code,predicted,truth,proof,g;
    if not IsPosInt(width) or width>10 or IsEmpty(masks) or
       Length(masks)<>Length(signs) or not ForAll(signs,IsInt) or
       not ForAll(masks,x->IsInt(x) and x>=0 and x<2^width) then
        Error("invalid signed projection");
    fi;
    size:=2^width; domain:=[1..width];
    bit:=function(m,k) return QuoInt(m,2^(k-1)) mod 2; end;
    read:=List(masks,m->Filtered(domain,i->bit(m,i)=1));
    values:=[];
    for i in [0..size-1] do
        g:=0;
        for j in [1..Length(read)] do
            if ForAll(read[j],k->bit(i,k)=1) then g:=g+signs[j]; fi;
        od;
        Add(values,g);
    od;
    coefficients:=Difference(Set(values),[0]);
    if Length(coefficients)<>1 then return fail; fi;
    live:=Positions(values,coefficients[1])-1;
    positive:=Filtered(domain,k->ForAll(live,x->bit(x,k)=1));
    negative:=Filtered(domain,k->ForAll(live,x->bit(x,k)=0));
    predicted:=[];
    for i in [0..size-1] do
        equal:=ForAll(positive,k->bit(i,k)=1);
        different:=ForAll(negative,k->bit(i,k)=0);
        if equal and different then Add(predicted,2); else Add(predicted,1); fi;
    od;
    truth:=List(values,function(x) if x=0 then return 1; else return 2; fi; end);
    if truth<>predicted then return fail; fi;
    # Audit both restriction and restoration, including the zero cells.
    code:=ACGainImage(values);
    proof:=MapOfFinSets(FinSet1(size),code.projection,FinSet1(Length(code.values)));
    if PreCompose(proof,MapOfFinSets(Range(proof),List(code.values,v->truth[Position(values,v)]),FinSet1(2)))<>
       MapOfFinSets(Source(proof),predicted,FinSet1(2)) then Error("inexact pair factor"); fi;
    return Immutable(rec(equal:=positive,different:=negative,weight:=coefficients[1],
                         values:=values,projection:=code.projection));
end;

# Derive the pure subproblem from a fully instantiated parent. A term
# reading the candidate axis has a nonzero binder. Keep the exact sign
# and index of each original occurrence, after the term pullback.
ACGainPairPlan := function(parent)
    local p,terms,plan,common,anchor;
    p:=ACGenerateGain(parent,[1],[[1]],[1],[1]);
    terms:=p.terms;
    if not IsEmpty(p.termProjection) then terms:=terms{p.termProjection}; fi;
    if not ForAll(terms,t->(QuoInt(t[1],2) mod 2=1)=(t[2]<>0)) then return fail; fi;
    plan:=ACPairFibre(3,List(terms,First),p.signs);
    if plan=fail then return fail; fi;
    common:=[1,3];
    anchor:=Intersection(plan.equal,common);
    if Length(anchor)<>1 or Length(Intersection(plan.different,common))<>1 or
       not (2 in plan.equal or 2 in plan.different) then return fail; fi;
    return Immutable(rec(byGroup:=anchor[1]=1,same:=2 in plan.equal,
        weight:=plan.weight,proof:=plan,masks:=List(terms,First),signs:=p.signs));
end;

# A comparison with one previous row costs one test, then at most one
# for each reading. Bound the speculative work by the measured parent
# node count. A refused plan always runs the untouched parent.
ACGainPairScan := function(plan,p)
    local key,other,groups,n,i,cost,k,j,left,right,x,total,score,
          gains,col,width,limit,nodes;
    if plan.byGroup then key:=p.group; other:=p.answer;
    else key:=p.answer; other:=p.group; fi;
    n:=Length(key); groups:=[]; cost:=0; left:=[]; right:=[];
    width:=Length(p.readings);
    if IsBound(p.nodeCount) then nodes:=p.nodeCount; else nodes:=Length(p.terms); fi;
    limit:=QuoInt(n*(nodes-1),width+1);
    for i in [1..n] do
        k:=key[i];
        if not IsBound(groups[k]) then groups[k]:=[i]; continue; fi;
        if cost+Length(groups[k])>limit then
            return rec(gains:=fail,work:=[2,i,cost,Length(left)]);
        fi;
        cost:=cost+Length(groups[k]);
        for j in groups[k] do
            if other[i]<>other[j] then Add(left,i); Add(right,j); fi;
        od;
        Add(groups[k],i);
    od;
    total:=Length(left);
    gains:=[];
    for col in p.readings do
        score:=0;
        for x in [1..total] do
            if col[left[x]]=col[right[x]] then score:=score+1; fi;
        od;
        if not plan.same then score:=total-score; fi;
        Add(gains,plan.weight*score);
    od;
    if not IsEmpty(p.readProjection) then gains:=gains{p.readProjection}; fi;
    return rec(gains:=gains,work:=[1,n,cost,total]);
end;

ACPairProof := function(code)
    local plan;
    plan:=ACGainPairPlan(code);
    if plan=fail then return fail; fi;
    return Concatenation([Length(code)],Flat(code),[Length(plan.signs)],plan.signs,
        plan.masks,plan.proof.values,plan.proof.projection);
end;

# Publication is bound to the actual parent, its inferred action and
# separated cost reviews. A withdrawn proof cannot select a child path.
ACCostGates := function(payload,proof,n)
    local rows,checks;
    rows:=List(SplitString(payload,"","\n"),s->List(SplitString(s,""," "),Int));
    if rows=[[0]] then return fail; fi;
    if Length(rows)<>n+1 or rows[1]<>proof then Error("unbound computation"); fi;
    checks:=rows{[2..n+1]};
    if not ForAll(checks,r->Length(r)=7 and ForAll(r,IsPosInt) and r[2]>r[3]
        and r[4]>r[5] and r[6]<=r[1] and r[7]<2^256) or Length(Set(checks,Last))<>n then
        Error("unverified computation");
    fi;
    return checks;
end;

ACReleasePairs := function(payload,parent)
    if ACCostGates(payload,ACPairProof(parent),3)=fail then return fail; fi;
    return ACGainPairPlan(parent);
end;

BindGlobal("ACPairReceipts",StringFile(Filename(DirectoriesPackageLibrary("ActionCognition","gap"),"pairs.proof")));
BindGlobal("ACPublishedPairs",ACReleasePairs(ACPairReceipts,ACPublishedGain));

# Restrict the inferred expression to the diagonal of its common
# coordinate. Project masks, add coefficients of coincident terms and
# keep the four remaining possibilities (neither, other, read, both).
ACGainResidual := function(pairs)
    local index,terms,j,mask,k;
    if pairs.byGroup then index:=4; else index:=1; fi;
    terms:=[0,0,0,0];
    for j in [1..Length(pairs.masks)] do
        mask:=pairs.masks[j];
        k:=1+QuoInt(mask,index) mod 2+2*(QuoInt(mask,2) mod 2);
        terms[k]:=terms[k]+pairs.signs[j];
    od;
    return terms;
end;

# Sum binomial multiplicities without storing a separate pair per
# label. The keys can be sparse (a product can have quadratic range).
ACGainRunPairs := function(keys)
    local ordered,last,k,seen,total;
    ordered:=ShallowCopy(keys); Sort(ordered);
    last:=0; seen:=0; total:=0;
    for k in ordered do
        if k<>last then last:=k; seen:=0; fi;
        total:=total+seen; seen:=seen+1;
    od;
    return total;
end;

# The dense input can itself be a counterexample to pair expansion.
# Its common key is checked anew, never inferred from an earlier call.
ACGainRestricted := function(plan,p)
    local c,key,other,n,base,score,col,gains;
    if plan.byGroup then key:=p.group; other:=p.answer;
    else key:=p.answer; other:=p.group; fi;
    n:=Length(key);
    # Use the same budget as the pair evaluator. This cut may replace
    # only an inevitably refused search on a verified constant key.
    p.probed:=0;
    if (n-1)*(Length(p.readings)+1)<=2*(p.nodeCount-1) then return fail; fi;
    p.probed:=2;
    if key[1]<>key[n] then return fail; fi;
    p.probed:=n+2;
    if Length(Set(key))<>1 then return fail; fi;
    c:=plan.residual;
    base:=c[1]*QuoInt(n*(n-1),2);
    if c[2]<>0 then base:=base+c[2]*ACGainRunPairs(other); fi;
    gains:=[];
    for col in p.readings do
        score:=base;
        if c[3]<>0 then score:=score+c[3]*ACGainRunPairs(col); fi;
        if c[4]<>0 then score:=score+c[4]*ACGainRunPairs((n+1)*col+other); fi;
        Add(gains,score);
    od;
    p.histograms:=ACDecisionBit(c[2]<>0)+Length(p.readings)*Number(c{[3,4]},x->x<>0);
    return rec(gains:=gains{p.readProjection},work:=[3,n,0,0]);
end;

# Determine the exact producers of a set of read ports. All indices
# belong to an already checked acyclic program. Do not traverse the
# data input when the consumer asks only for the inverse enumeration.
ACGainDemand := function(code,pairs)
    local types,roots,i,need,visit,late,early,bound,fixed,varying,term,
          arity,projection,wire,residual;
    if pairs=fail or ACGainPairPlan(code)<>pairs then return fail; fi;
    types:=ACTypeGraph(code,ACGainTypes);
    roots:=Positions(types,2);
    if Length(roots)<2 or not 5 in types or not 6 in types then return fail; fi;
    # The pair evaluator uses the read table and the pullback to names.
    # For the term image it asks only for the number of distinct nodes.
    need:=[]; projection:=[];
    visit:=function(j)
        if j=0 or j in need then return; fi;
        AddSet(need,j);
        if code[j][1]<>9 then visit(code[j][2]); fi;
        visit(code[j][3]);
    end;
    visit(First(roots));
    for i in [1..Length(code)] do
        if code[i][1]=9 then visit(i); Add(projection,i); fi;
    od;
    early:=need;
    late:=Difference([1..Length(code)],early);
    if IsEmpty(late) or IsEmpty(projection) or
       not ForAll(late,j->types[j] in [2,3,4,6]) then return fail; fi;
    # The binding coordinate is zero for a common producer and positive
    # for a separate producer per read. Deduplicate masks within each
    # fibre. A pair result uses both sides of this indexed coproduct.
    bound:=ACGenerateGain(code,[1],[[1]],[1],[1]).terms;
    fixed:=[]; varying:=[];
    for term in bound do
        if term[2]=0 then AddSet(fixed,term[1]);
        elif term[2]=1 then AddSet(varying,term[1]);
        else return fail; fi;
    od;
    if IsEmpty(varying) or not IsEmpty(Intersection(fixed,varying)) or
       Union(fixed,varying)<>Set(pairs.masks) then return fail; fi;
    arity:=[Length(fixed),Length(varying)];
    residual:=ACGainResidual(pairs);
    wire:=Concatenation(ACPairProof(code),arity,residual,[Length(early)],early,[Length(late)],late);
    return Immutable(rec(parent:=code,eager:=early,deferred:=late,fixed:=arity[1],
                         varying:=arity[2],wire:=wire,byGroup:=pairs.byGroup,residual:=residual));
end;

ACReleaseDemand := function(payload,code,pairs,receipts)
    local plan,parent;
    if pairs=fail then return fail; fi;
    parent:=ACCostGates(receipts,ACPairProof(code),3);
    if parent=fail then return fail; fi;
    plan:=ACGainDemand(code,pairs);
    if plan=fail then return fail; fi;
    if ACCostGates(payload,Concatenation(plan.wire,Flat(parent)),5)=fail then return fail; fi;
    return plan;
end;

BindGlobal("ACPublishedDemand",ACReleaseDemand(StringFile(Filename(DirectoriesPackageLibrary("ActionCognition","gap"),"demand.proof")),ACPublishedGain,ACPublishedPairs,ACPairReceipts));

ACGainSelect := function(group,columns,aliases,answer,options...)
    local p,result,best,winners,work,head,plan,count;
    plan:=ACPublishedDemand;
    # Legacy cost requests expose just the original pair/term counters.
    if options=[true] then plan:=fail; fi;
    p:=ACInstantiateGain(ACPublishedGain,group,columns,aliases,answer,plan);
    work:=[0,0,0,0];
    if plan=fail then count:=Length(p.terms); else count:=p.nodeCount; fi;
    if ACPublishedPairs=fail then result:=ACRunGain(p);
    else
        result:=fail;
        if plan<>fail then result:=ACGainRestricted(plan,p); fi;
        if result=fail then result:=ACGainPairScan(ACPublishedPairs,p); fi;
        work:=result.work;
        if result.gains=fail then
            if plan<>fail then
                ACGainSlice(p,plan.parent,plan.deferred,p.maps,p.readings,aliases);
                if count<>Length(p.terms) then Error("changed fallback image"); fi;
                result:=ACRunGain(p,ACGainRunPairs);
            else result:=ACRunGain(p); fi;
        fi;
    fi;
    best:=Maximum(result.gains);
    winners:=Positions(result.gains,best);
    head:=[Length(p.readings),count,best];
    if options=[true] or options=[2] then Append(head,work); fi;
    if options=[2] then
        if plan=fail then Append(head,[0,0,0,count,0]);
        else
            Append(head,[1,p.ordered,p.probed]);
            if IsBound(p.terms) then Append(head,[count,0]);
            elif IsBound(p.histograms) then Append(head,[0,p.histograms]);
            else Append(head,[0,0]); fi;
        fi;
    fi;
    return Concatenation(head,winners);
end;

# Derive the set of common observations for which a pair can require
# work. Verify the projection against the complete finite basis, including
# situations absent from the data used to propose a rewrite.
ACGainSupport := function(support)
    local projection,projectionMap,cover;
    if IsEmpty(support) then return fail; fi;
    projection:=List(support,i->1+(i-1) mod 2+2*QuoInt(i-1,4));
    projectionMap:=MapOfFinSets(FinSet1(Length(support)),projection,FinSet1(4));
    cover:=ImageEmbedding(projectionMap);
    if PreCompose(CoastrictionToImage(projectionMap),cover)<>projectionMap then
        Error("changed common observation");
    fi;
    return Immutable(rec(support:=support,projection:=projection,active:=Set(AsList(cover))));
end;

# A column matters if its two possible equality bits can give different
# coefficients. The compact state can keep one pending answer per group.
ACGainColumnDemand := function(values)
    local demand;
    if Length(values)<>8 or not ForAll(values,IsInt) then return fail; fi;
    demand:=ACGainSupport(Filtered([1..8],i->values[i]<>values[i-2*(QuoInt(i-1,2) mod 2)]));
    if demand=fail or demand.active<>[2] then return fail; fi;
    return demand;
end;

# To transport all previous scores the *whole* contribution must vanish.
# A contribution constant in the column is insufficient. Infer an ordered
# key and value for a functional-dependency check on the visible inputs.
# The host only knows how to evaluate this closed instruction.
ACGainExtension := function(values)
    local image,readers,key,other,mask;
    if Length(values)<>8 or not ForAll(values,IsInt) then return fail; fi;
    image:=ACGainSupport(Filtered([1..8],i->values[i]<>0));
    if image=fail then return fail; fi;
    readers:=[[false,true,false,true],[false,false,true,true]];
    for key in [1,2] do
        other:=3-key;
        mask:=Filtered([1..4],i->readers[key][i] and not readers[other][i]);
        if mask=image.active then
            return Immutable(rec(key:=key,value:=other,image:=image,
                wire:=Concatenation([key,other,Length(image.support)],image.support,
                                    image.projection,[Length(mask)],mask)));
        fi;
    od;
    return fail;
end;

# Differentiate the released pair-count graph with respect to one
# inserted/removed row. Equal terms on the common projections are paid
# once. Each executable definition still gets its own position on return.
ACGainDifferencePlan := function(code,pairs)
    local weights;
    if pairs=fail or ACGainPairPlan(code)<>pairs or not pairs.byGroup
       or pairs.same or not ForAll(pairs.masks,m->m mod 2=1) then return fail; fi;
    weights:=ACGainResidual(pairs);
    if weights[1]<>-weights[2] or weights[3]<>-weights[4] then return fail; fi;
    return Immutable(rec(parent:=code,common:=weights{[1,2]},column:=weights{[3,4]},
        demand:=ACGainColumnDemand(pairs.proof.values)));
end;

# The two multiplicities used at a node are its whole fibre and its
# subfibre having the current answer. An insertion sees its predecessors.
# A deletion sees only the remaining partners, excluding the removed row.
ACGainChange := function(counts,keys,group,answer,positions,sign,weights)
    local change,i,g,a,bucket,cells,k,node,t,u;
    change:=0;
    for i in positions do
        g:=group[i]; a:=answer[i];
        if keys=fail then
            bucket:=counts; k:=g;
        else
            if not IsBound(counts[g]) then counts[g]:=[]; fi;
            bucket:=counts[g]; k:=keys[i];
        fi;
        if not IsBound(bucket[k]) then bucket[k]:=[0,[]]; fi;
        node:=bucket[k]; cells:=node[2]; t:=node[1]; u:=0;
        if IsBound(cells[a]) then u:=cells[a]; fi;
        if sign=1 then
            change:=change+weights[1]*t+weights[2]*u;
        else
            if u<1 then Error("missing gain source"); fi;
            change:=change-weights[1]*(t-1)-weights[2]*(u-1);
        fi;
        node[1]:=t+sign;
        if u+sign=0 then Unbind(cells[a]); else cells[a]:=u+sign; fi;
        if node[1]=0 then
            Unbind(bucket[k]);
            if keys<>fail and IsEmpty(bucket) then Unbind(counts[g]); fi;
        fi;
    od;
    return change;
end;

BindGlobal("ACGainDifferences",ACGainDifferencePlan(ACPublishedGain,ACPublishedPairs));

# A numeric continuation is available only under the exact live parent.
# The receipt binds its complete signed expression, cost panels and
# projected instruction. Removing that certificate leaves revision
# processing intact but disables all host continuations.
ACReleaseExtension := function(payload,parent,pairs,receipts)
    local costs,program;
    if pairs=fail or parent=fail then return fail; fi;
    costs:=ACCostGates(receipts,ACPairProof(parent.parent),3);
    if costs=fail then return fail; fi;
    program:=ACGainExtension(pairs.proof.values);
    if program=fail then return fail; fi;
    if ACCostGates(payload,Concatenation(ACPairProof(parent.parent),Flat(costs),program.wire),3)=fail then
        return fail;
    fi;
    return program;
end;

BindGlobal("ACPublishedExtension",ACReleaseExtension(StringFile(Filename(
    DirectoriesPackageLibrary("ActionCognition","gap"),"extension.proof")),
    ACGainDifferences,ACPublishedPairs,ACPairReceipts));

# A pending bucket holds original positions, not a guessed value for a
# column. Once its projected answer splits, replay its retained prefix
# exactly once. A materialised bucket can remain live on retraction.
ACGainActiveRows := function(pending,old,size,keep,group,goal,expand)
    local drop,due,promoted,all,i,g,prior,n;
    n:=Length(group); due:=[]; drop:=[]; promoted:=0;
    if size>keep then
        for i in Reversed([keep+1..size]) do
            g:=old.group[i]; prior:=pending[g];
            if prior=fail then
                Add(drop,i);
            else
                if Remove(prior)<>i then Error("changed deferred gain origin"); fi;
                if IsEmpty(prior) then Unbind(pending[g]); fi;
            fi;
        od;
    fi;
    for i in [keep+1..n] do
        g:=group[i];
        if not IsBound(pending[g]) then
            pending[g]:=[i];
        else
            prior:=pending[g];
            if prior=fail then
                Add(due,i);
            elif goal[prior[1]]=goal[i] then
                Add(prior,i);
            else
                if prior[1]<=keep then promoted:=promoted+Number(prior,k->k<=keep); fi;
                Append(due,prior); Add(due,i);
                pending[g]:=fail;
            fi;
        fi;
    od;
    if keep=0 then all:=due;
    elif expand then all:=Filtered([1..n],k->pending[group[k]]=fail);
    else all:=[]; fi;
    return rec(due:=due,drop:=drop,promoted:=promoted,full:=all);
end;

# The caller supplies canonical labels only for the edited suffix, plus
# full values for genuinely new columns. One old column may be carried
# once. A split alias must enter as a new column with a full prefix.
ACGainWindow := function(windows,n,header,links,tail,answers,values,aliases)
    local plan,slot,revision,keep,width,old,size,used,reuse,group,goal,
          base,bins,columns,j,first,last,offset,cell,gains,best,
          winners,added,removed,requested,pending,due,drop,all,active,rows,skipped,restored,omitted,head;
    plan:=ACGainDifferences;
    requested:=Length(header)>=5 and header[5]>=4;
    old:=fail;
    slot:=header[1]; revision:=header[2]; keep:=header[3]; width:=header[4];
    if plan=fail or slot<1 or slot>512 or revision<1 or keep<0 or keep>n or
       width<1 or Length(links)<>width or Length(tail)<>n-keep or
       Length(answers)<>n-keep or Set(aliases)<>[1..width] then
        Error("invalid gain revision");
    fi;
    used:=Filtered(links,k->k<>0); reuse:=Length(used); size:=0;
    if keep>0 then
        if not IsBound(windows[slot]) then Error("missing gain predecessor"); fi;
        old:=windows[slot]; size:=Length(old.group);
        if old.requested<>requested or old.revision+1<>revision or size<keep or Length(Set(used))<>reuse or
           not ForAll(used,k->k>0 and k<=Length(old.columns)) then
            Error("crossed gain predecessor");
        fi;
    elif reuse>0 then Error("absent gain prefix"); fi;
    if Length(values)<>n*width-keep*reuse or
       not ForAll([tail,answers,values],row->ForAll(row,k->k>=1 and k<=n)) then
        Error("invalid gain suffix");
    fi;
    if keep=0 then
        group:=tail; goal:=answers; base:=0; bins:=[];
    else
        bins:=old.bins; base:=old.base;
        if size>keep then
            base:=base+ACGainChange(bins,fail,old.group,old.goal,[keep+1..size],-1,plan.common);
            group:=old.group{[1..keep]}; goal:=old.goal{[1..keep]};
        else group:=old.group; goal:=old.goal; fi;
        Append(group,tail); Append(goal,answers);
    fi;
    due:=[keep+1..n]; drop:=[keep+1..size]; all:=[1..n];
    base:=base+ACGainChange(bins,fail,group,goal,due,1,plan.common);
    skipped:=0; restored:=0; omitted:=0; pending:=fail;
    if requested and plan.demand<>fail then
        if keep>0 then pending:=old.pending;
        elif ForAny(bins,b->Number(b[2])=1) then pending:=[]; fi;
        if pending<>fail then
            active:=ACGainActiveRows(pending,old,size,keep,group,goal,width>reuse);
            due:=active.due; all:=active.full; drop:=active.drop;
            restored:=active.promoted*reuse;
            skipped:=(n-keep-Length(due))*reuse+restored+(n-Length(all))*(width-reuse);
            omitted:=(size-keep-Length(drop))*reuse;
        fi;
    fi;
    columns:=[]; gains:=[]; offset:=0;
    for j in links do
        if j=0 then
            cell:=rec(keys:=[],bins:=[],weight:=0); first:=1; rows:=all;
        else
            cell:=old.columns[j]; first:=keep+1; rows:=due;
            if size>keep then
                cell.weight:=cell.weight+ACGainChange(cell.bins,cell.keys,
                    old.group,old.goal,drop,-1,plan.column);
                cell.keys:=cell.keys{[1..keep]};
            fi;
        fi;
        last:=offset+n-first+1;
        Append(cell.keys,values{[offset+1..last]}); offset:=last;
        if not IsEmpty(rows) then
            cell.weight:=cell.weight+ACGainChange(cell.bins,cell.keys,group,goal,rows,1,plan.column);
        fi;
        Add(columns,cell); Add(gains,base+cell.weight);
    od;
    windows[slot]:=rec(group:=group,goal:=goal,bins:=bins,base:=base,columns:=columns,aliases:=aliases,
                       revision:=revision,requested:=requested,pending:=pending);
    best:=Maximum(gains);
    # The checked aliases cover every column. Only a whole fibre can
    # be maximal. Transfer its column once, then restore all definitions
    # through this request's alias map, never a preceding decision.
    if requested then winners:=Positions(gains,best);
    else winners:=Positions(gains{aliases},best); fi;
    added:=n*(1+width)-keep*(1+reuse); removed:=(size-keep)*(1+reuse);
    head:=[revision,keep,width,reuse,added,removed];
    if requested then Append(head,[skipped,restored,omitted]); fi;
    if Length(header)>=5 and header[5]>=8 then
        if ACPublishedExtension=fail then Add(head,0); else Add(head,ACPublishedExtension.key); fi;
    fi;
    return Concatenation(head,[best],winners);
end;

# Infer the smallest sufficient reader of a finite sequence. The inputs
# describe a pure computation, not syntax positions. A proposed merger
# must survive every later symbol, including symbols absent in this batch.
# Keep a concrete separating pair and letter at each split.
ACGenerateFold := function(outputs, transitions, start)
    local n, alphabet, states, step, ids, first, edits, cols, refined, k,
          i, peer, a, left, right, read, carriers, target, collapse, maps,
          report, terminal, labels, classes, program;
    n:=Length(outputs);
    states:=[1..n];
    if n=0 or not start in states or IsEmpty(transitions) or
       not ForAll(outputs,IsPosInt) or
       not ForAll(transitions,t->Length(t)=n and ForAll(t,x->x in states)) then
        Error("incomplete observation or successor");
    fi;
    alphabet:=[1..Length(transitions)];
    ids:=ACGainImage(outputs).projection;
    edits:=[];
    while true do
        first:=List([1..Maximum(ids)],j->Position(ids,j));
        cols:=List(transitions,t->ids{t});
        refined:=ACGainImage(List(states,j->Concatenation([ids[j]],List(cols,c->c[j])))).projection;
        if refined=ids then break; fi;
        for i in states do
            peer:=first[ids[i]];
            if refined[peer]<>refined[i] then
                a:=First(alphabet,j->cols[j][peer]<>cols[j][i]);
                Add(edits,[peer,i,a,transitions[a][peer],transitions[a][i]]);
            fi;
        od;
        ids:=refined;
    od;
    # Check each square in FinSets. Equality of the observations at
    # the representatives alone would miss later distinguishing words.
    k:=Length(first);
    carriers:=FinSet1(n);
    target:=FinSet1(k);
    collapse:=MapOfFinSets(carriers,ids,target);
    labels:=Set(outputs);
    left:=MapOfFinSets(carriers,List(outputs,x->PositionSorted(labels,x)),FinSet1(Length(labels)));
    read:=outputs{first};
    right:=MapOfFinSets(target,List(read,x->PositionSorted(labels,x)),Range(left));
    if PreCompose(collapse,right)<>left then Error("lost observation"); fi;
    maps:=[];
    for a in alphabet do
        step:=MapOfFinSets(carriers,transitions[a],carriers);
        report:=MapOfFinSets(target,cols[a]{first},target);
        if PreCompose(step,collapse)<>PreCompose(collapse,report) then Error("broken action transfer"); fi;
        Add(maps,AsList(report));
    od;
    classes:=ACGainImage(maps);
    terminal:=List([1..k],j->ForAll(classes.values,c->c[j]=j));
    program:=rec(start:=ids[start], read:=read, successors:=classes.values,
                 letters:=classes.projection, terminal:=terminal);
    return Immutable(rec(program:=program, projection:=ids, splits:=edits, representatives:=first));
end;

# Induce a reader for finite sets of simultaneous obligations. Commuting,
# repeatable observations are required by this particular presentation.
# Context-sensitive computations instead supply their ordered transitions.
ACGenerateSetFold := function(symbols, outputs)
    local supports, steps;
    if not IsPosInt(symbols) or Length(outputs)<>2^symbols then
        Error("incomplete set observations");
    fi;
    supports:=Set(Combinations([1..symbols]));
    steps:=List([1..symbols],a->List(supports,s->PositionSorted(supports,Union(s,[a]))));
    return ACGenerateFold(outputs,steps,PositionSorted(supports,[]));
end;

# Consult the existing finite diagram for every generating support.
# No control, event, permission or timing is part of the residual code.
ACGoalObservation := function()
    local supports,n,values,columns,answer,out,i;
    supports:=Set(Combinations([1..3]));
    n:=Length(supports);
    values:=List(supports,s->Concatenation(s,List([1..3-Length(s)],i->3)));
    columns:=TransposedMat(values);
    answer:=ACObserveGoalStatus(n,List([1..n],i->2),columns);
    out:=List([1..n],i->1);
    for i in [1..answer[1]] do out[answer[3+i]]:=3; od;
    for i in [1..answer[2]] do out[answer[3+answer[1]+i]]:=2; od;
    return out;
end;

ACFoldWire := function(g)
    local p,stops,entry;
    p:=g.program;
    stops:=[];
    for entry in p.terminal do
        if entry then Add(stops,1); else Add(stops,0); fi;
    od;
    return Concatenation([Length(p.read),p.start,Length(p.successors)],
        p.read,p.letters,Flat(p.successors),stops,g.projection);
end;

# Rebuild from the mathematical observation, not from a dispatch trace.
# The external checker binds each digest to all timings, sources, answers
# and disjoint domains. A new task never inherits action eligibility.
ACReleaseGoalFold := function(payload)
    local lines,rows,g;
    lines:=SplitString(payload,"","\n");
    if Length(lines)<>4 then Error("incomplete fold release"); fi;
    rows:=List(lines,s->List(SplitString(s,""," "),Int));
    if not ForAll(rows{[2..4]},x->Length(x)=4 and ForAll(x,IsPosInt) and
            x[2]>x[3] and x[4]<2^256) or Length(Set(List([2..4],i->rows[i][4])))<>3 then
        Error("unverified fold improvement");
    fi;
    g:=ACGenerateSetFold(3,ACGoalObservation());
    if rows[1]<>ACFoldWire(g) then Error("changed observation or program"); fi;
    return g.program;
end;

BindGlobal("ACPublishedGoalFold",ACReleaseGoalFold(StringFile(
    Filename(DirectoriesPackageLibrary("ActionCognition","gap"),"goal.proof"))));

# Generate a classifier for a family of finite point pullbacks. Probe the
# coproduct of all points, not just labels present on a training task.
# Its action is determined on every input by restriction along the reader.
# The column image merges only points that feed exactly the same ports.
ACGenerateSections := function(width,wanted)
    local domain,basis,paths,k,i,image,projection,port,truth,induced;
    if not IsPosInt(width) or IsEmpty(wanted) or not ForAll(wanted,x->x in [1..width]) then
        Error("invalid finite observation");
    fi;
    domain:=[1..width];
    basis:=ACConstructLabelFibres(domain,domain,width,wanted);
    paths:=List(domain,x->[]);
    for k in [1..Length(basis)] do
        for i in basis[k] do Add(paths[i],k); od;
    od;
    image:=ACGainImage(paths);
    projection:=MapOfFinSets(FinSet1(width),image.projection,FinSet1(Length(image.values)));
    for k in [1..Length(basis)] do
        port:=k;
        truth:=MapOfFinSets(Source(projection),
            List(domain,i->Position([false,true],i in basis[port])),FinSet1(2));
        induced:=MapOfFinSets(Range(projection),
            List(image.values,word->Position([false,true],port in word)),FinSet1(2));
        if PreCompose(projection,induced)<>truth then Error("non-natural finite section"); fi;
    od;
    return Immutable(rec(width:=width,ports:=wanted,classes:=image.projection,paths:=image.values));
end;

# A classifier holds no command, binding, answer or claim. Even two
# indistinguishable points keep both source occurrences, in input order.
ACRunSections := function(method,active,labels)
    local result,i,port;
    if Length(active)<>Length(labels) then Error("wrong finite carrier"); fi;
    result:=List(method.ports,x->[]);
    for i in [1..Length(active)] do
        for port in method.paths[method.classes[labels[i]]] do Add(result[port],active[i]); od;
    od;
    return result;
end;

ACSectionWire := function(method)
    local result,word;
    result:=Concatenation([method.width,Length(method.ports)],method.ports,method.classes,[Length(method.paths)]);
    for word in method.paths do Add(result,Length(word)); Append(result,word); od;
    return result;
end;

# The compact file contains no game or answers. Rebuild every method
# from CAP, check the complete wire and require lower costs for each
# independent family and phase. A retired release uses the original CAP
# implementation, including for inputs not covered by a generated method.
ACReleaseSections := function(payload)
    local rows,n,programs,i,wire,program,measures;
    rows:=List(SplitString(payload,"","\n"),s->List(SplitString(s,""," "),Int));
    if rows=[[0]] then return []; fi;
    if IsEmpty(rows) or Length(rows[1])<>1 or not IsPosInt(rows[1][1]) then
        Error("invalid section release");
    fi;
    n:=rows[1][1];
    if Length(rows)<>n+7 then Error("missing section evaluation"); fi;
    programs:=[];
    for i in [2..n+1] do
        wire:=rows[i];
        if Length(wire)<4 or not IsPosInt(wire[2]) or wire[2]+2>=Length(wire) or
            not IsPosInt(wire[1]) or wire[1]>Length(wire) then Error("missing section diagram"); fi;
        program:=ACGenerateSections(wire[1],wire{[3..2+wire[2]]});
        if ACSectionWire(program)<>wire or program in programs then Error("stale section program"); fi;
        Add(programs,program);
    od;
    measures:=rows{[n+2..n+7]};
    if not ForAll(measures,r->Length(r)=7 and ForAll(r,IsPosInt) and r[3]>r[4] and
        r[5]>r[6] and r[7]<2^256) or Length(Set(measures,Last))<>6 then
        Error("unverified section costs");
    fi;
    return Immutable(programs);
end;

BindGlobal("ACPublishedSections",ACReleaseSections(StringFile(Filename(DirectoriesPackageLibrary("ActionCognition","gap"),"sections.proof"))));

InstallGlobalFunction(ACLabelFibres,function(active,labels,width,wanted)
    local method;
    for method in ACPublishedSections do
        if method.width=width and method.ports=wanted then return ACRunSections(method,active,labels); fi;
    od;
    return ACConstructLabelFibres(active,labels,width,wanted);
end);
