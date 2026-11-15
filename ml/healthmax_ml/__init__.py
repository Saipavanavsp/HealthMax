"""HealthMax AI machine-learning package.

Sub-packages mirror the pipeline stages:

* ``datasets``            - dataset download, verification and loading
* ``preprocessing``       - unit handling, resampling, sliding windows
* ``feature_engineering`` - window features shared by training and inference
* ``training``            - training entry points (MLflow-tracked)
* ``evaluation``          - metrics, confusion matrices, anomaly evaluation
* ``models``              - artifact registry (metadata, checksums, loading)
* ``inference``           - HAR / fall-like-event / anomaly inference used by the API
"""

__version__ = "0.3.0"
