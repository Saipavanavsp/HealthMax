"""Shared constants. Changing any of these requires retraining the models."""

from __future__ import annotations

GRAVITY_MS2 = 9.80665

# Human activity recognition (UCI HAR conventions)
HAR_SAMPLE_RATE_HZ = 50
HAR_WINDOW = 128  # 2.56 s
HAR_STEP = 64  # 50 % overlap
HAR_CHANNELS = ("acc_x", "acc_y", "acc_z", "gyro_x", "gyro_y", "gyro_z")  # acc in g (incl. gravity), gyro in rad/s

# Order matches UCI HAR activity_labels.txt (ids 1..6).
ACTIVITY_LABELS: tuple[str, ...] = (
    "walking",
    "walking_upstairs",
    "walking_downstairs",
    "sitting",
    "standing",
    "lying",
)
ACTIVITY_DISPLAY = {
    "walking": "Walking",
    "walking_upstairs": "Walking upstairs",
    "walking_downstairs": "Walking downstairs",
    "sitting": "Sitting",
    "standing": "Standing",
    "lying": "Lying down",
}

# Fall-like event detection
FALL_SAMPLE_RATE_HZ = 50
FALL_WINDOW_SECONDS = 6.0
