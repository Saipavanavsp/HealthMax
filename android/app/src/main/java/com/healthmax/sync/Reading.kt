package com.healthmax.sync

import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant
import java.time.temporal.ChronoUnit

/** One reading in HealthMax's metric names and units (see backend/app/monitoring/catalog.py). */
data class Reading(val metric: String, val value: Double, val unit: String, val measuredAt: Instant)

object Batches {
    const val SIZE = 500 // the server accepts up to 1000 per request

    fun body(readings: List<Reading>, simulated: Boolean): String {
        val items = JSONArray()
        readings.forEach {
            items.put(
                JSONObject()
                    .put("metric_type", it.metric)
                    .put("value", it.value)
                    .put("unit", it.unit)
                    .put("measured_at", it.measuredAt.truncatedTo(ChronoUnit.SECONDS).toString())
            )
        }
        return JSONObject()
            .put("source", if (simulated) "simulated_device" else "device")
            .put("measurements", items)
            .toString()
    }

    /** Preview text: how many readings of each type, in a stable order. */
    fun summary(readings: List<Reading>): String {
        if (readings.isEmpty()) return "No new readings found in Health Connect."
        val lines = readings.groupBy { it.metric }.toSortedMap().map { (m, rs) -> "${LABELS[m] ?: m}: ${rs.size}" }
        return "Ready to send ${readings.size} readings:\n" + lines.joinToString("\n")
    }

    val LABELS = mapOf(
        "heart_rate" to "Heart rate",
        "spo2" to "Blood oxygen",
        "systolic_bp" to "Systolic blood pressure",
        "diastolic_bp" to "Diastolic blood pressure",
        "respiratory_rate" to "Respiratory rate",
        "body_temperature" to "Body temperature",
        "blood_glucose" to "Blood glucose",
        "weight" to "Weight",
        "steps" to "Steps (hourly totals)",
    )
}

/** Debug builds only: made-up readings, always sent as SIMULATED. They describe no real person. */
object Simulated {
    fun readings(now: Instant, hours: Int = 12, seed: Long = 20261228L): List<Reading> {
        val rng = java.util.Random(seed)
        return (hours downTo 1).flatMap { h ->
            val at = now.truncatedTo(ChronoUnit.HOURS).minus(h.toLong(), ChronoUnit.HOURS)
            listOf(
                Reading("heart_rate", 62.0 + rng.nextInt(27), "bpm", at),
                Reading("spo2", 95.0 + rng.nextInt(5), "%", at),
                Reading("steps", rng.nextInt(900).toDouble(), "steps", at),
            )
        }
    }
}
