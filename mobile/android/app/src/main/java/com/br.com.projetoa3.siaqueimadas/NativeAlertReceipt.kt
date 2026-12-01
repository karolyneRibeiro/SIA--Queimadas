package br.com.projetoa3.siaqueimadas

import android.util.Log
import com.google.firebase.auth.FirebaseAuth
import com.google.firebase.firestore.FieldValue
import com.google.firebase.firestore.FirebaseFirestore
import org.json.JSONObject

/** Persiste o OK das telas nativas, que não passam pelo botão React Native. */
internal fun reportNativeAcknowledgement(alert: JSONObject) {
    val receiptId = alert.optString("receipt_id")
    if (!Regex("^[0-9a-f]{32}$").matches(receiptId)) return
    val user = FirebaseAuth.getInstance().currentUser
    if (user == null || !user.isAnonymous) {
        Log.w("SIAAlerts", "OK local registrado, mas a autenticação do recibo está indisponível.")
        return
    }
    FirebaseFirestore.getInstance().collection("alert_receipts").document(receiptId)
        .set(mapOf("uid" to user.uid, "status" to "acknowledged",
            "updatedAt" to FieldValue.serverTimestamp()))
        .addOnFailureListener { error -> Log.w("SIAAlerts", "Falha ao gravar OK no Firebase.", error) }
}
