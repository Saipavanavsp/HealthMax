# Anomaly detection: planted-episode evaluation (SIMULATED data)

Protocol: 2001-2030 (evaluation only; development uses 1-10); 60 days per patient; last 14 complete days analysed against the previous 42.

| Decision | Episode days found | Day precision | False alarms / normal day | Per 30 normal days | Episodes detected |
| --- | --- | --- | --- | --- | --- |
| robust_z | 90/90 (100%) | 0.92 | 2.4% | 0.73 | 30 |
| isolation_forest | 71/90 (79%) | 0.62 | 13.0% | 3.91 | 27 |
| autoencoder | 90/90 (100%) | 0.56 | 21.8% | 6.55 | 30 |
| ensemble | 90/90 (100%) | 0.74 | 9.7% | 2.91 | 30 |

Contributing measurements on detected episode days (share of listed deviations):

- heart_rate_night: 27%
- heart_rate_mean: 27%
- body_temperature_mean: 20%
- systolic_bp_mean: 7%
- sleep_duration_total: 5%
- respiratory_rate_mean: 5%
- weight_mean: 3%
- diastolic_bp_mean: 2%
- blood_glucose_mean: 2%
- steps_total: 1%
- active_minutes_total: 1%

Simulated data only; not evidence of clinical or real-world performance.
