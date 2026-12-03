"""Merge and validate raw datasets without changing generator source hashes."""
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import OneHotEncoder
from core.config import ML_DATASET_COLUMNS, ML_FEATURE_COLUMNS
from core import FactoryOptimizer


def catalog():
    return list(FactoryOptimizer().catalog)


def validate(df, categories):
    if list(df.columns) != list(ML_DATASET_COLUMNS):
        raise ValueError('Ожидаются ровно 49 столбцов в порядке ML_DATASET_COLUMNS')
    if df.empty or df.isna().any().any():
        raise ValueError('Пустой датасет или пропущенные значения')
    if not df.Target_name.isin(categories).all():
        raise ValueError('Неизвестный материал')
    df = df.copy()
    cols = [c for c in df if c != 'Target_name']
    df[cols] = df[cols].apply(pd.to_numeric, errors='raise')
    if not np.isfinite(df[cols].to_numpy(dtype=float)).all() or (df[cols]<0).any().any():
        raise ValueError('Отрицательные или не конечные значения')
    integers = ['Number', *ML_FEATURE_COLUMNS[:1], *ML_FEATURE_COLUMNS[2:43], 'Max_Distance']
    if not (df[integers] % 1 == 0).all().all() or (df[['Number','Target_quantity']]<1).any().any():
        raise ValueError('Некорректные целочисленные признаки')
    n = df[list(ML_FEATURE_COLUMNS[2:14])].sum(axis=1).to_numpy(dtype=float)
    e = df[list(ML_FEATURE_COLUMNS[14:43])].sum(axis=1).to_numpy(dtype=float)
    density = np.divide(2*e,n*(n-1),out=np.zeros_like(n),where=n>1)
    if (n<1).any() or not np.allclose(density,df.Density,rtol=1e-8,atol=1e-10):
        raise ValueError('Density не соответствует количеству модулей и связей')
    return df


def merge(paths, output, categories=None):
    categories = catalog() if categories is None else list(categories)
    paths = [Path(p).resolve() for p in paths]; output=Path(output).resolve()
    if not paths or len(set(paths))!=len(paths) or output in paths:
        raise ValueError('Укажите различные входные файлы и отдельный выходной файл')
    df=pd.concat([validate(pd.read_csv(p),categories) for p in paths],ignore_index=True)
    df['Number']=np.arange(1,len(df)+1)
    output.parent.mkdir(parents=True,exist_ok=True)
    df.to_csv(output,index=False)
    report={'rows':len(df),'columns':len(df.columns),'coverage':df.Target_name.nunique(),
            'missing_materials': sorted(set(categories)-set(df.Target_name)),
            'identical_rows_diagnostic':int(df.drop(columns='Number').duplicated().sum()),
            'by_quantity':df.groupby('Target_quantity').size().to_dict(),
            'by_material':df.groupby('Target_name').size().to_dict(),
            'score':df.Score.describe().to_dict()}
    return df,report


def make_encoder(categories):
    if len(categories)!=53 or len(set(categories))!=53: raise ValueError('Ожидаются 53 категории')
    return ColumnTransformer([
        ('quantity','passthrough',['Target_quantity']),
        ('material',OneHotEncoder(categories=[list(categories)],drop='first',handle_unknown='error',sparse_output=False),['Target_name']),
        ('numeric','passthrough',list(ML_FEATURE_COLUMNS[2:]))], verbose_feature_names_out=False)


SPLIT_METHOD = 'Stratified by Target_name; identical input features kept together'


