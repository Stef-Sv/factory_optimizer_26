"""Raw ML features shared by future dataset collection and SA inference.
No routing, Score, or fitted preprocessing is used here.
"""
from collections import Counter
from math import prod

from .config import ML_FEATURE_COLUMNS, ML_MODULE_TYPES, ML_CONNECTION_TYPES

STATIC_FEATURE_COLUMNS = ML_FEATURE_COLUMNS[:44]
DYNAMIC_FEATURE_COLUMNS = ML_FEATURE_COLUMNS[44:]


def extract_static_features(engine):
    """Compute once after prepare_order; return a fresh ordered dictionary."""
    if engine.TARGET not in engine.catalog:
        raise ValueError('ML target must be one of the producible materials.')
    units = [engine.recipes[name][0] for name in engine.names]
    module_counts = Counter(units)
    connection_counts = Counter((units[a], units[b]) for a, b, _ in engine.edges)
    unknown_units = module_counts.keys() - set(ML_MODULE_TYPES)
    unknown_edges = connection_counts.keys() - set(ML_CONNECTION_TYPES)
    if unknown_units or unknown_edges:
        raise ValueError(f'Unknown ML types: modules={unknown_units}, connections={unknown_edges}')
    n, e = len(units), len(engine.edges)
    values = (engine.QUANTITY, engine.TARGET,
              *(module_counts[t] for t in ML_MODULE_TYPES),
              *(connection_counts[t] for t in ML_CONNECTION_TYPES),
              2 * e / (n * (n - 1)) if n > 1 else 0.0)
    return dict(zip(STATIC_FEATURE_COLUMNS, values, strict=True))


def extract_dynamic_features(engine, poses):
    """Estimate distances from geometric ports and the module-only bounding box.

    Port cells must be inside the grid and not occupied by a module body.
    No paths, port assignment, or obstacles between endpoints are considered.
    A shared port gives distance 1 by the agreed formula (not a routed length).
    """
    poses = tuple(poses)
    n = len(engine.names)
    if len(poses) != n or not n:
        raise ValueError('Expected one pose per module in the prepared graph.')
    bodies = engine.geometry(poses)
    if bodies is None:
        raise ValueError('Invalid module geometry for ML features.')
    shapes = [engine.shape(i, p) for i, p in enumerate(poses)]
    def available(side):
        return tuple(p for p in side if engine.inside(p) and p not in bodies)
    inputs = [available(s[1]) for s in shapes]
    outputs = [available(s[2]) for s in shapes]
    distances = []
    for a, b, _ in engine.edges:
        if not outputs[a] or not inputs[b]:
            raise ValueError(f'No geometric port for edge {a} -> {b}.')
        distances.append(min(abs(x-u)+abs(y-v)+1
                             for x,y in outputs[a] for u,v in inputs[b]))
    average = sum(distances) / len(distances) if distances else 0.0
    area = max(x for x,y in bodies) * max(y for x,y in bodies)
    minimum = sum(prod(size) for size in engine.sizes)
    maximum = engine.W * engine.H  # 4900 on the architecture's 70 x 70 grid
    if minimum >= maximum:
        raise ValueError('ML bounding-box normalization requires positive free area.')
    return dict(zip(DYNAMIC_FEATURE_COLUMNS, (
        1000 * average / (n * (engine.W + engine.H)),
        max(distances, default=0),
        1000 * (area - minimum) / (maximum - minimum),
    ), strict=True))


def extract_ml_features(engine, poses, *, static_features=None):
    """Return 47 raw features in the exact configured column order.

    Reuse static_features only for the same prepared production order.
    """
    static = extract_static_features(engine) if static_features is None else static_features
    if tuple(static) != STATIC_FEATURE_COLUMNS:
        raise ValueError('Unexpected static feature schema/order.')
    return {**static, **extract_dynamic_features(engine, poses)}


def extract_candidate_features(engine, candidate, *, static_features=None):
    """Read module poses from a packed candidate, without reading its paths or Score."""
    modules = {m['id']: m for m in candidate['modules']}
    poses = tuple((modules[f'module_{i+1}']['X'], modules[f'module_{i+1}']['Y'],
                   modules[f'module_{i+1}']['rotation']//90)
                  for i in range(len(engine.names)))
    return extract_ml_features(engine, poses, static_features=static_features)
