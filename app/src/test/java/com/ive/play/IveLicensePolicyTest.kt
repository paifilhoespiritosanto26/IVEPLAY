package com.ive.play

import org.junit.Assert.assertEquals
import org.junit.Test

class IveLicensePolicyTest {
    private val mac = "02:12:34:56:AB:CD"
    @Test fun validLeaseIsCapped() {
        assertEquals(31000L, IveLicensePolicy.deadline(mac,true,false,500,100,1000))
        assertEquals(3000L, IveLicensePolicy.deadline(mac,true,false,102,100,1000))
    }
    @Test fun permanentFounderStillRequiresShortServerLease() {
        assertEquals(31000L, IveLicensePolicy.deadline(mac,true,false,0,100,1000,true))
        assertEquals(0L, IveLicensePolicy.deadline(mac,false,false,0,100,1000,true))
        assertEquals(0L, IveLicensePolicy.deadline(mac,true,true,0,100,1000,true))
        assertEquals(0L, IveLicensePolicy.deadline(mac,true,false,0,100,1000))
        assertEquals(0L, IveLicensePolicy.deadline(mac,true,false,500,100,1000,true))
        assertEquals(0L, IveLicensePolicy.deadline(null,true,false,0,100,1000,true))
        assertEquals(0L, IveLicensePolicy.deadline(mac,true,false,0,0,1000,true))
        assertEquals(0L, IveLicensePolicy.deadline(mac,true,false,0,100,Long.MAX_VALUE,true))
    }
    @Test fun renewsOnlyWithinWindowAndBeforeExpiry() {
        org.junit.Assert.assertFalse(IveLicensePolicy.shouldRenew(31000L,1000L))
        org.junit.Assert.assertFalse(IveLicensePolicy.shouldRenew(31000L,15999L))
        org.junit.Assert.assertTrue(IveLicensePolicy.shouldRenew(31000L,16000L))
        org.junit.Assert.assertTrue(IveLicensePolicy.shouldRenew(31000L,30999L))
        org.junit.Assert.assertFalse(IveLicensePolicy.shouldRenew(31000L,31000L))
        org.junit.Assert.assertFalse(IveLicensePolicy.shouldRenew(0L,1000L))
        org.junit.Assert.assertFalse(IveLicensePolicy.shouldRenew(31000L,-1L))
    }
    @Test fun deniesInactiveBlockedAndExpired() {
        assertEquals(0L,IveLicensePolicy.deadline(mac,false,false,500,100,1000))
        assertEquals(0L,IveLicensePolicy.deadline(mac,true,true,500,100,1000))
        assertEquals(0L,IveLicensePolicy.deadline(mac,true,false,100,100,1000))
        assertEquals(0L,IveLicensePolicy.deadline(mac,true,false,99,100,1000))
    }
    @Test fun deniesMalformedIdentityAndTime() {
        for (bad in listOf(null,"", "AA:12:34:56:AB:CD","02:12"))
            assertEquals(0L,IveLicensePolicy.deadline(bad,true,false,500,100,1000))
        assertEquals(0L,IveLicensePolicy.deadline(mac,true,false,500,0,1000))
        assertEquals(0L,IveLicensePolicy.deadline(mac,true,false,500,100,-1))
        assertEquals(0L,IveLicensePolicy.deadline(mac,true,false,500,100,Long.MAX_VALUE))
    }
    @Test fun permanentFounderContractRequiresExactFields() {
        assertEquals(true, IveLicensePolicy.isPermanentFounder("pro", "founder_permanent", true, true))
        assertEquals(false, IveLicensePolicy.isPermanentFounder("pro", "founder_permanent", false, true))
        assertEquals(false, IveLicensePolicy.isPermanentFounder("pro", "founder_permanent", true, false))
        assertEquals(false, IveLicensePolicy.isPermanentFounder("original", "founder_permanent", true, true))
        assertEquals(false, IveLicensePolicy.isPermanentFounder("pro", "paid", true, true))
    }
    @Test fun renewalPreservesPaidAndDeniesRecoveryPending() {
        assertEquals(31000L, IveLicensePolicy.deadline(mac, true, false, 500, 100, 1000))
        assertEquals(0L, IveLicensePolicy.deadline(mac, false, false, 0, 100, 1000, true))
        assertEquals(0L, IveLicensePolicy.deadline(mac, false, false, 500, 100, 1000))
        assertEquals(0L, IveLicensePolicy.deadline(mac, true, true, 0, 100, 1000, true))
    }
}
