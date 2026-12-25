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
        generation++
        main.removeCallbacksAndMessages(null)
        enabled = value
        loading = false
        panel.streamActions(value) { kind -> query(kind, false, 0) }
    }

    fun close() {
        closed = true
        generation++
        main.removeCallbacksAndMessages(null)
        worker.shutdownNow()
    }

    private fun valid(g: Int) = !closed && enabled && generation == g &&
        !activity.isFinishing && !activity.isDestroyed

    private fun query(kind: String, submit: Boolean, round: Int) {
        if (!valid(generation) || loading) return
        val g = ++generation
        val trial = kind == "trial"
        loading = true
        panel.streamNote(if (submit) "Enviando pedido…" else "Consultando pedido…")
        worker.execute {
            val reply = runCatching { client.mobileStream(kind, submit) }.getOrNull()
            val access = if (reply?.optString("status") == "ready")
                runCatching { StreamMailbox.open(reply) }.getOrNull() else null
            main.post {
                if (!valid(g)) return@post
                loading = false
                when (reply?.optString("status")) {
                    "available", "cancelled", "expired" -> {
                        panel.streamNote("O pedido só será enviado se você confirmar.")
                        if (!activity.hasWindowFocus()) return@post
                        AlertDialog.Builder(activity)
                            .setTitle(if (trial) "Teste de canais grátis" else "Assinatura de canais")
                            .setMessage((if (trial) "4 horas a partir da emissão." else
                                "1 mês (28 a 31 dias) por R$ 25,00. Combine o pagamento com o vendedor. Não há cobrança automática.") +
                                "\n\nA lista ficará disponível neste aparelho após a aprovação. A licença do app é separada.")
                            .setNegativeButton("Cancelar", null)
                            .setPositiveButton("Enviar pedido") { _, _ -> if (valid(g)) query(kind, true, 0) }
                            .show()
                    }
                    "pending" -> {
                        val hint = if (trial) "Teste solicitado. Aguarde a aprovação." else
                            "Assinatura solicitada. Aguarde a confirmação do pagamento pelo vendedor."
                        panel.streamNote(hint + " Toque no mesmo botão para consultar.")
                        if (round < 10) main.postDelayed({
                            if (valid(g) && activity.hasWindowFocus()) query(kind, false, round + 1)
                        }, 30000L)
                    }
                    "ready" -> {
                        if (access == null) panel.streamNote("Não foi possível abrir a lista neste aparelho. Consulte o vendedor.")
                        else {
                            panel.streamNote("Lista disponível. Toque no mesmo botão para abrir.")
                            if (activity.hasWindowFocus()) receive?.invoke(access)
                        }
                    }
                    "manual", "existing" -> panel.streamNote("Já existe um atendimento. Confira a entrega com o vendedor.")
                    "used" -> panel.streamNote("Teste já utilizado. Para continuar, escolha Criar assinatura.")
                    else -> panel.streamNote("Não foi possível confirmar o pedido. Confira a conexão e consulte o vendedor antes de repetir.")
                }
            }
        }
    }
}
