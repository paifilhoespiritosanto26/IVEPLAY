package com.ive.play

import android.app.Activity
import android.app.AlertDialog
import android.content.Context
import android.content.Intent
import android.content.res.Configuration
import android.graphics.Bitmap
import android.graphics.Color
import android.net.Uri
import android.os.SystemClock
import android.widget.ImageView
import android.widget.Toast
import com.google.zxing.BarcodeFormat
import com.google.zxing.qrcode.QRCodeWriter

internal object IveMacLinks {
    const val PORTAL = "https://iveplay-painel-homologacao.onrender.com/commercial-activation"
    private const val SUPPORT = "https://wa.me/5527981023984?text="

    fun valid(link: String) = link.startsWith(PORTAL + "#") &&
        link.substringAfter('#').matches(Regex("[A-Za-z0-9_-]{43}"))

    private fun open(context: Context, link: String, target: String? = null): Boolean = try {
        context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(link)).apply {
            if (target != null) setPackage(target)
        })
        true
    } catch (_: Exception) { false }

    fun qr(context: Context, link: String, description: String): ImageView {
        val matrix = QRCodeWriter().encode(link, BarcodeFormat.QR_CODE, 512, 512)
        val pixels = IntArray(matrix.width * matrix.height) { i ->
            if (matrix[i % matrix.width, i / matrix.width]) Color.BLACK else Color.WHITE
        }
        return ImageView(context).apply {
            contentDescription = description
            adjustViewBounds = true
            scaleType = ImageView.ScaleType.FIT_CENTER
            maxHeight = minOf((240 * resources.displayMetrics.density).toInt(),
                resources.displayMetrics.heightPixels * 2 / 5)
            setImageBitmap(Bitmap.createBitmap(pixels, matrix.width, matrix.height, Bitmap.Config.ARGB_8888))
        }
    }

    fun support(context: Context, recovery: Boolean = false) {
        val text = if (recovery) "Olá! Preciso recuperar meu acesso ao IVEPLAY."
            else "Olá! Preciso de ajuda com a ativação ou a lista do IVEPLAY."
        val link = SUPPORT + Uri.encode(text)
        val tv = (context.resources.configuration.uiMode and Configuration.UI_MODE_TYPE_MASK) ==
            Configuration.UI_MODE_TYPE_TELEVISION
        if (!tv && (open(context, link, "com.whatsapp") || open(context, link, "com.whatsapp.w4b") ||
                open(context, link))) return
        AlertDialog.Builder(context, android.R.style.Theme_Material_Dialog_Alert).setTitle("Suporte pelo WhatsApp")
            .setMessage("+55 27 98102-3984\nEscaneie com o celular para abrir a conversa.")
            .setView(qr(context, link, "WhatsApp do suporte"))
            .setPositiveButton("Fechar", null).show()
    }

    fun unavailable(activity: Activity) {
        AlertDialog.Builder(activity, android.R.style.Theme_Material_Dialog_Alert).setTitle("Ativação por MAC")
            .setMessage("Não foi possível gerar o acesso. Confira sua conexão e consulte novamente. Se continuar, peça ao suporte que confira o vínculo do aparelho.")
            .setPositiveButton("WhatsApp") { _, _ -> support(activity) }
            .setNegativeButton("Voltar", null).show()
    }

    fun show(activity: Activity, link: String, started: Long, onOpen: () -> Unit, onCheck: () -> Unit,
             poll: ((Boolean?) -> Unit) -> Unit): AlertDialog? {
        // Leave a margin for transit. The server redeems each ticket only once.
        val expires = started + 295_000L
        if (!valid(link) || SystemClock.elapsedRealtime() >= expires) { unavailable(activity); return null }
        val image = qr(activity, link, "Ativação por MAC")
        val dialog = AlertDialog.Builder(activity, android.R.style.Theme_Material_Dialog_Alert).setTitle("Ativar MAC")
            .setMessage("Escaneie ou abra aqui. Código de uso único por até 5 minutos. Deixe esta tela aberta para a ativação automática.")
            .setView(image)
            .setNegativeButton("Voltar", null)
            .setNeutralButton("Consultar") { _, _ -> onCheck() }
            .setPositiveButton("Abrir aqui", null).create()
        val expire = Runnable { if (dialog.isShowing) dialog.dismiss() }
        val handler = android.os.Handler(android.os.Looper.getMainLooper())
        fun live() = dialog.isShowing && !activity.isFinishing && !activity.isDestroyed &&
            SystemClock.elapsedRealtime() < expires
        val check = object : Runnable {
            override fun run() {
                if (!live()) return
                if (!image.hasWindowFocus()) {
                    handler.postDelayed(this, 5_000L)
                    return
                }
                // One request at a time. A late reply cannot reopen a closed screen.
                poll { paid ->
                    if (live()) {
                        if (paid == true && image.hasWindowFocus()) {
                            dialog.dismiss()
                            onCheck()
                        } else {
                            handler.postDelayed(this, if (paid == null) 30_000L else 12_000L)
                        }
                    }
                }
            }
        }
        dialog.setOnDismissListener {
            handler.removeCallbacks(expire)
            handler.removeCallbacks(check)
        }
        dialog.show()
        handler.postDelayed(expire, expires - SystemClock.elapsedRealtime())
        handler.postDelayed(check, 8_000L)
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
            if (SystemClock.elapsedRealtime() >= expires) {
                dialog.dismiss()
                Toast.makeText(activity, "Código expirado. Toque em Ativar MAC novamente.", Toast.LENGTH_LONG).show()
            } else if (open(activity, link)) {
                onOpen()
                dialog.dismiss()
            } else Toast.makeText(activity, "Use o celular para escanear o QR.", Toast.LENGTH_LONG).show()
        }
        return dialog
    }
}
