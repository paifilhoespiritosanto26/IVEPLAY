package com.ive.play

import android.app.Activity
import android.app.AlertDialog
import android.os.SystemClock
import android.view.ContextThemeWrapper
import android.os.Handler
import android.os.Looper
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.util.Base64
import org.json.JSONObject
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.spec.MGF1ParameterSpec
import java.util.concurrent.Executors
import javax.crypto.Cipher
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.OAEPParameterSpec
import javax.crypto.spec.PSource
import javax.crypto.spec.SecretKeySpec

/** One key per installation. Only the public key goes to the panel. */
internal object StreamMailbox {
    private const val alias = "ive_stream_mailbox_v1"
    private fun store() = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }

    @Synchronized fun publicKey(): String {
        val ks = store()
        val key = ks.getCertificate(alias)?.publicKey ?: run {
            val gen = KeyPairGenerator.getInstance("RSA", "AndroidKeyStore")
            gen.initialize(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_DECRYPT)
                .setKeySize(2048)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_RSA_OAEP)
                .setDigests(KeyProperties.DIGEST_SHA256, KeyProperties.DIGEST_SHA1).build())
            gen.generateKeyPair().public
        }
        return Base64.encodeToString(key.encoded, Base64.NO_WRAP)
    }

    fun open(result: JSONObject): Array<String> {
        val data = Base64.decode(result.getString("sealed"), Base64.NO_WRAP)
        require(data.size in 285..17000)
        val rsa = Cipher.getInstance("RSA/ECB/OAEPWithSHA-256AndMGF1Padding")
        rsa.init(Cipher.DECRYPT_MODE, store().getKey(alias, null),
            OAEPParameterSpec("SHA-256", "MGF1", MGF1ParameterSpec.SHA1, PSource.PSpecified.DEFAULT))
        val aes = Cipher.getInstance("AES/GCM/NoPadding")
        aes.init(Cipher.DECRYPT_MODE, SecretKeySpec(rsa.doFinal(data, 0, 256), "AES"),
            GCMParameterSpec(128, data, 256, 12))
        aes.updateAAD(result.getString("order").toByteArray(Charsets.US_ASCII))
        val link = String(aes.doFinal(data, 268, data.size - 268), Charsets.UTF_8)
        val url = java.net.URI(link)
        require(url.scheme in setOf("https","http") && url.host != null && url.rawUserInfo == null &&
            url.rawPath == "/get.php" && url.rawFragment == null)
        val uri = android.net.Uri.parse(link)
        fun value(name: String) = uri.getQueryParameters(name).single().also { v ->
            require(v.isNotBlank() && v.none { it.isISOControl() })
        }
        return arrayOf(url.scheme + "://" + url.rawAuthority, value("username"), value("password"))
    }
}

