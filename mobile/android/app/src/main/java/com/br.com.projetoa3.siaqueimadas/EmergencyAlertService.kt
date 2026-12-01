package br.com.projetoa3.siaqueimadas

import android.app.*
import android.content.*
import android.content.pm.ServiceInfo
import android.graphics.PixelFormat
import android.media.AudioAttributes
import android.media.AudioManager
import android.media.MediaPlayer
import android.net.Uri
import android.os.*
import android.provider.Settings
import android.util.Log
import android.view.*
import android.widget.Toast
import org.json.JSONObject

class EmergencyAlertService : Service() {
    private var player: MediaPlayer? = null
    private var overlay: View? = null
    private var originalVolume: Int? = null
    private val handler = Handler(Looper.getMainLooper())
    private var pendingTest: Runnable? = null
    private var testWakeLock: PowerManager.WakeLock? = null

    private fun releaseTestWakeLock() {
        testWakeLock?.let { if (it.isHeld) it.release() }
        testWakeLock = null
    }

    companion object {
        const val NOTIFICATION_ID = 4001
        private const val TEST_NOTIFICATION_ID = 4002
        private const val CHANNEL_ID = "emergency_alerts_v1"
        private const val TEST_CHANNEL_ID = "emergency_tests"
        const val ACTION_TEST = "sia.LOCAL_LOCK_TEST"
        private const val ACTION_CANCEL_TEST = "sia.CANCEL_LOCK_TEST"
        var instance: EmergencyAlertService? = null
            private set

        private fun notification(context: Context, fullScreen: Boolean, waiting: Boolean = false): Notification {
            val manager = context.getSystemService(NotificationManager::class.java)
            val channelId = if (waiting) TEST_CHANNEL_ID else CHANNEL_ID
            val alert = if (waiting) null else runCatching {
                context.getSharedPreferences("emergency", 0).getString("active", null)?.let { JSONObject(it) }
            }.getOrNull()
            val citizen = alert?.optString("tipo_alerta") == "populacao"
            val instruction = alert?.optString("instrucao").orEmpty()
            val coordinates = if (citizen) "" else alert?.optString("coordenadas").orEmpty()
            val details = if (coordinates.isBlank()) instruction else "$instruction | Coordenadas: $coordinates"
            if (Build.VERSION.SDK_INT >= 26) {
                val channel = NotificationChannel(channelId,
                    if (waiting) "Teste local programado" else "Alertas de queimadas",
                    if (waiting) NotificationManager.IMPORTANCE_LOW else NotificationManager.IMPORTANCE_HIGH)
                channel.setSound(null, null)
                channel.lockscreenVisibility = Notification.VISIBILITY_PUBLIC
                manager.createNotificationChannel(channel)
            }
            val open = Intent(context, if (waiting) MainActivity::class.java else EmergencyAlertActivity::class.java)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP)
            val options = if (Build.VERSION.SDK_INT >= 35) ActivityOptions.makeBasic().apply {
                setPendingIntentCreatorBackgroundActivityStartMode(ActivityOptions.MODE_BACKGROUND_ACTIVITY_START_ALLOWED)
            }.toBundle() else null
            val pending = PendingIntent.getActivity(context, if (waiting) 1 else 0, open,
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE, options)
            val builder = if (Build.VERSION.SDK_INT >= 26) Notification.Builder(context, channelId)
                else Notification.Builder(context)
            builder.setSmallIcon(android.R.drawable.ic_dialog_alert)
                .setContentTitle(if (waiting) "Teste local em 10 segundos" else if (citizen) "ALERTA DE QUEIMADA" else "ACIONAMENTO DE RESGATE")
                .setContentText(if (waiting) "Bloqueie a tela. Este teste não usa o Firebase." else details.ifBlank { "Toque para ler e confirmar o alerta." })
                .setCategory(Notification.CATEGORY_ALARM)
                .setVisibility(Notification.VISIBILITY_PUBLIC)
                .setOngoing(true)
                .setContentIntent(pending)
            if (!waiting && details.isNotBlank()) builder.setStyle(Notification.BigTextStyle().bigText(details))
            if (Build.VERSION.SDK_INT < 26) builder.setPriority(Notification.PRIORITY_HIGH)
            if (waiting) {
                val cancel = PendingIntent.getService(context, 2,
                    Intent(context, EmergencyAlertService::class.java).setAction(ACTION_CANCEL_TEST),
                    PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
                builder.addAction(Notification.Action.Builder(null, "Cancelar teste", cancel).build())
            }
            if (fullScreen && (Build.VERSION.SDK_INT < 34 || manager.canUseFullScreenIntent())) {
                builder.setFullScreenIntent(pending, true)
            }
            return builder.build()
        }

        fun postFallback(context: Context) {
            val manager = context.getSystemService(NotificationManager::class.java)
            if (manager.areNotificationsEnabled()) manager.notify(NOTIFICATION_ID, notification(context, true))
        }
    }

    override fun onCreate() {
        super.onCreate()
        instance = this
    }

    override fun onBind(intent: Intent?) = null

