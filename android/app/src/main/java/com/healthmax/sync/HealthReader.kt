package com.healthmax.sync

import android.content.Context
import androidx.health.connect.client.HealthConnectClient
import androidx.health.connect.client.permission.HealthPermission
import androidx.health.connect.client.records.BloodGlucoseRecord
import androidx.health.connect.client.records.BloodPressureRecord
import androidx.health.connect.client.records.BodyTemperatureRecord
import androidx.health.connect.client.records.HeartRateRecord
import androidx.health.connect.client.records.OxygenSaturationRecord
import androidx.health.connect.client.records.Record
import androidx.health.connect.client.records.RespiratoryRateRecord
import androidx.health.connect.client.records.StepsRecord
import androidx.health.connect.client.records.WeightRecord
import androidx.health.connect.client.request.AggregateGroupByDurationRequest
import androidx.health.connect.client.request.ReadRecordsRequest
import androidx.health.connect.client.time.TimeRangeFilter
import java.time.Duration
import java.time.Instant
import java.time.temporal.ChronoUnit
import kotlin.reflect.KClass

/** Reads Health Connect (read permissions only) and turns records into HealthMax readings. */
class HealthReader(context: Context) {
    private val client = HealthConnectClient.getOrCreate(context)

    suspend fun missingPermissions(): Set<String> =
        PERMISSIONS - client.permissionController.getGrantedPermissions()

    /** Readings measured in [from, until). Steps are sent as hourly totals for complete hours only. */
    suspend fun read(from: Instant, until: Instant): List<Reading> {
        val granted = client.permissionController.getGrantedPermissions()
        val out = mutableListOf<Reading>()
        val range = TimeRangeFilter.between(from, until)
        if (can(granted, HeartRateRecord::class)) {
            all(HeartRateRecord::class, range).forEach { r ->
                r.samples.forEach { out += Reading("heart_rate", it.beatsPerMinute.toDouble(), "bpm", it.time) }
            }
        }
        if (can(granted, OxygenSaturationRecord::class)) {
            all(OxygenSaturationRecord::class, range).forEach { out += Reading("spo2", it.percentage.value, "%", it.time) }
        }
        if (can(granted, BloodPressureRecord::class)) {
            all(BloodPressureRecord::class, range).forEach {
                out += Reading("systolic_bp", it.systolic.inMillimetersOfMercury, "mmHg", it.time)
                out += Reading("diastolic_bp", it.diastolic.inMillimetersOfMercury, "mmHg", it.time)
            }
        }
        if (can(granted, RespiratoryRateRecord::class)) {
            all(RespiratoryRateRecord::class, range).forEach { out += Reading("respiratory_rate", it.rate, "breaths/min", it.time) }
        }
        if (can(granted, BodyTemperatureRecord::class)) {
            all(BodyTemperatureRecord::class, range).forEach { out += Reading("body_temperature", it.temperature.inCelsius, "degC", it.time) }
        }
        if (can(granted, BloodGlucoseRecord::class)) {
            all(BloodGlucoseRecord::class, range).forEach {
                out += Reading("blood_glucose", it.level.inMilligramsPerDeciliter, "mg/dL", it.time)
            }
        }
        if (can(granted, WeightRecord::class)) {
            all(WeightRecord::class, range).forEach { out += Reading("weight", it.weight.inKilograms, "kg", it.time) }
        }
        if (can(granted, StepsRecord::class)) {
            // Health Connect's aggregate removes overlaps between apps (phone + watch), so steps are not counted
            // twice. Only complete hours are sent: a partial hour would be saved and never updated.
            val start = from.truncatedTo(ChronoUnit.HOURS)
            val end = until.truncatedTo(ChronoUnit.HOURS)
            if (end.isAfter(start)) {
                client.aggregateGroupByDuration(
                    AggregateGroupByDurationRequest(
                        metrics = setOf(StepsRecord.COUNT_TOTAL),
                        timeRangeFilter = TimeRangeFilter.between(start, end),
                        timeRangeSlicer = Duration.ofHours(1),
                    )
                ).forEach { g ->
                    val steps = g.result[StepsRecord.COUNT_TOTAL]
                    if (steps != null && steps > 0) out += Reading("steps", steps.toDouble(), "steps", g.startTime)
                }
            }
        }
        return out.sortedBy { it.measuredAt }
    }

    private suspend fun <T : Record> all(type: KClass<T>, range: TimeRangeFilter): List<T> {
        val records = mutableListOf<T>()
        var token: String? = null
        do {
            val page = client.readRecords(ReadRecordsRequest(recordType = type, timeRangeFilter = range, pageToken = token))
            records += page.records
            token = page.pageToken
        } while (!token.isNullOrEmpty())
        return records
    }

    private fun can(granted: Set<String>, type: KClass<out Record>) = HealthPermission.getReadPermission(type) in granted

    companion object {
        val PERMISSIONS: Set<String> = setOf(
            HealthPermission.getReadPermission(HeartRateRecord::class),
            HealthPermission.getReadPermission(OxygenSaturationRecord::class),
            HealthPermission.getReadPermission(BloodPressureRecord::class),
            HealthPermission.getReadPermission(RespiratoryRateRecord::class),
            HealthPermission.getReadPermission(BodyTemperatureRecord::class),
            HealthPermission.getReadPermission(BloodGlucoseRecord::class),
            HealthPermission.getReadPermission(WeightRecord::class),
            HealthPermission.getReadPermission(StepsRecord::class),
        )

        fun available(context: Context): Boolean =
            HealthConnectClient.getSdkStatus(context) == HealthConnectClient.SDK_AVAILABLE
    }
}
