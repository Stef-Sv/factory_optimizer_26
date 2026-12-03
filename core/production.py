from ._imports import *

class ProductionMixin:
    def equipment(self, unit):
        """Вернуть размеры корпуса в клетках по строке facilities.csv."""
        facilities = self.facilities
        return tuple(map(int,facilities[unit]["Size"].lower().split("x")))

    def demand(self, target, quantity, minutes):
        """Решить баланс выпуска и потребления, включая замкнутые цепочки, в точных дробях."""
        BELT_RATE = self.BELT_RATE
        H = self.H
        LOGISTICS_RATE = self.LOGISTICS_RATE
        W = self.W
        equipment = self.equipment
        facilities = self.facilities
        formulas = self.formulas
        leaf_share = self.leaf_share
        materials = self.materials
        if target not in materials or Fraction(str(quantity))<=0:
            raise ValueError("Нужны материал из справочника и положительный объём.")
        if min(BELT_RATE,LOGISTICS_RATE,W,H)<=0:
            raise ValueError("Скорости и размеры карты должны быть положительными.")
        recipes = {}
        def visit(k):
            """Добавить достижимые рецепты и сырьё, прерывая повторный обход циклов."""
            if k in recipes:
                return
            if k.startswith("Лист со склада: "):
                recipes[k] = ("Depot Unloader", equipment("Depot Unloader"), LOGISTICS_RATE, {})
                return
            if k not in materials:
                raise ValueError(f"Нет материала {k} в materials.csv")
            if k not in formulas:
                recipes[k] = ("Depot Unloader",equipment("Depot Unloader"),LOGISTICS_RATE,{})
                return
            row = formulas[k]
            unit = row["Unit"]
            batch = Fraction(row["Qty targ"])
            ingredients = Counter()
            for suffix in ("1st","2nd"):
                name = row[suffix+" material"].strip()
                if name and name!="0":
                    ingredients[name] += Fraction(row["Qty "+suffix])/batch
            if unit == "Seed-Picking Unit":
                leaf = next(iter(ingredients))
                total = ingredients.pop(leaf)
                ingredients["Лист со склада: "+leaf] = total*leaf_share
                if leaf_share < 1:
                    ingredients[leaf] = total*(1-leaf_share)
            recipes[k] = (unit,equipment(unit),60*batch/Fraction(facilities[unit]["Speed (s)"]),ingredients)
            for name in ingredients:
                visit(name)
        visit(target)
        sink = "склад продукции"
        recipes[sink] = ("Protocol Stash",equipment("Protocol Stash"),LOGISTICS_RATE,{target:1})
        keys = list(reversed(recipes))
        # Для руды один логистический цикл — время подачи одной единицы.
        cycle = Fraction(facilities[recipes[target][0]]["Speed (s)"])/60 if target in formulas else Fraction(1, LOGISTICS_RATE)
        duration = cycle if minutes is None else Fraction(str(minutes))
        if duration<=0:
            raise ValueError("Срок должен быть положительным.")
        # F_сырья = сумма расходов потребителей. Последняя колонка — внешний заказ.
        rows = [[Fraction(i==j)-recipes[j][3].get(i,0) for j in keys] +
                [Fraction(str(quantity))/duration if i==sink else Fraction(0)] for i in keys]
        for j in range(len(keys)):
            pivot = next((i for i in range(j,len(keys)) if rows[i][j]),None)
            if pivot is None:
                raise ValueError("Баланс не имеет единственного решения.")
            rows[j],rows[pivot] = rows[pivot],rows[j]
            rows[j] = [v/rows[j][j] for v in rows[j]]
            for i in range(len(keys)):
                if i!=j and rows[i][j]:
                    factor = rows[i][j]
                    rows[i] = [v-factor*b for v,b in zip(rows[i],rows[j])]
        flow = {k:row[-1] for k,row in zip(keys,rows)}
        if min(flow.values())<=0:
            raise ValueError("Нет положительного стационарного баланса.")
        # Источники, затем стадии в порядке обхода зависимостей и последним — склад.
        ordered = sorted(keys,key=lambda k: 0 if not recipes[k][3] else 2 if k==sink else 1)
        counts = {k:ceil(flow[k]/recipes[k][2]) for k in ordered}
        return recipes,flow,counts

    def network(self, recipes, flow, counts):
        # Отдельная линия сырья для каждого физического потребителя.
        BELT_RATE = self.BELT_RATE
        LOGISTICS_RATE = self.LOGISTICS_RATE
        machines = [k for k,n in counts.items() if recipes[k][3] for _ in range(n)]
        names = list(machines)
        edges = []
        for material in counts:
            suppliers = deque(i for i,k in enumerate(machines) if k == material)
            supply = flow[material] / counts[material]
            left = supply
            for j, consumer in enumerate(machines):
                need = recipes[consumer][3].get(material, 0) * flow[consumer] / counts[consumer]
                while need:
                    if not recipes[material][3]:
                        source = len(names)
                        names.append(material)
                        amount = min(need, BELT_RATE, LOGISTICS_RATE)
                    else:
                        source = suppliers[0]
                        amount = min(need, left, BELT_RATE)
                        left -= amount
                        if not left:
                            suppliers.popleft()
                            left = supply
                    edges.append((source, j, amount))
                    need -= amount
        # Проверяем поток каждого ингредиента на входе каждого экземпляра.
        received = [Counter() for _ in names]
        sent = Counter()
        for a,b,rate in edges:
            received[b][names[a]] += rate
            sent[a] += rate
        for i,k in enumerate(machines):
            load = flow[k]/counts[k]
            assert received[i] == {m:ratio*load for m,ratio in recipes[k][3].items()}
            if k != "склад продукции":
                assert sent[i] == load
        return names, edges, recipes

    def required_area(self, module_area, module_count):
        """Предварительная оценка площади по архитектуре: корпуса + запас под связи."""
        return module_area + 4 * max(0, module_count - 1)

    def prepare(self):
        H = self.H
        MINUTES = self.MINUTES
        QUANTITY = self.QUANTITY
        TARGET = self.TARGET
        W = self.W
        demand = self.demand
        network = self.network
        required_area = self.required_area
        for self.leaf_share in map(Fraction, ("1", "1/2", "1/4", "1/8", "1/16")):
            rec, flow, counts = demand(TARGET, QUANTITY, MINUTES)
            if required_area(sum(prod(rec[k][1])*n for k,n in counts.items()), sum(counts.values())) > W*H:
                continue
            if sum(n for k,n in counts.items() if not rec[k][3]) > H//3:
                continue
            while required_area(sum(prod(rec[k][1])*n for k,n in counts.items()), sum(counts.values())) <= W*H:
                ns, es, rec = network(rec, flow, counts)
                ds = {i for i,k in enumerate(ns) if not rec[k][3]}
                sz = [rec[k][1] for k in ns]
                if len(ds)>H//3 or required_area(sum(map(prod,sz)), len(sz))>W*H:
                    break
                incoming = Counter(b for a,b,rate in es)
                outgoing = Counter(a for a,b,rate in es)
                overloaded = {k for i,k in enumerate(ns) if i not in ds
                              and max(incoming[i],outgoing[i]) > max(sz[i])}
                if not overloaded:
                    return ns, es, rec, ds, sz
                # Разделяем нагрузку между дополнительными экземплярами, затем
                # пересчитываем все входы и выходы с тем же суммарным выпуском.
                for k in overloaded:
                    counts[k] += 1
        raise ValueError("Производство заданного количества материала невозможно разместить на данной площади")
