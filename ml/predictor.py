from pathlib import Path
import json
import joblib
import pandas as pd
from core.config import ML_FEATURE_COLUMNS
from core.ml_features import extract_static_features, extract_ml_features

class Predictor:
    def __init__(self, path):
        path=Path(path)
        meta=json.loads((path.parent/'model_metadata.json').read_text(encoding='utf-8'))
        if meta['raw_columns']!=list(ML_FEATURE_COLUMNS): raise ValueError('Несовместимая схема ML')
        self.pipeline=joblib.load(path) # load only trusted project artifacts
        if list(self.pipeline.named_steps['encoder'].get_feature_names_out())!=meta['encoded_columns']: raise ValueError('Несовместимый encoder')
    def prepare(self, engine):
        static=extract_static_features(engine)
        def score(poses):
            row=extract_ml_features(engine,poses,static_features=static)
            return float(self.pipeline.predict(pd.DataFrame([row],columns=ML_FEATURE_COLUMNS))[0])
        return score
