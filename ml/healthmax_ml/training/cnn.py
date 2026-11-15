"""Neural networks for raw inertial windows. Input normalisation is part of each model, so the exported
ONNX graphs take raw g / rad/s values (n, time, 6)."""

from __future__ import annotations

import torch
from torch import nn


def _block(c_in: int, c_out: int, k: int) -> nn.Sequential:
    return nn.Sequential(nn.Conv1d(c_in, c_out, k, padding=k // 2), nn.BatchNorm1d(c_out), nn.ReLU(inplace=True))


class _Normalised(nn.Module):
    mean: torch.Tensor  # registered buffers
    std: torch.Tensor

    def __init__(self, mean: torch.Tensor, std: torch.Tensor, channels: int):
        super().__init__()
        self.register_buffer("mean", mean.reshape(1, channels, 1).float())
        self.register_buffer("std", std.reshape(1, channels, 1).float())

    def norm(self, x: torch.Tensor) -> torch.Tensor:  # (n, t, c) -> (n, c, t), standardised
        return (x.transpose(1, 2) - self.mean) / self.std


class HARCNN(_Normalised):
    """1-D CNN: 4 conv blocks + global average pooling (~110k parameters)."""

    def __init__(self, mean: torch.Tensor, std: torch.Tensor, n_classes: int = 6, channels: int = 6):
        super().__init__(mean, std, channels)
        self.features = nn.Sequential(
            _block(channels, 64, 7),
            _block(64, 64, 5),
            nn.MaxPool1d(2),
            _block(64, 128, 5),
            _block(128, 128, 3),
            nn.AdaptiveAvgPool1d(1),
        )
        self.head = nn.Sequential(nn.Flatten(), nn.Dropout(0.3), nn.Linear(128, n_classes))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.head(self.features(self.norm(x)))


class HARCNNLSTM(_Normalised):
    """CNN-LSTM: convolutions learn local motion patterns, a bidirectional LSTM models their order over the
    2.56 s window (e.g. the rhythm of steps on stairs). ~200k parameters, well within 8 GB VRAM."""

    def __init__(self, mean: torch.Tensor, std: torch.Tensor, n_classes: int = 6, channels: int = 6):
        super().__init__(mean, std, channels)
        self.conv = nn.Sequential(_block(channels, 64, 5), _block(64, 64, 5), nn.MaxPool1d(2))  # 128 -> 64 steps
        self.lstm = nn.LSTM(64, 64, num_layers=1, batch_first=True, bidirectional=True)
        self.head = nn.Sequential(nn.Dropout(0.3), nn.Linear(128, n_classes))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        h = self.conv(self.norm(x)).transpose(1, 2)  # (n, t, 64)
        out, _ = self.lstm(h)
        return self.head(out.mean(dim=1))


class FallCNN(_Normalised):
    """Lightweight 1-D CNN for 6 s fall windows (300 x 6): ~30k parameters."""

    def __init__(self, mean: torch.Tensor, std: torch.Tensor, channels: int = 6):
        super().__init__(mean, std, channels)
        self.features = nn.Sequential(
            _block(channels, 32, 9),
            nn.MaxPool1d(2),
            _block(32, 48, 7),
            nn.MaxPool1d(2),
            _block(48, 64, 5),
            nn.AdaptiveMaxPool1d(1),
        )
        self.head = nn.Sequential(nn.Flatten(), nn.Dropout(0.3), nn.Linear(64, 2))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.head(self.features(self.norm(x)))
