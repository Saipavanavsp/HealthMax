# Anomaly detection: planted-episode evaluation (SIMULATED data)

Protocol: 1001-1030 (evaluation only; development uses 1-10); 60 days per patient; last 14 complete days analysed against the previous 42.

| Decision | Episode days found | Day precision | False alarms / normal day | Per 30 normal days | Episodes detected |
| --- | --- | --- | --- | --- | --- |
| robust_z | 90/90 (100%) | 0.89 | 3.3% | 1.0 | 30 |
| isolation_forest | 71/90 (79%) | 0.70 | 9.4% | 2.82 | 27 |
| autoencoder | 90/90 (100%) | 0.66 | 13.9% | 4.18 | 30 |
| ensemble | 90/90 (100%) | 0.81 | 6.4% | 1.91 | 30 |

Contributing measurements on detected episode days (share of listed deviations):

- heart_rate_mean: 27%
- heart_rate_night: 27%
- body_temperature_mean: 19%
- sleep_duration_total: 6%
- respiratory_rate_mean: 5%
- systolic_bp_mean: 5%
- diastolic_bp_mean: 4%
- active_minutes_total: 3%
- steps_total: 2%
- weight_mean: 2%
- blood_glucose_mean: 1%

Simulated data only; not evidence of clinical or real-world performance.
