package com.ive.play

import android.content.Context
import android.graphics.Color
import android.graphics.Bitmap
import android.widget.ImageView
import com.google.zxing.BarcodeFormat
import com.google.zxing.qrcode.QRCodeWriter
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.StateListDrawable
import android.graphics.drawable.LayerDrawable
import android.view.Gravity
import android.view.View
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import java.net.URI

/** Presentation only. Host must dispatch network actions on a worker and enforce license state. */
class IveActivationPanel(context: Context, private val accent: Int,
    onRefresh: () -> Unit, onTrial: () -> Unit, onPair: () -> Unit, onPortal: (String) -> Unit
) : LinearLayout(context) {
    private fun dp(n: Int) = (n * resources.displayMetrics.density).toInt()
    private fun label(value: String, size: Float) = TextView(context).apply {
        text = value; textSize = size; setTextColor(Color.WHITE)
    }
    private fun surface() = GradientDrawable().apply {
        setColor(Color.rgb(12,18,16)); cornerRadius=dp(14).toFloat(); setStroke(dp(2),accent)
    }
    private fun luminous(focused: Boolean): android.graphics.drawable.Drawable {
        val halo = GradientDrawable().apply {
            setColor(Color.TRANSPARENT); cornerRadius=dp(15).toFloat()
            setStroke(dp(if (focused) 5 else 3), (accent and 0x00ffffff) or (if (focused) 0x77000000 else 0x33000000))
        }
        val inner = GradientDrawable(GradientDrawable.Orientation.TL_BR,
            intArrayOf(Color.rgb(25,55,34),Color.rgb(5,15,10),Color.rgb(8,22,14))).apply {
            cornerRadius=dp(13).toFloat(); setStroke(dp(if (focused) 3 else 2),accent)
        }
        return LayerDrawable(arrayOf(halo,inner)).apply { setLayerInset(1,dp(2),dp(2),dp(2),dp(2)) }
    }
    private fun tileBackground() = StateListDrawable().apply {
        addState(intArrayOf(android.R.attr.state_focused),luminous(true))
        addState(intArrayOf(android.R.attr.state_pressed),luminous(true))
        addState(intArrayOf(),luminous(false))
    }
    private fun square(value: String, symbol: String, callback: () -> Unit): Button {
        return action(value,callback).apply {
            text = symbol + "\n" + value
            textSize=15f
            gravity=Gravity.CENTER
            minHeight=dp(78)
            background=tileBackground()
            backgroundTintList=null
            contentDescription=value
        }
    }
    private fun action(value: String, callback: () -> Unit) = Button(context).apply {
        text = value; isAllCaps = false; isFocusable = true; setTextColor(Color.WHITE)
        background=surface(); minHeight=dp(36); setPadding(dp(8),dp(6),dp(8),dp(6))
        setOnClickListener { callback() }
    }
    private val macLabel = label("MAC: aguardando identificação", 14f)
    private val stateLabel = label("Aguardando servidor de ativação", 13f)
    private val urlLabel = label("Endereço ainda indisponível", 12f)
    private var portalUrl: String? = null
    private var qrAddress: String? = null
    private val qrView = ImageView(context).apply {
        contentDescription = "QR Code do portal de ativação"
        scaleType = ImageView.ScaleType.FIT_CENTER
        visibility = View.GONE
    }
    private fun updateQr(address: String?) {
        if (address == qrAddress && (address == null || qrView.drawable != null)) return
        qrAddress = address
        qrView.setImageDrawable(null)
        qrView.visibility = View.GONE
        if (address == null) return
        try {
            val matrix = QRCodeWriter().encode(address, BarcodeFormat.QR_CODE, 512, 512)
            val pixels = IntArray(matrix.width * matrix.height) { i ->
                if (matrix[i % matrix.width, i / matrix.width]) Color.BLACK else Color.WHITE
            }
            val bitmap = Bitmap.createBitmap(pixels, matrix.width, matrix.height, Bitmap.Config.ARGB_8888)
            qrView.setImageBitmap(bitmap)
            qrView.visibility = View.VISIBLE
        } catch (_: Exception) {
            // The validated text address and portal button remain available.
        }
    }
    private val portalButton = action("Acessar") { portalUrl?.let(onPortal) }
    private val trialButton = action("Teste gratuito por 3 dias", onTrial)
    private val refreshButton = action("Consultar ativação", onRefresh)
    private val pairButton = action("Gerar código de vinculação", onPair).apply { isEnabled=false }
    fun enablePairing(enabled: Boolean) { pairButton.isEnabled = enabled }
    private val listOffer = LinearLayout(context).apply {
        orientation = VERTICAL
        visibility = View.GONE
    }
    private val subscribeButton = square("Criar assinatura", "⊞") {}.apply { isEnabled=false; alpha=0.55f }
    private val channelTrialButton = square("Testar lista de canais", "▷") {}.apply { isEnabled=false; alpha=0.55f }
    private val listPrice = label("", 14f)
    private val listAvailability = label("", 12f)
    // No purchase or trial action until the corresponding backend is implemented.
    fun renderListOffer(priceCents: Int?, trialState: String? = null) {
        listOffer.visibility = if (priceCents != null && priceCents in 1..10000000) View.VISIBLE else View.GONE
        if (listOffer.visibility == View.VISIBLE && priceCents != null) {
            val currency = java.text.NumberFormat.getCurrencyInstance(java.util.Locale("pt","BR"))
            listPrice.text = "Plano de 30 dias: " + currency.format(java.math.BigDecimal.valueOf(priceCents.toLong(),2))
            listAvailability.text = when (trialState) {
                "expired" -> "Seu teste venceu. Consulte seu revendedor para assinar."
                "active" -> "Teste da lista de canais ativo."
                "unavailable" -> "Não foi possível verificar o teste da lista."
                else -> "Teste e assinatura ainda indisponíveis. Consulte seu revendedor."
            }
        } else {
            listPrice.text = ""
            listAvailability.text = ""
        }
    }
    private val right = LinearLayout(context).apply {
        orientation=VERTICAL; background=surface(); setPadding(dp(10),dp(10),dp(10),dp(10))
    }
    private val gridTop = LinearLayout(context).apply { orientation=HORIZONTAL }
    private val gridBottom = LinearLayout(context).apply { orientation=HORIZONTAL }
    private val supportButton = square("Suporte WhatsApp","☎") {}.apply { isEnabled=false; alpha=0.55f }
    private fun gridCell(row: LinearLayout, child: View) {
        row.addView(child, LayoutParams(0,dp(84),1f).apply { setMargins(dp(3),dp(3),dp(3),dp(3)) })
    }
    private fun tile(parent: LinearLayout, child: View) {
        parent.addView(child, LayoutParams(-1,-2).apply { bottomMargin=dp(3) })
    }
    fun addEntryAction(title: String, callback: () -> Unit) {
        if (gridBottom.childCount != 0) return
        gridCell(gridBottom, square("Adicionar lista", "⊞", callback))
        if (supportButton.parent == null) gridCell(gridBottom,supportButton)
    }
    init {
        orientation = HORIZONTAL
        setBaselineAligned(false)
        setPadding(dp(6),dp(6),dp(6),dp(6))
        val left = LinearLayout(context).apply {
            orientation=VERTICAL; background=surface(); setPadding(dp(10),dp(10),dp(10),dp(10))
        }
        addView(left, LayoutParams(0,-2,1f).apply { rightMargin=dp(6) })
        addView(right, LayoutParams(0,-2,1f).apply { leftMargin=dp(6) })
        tile(left,label("Ativação do aplicativo",17f).apply { setTextColor(accent) })
        tile(left,label("Identificação do cliente",13f))
        tile(left,macLabel)
        val qrRow=LinearLayout(context).apply { orientation=HORIZONTAL; gravity=android.view.Gravity.CENTER_VERTICAL }
        qrRow.addView(qrView, LayoutParams(dp(64),dp(64)))
        qrRow.addView(label("Escaneie o QR Code para ativar",12f), LayoutParams(0,-2,1f).apply { leftMargin=dp(8) })
        tile(left,qrRow)
        tile(left,label("Portal de ativação",13f))
        tile(left,urlLabel)
        urlLabel.setOnClickListener { if(portalButton.isEnabled) portalUrl?.let(onPortal) }
        urlLabel.isFocusable=true
        tile(left,portalButton)
        tile(left,trialButton)
        tile(left,stateLabel)
        tile(left,pairButton)
        gridCell(gridTop,subscribeButton)
        gridCell(gridTop,channelTrialButton)
        tile(right,gridTop)
        tile(right,gridBottom)
        tile(right,refreshButton)
        listOffer.addView(listPrice)
        listOffer.addView(listAvailability)
        tile(right,listOffer)

        portalButton.isEnabled = false
        trialButton.isEnabled = false
    }
    /** Called on the main thread with verified status; never enable trial on network error. */
    fun render(mac: String?, state: String, address: String?, trialAvailable: Boolean, busy: Boolean) {
        val validMac = mac?.takeIf { it.matches(Regex("02(?::[0-9A-F]{2}){5}")) }
        macLabel.text = "MAC: " + (validMac ?: "aguardando identificação")
        stateLabel.text = state
        portalUrl = address?.takeIf {
            try {
                val uri = URI(it)
                it.length <= 2048 && uri.scheme == "https" && !uri.host.isNullOrBlank() &&
                    uri.userInfo == null && uri.fragment == null
            } catch (_: Exception) { false }
        }
        urlLabel.text = portalUrl ?: "Endereço ainda indisponível"
        updateQr(portalUrl)
        portalButton.isEnabled = !busy && portalUrl != null
        trialButton.isEnabled = !busy && validMac != null && trialAvailable
        refreshButton.isEnabled = !busy
    }
}
