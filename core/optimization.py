from ._imports import *

class OptimizationMixin:
    def optimize_layout(self, candidate, seed, hc_steps=100, sa_steps=5000):
        """Независимые HC и SA из одного baseline; локальная трассировка."""
        HC_BELT_BRIDGE = self.HC_BELT_BRIDGE
        HC_NEIGHBORS = self.HC_NEIGHBORS
        HC_REQUIRE_GAP = self.HC_REQUIRE_GAP
        SA_BELT_BRIDGE = self.SA_BELT_BRIDGE
        SA_COOLING = self.SA_COOLING
        SA_PER_TEMP = self.SA_PER_TEMP
        SA_REQUIRE_GAP = self.SA_REQUIRE_GAP
        SA_T_END = self.SA_T_END
        SA_T_START = self.SA_T_START
        buffers_clear = self.buffers_clear
        depots = self.depots
        edges = self.edges
        evaluate = self.evaluate
        geometry = self.geometry
        inside = self.inside
        pack_candidate = self.pack_candidate
        route_with_bridges = self.route_with_bridges
        shape = self.shape
        unpack_candidate = self.unpack_candidate
        validate_network = self.validate_network
        if HC_NEIGHBORS < 1 or SA_PER_TEMP < 1 or not (0 < SA_T_END < SA_T_START) or not (0 < SA_COOLING < 1) or min(hc_steps,sa_steps)<0:
            raise ValueError("Некорректные параметры постоптимизации")
        rng=Random(seed)
        poses, paths, bridges=unpack_candidate(candidate)
        validate_network(poses,paths,[],bridges)
        if not buffers_clear(poses):
            print("Внимание: исходная схема содержит перекрытие буферных зон корпусами. "
                  "HC/SA проверяют полную защиту каждого нового соседа; исходная схема "
                  "может сохраниться, если улучшение не найдено.", flush=True)
        movable=[i for i in range(len(poses)) if i not in depots]
        incident={i:[e for e,(a,b,_) in enumerate(edges) if i in (a,b)] for i in movable}
        # Сохраняем минимальный зазор исходной схемы (1 или 2), включая диагонали.
        bodies={i:shape(i,poses[i])[0] for i in movable}
        gap=2
        for i in movable:
            others=set().union(*(b for j,b in bodies.items() if j!=i))
            if any((x+dx,y+dy) in others for x,y in bodies[i] for dx in range(-2,3) for dy in range(-2,3)):
                gap=1; break
        def bridge_set(lines):
            return {p for p,c in Counter(p for line in lines.values() for p in line).items() if c>1}
        def route(e, ps, blocked):
            a,b,_=edges[e]
            starts=sorted(p for p in shape(a,ps[a])[2]-blocked if inside(p))
            goals={p for p in shape(b,ps[b])[1]-blocked if inside(p)}
            # Один BFS на несколько портов. Для совпадающих портов требуется >=2 клетки.
            rng.shuffle(starts)
            q=deque(starts); parent={p:None for p in starts}
            while q:
                p=q.popleft()
                if p in goals and parent[p] is not None:
                    result=[]
                    while p is not None:
                        result.append(p); p=parent[p]
                    return result[::-1]
                x,y=p
                for v in ((x+1,y),(x-1,y),(x,y+1),(x,y-1)):
                    if inside(v) and v not in blocked and v not in parent:
                        parent[v]=p; q.append(v)
            return None
        def propose(ps, lines, weights, allow_bridges=False, require_gap=True):
            if not movable: return None
            new=list(ps)
            kind=rng.choices(('shift','rotate'),weights=weights)[0]
            i=rng.choice(movable); x,y,r=ps[i]
            moved={i}
            if kind=='shift':
                dx,dy=rng.choice([(1,0),(-1,0),(0,1),(0,-1)])
                new[i]=(x+dx,y+dy,r)
            else:  # rotate
                new[i]=(x,y,(r+rng.choice([1,2,3]))%4)
            new=tuple(new); body=geometry(new)
            if body is None or not buffers_clear(new, body):return None
            if require_gap:
                for i in moved:
                    others=set().union(*(shape(j,new[j])[0] for j in movable if j!=i))
                    if any((x+dx,y+dy) in others for x,y in shape(i,new[i])[0] for dx in range(-gap,gap+1) for dy in range(-gap,gap+1)):return None
            changed=set(e for i in moved for e in incident[i])
            # Если новый корпус перекрывает чужую линию, её также перепрокладываем.
            changed.update(e for e,p in lines.items() if body.intersection(p))
            result={e:p for e,p in lines.items() if e not in changed}
            occupied=set().union(*result.values()) if result else set()
            order=sorted(changed); rng.shuffle(order)
            for e in order:
                p=route(e,new,body|occupied)
                if allow_bridges:
                    a,b,_=edges[e]
                    starts=sorted(shape(a,new[a])[2]); goals=shape(b,new[b])[1]
                    lower=min((abs(x-u)+abs(y-v)+1 for x,y in starts for u,v in goals if (x,y)!=(u,v)),default=2)
                    alternative=route_with_bridges(starts, goals, body, result) if p is None or len(p)>lower else None
                    if alternative is not None and (p is None or len(alternative)<len(p)):
                        p=alternative
                if p is None:return None
                result[e]=p; occupied.update(p)
            try:validate_network(new,result,[],bridge_set(result))
            except AssertionError:return None
            return new,result,evaluate(new,result)[2]
        from time import perf_counter
        start=(poses,paths,evaluate(poses,paths)[2]); stats={}; outputs={}
        for mode in ('HC','SA'):
            rng=Random(seed); current=best=start
            attempted=valid=accepted=iterations=0; begin=perf_counter(); temperature=SA_T_START
            if mode=='HC':
                hc_iteration_candidates = {}
                for _ in range(hc_steps):
                    iterations+=1; neighbor=None
                    for _ in range(HC_NEIGHBORS):
                        attempted+=1; trial=propose(current[0],current[1],(80,20),allow_bridges=HC_BELT_BRIDGE, require_gap=HC_REQUIRE_GAP)
                        if trial is None:continue
                        valid+=1
                        if neighbor is None or trial[2]<neighbor[2]:neighbor=trial
                    if neighbor is None:
                        continue
                    # Сохраняем лучшего валидного соседа даже без улучшения.
                    hc_iteration_candidates[iterations] = pack_candidate(*neighbor)
                    if neighbor[2] < current[2]:
                        current=best=neighbor; accepted+=1
                # Отбор для будущего датасета: лучший и каждый 10-й по номеру итерации.
                selected_iterations = {i for i in hc_iteration_candidates if i % 10 == 0}
                if hc_iteration_candidates:
                    selected_iterations.add(min(hc_iteration_candidates,
                        key=lambda i: hc_iteration_candidates[i]['score']))
                outputs['HC_iteration_candidates'] = hc_iteration_candidates
                outputs['HC_dataset_candidates'] = {
                    i: hc_iteration_candidates[i] for i in sorted(selected_iterations)
                }
            else:
                sa_dataset_candidates = {}
                sa_best_valid = None
                sa_best_number = None
                while attempted<sa_steps and temperature>SA_T_END:
                    weights=(40,30) if temperature>50 else (60,15) if temperature>10 else (85,5)
                    iterations+=1
                    for _ in range(min(SA_PER_TEMP,sa_steps-attempted)):
                        attempted+=1; trial=propose(current[0],current[1],weights,allow_bridges=SA_BELT_BRIDGE, require_gap=SA_REQUIRE_GAP)
                        if trial is None:continue
                        valid+=1; delta=trial[2]-current[2]
                        # Count every valid proposal, even when SA rejects it.
                        if valid % 377 == 0:
                            sa_dataset_candidates[valid] = pack_candidate(*trial)
                        if sa_best_valid is None or trial[2] < sa_best_valid['score']:
                            sa_best_valid = pack_candidate(*trial)
                            sa_best_number = valid
                        z = exp(-max(delta, 0.0)/temperature)
                        if delta<0 or rng.random()<z/(1+z):
                            current=trial; accepted+=1
                            if current[2]<best[2]:best=current
                    temperature*=SA_COOLING
                if sa_best_valid is not None:
                    sa_dataset_candidates[sa_best_number] = sa_best_valid
                outputs['SA_dataset_candidates'] = dict(sorted(sa_dataset_candidates.items()))
            validate_network(best[0],best[1],[],bridge_set(best[1]))
            outputs[mode]=pack_candidate(*best)
            stats[mode]=dict(iterations=iterations,attempts=attempted,valid=valid,accepted=accepted,score=best[2],seconds=perf_counter()-begin)
        return outputs,stats