/** Read status first. A purchase request requires an explicit tap and is never retried. */
internal class IveStreamOrders(private val activity: Activity, private val client: IveLicenseClient,
                              private val panel: IveActivationPanel) {
    private val worker = Executors.newSingleThreadExecutor()
    private val main = Handler(Looper.getMainLooper())
    private var generation = 0
    private var enabled = false
    private var loading = false
    private var closed = false
    private val dialogs = ContextThemeWrapper(activity, android.R.style.Theme_Material_Dialog_Alert)
    private val pending = activity.getSharedPreferences("ive_stream_pending_v1", Activity.MODE_PRIVATE)
    private var waitingForFocus: String? = null
    var hasList: () -> Boolean = { true }
    var receive: ((Array<String>, Long, Boolean) -> Unit)? = null

    // Persist just the kind. Restarts, returning from a banking app and focus changes
    // may consult an order, but never repeat a purchase or issue a second trial.
    private fun remember(kind: String?) {
        pending.edit().putString("kind", kind).apply()
    }

    fun hasPendingOrder() = loading || pending.getString("kind", null) in setOf("trial", "calendar")

    fun resume() {
        if (!enabled || closed || loading) return
        val kind = pending.getString("kind", null)?.takeIf { it == "trial" || it == "calendar" } ?: return
        waitingForFocus = kind
        onFocus()
    }

    fun onFocus() {
        val kind = waitingForFocus ?: return
        if (!valid(generation) || loading || !(activity.hasWindowFocus() ||
                    pix?.window?.decorView?.hasWindowFocus() == true)) return
        waitingForFocus = null
        query(kind, false, 1)
    }

    fun enable(value: Boolean) {
        closePix()
        generation++
        main.removeCallbacksAndMessages(null)
        enabled = value
        loading = false
        waitingForFocus = null
        panel.streamActions(value) { kind -> query(kind, false, 0) }
        if (value) resume()
    }

    fun close() {
        closed = true
        closePix()
        generation++
        main.removeCallbacksAndMessages(null)
        worker.shutdownNow()
    }

    private fun valid(g: Int) = !closed && enabled && generation == g &&
        !activity.isFinishing && !activity.isDestroyed

    private var pix: AlertDialog? = null

    private fun closePix() {
        pix?.dismiss()
        pix = null
    }

    private fun confirm(kind: String, g: Int, retry: Boolean, hours: Int?) {
        val trial = kind == "trial"
        if (trial && hours == null) {
            notice("Teste de canais", "Não foi possível confirmar a duração do teste. Consulte novamente antes de iniciar.")
            return
        }
        val email = if (trial) null else android.widget.EditText(dialogs).apply {
            inputType = android.text.InputType.TYPE_CLASS_TEXT or android.text.InputType.TYPE_TEXT_VARIATION_EMAIL_ADDRESS
            hint = "E-mail do pagador"
            isSingleLine = true
        }
        val builder = AlertDialog.Builder(dialogs)
            .setTitle(if (trial) "Teste grátis de canais" else "Assinatura por Pix")
            .setMessage((if (trial) "Uma conexão por $hours horas a partir da emissão. O teste começa assim que a lista for gerada."
                else if (retry) "Digite o mesmo e-mail para retomar o pedido de R$ 25,00. Se já pagou, não pague de novo."
                else "1 mês (28 a 31 dias) por R$ 25,00. Pagamento único pelo Mercado Pago. Após a confirmação do Pix, a lista será liberada aqui.") +
                "\n\nA licença do app é separada.")
            .setNegativeButton("Voltar", null)
            .setPositiveButton(if (trial) "Iniciar teste" else if (retry) "Retomar Pix" else "Gerar Pix", null)
        if (email != null) builder.setView(email)
        val dialog = builder.show()
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
            val payer = email?.text?.toString()?.trim()
            if (email != null && (payer.isNullOrBlank() || payer.length > 254 ||
                    !android.util.Patterns.EMAIL_ADDRESS.matcher(payer).matches())) {
                email.error = "Confira o e-mail"
            } else {
                dialog.dismiss()
                if (valid(g)) query(kind, true, 0, payer, confirmedHours = hours)
            }
        }
    }

    private fun showPix(code: String, kind: String) {
        if (pix?.isShowing == true || !activity.hasWindowFocus()) return
        if (code.length !in 30..2048 || !code.startsWith("000201") ||
                !code.contains("br.gov.bcb.pix", true) || code.any { it.isISOControl() }) return
        val d = AlertDialog.Builder(dialogs).setTitle("Pix • R$ 25,00")
            .setMessage("1 mês de canais. Confira o valor e o destinatário no banco. Após pagar, volte aqui para consultar. Não pague duas vezes.")
            .setView(IveMacLinks.qr(activity, code, "QR do Pix para assinatura"))
            .setPositiveButton("Copiar Pix", null)
            .setNeutralButton("Consultar", null)
            .setNegativeButton("Voltar", null).show()
        pix = d
        d.setOnDismissListener { if (pix === d) pix = null }
        d.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
            val clip = activity.getSystemService(android.content.Context.CLIPBOARD_SERVICE) as android.content.ClipboardManager
            clip.setPrimaryClip(android.content.ClipData.newPlainText("Pix IVEPLAY", code))
            android.widget.Toast.makeText(activity, "Pix copiado", android.widget.Toast.LENGTH_SHORT).show()
        }
        d.getButton(AlertDialog.BUTTON_NEUTRAL).setOnClickListener {
            if (!closed && enabled && !loading) query(kind, false, 0)
        }
        d.window?.decorView?.postDelayed({ if (pix === d) closePix() }, 900_000L)
    }

    private fun notice(title: String, text: String) {
        panel.streamNote(text)
        if (activity.hasWindowFocus()) {
            AlertDialog.Builder(dialogs).setTitle(title).setMessage(text)
                .setPositiveButton("Entendi", null)
                .setNegativeButton("WhatsApp") { _, _ -> IveMacLinks.support(activity) }.show()
        } else android.widget.Toast.makeText(activity, text, android.widget.Toast.LENGTH_LONG).show()
    }

    private fun deliver(reply: JSONObject, kind: String, g: Int, approvedOrder: String?) {
        if (!valid(g)) return
        if (!activity.hasWindowFocus()) {
            waitingForFocus = kind
            return
        }
        val order = reply.optString("order")
        when (IveStreamDelivery.action(order, hasList(), approvedOrder)) {
            IveStreamDelivery.Action.REJECT -> {
                remember(null)
                notice("Lista indisponível", "Não foi possível verificar o pedido. Consulte novamente.")
                return
            }
            IveStreamDelivery.Action.CONFIRM_REPLACEMENT -> {
                remember(null)
                AlertDialog.Builder(dialogs).setTitle("Substituir sua lista?")
                    .setMessage("A nova lista já está disponível. Ao abrir, você substituirá a lista salva neste aparelho.")
                    .setNegativeButton("Manter atual", null)
                    .setPositiveButton("Abrir lista") { _, _ ->
                        if (valid(g)) query(kind, false, 1, approvedOrder = order)
                    }.show()
                return
            }
            IveStreamDelivery.Action.VERIFY_LICENSE -> Unit
        }
        loading = true
        panel.streamNote("Lista pronta. Verificando a ativação…")
        worker.execute {
            // The original 30-second lease may have expired while the supplier or
            // the bank processed the order. Never authorize playback from that lease.
            val started = SystemClock.elapsedRealtime()
            val verified = runCatching {
                val state = client.status()
                check(state.getString("app") == reply.getString("app"))
                val appExpiry = if (IveLicensePolicy.isPermanentFounder(
                    state.optString("app"), state.optString("license_kind"),
                    state.has("expires_at"), state.isNull("expires_at"))) Long.MAX_VALUE else state.getLong("expires_at")
                val deadline = IveStreamDelivery.deadline(state.getString("mac"), reply.getString("mac"),
                    state.getBoolean("active"), state.getBoolean("blocked"),
                    state.optBoolean("recovery_pending", false), appExpiry, reply.getLong("expires"),
                    state.getLong("server_time"), started)
                check(deadline > SystemClock.elapsedRealtime())
                Triple(StreamMailbox.open(reply), deadline, state.optString("license_kind") == "trial")
            }.getOrNull()
            main.post {
                if (!valid(g)) return@post
                loading = false
                if (!activity.hasWindowFocus()) {
                    waitingForFocus = kind
                    return@post
                }
                remember(null)
                if (verified == null || verified.second <= SystemClock.elapsedRealtime()) {
                    notice("Lista pronta", "Não foi possível validar o acesso. Toque em Consultar ativação e depois na mesma opção de canais.")
                } else {
                    panel.streamNote("Abrindo sua lista…")
                    if (verified.first[0].startsWith("http://")) android.widget.Toast.makeText(activity,
                        "O fornecedor usa conexão sem criptografia (HTTP).", android.widget.Toast.LENGTH_LONG).show()
                    receive?.invoke(verified.first + arrayOf(reply.getString("mac"), reply.getLong("expires").toString()),
                        verified.second, verified.third)
                }
            }
        }
    }

    private fun query(kind: String, submit: Boolean, round: Int, email: String? = null,
                      approvedOrder: String? = null, confirmedHours: Int? = null) {
        if (!valid(generation) || loading) return
        val g = ++generation
        waitingForFocus = null
        if (submit) remember(kind)
        loading = true
        panel.streamNote(if (submit) "Processando pedido…" else "Consultando pedido…")
        worker.execute {
            val reply = runCatching { client.mobileStream(kind, submit, email, confirmedHours) }.getOrNull()
            main.post {
                if (!valid(g)) return@post
                loading = false
                val status = reply?.optString("status")
                if (status != null && status != "pix") closePix()
                when (status) {
                    "ready", "preparing", "paid", "pix", "pending" -> remember(kind)
                    null -> Unit
                    else -> if (pending.getString("kind", null) == kind) remember(null)
                }
                fun poll(delay: Long = 10_000L) {
                    if (round < 90) main.postDelayed({
                        if (valid(g)) {
                            if (activity.hasWindowFocus() || pix?.window?.decorView?.hasWindowFocus() == true)
                                query(kind, false, round + 1)
                            else waitingForFocus = kind
                        }
                    }, delay)
                }
                when (status) {
                    "available", "cancelled", "expired", "resume" -> {
                        panel.streamNote(if (status == "cancelled") "Pedido encerrado. Se já pagou, procure o suporte." else "Confirme para continuar.")
                        if (round == 0 && activity.hasWindowFocus()) {
                            val hours = if (kind == "trial") IveStreamDelivery.trialHours(reply?.opt("trial_hours")) else null
                            confirm(kind, g, status == "resume", hours)
                        }
                    }
                    "pix" -> {
                        panel.streamNote("Aguardando o Pix. Toque em Criar assinatura para consultar.")
                        showPix(reply?.optString("pix_code").orEmpty(), kind)
                        poll()
                    }
                    "preparing", "paid" -> {
                        panel.streamNote(if (status == "paid") "Pix aprovado. Preparando a lista…" else "Preparando seu pedido. Aguarde…")
                        poll(6000L)
                    }
                    "pending" -> {
                        panel.streamNote("Pedido anterior em atendimento. Toque no mesmo botão para consultar.")
                        poll(30000L)
                    }
                    "ready" -> {
                        val result = reply ?: return@post
                        main.postDelayed({ deliver(result, kind, g, approvedOrder) }, 300L)
                    }
                    "manual", "existing" -> panel.streamNote("Já existe um atendimento. Confira a entrega com o vendedor.")
                    "used" -> panel.streamNote("Teste já utilizado. Para continuar, escolha Criar assinatura.")
                    "review" -> notice(if (kind == "trial") "Teste em verificação" else "Assinatura em verificação",
                        IveStreamDelivery.reviewMessage(kind == "trial"))
                    "unavailable" -> panel.streamNote("Serviço automático indisponível no momento. Consulte novamente ou fale com o suporte.")
                    else -> {
                        panel.streamNote(if (kind == "trial") "Não foi possível consultar o teste. Toque em Teste de canais para tentar de novo."
                            else "Não foi possível confirmar. Consulte o mesmo pedido antes de pagar ou repetir.")
                        if (round < 3) poll()
                    }
                }
            }
        }
    }
}
