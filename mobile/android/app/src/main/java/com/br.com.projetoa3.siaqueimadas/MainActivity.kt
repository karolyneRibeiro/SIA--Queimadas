package br.com.projetoa3.siaqueimadas

import com.facebook.react.ReactActivity
import com.facebook.react.ReactActivityDelegate
import com.facebook.react.defaults.DefaultNewArchitectureEntryPoint.fabricEnabled
import com.facebook.react.defaults.DefaultReactActivityDelegate
import com.google.firebase.appdistribution.FirebaseAppDistribution
import com.google.firebase.appdistribution.FirebaseAppDistributionException
import android.util.Log

class MainActivity : ReactActivity() {
  private var updateCheckInProgress = false
  private val updatePreferences by lazy { getSharedPreferences("updates", 0) }

  private fun updateErrorMessage(error: Exception?): String =
    when ((error as? FirebaseAppDistributionException)?.getErrorCode()) {
      FirebaseAppDistributionException.Status.AUTHENTICATION_FAILURE ->
        "Conta de testador sem acesso. Toque em Trocar conta de testador e entre com a conta Google que aceitou o convite no Firebase App Distribution."
      FirebaseAppDistributionException.Status.AUTHENTICATION_CANCELED ->
        "Login do testador cancelado. Tente novamente quando quiser atualizar."
      FirebaseAppDistributionException.Status.API_DISABLED ->
        "API Firebase App Testers desativada no projeto. Contate o responsável pela distribuição."
      FirebaseAppDistributionException.Status.NETWORK_FAILURE ->
        "Sem conexão com o Firebase. Verifique a internet e tente novamente."
      else -> "Falha na consulta: ${error?.localizedMessage ?: "verifique a internet e o acesso do testador."}"
    }

  fun getUpdateInfo(): String {
    val (versionName, _) = installedVersion(this)
    val state = if (BuildConfig.BUILD_TYPE == "beta") {
      updatePreferences.getString("status", "Aguardando primeira consulta.")
    } else "Esta instalação não é a variante beta e não verifica atualizações."
    return org.json.JSONObject()
      .put("version", versionName)
      .put("channel", BuildConfig.BUILD_TYPE)
      .put("status", state)
      .put("needsTesterSignIn", updatePreferences.getBoolean("needsTesterSignIn", false))
      .toString()
  }

  fun changeTesterAccount(onComplete: () -> Unit) {
    if (BuildConfig.BUILD_TYPE != "beta" || updateCheckInProgress ||
      getSharedPreferences("emergency", 0).contains("active")) {
      onComplete()
      return
    }
    updateCheckInProgress = true
    updatePreferences.edit().putString("status", "Abrindo login do testador…").apply()
    val distribution = FirebaseAppDistribution.getInstance()
    distribution.signOutTester()
    distribution.signInTester().addOnCompleteListener { task ->
      updateCheckInProgress = false
      if (task.isSuccessful) {
        checkForUpdates(onComplete)
      } else {
        val error = task.exception
        updatePreferences.edit().putString("status", updateErrorMessage(error))
          .putBoolean("needsTesterSignIn", true).apply()
        Log.w("SIAUpdates", "Falha ao autenticar testador.", error)
        onComplete()
      }
    }
  }

  fun checkForUpdates(onComplete: (() -> Unit)? = null) {
    if (BuildConfig.BUILD_TYPE != "beta") {
      onComplete?.invoke()
      return
    }
    if (getSharedPreferences("emergency", 0).contains("active")) {
      updatePreferences.edit().putString("status", "Confirme o alerta antes de verificar atualizações.").apply()
      onComplete?.invoke()
      return
    }
    if (updateCheckInProgress) {
      onComplete?.invoke()
      return
    }
    updateCheckInProgress = true
    updatePreferences.edit().putString("status", "Verificando atualizações…").apply()
    FirebaseAppDistribution.getInstance().updateIfNewReleaseAvailable()
      .addOnCompleteListener { task ->
        updateCheckInProgress = false
        val error = task.exception
        val status = if (task.isSuccessful) "Consulta concluída. Verifique também o Firebase App Tester."
          else updateErrorMessage(error)
        val needsSignIn = (error as? FirebaseAppDistributionException)?.getErrorCode() ==
          FirebaseAppDistributionException.Status.AUTHENTICATION_FAILURE
        updatePreferences.edit().putString("status", status)
          .putBoolean("needsTesterSignIn", needsSignIn).apply()
        if (!task.isSuccessful) Log.w("SIAUpdates", "Falha ao verificar versão beta.", task.exception)
        onComplete?.invoke()
      }
  }

  override fun onResume() {
    super.onResume()
    try {
      BackgroundLocationTracking.resume(this)
    } catch (error: Exception) {
      Log.w("SIALocation", "Não foi possível retomar a localização em segundo plano.", error)
    }
    // The beta SDK may show an installer dialog. Never interrupt an active emergency alert.
    checkForUpdates()
  }

  /**
   * Returns the name of the main component registered from JavaScript. This is used to schedule
   * rendering of the component.
   */
  override fun getMainComponentName(): String = "SIAQueimadas"

  /**
   * Returns the instance of the [ReactActivityDelegate]. We use [DefaultReactActivityDelegate]
   * which allows you to enable New Architecture with a single boolean flags [fabricEnabled]
   */
  override fun createReactActivityDelegate(): ReactActivityDelegate =
      DefaultReactActivityDelegate(this, mainComponentName, fabricEnabled)
}
