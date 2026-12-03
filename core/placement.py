from ._imports import *

class PlacementMixin:
    def distance_maps(self, blocked, sources):
        """Расстояния от каждого выходного буфера по свободным клеткам."""
        H = self.H
        W = self.W
        inside = self.inside
        grid = np.arange(H*W).reshape(H,W)
        free = ~blocked
        horizontal = free[:,1:] & free[:,:-1]
        vertical = free[1:] & free[:-1]
        a = np.r_[grid[:,:-1][horizontal], grid[:-1][vertical]]
        b = np.r_[grid[:,1:][horizontal], grid[1:][vertical]]
        graph = csr_matrix((np.ones(2*len(a)), (np.r_[a,b], np.r_[b,a])), shape=(H*W,H*W))
        maps = []
        for ports in sources:
            starts = [(y-1)*W+x-1 for x,y in ports if inside((x,y)) and free[y-1,x-1]]
            if not starts: return []
            maps.append(dijkstra(graph,indices=starts,min_only=True,unweighted=True).reshape(H,W))
        return maps

    def placements(self, i, placed, neighbors, rng, strategy=0):
        H = self.H
        W = self.W
        depots = self.depots
        distance_maps = self.distance_maps
        inside = self.inside
        names = self.names
        shape = self.shape
        tight = strategy>=3
        strategy = strategy%3
        occupied=np.zeros((H,W),bool)
        reserved=occupied.copy()
        for j,p in placed.items():
            body,inp,out=shape(j,p)
            for x,y in body: occupied[y-1,x-1]=True
            for x,y in body|inp|out:
                if inside((x,y)): reserved[y-1,x-1]=True
        port_obstacles=reserved.copy()
        reserved |= maximum_filter(occupied, size=3 if tight else 5, mode="constant")
        maps=distance_maps(occupied,[shape(j,placed[j])[side] for j,side in neighbors])
        if not maps:return []
        choices=[]
        for r in range(4):
            body,inp,out=shape(i,(1,1,r))
            w=max(x for x,y in body)
            h=max(y for x,y in body)
            space=correlate2d(reserved.astype(int),np.ones((h,w),int),mode="valid")==0
            if strategy==2 or (len(names)>65 and len(names)-len(depots)<=68):
                # Регулярные проходы сохраняют подходы к портам при плотной загрузке.
                yy,xx=np.indices(space.shape)
                step=7 if strategy==2 else 8
                space &= ((xx-(4 if step==7 else 5))%step==0) & ((yy-1)%step==0)
            ys,xs=np.where(space)
            scores=np.zeros(len(xs))
            radius=np.zeros(len(xs))
            for distance,(_,side) in zip(maps,neighbors):
                best=np.full(len(xs),np.inf)
                for x,y in (inp if side==2 else out):
                    xx,yy=xs+x-1,ys+y-1
                    ok=(xx>=0)&(yy>=0)&(xx<W)&(yy<H)
                    best[ok]=np.minimum(best[ok],distance[yy[ok],xx[ok]])
                scores+=best
                radius+=best/len(neighbors)
            # Обе рабочие стороны должны оставаться доступными.
            for ports in (inp,out):
                for x,y in ports:
                    xx,yy=xs+x-1,ys+y-1
                    ok=(xx>=0)&(yy>=0)&(xx<W)&(yy<H)
                    clear=ok.copy()
                    clear[ok]=~port_obstacles[yy[ok],xx[ok]]
                    scores[~clear]=np.inf
            # Предпочтение свободным транспортным коридорам, а не только ближайшим корпусам.
            if strategy:
                density=maximum_filter(occupied, size=7, mode="constant").astype(int)
                near=correlate2d(density,np.ones((h,w),int),mode="valid")
                scores += 1.5*near[ys,xs]/max(w,h)
            valid=np.isfinite(scores)&(radius<=80)
            for k in np.flatnonzero(valid)[np.argsort(scores[valid])[:8]]:
                choices.append((scores[k]+rng.random()*(12 if strategy else 5),(int(xs[k])+1,int(ys[k])+1,r)))
        return [p for _,p in sorted(choices)]

    def production_groups(self, module_count, connections):
        """Слабосвязные компоненты: общие поставщики, слияния и циклы остаются вместе."""
        adjacency = [set() for _ in range(module_count)]
        for a, b, _ in connections:
            adjacency[a].add(b)
            adjacency[b].add(a)
        unseen = set(range(module_count))
        groups = []
        while unseen:
            root = min(unseen)
            unseen.remove(root)
            queue = deque([root])
            group = [root]
            while queue:
                for j in sorted(adjacency[queue.popleft()] & unseen):
                    unseen.remove(j)
                    queue.append(j)
                    group.append(j)
            groups.append(tuple(sorted(group)))
        return groups

    def generate(self, seed, strategy=0):
        depots = self.depots
        edges = self.edges
        groups = self.groups
        names = self.names
        placements = self.placements
        wall_slots = self.wall_slots
        rng=Random(seed)
        placed=dict(wall_slots)
        parents=[[] for _ in names]
        children=[[] for _ in names]
        for a,b,_ in edges:
            parents[b].append(a)
            children[a].append(b)
        depth={i:0 for i in placed}
        for _ in names:
            ready={i:1+max(depth[j] for j in parents[i]) for i in range(len(names))
                   if i not in depth and parents[i] and all(j in depth for j in parents[i])}
            if not ready:break
            depth.update(ready)
        from time import monotonic
        last_report = monotonic()
        budget=3*len(names)
        def visit():
            nonlocal budget, last_report
            now = monotonic()
            if now-last_report >= 5:
                print(f"  Размещено сейчас: {len(placed)}/{len(names)}. Проверено ходов: {3*len(names)-budget}.", flush=True)
                last_report = now
            if len(placed)==len(names):return tuple(placed[i] for i in range(len(names)))
            # До завершения текущей группы не размещаем корпуса следующей.
            # Разгрузчики всех групп уже закреплены на стене, как в исходной версии.
            active_group = next(g for g in groups if any(i not in placed for i in g))
            options=[i for i in active_group if i not in placed]
            # В цикле сначала берём узел с уже размещённым источником.
            linked=lambda i:sum(j in placed for j in parents[i])
            options=[i for i in options if linked(i)]
            if not options:return
            i=max(options,key=lambda i:(all(j in placed for j in parents[i]),any(j in depots for j in parents[i]),-depth.get(i,1),linked(i),-min((placed[j][1] for j in parents[i] if j in placed)),rng.random()))
            neighbors=[(j,2) for j in parents[i] if j in placed]+[(j,1) for j in children[i] if j in placed]
            for pose in placements(i,placed,neighbors,rng,strategy)[:5]:
                if budget<=0:break
                budget-=1
                placed[i]=pose
                result=visit()
                if result:return result
                del placed[i]
        return visit()

    def identify_folded_groups(self):
        """Структурный шаблон, не зависящий от названий материалов.

        Один разгрузчик -> 5x5 -> две цепочки 5x5 -> 3x3 -> 3x3.
        Другие топологии, размеры и общие поставщики обрабатывает исходный PBC.
        """
        CGP_MAX_GROUPS = self.CGP_MAX_GROUPS
        CGP_MIN_GROUPS = self.CGP_MIN_GROUPS
        H = self.H
        W = self.W
        depots = self.depots
        edges = self.edges
        groups = self.groups
        names = self.names
        sizes = self.sizes
        capacity = ((W-9+1)//20) * ((H-10)//12+1)
        if not CGP_MIN_GROUPS <= len(groups) <= min(CGP_MAX_GROUPS, capacity):
            return None
        outgoing = [[] for _ in names]
        for e,(a,b,_) in enumerate(edges):
            outgoing[a].append((b,e))
        result=[]
        for group in groups:
            ds=[i for i in group if i in depots]
            if (len(group)!=8 or len(ds)!=1 or sizes[ds[0]]!=(1,3)
                    or len(outgoing[ds[0]])!=1):
                return None
            depot=ds[0]
            root,external=outgoing[depot][0]
            if sizes[root]!=(5,5) or len(outgoing[root])!=2:
                return None
            branches=[]
            used={depot,root}
            for plant,e1 in sorted(outgoing[root]):
                if sizes[plant]!=(5,5) or len(outgoing[plant])!=1:
                    return None
                ref,e2=outgoing[plant][0]
                if sizes[ref]!=(3,3) or len(outgoing[ref])!=1:
                    return None
                stash,e3=outgoing[ref][0]
                if sizes[stash]!=(3,3) or outgoing[stash]:
                    return None
                used.update((plant,ref,stash))
                branches.append((plant,ref,stash,e1,e2,e3))
            if used!=set(group) or len(used)!=8:
                return None
            result.append((root,branches))
        return result

    def compact_group_candidate(self, seed):
        """Укладка групп 19x10 с двумя встречными ветвями и проходами между рядами.

        Шаблон использует зазор 1 клетка (старый PBC сохраняет 2). Все внутренние
        линии фиксируются до поиска внешних. Проверка полного графа обязательна.
        Никакого дополнительного перебора с откатами нет.
        """
        H = self.H
        W = self.W
        depots = self.depots
        edges = self.edges
        folded_groups = self.folded_groups
        geometry = self.geometry
        inside = self.inside
        names = self.names
        negotiated = self.negotiated
        shape = self.shape
        wall_slots = self.wall_slots
        if folded_groups is None: return None
        rng=Random(seed)
        count=len(folded_groups)
        # Слева минимум 8 свободных столбцов для внешних линий. Ряды через 12 клеток.
        capacity_cols=(W-9+1)//20
        capacity_rows=(H-10)//12+1
        cols=max(1,ceil(count/capacity_rows))
        if count<capacity_rows and count>=4:
            cols=rng.choice([1,2])
        if cols>capacity_cols or ceil(count/cols)>capacity_rows: return None
        max_x=W-(cols-1)*20-18
        x0=rng.randint(9,min(11,max_x))
        rows=ceil(count/cols)
        max_y=H-(rows-1)*12-9
        y0=rng.randint(1,min(3,max_y))
        slots=[(x0+c*20,y0+r*12) for r in range(rows) for c in range(cols)]
        placed=dict(wall_slots)
        fixed={}
        for (root,branches),(x,y) in zip(folded_groups,slots):
            placed[root]=(x,y,0)
            # Варианты seed меняют назначение двух равноправных ветвей.
            branches=list(branches)
            rng.shuffle(branches)
            for j,(plant,ref,stash,e1,e2,e3) in enumerate(branches):
                if j==0:
                    placed[plant]=(x+6,y,0)
                    placed[ref]=(x+12,y+1,0)
                    placed[stash]=(x+16,y+1,0)
                    local=[[(5,0),(5,1)],[(11,1),(11,2)],[(15,1),(15,2)]]
                else:
                    placed[plant]=(x+12,y+5,2)
                    placed[ref]=(x+8,y+6,2)
                    placed[stash]=(x+4,y+6,2)
                    local=[[(5,4)]+[(k,5) for k in range(5,12)]
                           +[(k,4) for k in range(11,18)]+[(17,5),(17,6)],
                           [(11,6),(11,7)],[(7,6),(7,7)]]
                for e,path in zip((e1,e2,e3),local):
                    fixed[e]=[(x+u,y+v) for u,v in path]
        poses=tuple(placed[i] for i in range(len(names)))
        if geometry(poses) is None: return None
        # Проверка зазора 1 между всеми производственными корпусами.
        # У разгрузчиков вдоль стены сохранена исходная фиксация без зазора.
        occupied=set()
        for i,p in enumerate(poses):
            if i in depots: continue
            body=shape(i,p)[0]
            if any((x+dx,y+dy) in occupied for x,y in body
                   for dx in (-1,0,1) for dy in (-1,0,1)):
                return None
            occupied.update(body)
        # Защитная проверка фиксированных маршрутов до передачи маршрутизатору.
        fixed_cells=[p for path in fixed.values() for p in path]
        if len(fixed_cells)!=len(set(fixed_cells)): return None
        if not all(map(inside,fixed_cells)): return None
        if geometry(poses)&set(fixed_cells): return None
        print(f"  Компактные группы: {count}; внутренние линии: {len(fixed)}; внешние: {len(edges)-len(fixed)}.",flush=True)
        routed=negotiated(poses,rounds=80,route_seed=seed,fixed_paths=fixed)
        return (poses,routed) if routed is not None else None
