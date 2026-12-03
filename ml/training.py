"""Fit and compare four regressors; persist encoder and model together."""
import json
from pathlib import Path
from time import perf_counter
import joblib
import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
class ModelBundle:
    """Explicit encoder + estimator; works across CatBoost/sklearn tag APIs."""
    def __init__(self, encoder, model):
        self.named_steps = {'encoder': encoder, 'model': model}
    def fit(self, X, y):
        z = self.named_steps['encoder'].fit_transform(X)
        self.named_steps['model'].fit(z, y)
        return self
    def predict(self, X):
        return self.named_steps['model'].predict(self.named_steps['encoder'].transform(X))
from core.config import ML_FEATURE_COLUMNS
from .preprocessing import validate, make_encoder, catalog, stratified_indices, SPLIT_METHOD


def models():
    from catboost import CatBoostRegressor
    from xgboost import XGBRegressor
    return {'Linear Regression':LinearRegression(fit_intercept=True),
            'Random Forest':RandomForestRegressor(n_estimators=200,max_depth=5,min_samples_leaf=5,max_features='sqrt',random_state=42,n_jobs=-1),
            'CatBoost':CatBoostRegressor(iterations=500,learning_rate=.05,depth=6,loss_function='RMSE',random_seed=42,verbose=100,allow_writing_files=False),
            'XGBoost':XGBRegressor(n_estimators=500,learning_rate=.05,max_depth=5,subsample=.8,colsample_bytree=.8,reg_alpha=.1,reg_lambda=1,random_state=42,n_jobs=-1,objective='reg:squarederror')}


def train(df, output_dir, categories=None, estimators=None):
    categories=catalog() if categories is None else list(categories)
    df=validate(df,categories)
    X=df[list(ML_FEATURE_COLUMNS)]; y=df.Score
    groups=df.Target_name.astype(str)+'|'+df.Target_quantity.astype(str)
    tr,te=stratified_indices(df)
    if len(te)<2: raise ValueError('Недостаточно тестовых строк')
    out=Path(output_dir); out.mkdir(parents=True,exist_ok=True)
    scores=[]; fitted={}
    for name,est in (models() if estimators is None else estimators).items():
        p=ModelBundle(make_encoder(categories),est)
        t=perf_counter(); p.fit(X.iloc[tr],y.iloc[tr]); fit=perf_counter()-t
        t=perf_counter(); pred=p.predict(X.iloc[te]); elapsed=perf_counter()-t
        ranks=[]
        for g in groups.iloc[te].unique():
            mask=groups.iloc[te].to_numpy()==g
            if mask.sum()>1:
                a=pd.Series(y.iloc[te].to_numpy()[mask]); b=pd.Series(pred[mask]); r=a.rank().corr(b.rank()) if a.nunique()>1 and b.nunique()>1 else np.nan
                if np.isfinite(r): ranks.append(r)
        scores.append(dict(model=name,MAE=mean_absolute_error(y.iloc[te],pred),RMSE=np.sqrt(mean_squared_error(y.iloc[te],pred)),R2=r2_score(y.iloc[te],pred),rank_spearman=float(np.mean(ranks)) if ranks else np.nan,train_seconds=fit,predict_ms_per_row=elapsed*1000/len(te)))
        fitted[name]=p
        joblib.dump(p,out/(name.lower().replace(' ','_')+'.joblib'))
    report=pd.DataFrame(scores).sort_values('RMSE'); best=report.iloc[0].model
    joblib.dump(fitted[best],out/'best_model.joblib')
    enc=fitted[best].named_steps['encoder']; names=enc.get_feature_names_out().tolist()
    assert len(names)==98
    encoded=pd.DataFrame(enc.transform(X),columns=names); encoded.insert(0,'Number',df.Number.to_numpy()); encoded['Score']=y.to_numpy(); encoded.to_csv(out/'dataset_encoded.csv',index=False)
    report.to_csv(out/'metrics.csv',index=False)
    pd.DataFrame({'Number':df.Number,'group':groups,'split':np.where(np.isin(np.arange(len(df)),te),'test','train')}).to_csv(out/'split.csv',index=False)
    metadata=dict(best_model=best,selection='minimum holdout RMSE (provisional)',raw_columns=list(ML_FEATURE_COLUMNS),encoded_columns=names,categories=categories,train_rows=len(tr),test_rows=len(te),split=SPLIT_METHOD,missing_train_materials=sorted(set(categories)-set(X.iloc[tr].Target_name)))
    (out/'model_metadata.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
    if 'Linear Regression' in fitted:
        linear=fitted['Linear Regression']; coef=pd.Series(linear.named_steps['model'].coef_,index=linear.named_steps['encoder'].get_feature_names_out()); print('Linear Regression intercept:',linear.named_steps['model'].intercept_); print(coef.loc[['Density','NVoAD','Max_Distance','NVoBBA']])
    return report,metadata
