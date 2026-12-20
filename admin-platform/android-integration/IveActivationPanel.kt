package com.ive.play

import android.content.Context
import android.graphics.Color
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Path
import android.graphics.drawable.BitmapDrawable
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
    onRefresh: () -> Unit, onTrial: () -> Unit, onPair: () -> Unit, private val onPortal: (String) -> Unit,
    onRecovery: () -> Unit, onSaveRecovery: () -> Unit
) : LinearLayout(context) {
    private fun dp(n: Int) = (n * resources.displayMetrics.density).toInt()
    private fun label(value: String, size: Float) = TextView(context).apply {
        text = value; textSize = size; setTextColor(Color.WHITE)
    }
    private fun surface() = GradientDrawable().apply {
        setColor(Color.rgb(12,18,16)); cornerRadius=dp(14).toFloat(); setStroke(dp(2),accent)
    }
    private fun luminous(focused: Boolean): android.graphics.drawable.Drawable {
        val neon = Color.rgb(112,255,38)
        fun glow(alpha: Int, stroke: Int, radius: Int) = GradientDrawable().apply {
            setColor(Color.TRANSPARENT); cornerRadius=dp(radius).toFloat()
            setStroke(dp(stroke), (neon and 0x00ffffff) or (alpha shl 24))
        }
        val inner = GradientDrawable(GradientDrawable.Orientation.TL_BR,
            intArrayOf(Color.rgb(55,101,57),Color.rgb(16,40,22),Color.rgb(3,12,6),Color.rgb(20,48,25))).apply {
            cornerRadius=dp(12).toFloat()
            setStroke(dp(if (focused) 3 else 2), if(focused) Color.rgb(215,255,184) else neon)
        }
        val reflection = GradientDrawable(GradientDrawable.Orientation.TOP_BOTTOM,
            intArrayOf(0x55ffffff,0x10aaffaa,0x00000000,0x00000000)).apply {
            cornerRadius=dp(11).toFloat()
        }
        return LayerDrawable(arrayOf(glow(38,7,18),glow(105,5,16),glow(220,3,14),inner,reflection)).apply {
            setLayerInset(1,dp(2),dp(2),dp(2),dp(2))
            setLayerInset(2,dp(4),dp(4),dp(4),dp(4))
            setLayerInset(3,dp(6),dp(6),dp(6),dp(6))
            setLayerInset(4,dp(9),dp(9),dp(9),dp(9))
        }
    }
    private fun tileBackground() = StateListDrawable().apply {
        addState(intArrayOf(android.R.attr.state_focused),luminous(true))
        addState(intArrayOf(android.R.attr.state_pressed),luminous(true))
        addState(intArrayOf(),luminous(false))
    }
    private fun tileIcon(kind: String): BitmapDrawable {
        val size = dp(34)
        val bitmap = Bitmap.createBitmap(size,size,Bitmap.Config.ARGB_8888)
        val c = Canvas(bitmap)
        c.scale(size/48f,size/48f)
        val p = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            color=Color.rgb(125,255,65); style=Paint.Style.STROKE
            strokeWidth=3f; strokeCap=Paint.Cap.ROUND; strokeJoin=Paint.Join.ROUND
        }
        fun line(x:Float,y:Float,x2:Float,y2:Float) = c.drawLine(x,y,x2,y2,p)
        when(kind) {
            "subscription" -> {
                c.drawRoundRect(5f,10f,43f,38f,5f,5f,p)
                line(6f,19f,42f,19f); line(11f,30f,20f,30f)
                line(33f,25f,33f,35f); line(28f,30f,38f,30f)
            }
            "channels" -> {
                c.drawRoundRect(5f,7f,43f,34f,4f,4f,p)
                line(24f,34f,24f,41f); line(15f,41f,33f,41f)
                c.drawPath(Path().apply { moveTo(19f,14f); lineTo(31f,21f); lineTo(19f,28f); close() },p)
            }
            "list" -> {
                c.drawRoundRect(6f,5f,34f,43f,4f,4f,p)
                line(12f,14f,27f,14f); line(12f,22f,27f,22f); line(12f,30f,21f,30f)
                p.style=Paint.Style.FILL; p.color=Color.rgb(9,24,13); c.drawCircle(36f,34f,11f,p)
                p.style=Paint.Style.STROKE; p.color=Color.rgb(125,255,65); c.drawCircle(36f,34f,10f,p)
                line(30f,34f,42f,34f); line(36f,28f,36f,40f)
            }
            else -> {
                p.style=Paint.Style.FILL; p.color=Color.rgb(37,211,102)
                c.drawPath(Path().apply { moveTo(8f,32f); lineTo(4f,44f); lineTo(17f,40f); close() },p)
                c.drawCircle(25f,23f,19f,p)
                p.color=Color.WHITE
                c.drawPath(Path().apply {
                    moveTo(15f,12f); cubicTo(10f,16f,16f,29f,28f,34f)
                    cubicTo(34f,37f,38f,32f,36f,29f); lineTo(29f,25f); lineTo(26f,29f)
                    cubicTo(21f,27f,18f,23f,18f,20f); lineTo(22f,17f); lineTo(18f,11f); close()
                },p)
            }
        }
        return BitmapDrawable(resources,bitmap).apply { setBounds(0,0,size,size) }
    }
    private fun square(value: String, symbol: String, callback: () -> Unit): Button {
        return action(value,callback).apply {
            text = value
            textSize=14f
            gravity=Gravity.CENTER
            minHeight=dp(78)
            background=tileBackground()
            backgroundTintList=null
            setCompoundDrawables(null,tileIcon(symbol),null,null)
            compoundDrawablePadding=dp(2)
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
    private var informationalUrl: String? = null
    private val qrHint = label("Escaneie o QR Code para ativar",12f)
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
    private val portalButton = action("Acessar") { (portalUrl ?: informationalUrl)?.let(onPortal) }
    private var trialAlreadyUsed = false
    private val trialButton = action("Teste gratuito por 3 dias") {
        if (trialAlreadyUsed) showTrialEnded()
        else onTrial()
    }
    fun showTrialEnded() = showExpiration(true, false)
    fun showLicenseEnded(paid: Boolean) = showExpiration(false, paid)
    private fun showExpiration(trial: Boolean, paid: Boolean) {
        val dialog = android.app.AlertDialog.Builder(context)
            .setTitle(if (trial) "Teste do aplicativo encerrado" else "Licença do aplicativo encerrada")
            .setMessage((if (trial) "Seu período gratuito de 3 dias do aplicativo terminou." else if (paid) "A validade da sua assinatura do aplicativo terminou." else "A licença do aplicativo não está mais ativa.") + "\n\nIsso não significa que sua lista de canais esteja vencida ou com problemas.\n\n" + (if (paid) "Renove a licença do aplicativo para continuar utilizando sua lista normalmente." else "Ative a licença do aplicativo para continuar utilizando sua lista normalmente."))
            .setPositiveButton(if (paid) "Renovar aplicativo" else "Ativar aplicativo") { _, _ ->
                val url = portalUrl
                if (url != null) onPortal(url)
                else android.widget.Toast.makeText(context,"Portal de ativação ainda indisponível. Procure seu revendedor.",android.widget.Toast.LENGTH_LONG).show()
            }
            .setNegativeButton("Voltar",null)
            .create()
        dialog.setOnShowListener {
            dialog.getButton(android.app.AlertDialog.BUTTON_POSITIVE).setTextColor(accent)
            dialog.getButton(android.app.AlertDialog.BUTTON_NEGATIVE).setTextColor(accent)
        }
        dialog.show()
    }
    private val recoverButton = action("Recuperar minha licença", onRecovery).apply { visibility = View.GONE }
    private val saveRecoveryButton = action("Gerar código de recuperação", onSaveRecovery).apply { visibility = View.GONE }
    private val infoButton = action("Informações do app") {
        val info = buildString {
            appendLine("IVEPLAY PRO")
            appendLine("Versão ${BuildConfig.VERSION_NAME} (${BuildConfig.VERSION_CODE})")
            appendLine("Compilação: ${BuildConfig.PILOT_BUILD}")
            appendLine("Pacote: ${context.packageName}")
            appendLine("Android ${android.os.Build.VERSION.RELEASE} • API ${android.os.Build.VERSION.SDK_INT}")
            appendLine("Aparelho: ${android.os.Build.MANUFACTURER} ${android.os.Build.MODEL}")
            appendLine(macLabel.text)
            appendLine(if (BuildConfig.LICENSE_PILOT_URL.isBlank()) "Ambiente: sem servidor" else "Ambiente: homologação")
            appendLine(when {
                portalUrl?.contains("/commercial-activation#") == true -> "Portal: comercial"
                informationalUrl != null -> "Portal: consulta sem pagamento"
                else -> "Portal: indisponível"
            })
            append("Ativação: ").append(stateLabel.text)
        }
        android.app.AlertDialog.Builder(context)
            .setTitle("Informações do app")
            .setMessage(info)
            .setPositiveButton("Fechar", null)
            .setNeutralButton("Copiar dados") { _, _ ->
                val clipboard = context.getSystemService(Context.CLIPBOARD_SERVICE) as android.content.ClipboardManager
                clipboard.setPrimaryClip(android.content.ClipData.newPlainText("IVEPLAY PRO", info))
                android.widget.Toast.makeText(context, "Dados copiados", android.widget.Toast.LENGTH_SHORT).show()
            }.show()
    }
    private val refreshButton = action("Consultar ativação", onRefresh)
    private val pairButton = action("Gerar código de vinculação", onPair).apply { isEnabled=false; visibility=View.GONE }
    fun enablePairing(enabled: Boolean) { pairButton.isEnabled = false; pairButton.visibility = View.GONE }
    fun enableRecovery(available: Boolean, canIssue: Boolean) {
        recoverButton.visibility = View.GONE
        saveRecoveryButton.visibility = View.GONE
    }
    private val listOffer = LinearLayout(context).apply {
        orientation = VERTICAL
        visibility = View.GONE
    }
    private val subscribeButton = square("Criar assinatura", "subscription") {}.apply { isEnabled=false; alpha=0.88f }
    private val channelTrialButton = square("Teste de canais", "channels") {}.apply { isEnabled=false; alpha=0.88f }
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
    private val supportButton = square("Suporte WhatsApp","whatsapp") {}.apply { isEnabled=false; alpha=0.88f }
    private fun gridCell(row: LinearLayout, child: View) {
        row.addView(child, LayoutParams(0,dp(96),1f).apply { setMargins(dp(3),dp(3),dp(3),dp(3)) })
    }
    private fun tile(parent: LinearLayout, child: View) {
        parent.addView(child, LayoutParams(-1,-2).apply { bottomMargin=dp(3) })
    }
    fun addEntryAction(title: String, callback: () -> Unit) {
        if (gridBottom.childCount != 0) return
        gridCell(gridBottom, square("Adicionar lista", "list", callback))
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
        qrRow.addView(qrHint, LayoutParams(0,-2,1f).apply { leftMargin=dp(8) })
        tile(left,qrRow)
        tile(left,label("Portal de ativação",13f))
        tile(left,urlLabel)
        urlLabel.setOnClickListener { if(portalButton.isEnabled) (portalUrl ?: informationalUrl)?.let(onPortal) }
        urlLabel.isFocusable=true
        tile(left,portalButton)
        tile(left,trialButton)
        tile(left,stateLabel)
        saveRecoveryButton.isEnabled = false
        gridCell(gridTop,subscribeButton)
        gridCell(gridTop,channelTrialButton)
        tile(right,gridTop)
        tile(right,gridBottom)
        val controls = LinearLayout(context).apply { orientation = HORIZONTAL }
        for (control in listOf(refreshButton, infoButton)) {
            control.textSize = 13f
            controls.addView(control, LayoutParams(0,dp(58),1f).apply { setMargins(dp(2),0,dp(2),0) })
        }
        tile(right,controls)
        // Approved recovery notice; keep the existing entry grid unchanged.
        val recoveryNotice = LinearLayout(context).apply {
            orientation=HORIZONTAL
            gravity=Gravity.CENTER_VERTICAL
            background=surface()
            setPadding(dp(8),dp(6),dp(8),dp(6))
        }
        val recoveryIcon = label("↻",30f).apply { setTextColor(accent); gravity=Gravity.CENTER }
        recoveryNotice.addView(recoveryIcon,LayoutParams(dp(36),-2))
        val recoveryText = LinearLayout(context).apply { orientation=VERTICAL }
        recoveryText.addView(label("Já possui uma ativação?",14f).apply {
            setTextColor(accent)
            setTypeface(typeface,android.graphics.Typeface.BOLD)
        })
        recoveryText.addView(label("Se você reinstalou o aplicativo e já possui uma ativação, entre em contato com seu fornecedor pelo WhatsApp para recuperar o acesso e continuar utilizando seu plano.",11f))
        recoveryNotice.addView(recoveryText,LayoutParams(0,-2,1f).apply { leftMargin=dp(4); rightMargin=dp(4) })
        val recoverySupport = action("Suporte WhatsApp") { supportButton.performClick() }.apply {
            textSize=11f
            isEnabled=supportButton.isEnabled
            alpha=0.88f
            setCompoundDrawables(null,tileIcon("whatsapp"),null,null)
        }
        recoveryNotice.addView(recoverySupport,LayoutParams(dp(88),-2))
        tile(right,recoveryNotice)
        listOffer.addView(listPrice)
        listOffer.addView(listAvailability)
        tile(right,listOffer)

        portalButton.isEnabled = false
        trialButton.isEnabled = false
        trialButton.visibility = View.GONE
    }
    /** Called on the main thread with verified status; never enable trial on network error. */
    fun render(mac: String?, state: String, address: String?, trialAvailable: Boolean, busy: Boolean, trialExpired: Boolean = false, informationalAddress: String? = null) {
        val validMac = mac?.takeIf { it.matches(Regex("02(?::[0-9A-F]{2}){5}")) }
        macLabel.text = "MAC: " + (validMac ?: "aguardando identificação")
        stateLabel.text = state
        portalUrl = address?.takeIf {
            try {
                val uri = URI(it)
                it.length <= 2048 && uri.scheme == "https" && !uri.host.isNullOrBlank() &&
                    uri.userInfo == null && uri.rawQuery == null && uri.path in setOf("/activation-checkout", "/commercial-activation") &&
                    uri.rawFragment?.matches(Regex("[A-Za-z0-9_-]{43}")) == true
            } catch (_: Exception) { false }
        }
        informationalUrl = if (!busy && validMac != null && portalUrl == null)
            IveActivationContract.informationalPortal(informationalAddress) else null
        val displayAddress = portalUrl ?: informationalUrl
        urlLabel.text = displayAddress?.substringBefore("#") ?: "Endereço ainda indisponível"
        qrHint.text = if (informationalUrl != null) "QR Code de consulta (sem pagamento)" else "Escaneie o QR Code para ativar"
        portalButton.text = if (informationalUrl != null) "Consultar portal" else "Acessar e gerar QR"
        updateQr(if (busy) null else displayAddress)
        portalButton.isEnabled = !busy && displayAddress != null
        trialAlreadyUsed = trialExpired
        // Legacy manual trial is visible only for a verified eligible installation.
        // Automatic-trial servers already activate eligible installations before rendering.
        trialButton.visibility = if (!busy && validMac != null && trialAvailable) View.VISIBLE else View.GONE
        trialButton.isEnabled = !busy && validMac != null && trialAvailable
        refreshButton.isEnabled = !busy
        recoverButton.isEnabled = !busy
        saveRecoveryButton.isEnabled = !busy && validMac != null
    }
}
