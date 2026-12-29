package com.ive.play

/** A prepared order is not permission to replace a saved login or bypass activation. */
internal object IveStreamDelivery {
    enum class Action { REJECT, CONFIRM_REPLACEMENT, VERIFY_LICENSE }

    // Only reconnect a saved list. An older login has no delivery metadata;
    // its provider must still return live channels before the player opens.
    fun reconnect(mac: String?, now: Long, savedMac: String?, expiry: Long?,
                  pending: Boolean, adding: Boolean): Boolean {
        if (pending || adding || now <= 0L || mac == null ||
            !mac.matches(Regex("02(?::[0-9A-F]{2}){5}"))) return false
        if (savedMac == null && expiry == null) return true
        return savedMac == mac && expiry != null && expiry > now
    }

    fun trialHours(raw: Any?): Int? = when (raw) {
        3, 3L -> 3
        4, 4L -> 4
        else -> null
    }

    fun trialHoursParam(submit: Boolean, confirmedHours: Int?): String =
        if (submit) requireNotNull(trialHours(confirmedHours)).toString() else "0"

    fun action(order: String, hasList: Boolean, approvedOrder: String?): Action = when {
        !order.matches(Regex("[a-f0-9]{32}")) -> Action.REJECT
        hasList && approvedOrder != order -> Action.CONFIRM_REPLACEMENT
        else -> Action.VERIFY_LICENSE
    }

    fun deadline(mac: String, expectedMac: String, active: Boolean, blocked: Boolean,
                 recovering: Boolean, appExpiry: Long, listExpiry: Long,
                 serverTime: Long, started: Long): Long {
        if (mac != expectedMac || recovering) return 0L
        return IveLicensePolicy.deadline(mac, active, blocked, minOf(appExpiry, listExpiry), serverTime, started)
    }

    fun reviewMessage(trial: Boolean): String = if (trial)
        "Ainda não foi possível confirmar a emissão do teste grátis. Para consultar, toque novamente em Teste de canais. Se precisar, chame o suporte."
    else
        "Sua assinatura está em verificação. Não pague novamente. Toque em Criar assinatura para consultar ou fale com o suporte."
}
