from ._imports import *

class GeometryMixin:
    def shape(self, i, pose):
        """Построить клетки корпуса, входной и выходной стороны при повороте по часовой стрелке."""
        depots = self.depots
        sizes = self.sizes
        x,y,r = pose
        w,h = sizes[i]
        if r % 2:
            w,h = h,w
        body = {(a,b) for a in range(x,x+w) for b in range(y,y+h)}
        if i in depots:
            return body, set(), {(x+1,y+1)}  # единственный выход, напротив средней клетки
        sides = [{(x+w,b) for b in range(y,y+h)}, {(a,y+h) for a in range(x,x+w)},
                 {(x-1,b) for b in range(y,y+h)}, {(a,y-1) for a in range(x,x+w)}]
        return body, sides[(r+2)%4], sides[r]

    def inside(self, cell):
        """Проверить координаты основной зоны. Склад расположен вне неё при x=0."""
        H = self.H
        W = self.W
        x,y = cell
        return 1 <= x <= W and 1 <= y <= H

    def geometry(self, poses):
        """Вернуть занятые клетки либо None при пересечении, выходе за карту или смещении разгрузчика."""
        depots = self.depots
        inside = self.inside
        shape = self.shape
        wall_slots = self.wall_slots
        busy = set()
        for i,p in enumerate(poses):
            body = shape(i,p)[0]
            if (i in depots and p != wall_slots[i]) or busy & body or not all(map(inside,body)):
                return None
            busy.update(body)
        if any((2,y+1) in busy for _,y,_ in wall_slots.values()): return None
        return busy
