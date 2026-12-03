from ._imports import *

class RoutingMixin:
    def validate_network(self, poses,paths,poles,bridges):
        BELT_RATE = self.BELT_RATE
        depots = self.depots
        edges = self.edges
        geometry = self.geometry
        inside = self.inside
        shape = self.shape
        assert set(paths)==set(range(len(edges)))
        assert len(depots)<=23 and all(sum(a==i for a,b,f in edges)==1 for i in depots)
        inputs = Counter(b for a,b,f in edges)
        outputs = Counter(a for a,b,f in edges)
        for i,pose in enumerate(poses):
            _,inp,out = shape(i,pose)
            assert inputs[i]<=len(inp) and outputs[i]<=len(out)
        bodies=geometry(poses)
        assert bodies is not None
        use={}
        for e,path in paths.items():
            i,j,f=edges[e]
            assert len(path)>=2 and 0<f<=BELT_RATE and path[0] in shape(i,poses[i])[2] and path[-1] in shape(j,poses[j])[1]
            assert len(set(path))==len(path) and not bodies.intersection(path) and all(map(inside,path))
            assert all(abs(x-a)+abs(y-b)==1 for (x,y),(a,b) in zip(path,path[1:]))
            for k,p in enumerate(path):
                axis=0
                if 0<k<len(path)-1:
                    a,b=path[k-1],path[k+1]
                    axis=1 if a[1]==b[1] else 2 if a[0]==b[0] else 0
                use.setdefault(p,[]).append(axis)
        assert {p for p,v in use.items() if len(v)>1}==bridges
        assert all(sorted(use[p])==[1,2] for p in bridges)

    def negotiated(self, poses, rounds=80, route_seed=None, fixed_paths=None, adaptive=False):
        """Перепрокладывать конфликтующие линии с накоплением штрафа за перегруженные клетки."""
        H = self.H
        W = self.W
        edges = self.edges
        geometry = self.geometry
        inside = self.inside
        shape = self.shape
        validate_network = self.validate_network
        body=geometry(poses)
        route_rng = Random(route_seed)
        poles=[]
        if body is None: return None
        fixed_paths = {} if fixed_paths is None else dict(fixed_paths)
        # Внутренние связи шаблона фиксированы; внешние линии их не пересекают.
        fixed_cells = set().union(*fixed_paths.values()) if fixed_paths else set()
        if body & fixed_cells: return None
        blocked=body | fixed_cells
        edge_ids=[e for e in range(len(edges)) if e not in fixed_paths]
        if not edge_ids:
            validate_network(poses, fixed_paths, poles, set())
            return fixed_paths, poles, set()
        n=W*H
        def cell_id(p):
            return (p[1]-1)*W+p[0]-1
        # Два направления в каждой клетке. Их независимое использование даёт прямой мост.
        starts=[];ends=[]
        for e in edge_ids:
            i,j,_=edges[e]
            sides=[shape(i,poses[i])[2],shape(j,poses[j])[1]]
            for side,store in zip(sides,(starts,ends)):
                ids=[cell_id(p) for p in sorted(side-blocked) if inside(p)]
                if not ids: return None
                store.append(np.array(ids))
        neighbor=[]
        for y in range(1,H+1):
            for x in range(1,W+1):
                if (x,y) in blocked:continue
                k=cell_id((x,y))
                neighbor.append((k,k+n))
                if x<W and (x+1,y) not in blocked:neighbor.append((k,k+1))
                if y<H and (x,y+1) not in blocked:neighbor.append((k+n,k+n+W))
        a,b=np.array(neighbor).T
        graph=csr_matrix((np.ones(2*len(a)),(np.r_[a,b],np.r_[b,a])),shape=(2*n,2*n))
        targets=graph.indices
        origins=np.repeat(np.arange(2*n),np.diff(graph.indptr))
        loads=np.zeros(2*n); history=np.zeros(2*n)
        resources={};paths={}
        def find_route(e,cost):
            graph.data[:]=(cost[targets]+cost[origins])*0.5
            src=starts[e];dst=ends[e]
            # Клемма занимает обе оси. Учитываем занятость каждой даже на прямом участке.
            # Добавить стоимость обеих осей начальной клеммы к каждому источнику.
            source_nodes=np.r_[src,src+n]
            penalties=cost[(source_nodes+n)%(2*n)]
            goals=np.r_[dst,dst+n]
            from scipy.sparse import vstack, hstack
            source_row=csr_matrix((penalties,(np.zeros(len(source_nodes),dtype=int),source_nodes)),shape=(1,2*n))
            augmented=hstack((vstack((graph,source_row),format="csr"),csr_matrix((2*n+1,1))),format="csr")
            distances,parent=dijkstra(augmented,indices=2*n,directed=True,return_predecessors=True)
            end=int(goals[np.argmin(distances[goals]+cost[(goals+n)%(2*n)])])
            if not np.isfinite(distances[end]):return None
            chain=[]
            while end>=0 and end!=2*n:
                chain.append(end);end=parent[end]
            chain.reverse()
            if chain[0]%n==chain[-1]%n:
                all_dist,all_parent=dijkstra(graph,indices=source_nodes,return_predecessors=True)
                scores=all_dist[:,goals]+penalties[:,None]+cost[(goals+n)%(2*n)][None,:]
                scores[(source_nodes[:,None]%n)==(goals[None,:]%n)]=np.inf
                if not np.isfinite(scores).any():return None
                si,gi=np.unravel_index(np.argmin(scores),scores.shape)
                end=int(goals[gi]);chain=[]
                while end>=0:
                    chain.append(end);end=all_parent[si,end]
                chain.reverse()
            cells=list(dict.fromkeys(k%n for k in chain))
            path=[(int(k%W+1),int(k//W+1)) for k in cells]
            if any(abs(x-u)+abs(y-v)!=1 for (x,y),(u,v) in zip(path,path[1:])):return None
            used=np.unique(chain+[cells[0],cells[0]+n,cells[-1],cells[-1]+n])
            return path,used
        order=list(range(len(edge_ids)))
        best=None
        for epoch in range(rounds):
            route_rng.shuffle(order)
            for e in order:
                if e in resources:
                    old=resources[e]
                    if not np.any(loads[old]>1) and not (adaptive and epoch%10==9 and route_rng.random()<0.20):continue
                    loads[old]-=1
                result=find_route(e,1+history+(8+epoch)*loads)
                if result is None:return None
                path,used=result
                resources[e]=used;loads[used]+=1;paths[e]=path
            clashes=loads>1
            if epoch%20==0: print("Итерация",epoch,"конфликтных ресурсов",int(clashes.sum()),flush=True)
            if not clashes.any():
                bridges={(k%W+1,k//W+1) for k in range(n) if loads[k] and loads[k+n]
                         and sum((k%W+1,k//W+1) in p for p in paths.values())>1}
                all_paths = {**fixed_paths, **{edge_ids[e]:p for e,p in paths.items()}}
                validate_network(poses,all_paths,poles,bridges)
                return all_paths,poles,bridges
            count=int(clashes.sum())
            if count<=5 and (best is None or count<best[0]):
                best=(count,dict(paths),dict(resources),loads.copy())
            if adaptive:
                history *= 0.96
            history[clashes]+=(3 if adaptive else 2)*(loads[clashes]-1)
        if best is None:return None
        count,base_paths,base_resources,base_loads=best
        bad={e for e,u in base_resources.items() if np.any(base_loads[u]>1)}
        conflict_cells=np.flatnonzero(base_loads>1)%n
        cx=conflict_cells%W;cy=conflict_cells//W
        def proximity(e):
            cells=base_resources[e]%n
            return int(np.min(abs(cells[:,None]%W-cx)+abs(cells[:,None]//W-cy)))
        nearby=sorted(set(base_resources)-bad,key=lambda e:(proximity(e),e))
        print("LRR: conflicts",count,"routes",len(bad),flush=True)
        for extra in (0,2,4,8,12):
            selected=sorted(bad | set(nearby[:extra]))
            for trial in range(8):
                order=selected.copy()
                if trial:route_rng.shuffle(order)
                trial_paths={e:p for e,p in base_paths.items() if e not in selected}
                trial_loads=base_loads.copy()
                for e in selected:trial_loads[base_resources[e]]-=1
                for e in order:
                    result=find_route(e,1+1e7*trial_loads)
                    if result is None:break
                    path,used=result
                    if np.any(trial_loads[used]):break
                    trial_paths[e]=path;trial_loads[used]+=1
                else:
                    all_paths={**fixed_paths,**{edge_ids[e]:p for e,p in trial_paths.items()}}
                    counts=Counter(p for path in all_paths.values() for p in path)
                    bridges={p for p,v in counts.items() if v>1}
                    try:validate_network(poses,all_paths,poles,bridges)
                    except AssertionError:continue
                    print("LRR SUCCESS",extra,trial,flush=True)
                    return all_paths,poles,bridges
        return None

    def route_with_bridges(self, starts, goals, body, lines):
        """Multi-source BFS with incoming direction; bridges only on straight interiors."""
        inside = self.inside
        use = {}
        for path in lines.values():
            for k, p in enumerate(path):
                axis = 0
                if 0 < k < len(path)-1:
                    a,b = path[k-1],path[k+1]
                    axis = 1 if a[1]==b[1] else 2 if a[0]==b[0] else 0
                use.setdefault(p, []).append(axis)
        crossing = {p: 3-v[0] for p,v in use.items() if len(v)==1 and v[0] in (1,2)}
        blocked = body | (set(use)-set(crossing))
        starts = [p for p in starts if inside(p) and p not in body and p not in use]
        goals = {p for p in goals if inside(p) and p not in body and p not in use}
        directions = ((1,0),(-1,0),(0,1),(0,-1))
        q = deque((p,-1) for p in starts)
        parent = {state:None for state in q}
        while q:
            state=q.popleft(); p,d=state
            if d!=-1 and p in goals:
                path=[]; cur=state
                while cur is not None:
                    path.append(cur[0]); cur=parent[cur]
                path.reverse()
                if len(path)>=2 and len(set(path))==len(path):
                    return path
            for nd,(dx,dy) in enumerate(directions):
                if d!=-1 and nd==(d^1): continue
                if p in crossing and nd!=d: continue
                v=(p[0]+dx,p[1]+dy)
                if not inside(v) or v in blocked: continue
                axis=1 if nd<2 else 2
                if v in crossing and crossing[v]!=axis: continue
                nxt=(v,nd)
                if nxt not in parent:
                    parent[nxt]=state; q.append(nxt)
        return None

    def buffers_clear(self, poses, body=None):
        """HC/SA: корпуса не должны занимать клетки входных и выходных зон."""
        geometry = self.geometry
        shape = self.shape
        if body is None:
            body = geometry(poses)
        if body is None:
            return False
        return all(not (body & (inp | out))
                   for i, pose in enumerate(poses)
                   for _, inp, out in (shape(i, pose),))
