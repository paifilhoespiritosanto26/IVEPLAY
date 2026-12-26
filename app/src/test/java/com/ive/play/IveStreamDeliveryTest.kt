package com.ive.play

import com.ive.play.IveStreamDelivery.Action
import org.junit.Assert.*
import org.junit.Test

class IveStreamDeliveryTest {
    private val mac = "02:11:22:33:44:55"
    private val order = "a".repeat(32)

    @Test fun firstListAndReplacementBothRequireFreshVerification() {
        assertEquals(Action.VERIFY_LICENSE, IveStreamDelivery.action(order, false, null))
        assertEquals(Action.CONFIRM_REPLACEMENT, IveStreamDelivery.action(order, true, null))
        assertEquals(Action.CONFIRM_REPLACEMENT, IveStreamDelivery.action(order, true, "b".repeat(32)))
        assertEquals(Action.VERIFY_LICENSE, IveStreamDelivery.action(order, true, order))
        assertEquals(Action.REJECT, IveStreamDelivery.action("", false, null))
    }

    @Test fun delayedDeliveryNeedsCurrentDeviceAndBothEntitlements() {
        fun deadline(expected: String = mac, active: Boolean = true, blocked: Boolean = false,
                     recovery: Boolean = false, app: Long = 2000, channels: Long = 3000) =
            IveStreamDelivery.deadline(mac, expected, active, blocked, recovery, app, channels, 1000, 45000)
        assertEquals(75000L, deadline())
        assertEquals(46000L, deadline(channels = 1001))
        assertEquals(0L, deadline(expected = "02:99:88:77:66:55"))
        assertEquals(0L, deadline(active = false))
        assertEquals(0L, deadline(blocked = true))
        assertEquals(0L, deadline(recovery = true))
        assertEquals(0L, deadline(app = 999))
        assertEquals(0L, deadline(channels = 1000))
    }

    @Test fun trialRequestUsesOnlyTheConfirmedOffer() {
        for (hours in listOf(3, 4)) {
            assertEquals(hours, IveStreamDelivery.trialHours(hours))
            assertEquals(hours, IveStreamDelivery.trialHours(hours.toLong()))
            assertEquals(hours.toString(), IveStreamDelivery.trialHoursParam(true, hours))
            assertEquals("0", IveStreamDelivery.trialHoursParam(false, hours))
        }
        assertEquals("0", IveStreamDelivery.trialHoursParam(false, null))
        for (invalid in listOf(null, 0, 2, 5, 3.5, "3", true)) {
            assertNull(IveStreamDelivery.trialHours(invalid))
            assertTrue(runCatching { IveStreamDelivery.trialHoursParam(true, invalid as? Int) }.isFailure)
        }
    }

    @Test fun freeTrialReviewDoesNotAskForPayment() {
        val text = IveStreamDelivery.reviewMessage(true)
        assertTrue(text.contains("Teste de canais"))
        assertFalse(text.contains("Pix", true))
        assertFalse(text.contains("pague", true))
        assertTrue(IveStreamDelivery.reviewMessage(false).contains("Não pague novamente"))
    }
}
