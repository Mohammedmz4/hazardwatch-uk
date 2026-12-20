"""Self-contained MLflow model loaded from source with the trusted fitted bundle."""
import joblib
import mlflow
import numpy as np
import pandas as pd


class BoroughModel(mlflow.pyfunc.PythonModel):
    def load_context(self, context):
        self.bundle = joblib.load(context.artifacts['bundle'])

    def predict(self, context, model_input, params=None):
        b = self.bundle
        x = model_input.loc[:, b['columns']]
        if not np.isfinite(x.to_numpy()).all():
            raise ValueError('Missing or invalid forecast input')
        model, adjustment = b['model'], b['adjustment']
        if b['binary']:
            p = model.predict_proba(x)[:, 1]
            bounded = np.clip(p, 1e-6, 1-1e-6)
            logits = np.log(bounded/(1-bounded)).reshape(-1, 1)
            return pd.DataFrame(dict(probability=p, calibrated=adjustment.predict_proba(logits)[:, 1]))
        p = model.predict(x)
        return pd.DataFrame(dict(expected=p, lower=np.maximum(0, np.ceil(p-adjustment)),
                                 upper=np.floor(p+adjustment)))


mlflow.models.set_model(BoroughModel())
