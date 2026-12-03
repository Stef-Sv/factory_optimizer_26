"""Experimental SA with predicted score; existing optimizer remains untouched."""
from random import Random
from math import exp, isfinite
from time import perf_counter
from collections import Counter


def optimize_ml(engine, baseline, score, seed, steps=None):
    start, paths, bridges=engine.unpack_candidate(baseline)
    engine.validate_network(start,paths,[],bridges)
    rng=Random(seed); start=tuple(start); current=start; current_score=score(start)
    if not isfinite(current_score): raise ValueError('Nonfinite initial prediction')
    top={}; movable=[i for i in range(len(start)) if i not in engine.depots]
    limit=engine.SA_STEPS if steps is None else steps
    temperature=engine.SA_T_START; attempted=valid=accepted=0; begin=perf_counter()
    while movable and attempted<limit and temperature>engine.SA_T_END:
        weights=(40,30) if temperature>50 else (60,15) if temperature>10 else (85,5)
        for _ in range(min(engine.SA_PER_TEMP,limit-attempted)):
            attempted+=1; kind=rng.choices(('shift','rotate'),weights=weights)[0]
            i=rng.choice(movable); x,y,r=current[i]; new=list(current)
            if kind=='shift':
                dx,dy=rng.choice([(1,0),(-1,0),(0,1),(0,-1)]); new[i]=(x+dx,y+dy,r)
            else: new[i]=(x,y,(r+rng.choice([1,2,3]))%4)
            new=tuple(new); body=engine.geometry(new)
            if body is None or not engine.buffers_clear(new,body): continue
            # Current architecture has no global gap; reject unsupported future changes.
            if engine.SA_REQUIRE_GAP: raise ValueError('SA_REQUIRE_GAP=True not supported in ML mode')
            shapes=[engine.shape(j,p) for j,p in enumerate(new)]
            if any(not any(engine.inside(p) and p not in body for p in shapes[a][2]) or not any(engine.inside(p) and p not in body for p in shapes[b][1]) for a,b,_ in engine.edges): continue
            value=score(new)
            if not isfinite(value): raise ValueError('Nonfinite prediction')
            valid+=1
            if new != start: top[new]=value
            if len(top)>5: del top[max(top,key=top.get)]
            delta=value-current_score; z=exp(-max(delta,0)/temperature)
            if delta<0 or rng.random()<z/(1+z): current,current_score=new,value; accepted+=1
        temperature*=engine.SA_COOLING
    checks=[]
    # The initial PBC layout is a fallback, not an ML-generated improvement.
    for poses,pred in sorted(top.items(),key=lambda x:x[1]):
        routed=engine.negotiated(poses,rounds=80,route_seed=seed,adaptive=True)
        if routed is None:
            checks.append({'predicted':pred,'valid':False}); continue
        lines,_,crossings=routed
        if crossings and not engine.SA_BELT_BRIDGE:
            checks.append({'predicted':pred,'valid':False}); continue
        try: engine.validate_network(poses,lines,[],crossings)
        except AssertionError:
            checks.append({'predicted':pred,'valid':False}); continue
        actual=engine.evaluate(poses,lines)[2]
        improved=bool(isfinite(actual) and actual < baseline['score'])
        checks.append({'predicted':pred,'valid':True,'actual':actual,'improved':improved})
        if not improved:
            continue
        return engine.pack_candidate(poses,lines,actual),dict(attempts=attempted,valid_geometry=valid,accepted=accepted,checks=checks,fallback=False,seconds=perf_counter()-begin)
    return baseline,dict(attempts=attempted,valid_geometry=valid,accepted=accepted,checks=checks,fallback=True,seconds=perf_counter()-begin)
