"""Final production entry point (PBC + SA/XGBoost)."""
from pathlib import Path
from time import perf_counter
from math import isclose, isfinite
from core import FactoryOptimizer
from ml.predictor import Predictor
from ml.optimization_ml import optimize_ml

ROOT = Path(__file__).resolve().parent
MODEL_PATH = ROOT / 'models' / 'best_model.joblib'


def run_pipeline(target, quantity, *, seed=None, model_path=MODEL_PATH):
    """Return (engine, result) for notebook/visualization. No interactive input."""
    if not isinstance(quantity, int) or isinstance(quantity, bool) or quantity <= 0:
        raise ValueError('quantity must be a positive integer')
    if not isinstance(target, str):
        raise ValueError('target must be a material name')
    engine = FactoryOptimizer(SEED=seed, OPTIMIZE_LAYOUT=False)
    if target not in engine.catalog:
        raise ValueError('Unknown target material: ' + target)
    predictor = Predictor(model_path)
    start = perf_counter()
    engine.prepare_order(target, quantity)
    pbc_start = perf_counter()
    result = engine.run()
    result['pbc_seconds'] = perf_counter() - pbc_start
    if result['verified']:
        baseline = result['best_candidate']
        candidate, stats = optimize_ml(engine, baseline, predictor.prepare(engine), result['RUN_SEED'])
        poses, paths, bridges = engine.unpack_candidate(candidate)
        engine.validate_network(poses, paths, [], bridges)
        length, area, actual = engine.evaluate(poses, paths)
        if not isfinite(actual) or not isclose(actual, candidate['score'], rel_tol=1e-10, abs_tol=1e-10) or actual > baseline['score']:
            raise RuntimeError('Invalid final Score')
        result.update(original_candidate=baseline, best_candidate=candidate, best_score=actual,
                      optimization_stats={'SA_ML': stats}, length=length, area=area,
                      pbc_score=baseline['score'])
        print('PBC Score:', baseline['score'])
        print('Final Score:', actual)
    result['total_seconds'] = perf_counter() - start
    return engine, result


def optimize_factory(target, quantity, *, seed=None, model_path=MODEL_PATH):
    """JSON-compatible result. Existing packed candidate keys are unchanged."""
    engine, result = run_pipeline(target, quantity, seed=seed, model_path=model_path)
    base = dict(target=target, quantity=quantity, seed=result['RUN_SEED'],
                verified=result['verified'], attempts=result['attempt'],
                candidate_count=len(result['candidates']), pbc_seconds=result['pbc_seconds'],
                total_seconds=result['total_seconds'])
    if not result['verified']:
        return dict(base, modules=[], conveyors=[], score=None, reason='PBC_NO_VALID_LAYOUT')
    return dict(base, **result['best_candidate'], pbc_score=result['pbc_score'],
                conveyor_length=result['length'], bounding_area=result['area'],
                optimization_stats=result['optimization_stats'])


if __name__ == '__main__':
    import argparse
    import json
    parser = argparse.ArgumentParser(description='Factory Optimizer')
    parser.add_argument('target')
    parser.add_argument('quantity', type=int)
    parser.add_argument('--seed', type=int, default=None)
    parser.add_argument('--output', type=Path, default=Path('result.json'))
    args = parser.parse_args()
    result = optimize_factory(args.target, args.quantity, seed=args.seed)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False), encoding='utf-8')
    print('Saved:', args.output)