def stratified_indices(df, test_size=.2, random_state=42):
    """Allocate test rows by material; identical feature vectors never cross the split.

    Randomized subset-sum within each material, then choose feasible counts
    minimizing squared deviation from proportional quotas at the global target.
    """
    if not 0 < test_size < 1:
        raise ValueError('test_size must be between 0 and 1')
    rng = np.random.default_rng(random_state)
    data = df.reset_index(drop=True)
    target = int(np.ceil(len(data) * test_size))
    options = []
    for name, material in data.groupby('Target_name', sort=True):
        blocks = [g.index.to_numpy() for _, g in material.groupby(list(ML_FEATURE_COLUMNS), sort=False, dropna=False)]
        if len(blocks) < 2:
            raise ValueError(f'Недостаточно различных признаков для материала {name}')
        rng.shuffle(blocks)
        reachable = {0: ()}
        for i, block in enumerate(blocks):
            for count, picked in list(reachable.items()):
                reachable.setdefault(count + len(block), picked + (i,))
        feasible = {k: v for k, v in reachable.items() if 0 < k < len(material)}
        options.append((len(material), blocks, feasible))
    # Dynamic programming across materials preserves the requested total where feasible.
    states = {0: (0., ())}
    for n, blocks, feasible in options:
        next_states = {}
        for total, (cost, counts) in states.items():
            for k in feasible:
                new_total = total + k
                if new_total > target:
                    continue
                new_cost = cost + (k - n * test_size)**2
                if new_total not in next_states or new_cost < next_states[new_total][0]:
                    next_states[new_total] = (new_cost, counts + (k,))
        states = next_states
    if target not in states:
        raise ValueError('Точное разделение невозможно без нарушения групп совпадающих признаков')
    counts = states[target][1]
    te = np.sort(np.concatenate([blocks[i] for (_, blocks, feasible), k in zip(options, counts) for i in feasible[k]]))
    tr = np.setdiff1d(np.arange(len(data)), te)
    return tr, te


def prepare_dataset(df, output_dir, categories=None):
    """Prepare numeric data and stratified holdout without fitting any regressor."""
    import json
    import joblib
    categories = catalog() if categories is None else list(categories)
    df = validate(df, categories)
    X = df[list(ML_FEATURE_COLUMNS)]
    groups = df.Target_name.astype(str) + '|' + df.Target_quantity.astype(str)
    tr, te = stratified_indices(df)
    encoder = make_encoder(categories)
    encoder.fit(X.iloc[tr])
    names = encoder.get_feature_names_out().tolist()
    encoded = pd.DataFrame(encoder.transform(X), columns=names)
    encoded.insert(0, 'Number', df.Number.to_numpy())
    encoded['Score'] = df.Score.to_numpy()
    binary = names[1:53]
    encoded[binary] = encoded[binary].astype(int)
    assert encoded.shape == (len(df), 100)
    assert np.array_equal(encoded[binary].sum(axis=1).to_numpy(), (df.Target_name != categories[0]).astype(int).to_numpy())
    for i, category in enumerate(categories[1:]):
        assert np.array_equal(encoded[binary[i]].to_numpy(), (df.Target_name == category).astype(int).to_numpy())
    assert set(X.iloc[tr].Target_name) == set(X.iloc[te].Target_name)
    assert pd.concat([X.iloc[tr].drop_duplicates(), X.iloc[te].drop_duplicates()]).duplicated().sum() == 0
    out = Path(output_dir); out.mkdir(parents=True, exist_ok=True)
    encoded.to_csv(out/'dataset_encoded.csv', index=False)
    encoded.iloc[tr].to_csv(out/'train_encoded.csv', index=False)
    encoded.iloc[te].to_csv(out/'test_encoded.csv', index=False)
    pd.DataFrame({'Number':df.Number,'group':groups,'split':np.where(np.isin(np.arange(len(df)),te),'test','train')}).to_csv(out/'split.csv',index=False)
    joblib.dump(encoder, out/'encoder.joblib')
    metadata = dict(rows=len(df), columns=100, features=98, categories=categories, dropped_category=categories[0], encoded_columns=names, train_rows=len(tr), test_rows=len(te), train_groups=groups.iloc[tr].nunique(), test_groups=groups.iloc[te].nunique(), missing_train_materials=sorted(set(categories)-set(X.iloc[tr].Target_name)), split=SPLIT_METHOD, random_state=42, test_size=.2, missing_test_materials=sorted(set(categories)-set(X.iloc[te].Target_name)))
    (out/'preprocessing_metadata.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
    return encoded, metadata