    private fun foreground(id: Int, message: Notification) {
        if (Build.VERSION.SDK_INT >= 29) startForeground(id, message, ServiceInfo.FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK)
        else startForeground(id, message)
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_CANCEL_TEST) {
            if (pendingTest != null) stopSelf()
            return START_NOT_STICKY
        }
        pendingTest?.let { handler.removeCallbacks(it) }
        pendingTest = null
        releaseTestWakeLock()
        if (intent?.action == ACTION_TEST) {
            foreground(TEST_NOTIFICATION_ID, notification(this, false, true))
            val raw = intent.getStringExtra("payload") ?: run { stopSelf(); return START_NOT_STICKY }
            testWakeLock = getSystemService(PowerManager::class.java)
                .newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "$packageName:lock-test")
                .apply { acquire(30_000) }
            pendingTest = Runnable {
                pendingTest = null
                val prefs = getSharedPreferences("emergency", 0)
                if (!prefs.contains("active")) {
                    prefs.edit().putString("active", raw).putString("lastMessageId", "")
                        .putLong("receivedAt", System.currentTimeMillis()).apply()
                    presentAlert(true)
                }
                getSystemService(NotificationManager::class.java).cancel(TEST_NOTIFICATION_ID)
                releaseTestWakeLock()
            }.also { handler.postDelayed(it, 10_000) }
        } else {
            getSystemService(NotificationManager::class.java).cancel(TEST_NOTIFICATION_ID)
            presentAlert(intent?.getBooleanExtra("background", true) ?: true)
        }
        return START_NOT_STICKY
    }

    private fun presentAlert(background: Boolean) {
        val prefs = getSharedPreferences("emergency", 0)
        val json = prefs.getString("active", null)
        if (json == null) { stopSelf(); return }
        foreground(NOTIFICATION_ID, notification(this, background))
        startSiren()
        removeOverlay()
        val keyguard = getSystemService(KeyguardManager::class.java)
        if (background && Settings.canDrawOverlays(this) && !keyguard.isKeyguardLocked) {
            showOverlay(JSONObject(json))
        } else if (background && !keyguard.isKeyguardLocked) {
            Log.w("SIAAlerts", "Sobreposição não autorizada; a tela desbloqueada exibe apenas a notificação.")
        }
        Log.i("SIAAlerts", "Alerta ativo; background=$background; locked=" +
            keyguard.isKeyguardLocked + "; receivedAt=" + prefs.getLong("receivedAt", 0))
    }

    private fun startSiren() {
        if (player != null) return
        try {
            val audio = getSystemService(AudioManager::class.java)
            originalVolume = audio.getStreamVolume(AudioManager.STREAM_ALARM)
            audio.setStreamVolume(AudioManager.STREAM_ALARM, audio.getStreamMaxVolume(AudioManager.STREAM_ALARM), 0)
            val siren = MediaPlayer()
            player = siren
            siren.setAudioAttributes(AudioAttributes.Builder()
                .setUsage(AudioAttributes.USAGE_ALARM)
                .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION).build())
            resources.openRawResourceFd(R.raw.siren).use { asset ->
                siren.setDataSource(asset.fileDescriptor, asset.startOffset, asset.length)
            }
            siren.isLooping = true
            siren.setWakeMode(applicationContext, PowerManager.PARTIAL_WAKE_LOCK)
            siren.prepare()
            siren.start()
        } catch (error: Exception) {
            Log.e("SIAAlerts", "Falha na sirene; alerta visual permanece disponível.", error)
            releaseAudio()
        }
    }

    private fun showOverlay(data: JSONObject) {
        val received = getSharedPreferences("emergency", 0).getLong("receivedAt", System.currentTimeMillis())
        val layout = EmergencyAlertView.create(this, data, received,
            onConfirm = {
                reportNativeAcknowledgement(data)
                getSharedPreferences("emergency", 0).edit().remove("active").apply()
                stopSelf()
            },
            onRoute = { coordinates ->
                try {
                    startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("geo:$coordinates?q=$coordinates"))
                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                    removeOverlay()
                } catch (_: ActivityNotFoundException) {
                    Toast.makeText(this, "Instale um aplicativo de mapas.", Toast.LENGTH_LONG).show()
                }
            })
        val type = if (Build.VERSION.SDK_INT >= 26) WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
            else WindowManager.LayoutParams.TYPE_PHONE
        val params = WindowManager.LayoutParams(-1, -1, type,
            WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON, PixelFormat.OPAQUE)
        try {
            getSystemService(WindowManager::class.java).addView(layout, params)
            overlay = layout
            layout.requestFocus()
        } catch (error: RuntimeException) {
            Log.w("SIAAlerts", "Sobreposição indisponível; use a notificação.", error)
        }
    }

    fun removeOverlay() {
        overlay?.let {
            try { getSystemService(WindowManager::class.java).removeView(it) }
            catch (_: IllegalArgumentException) { }
        }
        overlay = null
    }

    private fun releaseAudio() {
        player?.release()
        player = null
        originalVolume?.let { volume ->
            try { getSystemService(AudioManager::class.java).setStreamVolume(AudioManager.STREAM_ALARM, volume, 0) }
            catch (error: RuntimeException) { Log.w("SIAAlerts", "Não foi possível restaurar volume.", error) }
        }
        originalVolume = null
    }

    override fun onDestroy() {
        pendingTest?.let { handler.removeCallbacks(it) }
        pendingTest = null
        releaseTestWakeLock()
        removeOverlay()
        releaseAudio()
        getSystemService(NotificationManager::class.java).cancel(TEST_NOTIFICATION_ID)
        stopForeground(STOP_FOREGROUND_REMOVE)
        instance = null
        super.onDestroy()
    }
}

