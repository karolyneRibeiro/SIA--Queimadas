package br.com.projetoa3.siaqueimadas

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.os.Build
import android.os.CancellationSignal
import android.os.Looper
import android.util.Log
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.ExistingWorkPolicy
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.NetworkType
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import com.google.firebase.auth.FirebaseAuth
import com.google.firebase.firestore.FieldValue
import com.google.firebase.firestore.FirebaseFirestore
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.util.concurrent.TimeUnit
import kotlin.coroutines.resume

private const val WORK_NAME = "background_location_upload"
private const val PREFS_NAME = "background_location"
private const val TIMER_WORK_NAME = "background_location_timer_upload"
private val uploadMutex = Mutex()

internal object BackgroundLocationTracking {
    fun enabled(context: Context): Boolean =
        context.getSharedPreferences(PREFS_NAME, 0).getBoolean("enabled", false)

    fun permitted(context: Context): Boolean {
        val foreground = context.checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED ||
            context.checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED
        return foreground && (Build.VERSION.SDK_INT < 29 ||
            context.checkSelfPermission(Manifest.permission.ACCESS_BACKGROUND_LOCATION) == PackageManager.PERMISSION_GRANTED)
    }

    fun lastUploadAt(context: Context): Long =
        context.getSharedPreferences(PREFS_NAME, 0).getLong("lastUploadAtMs", 0)

    fun start(context: Context) {
        require(permitted(context)) { "Autorize a localização o tempo todo antes de ativar." }
        val request = PeriodicWorkRequestBuilder<BackgroundLocationWorker>(15, TimeUnit.MINUTES)
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
            .build()
        WorkManager.getInstance(context).enqueueUniquePeriodicWork(
            WORK_NAME, ExistingPeriodicWorkPolicy.KEEP, request)
        context.getSharedPreferences(PREFS_NAME, 0).edit().putBoolean("enabled", true).apply()
        try {
            startService(context)
        } catch (error: Exception) {
            context.getSharedPreferences(PREFS_NAME, 0).edit().putBoolean("enabled", false).commit()
            WorkManager.getInstance(context).cancelUniqueWork(WORK_NAME)
            throw error
        }
    }

    fun resume(context: Context) {
        if (enabled(context) && permitted(context) && !BackgroundLocationService.running) {
            startService(context)
        }
    }

    private fun startService(context: Context) {
        val intent = Intent(context, BackgroundLocationService::class.java)
        if (Build.VERSION.SDK_INT >= 26) context.startForegroundService(intent)
        else context.startService(intent)
    }

    fun stop(context: Context) {
        context.getSharedPreferences(PREFS_NAME, 0).edit().putBoolean("enabled", false).commit()
        WorkManager.getInstance(context).cancelUniqueWork(WORK_NAME)
        WorkManager.getInstance(context).cancelUniqueWork(TIMER_WORK_NAME)
        context.stopService(Intent(context, BackgroundLocationService::class.java))
    }

    fun enqueueTimerUpload(context: Context) {
        if (!enabled(context) || !permitted(context)) return
        val request = OneTimeWorkRequestBuilder<BackgroundLocationWorker>()
            .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
            .build()
        WorkManager.getInstance(context).enqueueUniqueWork(TIMER_WORK_NAME, ExistingWorkPolicy.KEEP, request)
    }
}

class BackgroundLocationWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result = uploadMutex.withLock { upload() }

    private suspend fun upload(): Result {
        if (!BackgroundLocationTracking.enabled(applicationContext) ||
            !BackgroundLocationTracking.permitted(applicationContext)) return Result.success()
        val lastUpload = BackgroundLocationTracking.lastUploadAt(applicationContext)
        if (lastUpload > 0 && System.currentTimeMillis() - lastUpload in 0..120000) return Result.success()
        val user = FirebaseAuth.getInstance().currentUser
        if (user == null || !user.isAnonymous) return Result.retry()
        val location = try { currentLocation() } catch (error: SecurityException) {
            Log.w("SIALocation", "Permissão de localização removida.", error)
            return Result.success()
        }
        if (location == null) {
            Log.i("SIALocation", "Nenhuma posição recente disponível nesta execução.")
            return Result.success()
        }
        if (!BackgroundLocationTracking.enabled(applicationContext) ||
            !BackgroundLocationTracking.permitted(applicationContext)) return Result.success()
        val values = mapOf(
            "latitude" to location.latitude,
            "longitude" to location.longitude,
            "accuracyMeters" to location.accuracy.toDouble(),
            "capturedAtMs" to location.time.toDouble(),
        )
        return try {
            val task = FirebaseFirestore.getInstance().collection("prototype_devices").document(user.uid)
                .update(mapOf("lastLocation" to values, "lastSeen" to FieldValue.serverTimestamp()))
            val completed = withTimeoutOrNull(20000) {
                suspendCancellableCoroutine<Boolean> { continuation ->
                    task.addOnCompleteListener { result ->
                        if (continuation.isActive) continuation.resume(result.isSuccessful)
                    }
                }
            } == true
            if (completed) {
                applicationContext.getSharedPreferences(PREFS_NAME, 0).edit()
                    .putLong("lastUploadAtMs", System.currentTimeMillis()).apply()
                Result.success()
            } else Result.retry()
        } catch (error: Exception) {
            Log.w("SIALocation", "Falha ao enviar localização.", error)
            Result.retry()
        }
    }

    private suspend fun currentLocation(): Location? {
        val manager = applicationContext.getSystemService(LocationManager::class.java)
        val fine = applicationContext.checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED
        val providers = buildList {
            if (manager.isProviderEnabled(LocationManager.NETWORK_PROVIDER)) add(LocationManager.NETWORK_PROVIDER)
            if (fine && manager.isProviderEnabled(LocationManager.GPS_PROVIDER)) add(LocationManager.GPS_PROVIDER)
        }
        for (provider in providers) {
            val timeoutMs = if (provider == LocationManager.NETWORK_PROVIDER) 8000L else 20000L
            val location = currentLocationFrom(manager, provider, timeoutMs)
            if (location != null && location.latitude.isFinite() && location.latitude in -90.0..90.0 &&
                location.longitude.isFinite() && location.longitude in -180.0..180.0 &&
                location.hasAccuracy() && location.accuracy in 0f..1000f &&
                location.time > 0 && System.currentTimeMillis() - location.time in -300000L..600000L) {
                return location
            }
        }
        return null
    }

    private suspend fun currentLocationFrom(
        manager: LocationManager, provider: String, timeoutMs: Long,
    ): Location? = withTimeoutOrNull(timeoutMs) {
        suspendCancellableCoroutine<Location?> { continuation ->
            val cancellation = CancellationSignal()
            var listener: LocationListener? = null
            continuation.invokeOnCancellation {
                cancellation.cancel()
                listener?.let(manager::removeUpdates)
            }
            if (Build.VERSION.SDK_INT >= 30) {
                manager.getCurrentLocation(provider, cancellation, applicationContext.mainExecutor) { location ->
                    if (continuation.isActive) continuation.resume(location)
                }
            } else {
                listener = object : LocationListener {
                    override fun onLocationChanged(location: Location) {
                        manager.removeUpdates(this)
                        if (continuation.isActive) continuation.resume(location)
                    }
                    override fun onProviderDisabled(disabledProvider: String) {
                        manager.removeUpdates(this)
                        if (continuation.isActive) continuation.resume(null)
                    }
                }
                manager.requestSingleUpdate(provider, listener!!, Looper.getMainLooper())
            }
        }
    }

}
