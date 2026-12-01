package br.com.projetoa3.siaqueimadas

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.util.Log

private const val CHANNEL_ID = "sia_background_location"
private const val NOTIFICATION_ID = 5003
private const val LOCATION_INTERVAL_MS = 15 * 60 * 1000L

class BackgroundLocationService : Service() {
    companion object {
        @Volatile var running = false
            private set
    }
    private val handler = Handler(Looper.getMainLooper())
    private val tick = object : Runnable {
        override fun run() {
            if (!BackgroundLocationTracking.enabled(this@BackgroundLocationService) ||
                !BackgroundLocationTracking.permitted(this@BackgroundLocationService)) {
                stopSelf()
                return
            }
            BackgroundLocationTracking.enqueueTimerUpload(this@BackgroundLocationService)
            handler.postDelayed(this, LOCATION_INTERVAL_MS)
        }
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (!BackgroundLocationTracking.enabled(this) || !BackgroundLocationTracking.permitted(this)) {
            stopSelf()
            return START_NOT_STICKY
        }
        try {
            if (Build.VERSION.SDK_INT >= 26) {
                getSystemService(NotificationManager::class.java).createNotificationChannel(
                    NotificationChannel(CHANNEL_ID, "Localização em segundo plano", NotificationManager.IMPORTANCE_LOW),
                )
            }
            val openApp = PendingIntent.getActivity(
                this, 0, Intent(this, MainActivity::class.java),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE,
            )
            val notification = (if (Build.VERSION.SDK_INT >= 26) Notification.Builder(this, CHANNEL_ID)
                else Notification.Builder(this))
                .setSmallIcon(android.R.drawable.ic_menu_mylocation)
                .setContentTitle("Localização ativa")
                .setContentText("O SIA-Queimadas atualiza sua posição a cada 15 minutos.")
                .setContentIntent(openApp)
                .setOngoing(true)
                .build()
            if (Build.VERSION.SDK_INT >= 29) {
                startForeground(NOTIFICATION_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_LOCATION)
            } else {
                startForeground(NOTIFICATION_ID, notification)
            }
            running = true
        } catch (error: Exception) {
            running = false
            Log.e("SIALocation", "Não foi possível iniciar o serviço de localização.", error)
            stopSelf()
            return START_NOT_STICKY
        }
        handler.removeCallbacks(tick)
        handler.post(tick)
        return START_STICKY
    }

    override fun onDestroy() {
        running = false
        handler.removeCallbacks(tick)
        super.onDestroy()
    }
}
