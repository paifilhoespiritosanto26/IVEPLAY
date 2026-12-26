package com.ive.play

import android.app.Activity
import android.app.AlertDialog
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
    var receive: ((Array<String>) -> Unit)? = null

    fun enable(value: Boolean) {
        closePix()
        generation++
        main.removeCallbacksAndMessages(null)
        enabled = value
        loading = false
        panel.streamActions(value) { kind -> query(kind, false, 0) }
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

    private fun confirm(kind: String, g: Int, retry: Boolean) {
        val trial = kind == "trial"
        val email = if (trial) null else android.widget.EditText(activity).apply {
            inputType = android.text.InputType.TYPE_CLASS_TEXT or android.text.InputType.TYPE_TEXT_VARIATION_EMAIL_ADDRESS
            hint = "E-mail do pagador"
            isSingleLine = true
        }
        val builder = AlertDialog.Builder(activity)
            .setTitle(if (trial) "Teste grátis de canais" else "Assinatura por Pix")
            .setMessage((if (trial) "Uma conexão por 4 horas a partir da emissão. O teste começa assim que a lista for gerada."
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
                if (valid(g)) query(kind, true, 0, payer)
            }
        }
    }

    private fun showPix(code: String, kind: String) {
        if (pix?.isShowing == true || !activity.hasWindowFocus()) return
        if (code.length !in 30..2048 || !code.startsWith("000201") ||
                !code.contains("br.gov.bcb.pix", true) || code.any { it.isISOControl() }) return
        val d = AlertDialog.Builder(activity).setTitle("Pix • R$ 25,00")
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

    private fun query(kind: String, submit: Boolean, round: Int, email: String? = null) {
        if (!valid(generation) || loading) return
        val g = ++generation
        loading = true
        panel.streamNote(if (submit) "Processando pedido…" else "Consultando pedido…")
        worker.execute {
            val reply = runCatching { client.mobileStream(kind, submit, email) }.getOrNull()
            val access = if (reply?.optString("status") == "ready")
                runCatching { StreamMailbox.open(reply) }.getOrNull() else null
            main.post {
                if (!valid(g)) return@post
                loading = false
                val status = reply?.optString("status")
                if (status != null && status != "pix") closePix()
                fun poll(delay: Long = 10_000L) {
                    if (round < 90) main.postDelayed({
                        if (valid(g) && (activity.hasWindowFocus() || pix?.window?.decorView?.hasWindowFocus() == true))
                            query(kind, false, round + 1)
                    }, delay)
                }
                when (status) {
                    "available", "cancelled", "expired", "resume" -> {
                        panel.streamNote(if (status == "cancelled") "Pedido encerrado. Se já pagou, procure o suporte." else "Confirme para continuar.")
                        if (round == 0 && activity.hasWindowFocus()) confirm(kind, g, status == "resume")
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
                        if (access == null) panel.streamNote("Não foi possível abrir a lista neste aparelho. Consulte o suporte.")
                        else {
                            panel.streamNote("Lista disponível. Toque no mesmo botão para abrir.")
                            main.postDelayed({ if (valid(g) && activity.hasWindowFocus()) receive?.invoke(access) }, 300L)
                        }
                    }
                    "manual", "existing" -> panel.streamNote("Já existe um atendimento. Confira a entrega com o vendedor.")
                    "used" -> panel.streamNote("Teste já utilizado. Para continuar, escolha Criar assinatura.")
                    "review" -> panel.streamNote("Pedido em verificação. Não pague novamente. Fale com o suporte pelo WhatsApp.")
                    "unavailable" -> panel.streamNote("Serviço automático indisponível no momento. Consulte novamente ou fale com o suporte.")
                    else -> {
                        panel.streamNote("Não foi possível confirmar. Consulte o mesmo pedido antes de pagar ou repetir.")
                        if (round < 3) poll()
                    }
                }
            }
        }
    }
}
