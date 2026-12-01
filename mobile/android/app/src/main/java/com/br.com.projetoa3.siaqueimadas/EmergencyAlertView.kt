package br.com.projetoa3.siaqueimadas

import android.content.Context
import android.graphics.Color
import android.view.KeyEvent
import android.view.View
import android.widget.*
import org.json.JSONObject
import java.text.DateFormat
import java.util.Date

/** Shared content for the lock-screen Activity and the unlocked overlay. */
object EmergencyAlertView {
    fun create(context: Context, data: JSONObject, receivedAt: Long,
        onConfirm: () -> Unit, onRoute: (String) -> Unit): View {
        val citizen = data.getString("tipo_alerta") == "populacao"
        val pad = (24 * context.resources.displayMetrics.density).toInt()
        val layout = LinearLayout(context).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(pad, pad, pad, pad)
            setBackgroundColor(Color.BLACK)
            isFocusableInTouchMode = true
            setOnKeyListener { _, key, _ -> key == KeyEvent.KEYCODE_BACK }
        }
        val content = LinearLayout(context).apply { orientation = LinearLayout.VERTICAL }
        fun label(value: String, size: Float) {
            content.addView(TextView(context).apply {
                text = value
                textSize = size
                setTextColor(Color.WHITE)
                setPadding(0, pad / 2, 0, pad / 2)
            })
        }
        label(if (citizen) "ALERTA DE QUEIMADA" else "ACIONAMENTO DE RESGATE", 28f)
        label("PERIGO: " + data.getString("nivel_perigo").uppercase(), 22f)
        label(if (citizen) data.getString("instrucao").uppercase() else data.getString("instrucao"), 30f)
        label("Recebido em " + DateFormat.getDateTimeInstance().format(Date(receivedAt)), 16f)
        if (!citizen) {
            val coordinates = data.getString("coordenadas").replace(" ", "")
            label("Coordenadas: $coordinates", 20f)
            content.addView(Button(context).apply {
                text = "Abrir Rota"
                setOnClickListener { onRoute(coordinates) }
            })
        }
        val scroll = ScrollView(context).apply { addView(content) }
        layout.addView(scroll, LinearLayout.LayoutParams(-1, 0, 1f))
        layout.addView(Button(context).apply {
            text = if (citizen) "OK - CLIENTE" else "OK - SERVIÇOS"
            setOnClickListener { onConfirm() }
        })
        return layout
    }
}
