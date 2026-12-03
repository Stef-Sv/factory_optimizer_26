"""Sequential, resumable raw dataset generation using the existing optimizer."""
import csv
import hashlib
import json
import os
import secrets
from pathlib import Path
from contextlib import redirect_stdout, nullcontext
from . import FactoryOptimizer, config
from .dataset_collector import collect_rows, selected_candidates


def atomic_write(path, write):
    path = Path(path)
    temp = path.with_name(path.name + '.tmp')
    with temp.open('w', encoding='utf-8', newline='') as f:
        write(f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, path)


def save_json(path, data):
    atomic_write(path, lambda f: json.dump(data, f, ensure_ascii=False, allow_nan=False, indent=2))


def build_orders(catalog, mode='all', custom=(), extra=()):
    if mode not in ('all', 'custom', 'combined'):
        raise ValueError('MODE: all, custom или combined')
    catalog = list(catalog)
    if mode == 'custom':
        orders = list(custom)
    else:
        orders = [(name, 1) for name in catalog]
        if mode == 'combined':
            extra = list(extra)
            if len(extra) != 20 or len(set(extra)) != 20:
                raise ValueError('Для combined укажите ровно 20 различных дополнительных рецептов.')
            orders.extend((name, q) for name in extra for q in (2, 3, 4))
    result = []
    for name, quantity in orders:
        if name not in catalog or type(quantity) is not int or quantity < 1:
            raise ValueError(f'Некорректное задание: {name!r}, {quantity!r}')
        if (name, quantity) in result:
            raise ValueError(f'Повтор задания: {name}, {quantity}. Для другого seed используйте новый каталог результатов.')
        result.append((name, quantity))
    if not result:
        raise ValueError('Список заданий пуст.')
    return result


def generate_dataset(orders, output_dir, *, base_seed=None, settings=None, data_dir=None, verbose=False):
    """One writer per output directory. Resume only with identical configuration."""
    settings = dict(settings or {})
    if 'SEED' in settings:
        raise ValueError('Используйте base_seed вместо settings[SEED].')
    if base_seed is not None and (type(base_seed) is not int or base_seed < 0):
        raise ValueError('base_seed должен быть неотрицательным целым числом или None.')
    data_dir = Path(data_dir or config.DATA_DIR).resolve()
    engine = FactoryOptimizer(data_dir=data_dir, **settings)
    orders = build_orders(engine.catalog, 'custom', custom=orders)
    if not engine.OPTIMIZE_LAYOUT:
        raise ValueError('Для сборки датасета OPTIMIZE_LAYOUT должен быть True.')
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    jobs = out / 'jobs'
    jobs.mkdir(exist_ok=True)
    # Hash the actual algorithm sources and source CSV files, so incompatible runs cannot mix.
    sources = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
               for p in sorted(Path(__file__).parent.glob('*.py'))}
    csv_hashes = {p: hashlib.sha256((data_dir / p).read_bytes()).hexdigest()
                  for p in ('materials.csv', 'facilities.csv', 'formulas.csv')}
    effective = {k: getattr(engine, k) for k in vars(config)
                 if k.isupper() and k not in ('DATA_DIR', 'SEED')}
    identity = json.loads(json.dumps({'orders': orders, 'settings': effective,
                                     'sources': sources, 'csv_hashes': csv_hashes}))
    manifest_path = out / 'manifest.json'
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        if manifest['identity'] != identity or (base_seed is not None and base_seed != manifest['base_seed']):
            raise ValueError('Настройки, задания, seed или код изменились. Используйте новый OUTPUT_DIR.')
    else:
        if any(jobs.glob('*.json')) or (out / 'dataset.csv').exists():
            raise ValueError('Найдены данные без manifest.json; используйте новый OUTPUT_DIR.')
        manifest = {'identity': identity, 'base_seed': secrets.randbits(64) if base_seed is None else base_seed}
        save_json(manifest_path, manifest)
    print('Base seed:', manifest['base_seed'], flush=True)

    def job_path(index):
        return jobs / f'{index:04d}.json'

    def rebuild():
        rows, journal = [], []
        for index, (name, quantity) in enumerate(orders, 1):
            path = job_path(index)
            if not path.exists():
                continue
            item = json.loads(path.read_text(encoding='utf-8'))
            if item['index'] != index or item['material'] != name or item['quantity'] != quantity:
                raise ValueError(f'Несовместимый checkpoint: {path}')
            for row in item['rows']:
                if tuple(row) != config.ML_DATASET_COLUMNS:
                    raise ValueError(f'Некорректная структура: {path}')
                rows.append({**row, 'Number': len(rows)+1})
            journal.append({k:v for k,v in item.items() if k != 'rows'})
        def write_csv(f):
            writer = csv.DictWriter(f, fieldnames=config.ML_DATASET_COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
        atomic_write(out / 'dataset.csv', write_csv)
        save_json(out / 'journal.json', journal)
        return len(rows), journal

    total, journal = rebuild()
    for index, (name, quantity) in enumerate(orders, 1):
        if job_path(index).exists():
            print(f'[{index}/{len(orders)}] {name} ×{quantity}: уже обработано.', flush=True)
            continue
        # Stable independent seed; rerun interrupted order with the same seed.
        seed = int.from_bytes(hashlib.sha256(f"{manifest['base_seed']}:{name}:{quantity}".encode()).digest()[:8], 'big')
        print(f'[{index}/{len(orders)}] {name} ×{quantity}; seed={seed}', flush=True)
        record = dict(index=index, material=name, quantity=quantity, seed=seed, rows=[], counts={})
        # Fresh instance avoids state leakage across recipes. Detailed output is retained on disk.
        with (out / f'job_{index:04d}.log').open('w', encoding='utf-8') as log:
            with nullcontext() if verbose else redirect_stdout(log):
                e = FactoryOptimizer(data_dir=data_dir, SEED=seed, **settings)
                try:
                    e.prepare_order(name, quantity)
                except ValueError as exc:
                    if str(exc) != 'Производство заданного количества материала невозможно разместить на данной площади':
                        raise
                    record.update(status='impossible', reason=str(exc))
                else:
                    result = e.run()
                    if not result['verified']:
                        record.update(status='not_found', reason='Лимит попыток PBC исчерпан без валидной схемы.')
                    else:
                        record['rows'] = collect_rows(e, result)
                        for stage, _, _ in selected_candidates(result):
                            record['counts'][stage] = record['counts'].get(stage, 0) + 1
                        record.update(status='ok', pbc_candidates=len(result['candidates']))
                e.shape.cache_clear()
        save_json(job_path(index), record)
        total, journal = rebuild()
        print(f"  {record['status']}: {record.get('reason', record['counts'])}; добавлено {len(record['rows'])}, всего {total}. CSV сохранён.", flush=True)
    missing = sorted(set(engine.catalog) - {j['material'] for j in journal if j['status']=='ok'})
    print(f'Итого: {total} записей, {len(journal)}/{len(orders)} заданий обработано. Материалов без записей: {len(missing)}.', flush=True)
    return {'rows': total, 'journal': journal, 'missing_materials': missing, 'path': out / 'dataset.csv'}
