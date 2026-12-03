def visualize(engine, result):
    H = engine.H
    QUANTITY = engine.QUANTITY
    TARGET = engine.TARGET
    W = engine.W
    depots = engine.depots
    edges = engine.edges
    names = engine.names
    recipes = engine.recipes
    shape = engine.shape
    sizes = engine.sizes
    unpack_candidate = engine.unpack_candidate
    validate_network = engine.validate_network
    verified = result.get('verified')
    best_candidate = result.get('best_candidate')
    best_id = result.get('best_id')
    best_score = result.get('best_score')
    if verified:
        import numpy as np
        import matplotlib.pyplot as plt
        from matplotlib.colors import ListedColormap, BoundaryNorm
        from matplotlib.patches import Patch, Rectangle

        winner, paths, bridges = unpack_candidate(best_candidate)
        validate_network(winner, paths, [], bridges)

        # Координаты x и y начинаются с 1; индексы массива — с 0.
        matrix = np.zeros((H,W), dtype=int)
        for i,pose in enumerate(winner):
            unit = recipes[names[i]][0]
            code = 2 if i in depots else 3 if unit == "Protocol Stash" else 1
            for x,y in shape(i,pose)[0]:
                matrix[y-1,x-1] = code
        for path in paths.values():
            for x,y in path:
                matrix[y-1,x-1] = 5
        for x,y in bridges:
            matrix[y-1,x-1] = 6

        # Числовая матрица сохраняется без изменений.
        legend = ["Свободно","Модуль","Разгрузчик","Протокол. запасник","Пилон","Конвейер","Пересечение"]
        print("   ".join(f"{i} — {name}" for i,name in enumerate(legend) if i!=4))
        grid = np.where((matrix==5)|(matrix==6),2,(matrix!=0).astype(int))
        for row in matrix:
            print(" ".join(map(str,row)))

        colors = ["#fafafa","#728897","#975aa5","#44956b","#e7b342","#2975ad","#cb572c"]
        fig,ax = plt.subplots(figsize=(10,9),layout="constrained")
        # Матрица остаётся прежней; только фоновая картинка не закрашивает маршруты.
        display_matrix = matrix.copy()
        display_matrix[(display_matrix == 5) | (display_matrix == 6)] = 0
        ax.imshow(display_matrix,cmap=ListedColormap(colors),norm=BoundaryNorm(np.arange(-.5,7.5),7),
                  interpolation="nearest",extent=(.5,W+.5,H+.5,.5))
        for i, (x, y, rotation) in enumerate(winner):
            width, height = sizes[i]
            if rotation % 2:
                width, height = height, width
            ax.add_patch(Rectangle((x - 0.5, y - 0.5), width, height,
                                   fill=False, edgecolor="#253442", linewidth=0.8, zorder=2))
        ax.set(title=f"{TARGET} · {QUANTITY} за цикл · вариант №{best_id} · Score {best_score:.2f}",
               xlabel="Столбец x",ylabel="Строка y")
        ticks = [1, *range(10, max(W,H)+1, 10)]
        ax.set_xticks([t for t in ticks if t <= W])
        ax.set_yticks([t for t in ticks if t <= H])
        ax.legend(handles=[Patch(color=color,label=name) for color,name in zip(colors,legend) if name!="Пилон"],
                  loc="upper center",bbox_to_anchor=(.5,-.07),ncol=4)
        # Центры клеток здесь имеют целочисленные координаты (extent imshow).
        # Доводим начало и конец маршрута до границы соответствующего корпуса.
        def port_boundary(cell, module):
            x, y = cell
            body = shape(module, winner[module])[0]
            adjacent = [(a,b) for a,b in ((x-1,y),(x+1,y),(x,y-1),(x,y+1)) if (a,b) in body]
            assert len(adjacent) == 1
            a,b = adjacent[0]
            return ((x+a)/2, (y+b)/2)

        def belt_points(e, path):
            a,b,_ = edges[e]
            return [port_boundary(path[0],a), *path, port_boundary(path[-1],b)]

        belt_width = 0.34  # доля ширины клетки; только визуализация
        # Вариант 1: непрерывные полилинии по центрам клеток.
        fig.canvas.draw()
        cell_points = abs(ax.transData.transform((1,0))[0] - ax.transData.transform((0,0))[0]) * 72 / fig.dpi
        lw = belt_width * cell_points
        for e,path in paths.items():
            xs,ys = zip(*belt_points(e,path))
            ax.plot(xs,ys,color=colors[5],linewidth=lw,solid_capstyle="butt",
                    solid_joinstyle="round",zorder=3)
        # Горизонтальный участок показан сверху условно: это не изменение маршрута.
        for x,y in bridges:
            ax.plot([x-.5,x+.5],[y,y],color=colors[0],linewidth=.58*cell_points,
                    solid_capstyle="butt",zorder=4)
            ax.plot([x-.5,x+.5],[y,y],color=colors[6],linewidth=lw,
                    solid_capstyle="butt",zorder=5)
        plt.show()

    return locals().copy()
