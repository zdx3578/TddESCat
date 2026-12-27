# Convert a paid revision to the logical full-question receipt used by
# the historical replay. Verify it from the original numerical request,
# without importing the production score or the host's alias expansion.
function capture_expected(request)
    (;groups,answers,columns,origins)=request
    n=length(groups)
    width=length(columns)
    width>0 && n==length(answers) && all(c->length(c)==n,columns) &&
        sort(unique(origins))==collect(1:width) || error("Malformed gain question")
    values=zeros(Int,width)
    for i in 1:n, j in 1:i-1
        groups[i]==groups[j] && answers[i]!=answers[j] || continue
        for (k,col) in pairs(columns)
            values[k]+=col[i]!=col[j]
        end
    end
    best=maximum(values)
    definitions=[i for (i,c) in pairs(origins) if values[c]==best]
    best>0 || error("No separating pair")
    (;width,best,definitions,positions=findall(==(best),values))
end

function capture_gain_revision(request,flags,result)
    (;width,best,definitions,positions)=capture_expected(request)
    flags in 0:7 || flags in 12:15 || error("Unknown gain protocol")
    score=flags>=12 ? 11 : flags>=4 ? 10 : 7
    length(result)>score && result[3]==width || error("Incomplete gain receipt")
    flags>=12 && !(result[10] in 0:2) && error("Unknown extension method")
    expected=flags>=4 ? positions : definitions
    result[score]==best && result[score+1:end]==expected ||
        error("Changed gain score or tied definitions")
    vcat(width,2width+2,best,definitions)
end

function capture_gain_transport(request,score,winners)
    (;width,best,definitions)=capture_expected(request)
    best==score && definitions==winners || error("Unjustified gain transport")
    vcat(width,2width+2,score,winners)
end
