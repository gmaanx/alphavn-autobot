import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import RobustScaler

from backend.quant.features import FEATURE_COLUMNS


class WalkForwardLGBMModel:
    def __init__(
        self,
        n_estimators: int = 90,
        learning_rate: float = 0.04,
        max_depth: int = 4,
        num_leaves: int = 12,
        min_child_samples: int = 18,
        random_state: int = 42,
    ) -> None:
        self.n_estimators = n_estimators
        self.learning_rate = learning_rate
        self.max_depth = max_depth
        self.num_leaves = num_leaves
        self.min_child_samples = min_child_samples
        self.random_state = random_state
        self._pipeline: Pipeline | None = None
        self._is_fitted: bool = False
        self._prior_prob: float = 0.50

    @property
    def is_fitted(self) -> bool:
        return self._is_fitted

    def fit(self, x_train: pd.DataFrame, y_train: pd.Series) -> "WalkForwardLGBMModel":
        valid_mask = y_train.notna() & x_train[FEATURE_COLUMNS].notna().any(axis=1)
        x_clean = x_train.loc[valid_mask, FEATURE_COLUMNS]
        y_clean = y_train.loc[valid_mask].astype(int)

        if len(x_clean) < 40:
            self._is_fitted = False
            self._prior_prob = float(y_clean.mean()) if len(y_clean) > 0 else 0.50
            return self

        unique_classes = np.unique(y_clean.to_numpy())
        if len(unique_classes) < 2:
            self._is_fitted = False
            self._prior_prob = float(unique_classes[0]) if len(unique_classes) == 1 else 0.50
            return self

        adaptive_min_child = max(8, min(self.min_child_samples, len(x_clean) // 5))
        pipeline = Pipeline(
            steps=[
                ("imputer", SimpleImputer(strategy="median")),
                ("scaler", RobustScaler()),
                (
                    "classifier",
                    LGBMClassifier(
                        n_estimators=self.n_estimators,
                        learning_rate=self.learning_rate,
                        max_depth=self.max_depth,
                        num_leaves=self.num_leaves,
                        min_child_samples=adaptive_min_child,
                        subsample=0.8,
                        subsample_freq=1,
                        colsample_bytree=0.8,
                        reg_alpha=0.5,
                        reg_lambda=1.5,
                        class_weight="balanced",
                        random_state=self.random_state,
                        n_jobs=1,
                        verbosity=-1,
                    ),
                ),
            ]
        )
        pipeline.fit(x_clean, y_clean)
        self._pipeline = pipeline
        self._is_fitted = True
        self._prior_prob = float(y_clean.mean())
        return self

    def predict_proba_up(self, x_eval: pd.DataFrame) -> np.ndarray:
        if len(x_eval) == 0:
            return np.array([], dtype=float)
        if not self._is_fitted or self._pipeline is None:
            return np.full(len(x_eval), self._prior_prob, dtype=float)
        probs = self._pipeline.predict_proba(x_eval[FEATURE_COLUMNS])[:, 1]
        return np.clip(probs.astype(float), 0.02, 0.98)

    def feature_importances(self) -> dict[str, float]:
        if not self._is_fitted or self._pipeline is None:
            return {col: 0.0 for col in FEATURE_COLUMNS}
        clf: LGBMClassifier = self._pipeline.named_steps["classifier"]
        raw = clf.feature_importances_.astype(float)
        total = float(raw.sum())
        if total <= 0:
            return {col: 0.0 for col in FEATURE_COLUMNS}
        return {col: float(val / total) for col, val in zip(FEATURE_COLUMNS, raw)}
