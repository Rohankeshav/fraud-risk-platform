# M3 walkthrough: offline model

Milestone 3 trains three approaches on a time-ordered split and writes a model artifact plus
a model card. It does not score live events.

**The ULB file was not available here, so no ULB metrics were measured.** The trainer was
tested on synthetic rows written by the test. Those synthetic metrics are not portfolio
results. Run `uv run fraud-risk-train` after `data/creditcard.csv` is in place, and read
`artifacts/model_card.md`. `artifacts/` is git-ignored.

## Files

### `src/fraud_risk/features.py`

One function builds the model input: `time_seconds`, `V1`..`V28`, `amount`. The label is not
in `FEATURE_NAMES`. Milestone 4 calls this same function.

### `src/fraud_risk/model/split.py`

Rows are sorted by time, then source row. The first 60% are training, the next 20% are
validation, and the last 20% are test. A random shuffle would leak later transactions into
training. The validation slice exists so the decision threshold is not chosen on the test
slice.

### `src/fraud_risk/model/rules.py`

The baseline flags a row when the amount is at least the training 99th percentile, or when
the largest absolute z-score across `V1`..`V28` is at least 4. Means, standard deviations,
and the amount cutoff are fit on training rows only. The rules do not assign a meaning to
any component.

### `src/fraud_risk/model/metrics.py`

Precision, recall, and PR-AUC (average precision). Accuracy is not reported: a model that
never flags fraud can look accurate on this imbalanced label. The threshold is the
validation score with the best F1. Ties keep the higher threshold.

### `src/fraud_risk/model/train.py`

Logistic regression uses a scaler fit on training rows only, and `class_weight="balanced"`.
The tree is `HistGradientBoostingClassifier` with `random_state=42`. The saved model is the
learned model with the higher validation PR-AUC, unless the rules baseline beats both on
that same validation PR-AUC. Test metrics are written after the choice.

`fraud-risk-train` writes `artifacts/model.joblib`, `model_card.json`, and `model_card.md`.

## Interview questions

**Q1. Why not shuffle before the split?**
The file is ordered in time. A random split lets the model train on transactions that
happened after the ones it is tested on. The split sorts by `Time` and cuts that order.

**Q2. Why choose the threshold on validation rather than test?**
The test slice is the estimate of how the fixed decision rule behaves on later data. Tuning
the threshold on test would make that estimate optimistic.

**Q3. Why is the scaler fit only on training rows?**
The scaler's mean and variance are part of the model. Fitting them on validation or test
would leak those rows into training.
