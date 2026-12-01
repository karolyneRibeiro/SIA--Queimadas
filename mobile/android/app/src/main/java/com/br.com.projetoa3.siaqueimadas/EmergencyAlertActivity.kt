package br.com.projetoa3.siaqueimadas

import android.app.Activity
import android.app.KeyguardManager
import android.app.NotificationManager
import android.content.*
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.util.Log
import android.view.WindowManager
import android.widget.Toast
import android.window.OnBackInvokedCallback
import android.window.OnBackInvokedDispatcher
import org.json.JSONObject

/** Alert-only task. Does not mount React Native or expose the configuration UI on the lock screen. */
class EmergencyAlertActivity : Activity(), SharedPreferences.OnSharedPreferenceChangeListener {
    private val preferences by lazy { getSharedPreferences("emergency", 0) }
    private var backCallback: OnBackInvokedCallback? = null

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON or WindowManager.LayoutParams.FLAG_FULLSCREEN)
        if (Build.VERSION.SDK_INT >= 27) {
            setShowWhenLocked(true)
            setTurnScreenOn(true)
        } else {
            window.addFlags(WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED or WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON)
        }
        if (Build.VERSION.SDK_INT >= 33) {
            backCallback = OnBackInvokedCallback { /* Explicit acknowledgement is required. */ }
            onBackInvokedDispatcher.registerOnBackInvokedCallback(OnBackInvokedDispatcher.PRIORITY_DEFAULT, backCallback!!)
        }
        preferences.registerOnSharedPreferenceChangeListener(this)
        renderAlert()
        Log.i("SIAAlerts", "Tela nativa aberta; keyguardLocked=" +
            getSystemService(KeyguardManager::class.java).isKeyguardLocked)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        renderAlert()
    }

    override fun onSharedPreferenceChanged(prefs: SharedPreferences, key: String?) {
        if (key == "active" || key == "receivedAt") runOnUiThread { renderAlert() }
    }

    private fun renderAlert() {
        val raw = preferences.getString("active", null)
        if (raw == null) {
            finishAndRemoveTask()
            return
        }
        EmergencyAlertService.instance?.removeOverlay()
        setContentView(EmergencyAlertView.create(this, JSONObject(raw),
            preferences.getLong("receivedAt", System.currentTimeMillis()),
            onConfirm = {
                reportNativeAcknowledgement(JSONObject(raw))
                preferences.edit().remove("active").apply()
                stopService(Intent(this, EmergencyAlertService::class.java))
                getSystemService(NotificationManager::class.java).cancel(EmergencyAlertService.NOTIFICATION_ID)
                finishAndRemoveTask()
            },
            onRoute = { coordinates ->
                val openMap = {
                    try {
                        startActivity(Intent(Intent.ACTION_VIEW, Uri.parse("geo:$coordinates?q=$coordinates")))
                    } catch (_: ActivityNotFoundException) {
                        Toast.makeText(this, "Instale um aplicativo de mapas.", Toast.LENGTH_LONG).show()
                    }
                }
                val keyguard = getSystemService(KeyguardManager::class.java)
                if (Build.VERSION.SDK_INT >= 26 && keyguard.isKeyguardLocked) {
                    keyguard.requestDismissKeyguard(this, object : KeyguardManager.KeyguardDismissCallback() {
                        override fun onDismissSucceeded() { openMap() }
                    })
                } else {
                    openMap()
                }
            }))
    }

    @Deprecated("Back must not acknowledge the alert")
    override fun onBackPressed() { /* Use the visible OK button. */ }

    override fun onDestroy() {
        preferences.unregisterOnSharedPreferenceChangeListener(this)
        if (Build.VERSION.SDK_INT >= 33) backCallback?.let { onBackInvokedDispatcher.unregisterOnBackInvokedCallback(it) }
        super.onDestroy()
    }
}
