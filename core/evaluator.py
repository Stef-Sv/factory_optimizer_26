from ._imports import *

class EvaluatorMixin:
    def evaluate(self, poses, paths):
        """Трассировщик передаёт сюда схемы после validate_network."""
        H = self.H
        W = self.W
        shape = self.shape
        bodies = [shape(i, pose)[0] for i, pose in enumerate(poses)]
        occupied = set().union(*bodies, *paths.values())
        xs, ys = zip(*occupied)
        # Рамка от начала основной зоны: x=1..W, y=1..H.
        area = max(xs) * max(ys)
        length = sum(len(path) for path in paths.values())
        min_area = sum(map(len, bodies))
        max_area = max(3*min_area, W*H)
        max_length = len(poses)*(W+H)
        norm_length = 1000*length/max_length if max_length else 0
        norm_area = 1000*(area-min_area)/(max_area-min_area) if max_area>min_area else 0
        return length, area, 0.8*norm_length + 0.2*norm_area

    def pack_candidate(self, poses, paths, score):
        """Формат архитектора: координаты 1..70, углы в градусах.
        rate — точная дробь в ед./мин, строка для JSON.
        ID стабилен в пределах производственного графа.
        """
        edges = self.edges
        names = self.names
        recipes = self.recipes
        sizes = self.sizes
        modules = []
        for i, (x, y, r) in enumerate(poses):
            w, h = sizes[i]
            modules.append(dict(id=f"module_{i+1}", type=1,
                                unit=recipes[names[i]][0], material=names[i],
                                X=int(x), Y=int(y), length=int(w), width=int(h),
                                rotation=int(r)*90))
        conveyors = [dict(**{"from": modules[a]["id"], "to": modules[b]["id"]},
                          path=[(int(x), int(y)) for x,y in paths[e]], rate=str(rate))
                     for e,(a,b,rate) in enumerate(edges)]
        return dict(modules=modules, conveyors=conveyors, score=float(score))

    def unpack_candidate(self, candidate):
        """Восстановить рабочий формат для текущего графа; порядок линий сохраняется."""
        edges = self.edges
        names = self.names
        modules = {m["id"]: m for m in candidate["modules"]}
        poses = tuple((modules[f"module_{i+1}"]["X"],
                       modules[f"module_{i+1}"]["Y"],
                       modules[f"module_{i+1}"]["rotation"]//90)
                      for i in range(len(names)))
        paths = {}
        for e, line in enumerate(candidate["conveyors"]):
            a,b,rate = edges[e]
            if (line["from"], line["to"], Fraction(line["rate"])) != (f"module_{a+1}", f"module_{b+1}", rate):
                raise ValueError("Связь кандидата не соответствует производственному графу.")
            paths[e] = [(x,y) for x,y in line["path"]]
        bridges = {p for p,count in Counter(p for path in paths.values() for p in path).items() if count>1}
        return poses, paths, bridges
