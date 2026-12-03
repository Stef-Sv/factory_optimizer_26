from ._imports import *
from . import config
from .production import ProductionMixin
from .geometry import GeometryMixin
from .placement import PlacementMixin
from .routing import RoutingMixin
from .evaluator import EvaluatorMixin
from .optimization import OptimizationMixin

class FactoryOptimizer(ProductionMixin, GeometryMixin, PlacementMixin, RoutingMixin, EvaluatorMixin, OptimizationMixin):
    def __init__(self, data_dir=None, **settings):
        for name in config.__dict__:
            if name.isupper() or name == 'leaf_share':
                setattr(self, name, getattr(config, name))
        if data_dir is not None:
            self.DATA_DIR = Path(data_dir)
        for name, value in settings.items():
            if not hasattr(self, name):
                raise TypeError(f"Unknown setting: {name}")
            setattr(self, name, value)
        self.shape = lru_cache(maxsize=4096)(self.shape)
        def records(name):
            path = self.DATA_DIR / f"{name}.csv"
            with path.open(encoding="utf-8-sig", newline="") as source:
                return list(csv.DictReader(source, delimiter=";"))

        materials = {r["English name"]:r for r in records("materials")}
        facilities = {r["English name"]:r for r in records("facilities")}
        formulas = {r["target material"]:r for r in records("formulas")}
        assert len(formulas)==len(records("formulas")), "Для альтернативных рецептов требуется выбор."
        print("Материалы, типы объектов, рецепты:",len(materials),len(facilities),len(formulas))
        self.materials, self.facilities, self.formulas = materials, facilities, formulas
        self.catalog = list(formulas)

    def prepare_order(self, target, quantity):
        self.TARGET, self.QUANTITY = target, quantity
        self.shape.cache_clear()
        self.names, self.edges, self.recipes, self.depots, self.sizes = self.prepare()
        self.wall_slots = {i:(1,3*k+1,0) for k,i in enumerate(sorted(self.depots))}
        print(f"{target}: {len(self.names)} модулей, {len(self.depots)} разгрузчиков, {len(self.edges)} связей")
        self.groups = sorted(self.production_groups(len(self.names), self.edges),
            key=lambda g: (min((self.wall_slots[i][1] for i in g if i in self.depots), default=self.H+1), g[0]))
        print(f"Производственных групп: {len(self.groups)}. Размеры: " + ", ".join(str(len(g)) for g in self.groups))
        self.folded_groups = self.identify_folded_groups()
        return self

    def run(self):
        CANDIDATE_COUNT = self.CANDIDATE_COUNT
        HC_STEPS = self.HC_STEPS
        MAX_ATTEMPTS = self.MAX_ATTEMPTS
        OPTIMIZE_LAYOUT = self.OPTIMIZE_LAYOUT
        SA_STEPS = self.SA_STEPS
        SEED = self.SEED
        compact_group_candidate = self.compact_group_candidate
        depots = self.depots
        edges = self.edges
        evaluate = self.evaluate
        folded_groups = self.folded_groups
        generate = self.generate
        names = self.names
        negotiated = self.negotiated
        optimize_layout = self.optimize_layout
        pack_candidate = self.pack_candidate
        if min(CANDIDATE_COUNT, MAX_ATTEMPTS)<1:
            raise ValueError("Число вариантов и лимит попыток должны быть положительными.")
        if SEED is not None and (not isinstance(SEED, int) or isinstance(SEED, bool)):
            raise ValueError("SEED должен быть целым числом или None.")
        RUN_SEED = SystemRandom().getrandbits(64) if SEED is None else SEED
        print(f"Seed запуска: {RUN_SEED}")
        candidates = []
        seen = set()
        print("Вариант | Попытка | Длина | Площадь рамки | Score")
        for attempt in range(1, MAX_ATTEMPTS+1):
            seed = RUN_SEED + attempt - 1
            print(f"Попытка {attempt}/{MAX_ATTEMPTS} — размещение {len(names)} модулей. Кандидатов: {len(candidates)}/{CANDIDATE_COUNT}.", flush=True)
            # Компактный шаблон только для подходящих повторяющихся графов.
            compact = compact_group_candidate(seed) if folded_groups is not None else None
            if compact is not None:
                poses, routed = compact
            else:
                # Для произвольных графов сохраняется прежний Placement by Connection.
                # В плотном шаблонном случае пробуем другой seed вместо дорогого отката.
                if (folded_groups is not None and len(folded_groups)>=8
                        and (candidates or attempt % 10 != 0)):
                    print("  Компактная укладка не прошла трассировку; следующий seed.",flush=True)
                    continue
                strategy = (attempt-1)%3 if len(names)-len(depots)>68 else (attempt-1)%2
                # Every fifth attempt explores a tighter placement and adaptive routing.
                adaptive = attempt % 5 == 0
                if adaptive: strategy = (seed-1)%3 + 3
                poses = generate(seed, strategy)
                if poses is None:
                    print("  Полная расстановка не найдена.", flush=True)
                    continue
                print(f"  Модули размещены. Трассировка {len(edges)} конвейеров.", flush=True)
                routed = negotiated(poses, rounds=80, route_seed=seed, adaptive=adaptive)
                if routed is None:
                    print("  Полный набор маршрутов не найден.", flush=True)
                    continue
            lines, bases, crossings = routed
            signature = (poses, tuple(tuple(lines[e]) for e in range(len(edges))))
            if signature in seen:
                print("  Повтор ранее найденного варианта.", flush=True)
                continue
            seen.add(signature)
            length, area, score = evaluate(poses, lines)
            candidates.append(pack_candidate(poses, lines, score))
            print(f"{len(candidates):7} | {attempt:7} | {length:5} | {area:13} | {score:.4f}", flush=True)
            if len(candidates) == CANDIDATE_COUNT:
                break
        print(f"Попыток: {attempt}. Уникальных проверенных схем: {len(candidates)} из {CANDIDATE_COUNT}.")
        verified = bool(candidates)
        best_candidate = min(candidates, key=lambda c: c["score"]) if verified else None
        if verified:
            best_id = candidates.index(best_candidate)+1
            best_score = best_candidate["score"]
            print(f"Выбран вариант №{best_id}, Score = {best_score:.4f}.")
        else:
            print("В пределах максимального количества попыток допустимая схема не найдена.")


        if verified and OPTIMIZE_LAYOUT:
            original_candidate = best_candidate
            optimization_candidates, optimization_stats = optimize_layout(original_candidate, RUN_SEED, HC_STEPS, SA_STEPS)
            hc_iteration_candidates = optimization_candidates["HC_iteration_candidates"]
            hc_dataset_candidates = optimization_candidates["HC_dataset_candidates"]
            print(f"HC: сохранено лучших соседей итераций: {len(hc_iteration_candidates)}; "
                  f"отобрано для датасета: {len(hc_dataset_candidates)}.")
            hc_candidate = optimization_candidates["HC"]
            sa_candidate = optimization_candidates["SA"]
            best_candidate = min([original_candidate, hc_candidate, sa_candidate], key=lambda c:c["score"])
            best_score = best_candidate["score"]
            print("Baseline:", original_candidate["score"])
            for mode, stat in optimization_stats.items():
                print(mode, stat)
            print("Итоговый Score:", best_score)
        return {k: v for k, v in locals().copy().items() if k in ("RUN_SEED", "candidates", "verified", "best_candidate", "best_id", "best_score", "optimization_candidates", "optimization_stats", "hc_iteration_candidates", "hc_dataset_candidates", "original_candidate", "hc_candidate", "sa_candidate", "attempt")}
