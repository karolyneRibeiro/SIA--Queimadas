package br.com.projetoa3.siaqueimadas

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.location.Location
import android.location.LocationListener
import android.location.LocationManager
import android.net.Uri
import android.os.Build
import android.os.CancellationSignal
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.provider.Settings
import android.view.WindowManager
import com.facebook.react.bridge.*
import com.facebook.react.ReactPackage
import com.facebook.react.uimanager.ViewManager
import org.json.JSONObject

class EmergencyAlertsModule(private val context: ReactApplicationContext) :
    ReactContextBaseJavaModule(context) {
    override fun getName() = "EmergencyAlerts"

    @ReactMethod
    fun getAutomaticAlertsOptIn(promise: Promise) {
        promise.resolve(context.getSharedPreferences("emergency", 0)
            .getBoolean("automaticAlertsOptIn", false))
    }

    @ReactMethod
    fun setAutomaticAlertsOptIn(enabled: Boolean, promise: Promise) {
        context.getSharedPreferences("emergency", 0).edit()
            .putBoolean("automaticAlertsOptIn", enabled).apply()
        promise.resolve(null)
    }

    @ReactMethod
    fun showMonitoringNotice(json: String, simulation: Boolean, promise: Promise) {
        try {
            val payload = JSONObject(json)
            if (!simulation && !context.getSharedPreferences("emergency", 0)
                    .getBoolean("automaticAlertsOptIn", false)) {
                promise.resolve(false)
                return
            }
            val detail = payload.optString("instrucao").trim()
            require(detail.isNotEmpty() && detail.length <= 500)
            val manager = context.getSystemService(NotificationManager::class.java)
            if (!manager.areNotificationsEnabled()) {
                promise.resolve(false)
                return
            }
            val channelId = "fire_monitoring_v1"
            if (Build.VERSION.SDK_INT >= 26) {
                manager.createNotificationChannel(NotificationChannel(
                    channelId, "Avisos de monitoramento", NotificationManager.IMPORTANCE_DEFAULT
                ).apply { setSound(null, null) })
            }
            val open = PendingIntent.getActivity(context, 0,
                Intent(context, MainActivity::class.java)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
            val title = if (simulation) "SIMULAÇÃO — possível foco" else "Possível foco nas proximidades"
            val notice = (if (Build.VERSION.SDK_INT >= 26)
                Notification.Builder(context, channelId) else Notification.Builder(context))
                .setSmallIcon(android.R.drawable.ic_dialog_info)
                .setContentTitle(title)
                .setContentText(detail)
                .setStyle(Notification.BigTextStyle().bigText(detail))
                .setCategory(Notification.CATEGORY_STATUS)
                .setAutoCancel(true)
                .setContentIntent(open)
                .build()
            manager.notify(if (simulation) 5002 else 5001, notice)
            promise.resolve(true)
        } catch (error: Exception) {
            promise.reject("MONITORING_NOTICE_FAILED", error.message, error)
        }
    }

    @ReactMethod
    fun getDeviceInfo(promise: Promise) {
        val (versionName, versionCode) = installedVersion(context)
        promise.resolve(Arguments.createMap().apply {
            putString("model", Build.MODEL.trim().take(80).ifBlank { "Android" })
            putString("manufacturer", Build.MANUFACTURER.trim().take(80))
            putString("versionName", versionName)
            putInt("versionCode", versionCode)
        })
    }

    @ReactMethod
    fun getCurrentLocation(promise: Promise) {
        val fine = context.checkSelfPermission(Manifest.permission.ACCESS_FINE_LOCATION) == PackageManager.PERMISSION_GRANTED
        val coarse = context.checkSelfPermission(Manifest.permission.ACCESS_COARSE_LOCATION) == PackageManager.PERMISSION_GRANTED
        if (!fine && !coarse) {
            promise.resolve(null)
            return
        }
        val manager = context.getSystemService(LocationManager::class.java)
        val provider = when {
            manager.isProviderEnabled(LocationManager.NETWORK_PROVIDER) -> LocationManager.NETWORK_PROVIDER
            fine && manager.isProviderEnabled(LocationManager.GPS_PROVIDER) -> LocationManager.GPS_PROVIDER
            else -> null
        }
        if (provider == null) {
            promise.resolve(null)
            return
        }
        val handler = Handler(Looper.getMainLooper())
        val cancellation = CancellationSignal()
        var completed = false
        var listener: LocationListener? = null
        val timeout = Runnable {
            if (!completed) {
                cancellation.cancel()
                listener?.let(manager::removeUpdates)
                completed = true
                promise.resolve(null)
            }
        }
        fun finish(location: Location?) {
            if (completed) return
            completed = true
            handler.removeCallbacks(timeout)
            listener?.let(manager::removeUpdates)
            promise.resolve(location?.let {
                Arguments.createMap().apply {
                    putDouble("latitude", it.latitude)
                    putDouble("longitude", it.longitude)
                    putDouble("accuracyMeters", it.accuracy.toDouble())
                    putDouble("capturedAtMs", it.time.toDouble())
                }
            })
        }
        try {
            handler.postDelayed(timeout, 15000)
            if (Build.VERSION.SDK_INT >= 30) {
                manager.getCurrentLocation(provider, cancellation, context.mainExecutor) { finish(it) }
            } else {
                listener = object : LocationListener {
                    override fun onLocationChanged(location: Location) = finish(location)
                    override fun onProviderDisabled(disabledProvider: String) = finish(null)
                }
                manager.requestSingleUpdate(provider, listener!!, Looper.getMainLooper())
            }
        } catch (error: Exception) {
            finish(null)
        }
    }

    @ReactMethod
    fun getBackgroundLocationStatus(promise: Promise) {
        promise.resolve(Arguments.createMap().apply {
            putBoolean("enabled", BackgroundLocationTracking.enabled(context))
            putBoolean("permitted", BackgroundLocationTracking.permitted(context))
            putDouble("lastUploadAtMs", BackgroundLocationTracking.lastUploadAt(context).toDouble())
        })
    }

    @ReactMethod
    fun startBackgroundLocation(promise: Promise) {
        try {
            BackgroundLocationTracking.start(context)
            promise.resolve(null)
        } catch (error: Exception) {
            promise.reject("BACKGROUND_LOCATION_FAILED", error.message, error)
        }
    }

    @ReactMethod
    fun stopBackgroundLocation(promise: Promise) {
        BackgroundLocationTracking.stop(context)
        promise.resolve(null)
    }

    @ReactMethod
    fun getUpdateInfo(promise: Promise) {
        UiThreadUtil.runOnUiThread {
            val activity = context.currentActivity as? MainActivity
            if (activity == null) promise.reject("NO_ACTIVITY", "Abra o aplicativo para consultar atualizações.")
            else promise.resolve(activity.getUpdateInfo())
        }
    }

    @ReactMethod
    fun checkForUpdates(promise: Promise) {
        UiThreadUtil.runOnUiThread {
            val activity = context.currentActivity as? MainActivity
            if (activity == null) promise.reject("NO_ACTIVITY", "Abra o aplicativo para consultar atualizações.")
            else activity.checkForUpdates { promise.resolve(activity.getUpdateInfo()) }
        }
    }

    @ReactMethod
    fun changeTesterAccount(promise: Promise) {
        UiThreadUtil.runOnUiThread {
            val activity = context.currentActivity as? MainActivity
            if (activity == null) promise.reject("NO_ACTIVITY", "Abra o aplicativo para entrar como testador.")
            else activity.changeTesterAccount { promise.resolve(activity.getUpdateInfo()) }
        }
    }

    @ReactMethod
    fun enterBackground(promise: Promise) {
        UiThreadUtil.runOnUiThread {
            val activity = context.currentActivity
            if (activity == null) promise.reject("NO_ACTIVITY", "Abra o aplicativo para concluir a configuração.")
            else {
                activity.moveTaskToBack(true)
                promise.resolve(null)
            }
        }
    }

    @ReactMethod
    fun scheduleLockScreenTest(alertType: String, promise: Promise) {
        try {
            require(alertType in listOf("populacao", "servicos"))
            val manager = context.getSystemService(NotificationManager::class.java)
            check(manager.areNotificationsEnabled()) { "Autorize as notificações antes do teste." }
            check(Build.VERSION.SDK_INT < 34 || manager.canUseFullScreenIntent()) { "Autorize tela cheia antes do teste." }
            check(!context.getSharedPreferences("emergency", 0).contains("active")) { "Confirme o alerta ativo antes de testar." }
            val payload = JSONObject().put("tipo_alerta", alertType).put("nivel_perigo", "alto")
                .put("instrucao", "SIMULAÇÃO LOCAL — teste de tela bloqueada, nenhuma ocorrência real.")
            if (alertType == "servicos") payload.put("coordenadas", "-23.5505, -46.6333")
            val intent = Intent(context, EmergencyAlertService::class.java)
                .setAction(EmergencyAlertService.ACTION_TEST).putExtra("payload", payload.toString())
            if (Build.VERSION.SDK_INT >= 26) context.startForegroundService(intent) else context.startService(intent)
            promise.resolve(null)
        } catch (error: Exception) {
            promise.reject("LOCK_TEST_FAILED", error.message, error)
        }
    }

    @ReactMethod
    fun showAlert(json: String, background: Boolean, messageId: String, promise: Promise) {
        try {
            val payload = JSONObject(json)
            require(payload.getString("tipo_alerta") in listOf("populacao", "servicos"))
            require(payload.getString("instrucao").isNotBlank())
            require(payload.getString("nivel_perigo").isNotBlank())
            val prefs = context.getSharedPreferences("emergency", 0)
            if (messageId.isNotBlank() && prefs.getString("lastMessageId", "") == messageId) {
                promise.resolve(null)
                return
            }
            prefs.edit().putString("active", json)
                .putString("lastMessageId", messageId)
                .putLong("receivedAt", System.currentTimeMillis()).apply()
            val intent = Intent(context, EmergencyAlertService::class.java)
                .putExtra("background", background)
            try {
                if (Build.VERSION.SDK_INT >= 26) context.startForegroundService(intent)
                else context.startService(intent)
            } catch (error: RuntimeException) {
                // Preserve the alert and provide a user-initiated path if Android denies FGS.
                EmergencyAlertService.postFallback(context)
                promise.reject("ALERT_BACKGROUND_RESTRICTED", "Android restringiu a sirene. Abra a notificação para ver o alerta.", error)
                return
            }
            if (!background) configureWindow(true)
            promise.resolve(null)
        } catch (error: Exception) {
            promise.reject("ALERT_FAILED", error)
        }
    }

    @ReactMethod
    fun getActiveAlert(promise: Promise) {
        val prefs = context.getSharedPreferences("emergency", 0)
        val active = prefs.getString("active", null)
        UiThreadUtil.runOnUiThread { EmergencyAlertService.instance?.removeOverlay() }
        configureWindow(active != null)
        promise.resolve(active?.let { JSONObject(it).put("received_at", prefs.getLong("receivedAt", 0)).toString() })
    }

    @ReactMethod
    fun acknowledge(promise: Promise) {
        context.getSharedPreferences("emergency", 0).edit().remove("active").apply()
        context.stopService(Intent(context, EmergencyAlertService::class.java))
        context.getSystemService(NotificationManager::class.java).cancel(EmergencyAlertService.NOTIFICATION_ID)
        configureWindow(false)
        promise.resolve(null)
    }

    private fun configureWindow(active: Boolean) {
        UiThreadUtil.runOnUiThread {
            val activity = context.currentActivity ?: return@runOnUiThread
            if (Build.VERSION.SDK_INT >= 27) {
                // The React Activity is configuration/foreground UI only.
                // Only EmergencyAlertActivity may cover the secure lock screen.
                activity.setShowWhenLocked(false)
                activity.setTurnScreenOn(false)
            } else {
                val legacy = WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED or
                    WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON
                activity.window.clearFlags(legacy)
            }
            if (active) activity.window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
            else activity.window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        }
    }

    @ReactMethod
    fun getCapabilities(promise: Promise) {
        val manager = context.getSystemService(NotificationManager::class.java)
        val power = context.getSystemService(PowerManager::class.java)
        val filter = manager.currentInterruptionFilter
        val alarmAllowed = try {
            val policy = if (Build.VERSION.SDK_INT >= 30) manager.consolidatedNotificationPolicy
                else manager.notificationPolicy
            filter == NotificationManager.INTERRUPTION_FILTER_ALL ||
            filter == NotificationManager.INTERRUPTION_FILTER_ALARMS ||
            (filter == NotificationManager.INTERRUPTION_FILTER_PRIORITY &&
                policy.priorityCategories and
                    NotificationManager.Policy.PRIORITY_CATEGORY_ALARMS != 0)
        } catch (_: SecurityException) { false }
        val values = Arguments.createMap().apply {
            putBoolean("overlay", Settings.canDrawOverlays(context))
            putBoolean("battery", power.isIgnoringBatteryOptimizations(context.packageName))
            putBoolean("fullScreen", Build.VERSION.SDK_INT < 34 || manager.canUseFullScreenIntent())
            putBoolean("notifications", manager.areNotificationsEnabled())
            putBoolean("alarmAllowed", alarmAllowed)
        }
        promise.resolve(values)
    }

    @ReactMethod
    fun getSetupStage(promise: Promise) {
        promise.resolve(context.getSharedPreferences("setup", 0).getInt("stage", 0))
    }

    @ReactMethod
    fun setSetupStage(stage: Int, promise: Promise) {
        if (stage !in 0..5) {
            promise.reject("INVALID_SETUP_STAGE", "Etapa de configuração inválida.")
            return
        }
        context.getSharedPreferences("setup", 0).edit().putInt("stage", stage).commit()
        promise.resolve(null)
    }

    @ReactMethod
    fun openSettings(kind: String, promise: Promise) {
        try {
            val uri = Uri.parse("package:" + context.packageName)
            val intent = when (kind) {
                "overlay" -> Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION, uri)
                "battery" -> Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, uri)
                "fullscreen" -> if (Build.VERSION.SDK_INT >= 34)
                    Intent(Settings.ACTION_MANAGE_APP_USE_FULL_SCREEN_INTENT, uri)
                    else Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS)
                        .putExtra(Settings.EXTRA_APP_PACKAGE, context.packageName)
                "dnd" -> Intent(Settings.ACTION_SOUND_SETTINGS)
                "backgroundLocation" -> Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, uri)
                else -> Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, uri)
            }
            context.startActivity(intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            promise.resolve(null)
        } catch (error: Exception) {
            promise.reject("SETTINGS_FAILED", "Configuração indisponível neste aparelho.", error)
        }
    }
}

class EmergencyAlertsPackage : ReactPackage {
    override fun createNativeModules(context: ReactApplicationContext): List<NativeModule> =
        listOf(EmergencyAlertsModule(context))
    override fun createViewManagers(context: ReactApplicationContext): List<ViewManager<*, *>> = emptyList()
}
