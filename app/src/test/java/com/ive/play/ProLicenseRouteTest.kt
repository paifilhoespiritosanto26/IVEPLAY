package com.ive.play

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ProLicenseRouteTest {
    @Test fun inactivePrivateResponseStillChecksCommercial() {
        assertTrue(ProLicenseRoute.needsCommercial(false,false,false,"unknown"))
        assertTrue(ProLicenseRoute.needsCommercial(false,false,false,"trial"))
        assertFalse(ProLicenseRoute.needsCommercial(true,false,false,"paid"))
        assertFalse(ProLicenseRoute.needsCommercial(false,true,false,"paid"))
        assertFalse(ProLicenseRoute.needsCommercial(false,false,true,"trial"))
        assertFalse(ProLicenseRoute.needsCommercial(false,false,false,"founder_permanent"))
    }
    @Test fun commercialTapIsIndependentOfPairingAndNeverAutomatic() {
        assertTrue(ProLicenseRoute.allowPortalTap(false,false,"unknown",false,false,false))
        assertTrue(ProLicenseRoute.allowPortalTap(false,false,"paid",false,false,false))
        assertTrue(ProLicenseRoute.allowPortalTap(false,false,"trial",false,true,true))
        assertFalse(ProLicenseRoute.allowPortalTap(false,false,"trial",false,true,false))
        assertFalse(ProLicenseRoute.allowPortalTap(false,false,"paid",true,false,false))
        assertFalse(ProLicenseRoute.allowPortalTap(true,false,"unknown",false,false,false))
        assertFalse(ProLicenseRoute.allowPortalTap(false,true,"paid",false,false,false))
        assertFalse(ProLicenseRoute.allowPortalTap(false,false,"founder_permanent",false,false,false))
    }
    @Test fun noRegistrationOnFallback() {
        for (code in listOf(400,409)) {
            assertTrue(ProLicenseRoute.retryCommercial(code,true))
            assertFalse(ProLicenseRoute.retryCommercial(code,false))
        }
        for (code in listOf(401,403,404,429,503)) assertFalse(ProLicenseRoute.retryCommercial(code,true))
    }
    @Test fun onlyUnexpiredPaidAccess() {
        assertTrue(ProLicenseRoute.validPaid("paid",false,false,20,10))
        assertFalse(ProLicenseRoute.validPaid("paid",false,false,10,10))
        assertFalse(ProLicenseRoute.validPaid("paid",false,false,20,0))
        assertFalse(ProLicenseRoute.validPaid("paid",true,false,20,10))
        assertFalse(ProLicenseRoute.validPaid("paid",false,true,20,10))
        assertFalse(ProLicenseRoute.validPaid("unknown",false,false,20,10))
    }
    @Test fun sandboxIsNotCommercialPayment() {
        assertTrue(ProLicenseRoute.needsCommercial(true,false,false,"paid",true))
        assertFalse(ProLicenseRoute.needsCommercial(true,true,false,"paid",true))
        assertFalse(ProLicenseRoute.needsCommercial(true,false,true,"paid",true))
        assertTrue(ProLicenseRoute.offerCheckout(true,true,true,false))
        assertFalse(ProLicenseRoute.offerCheckout(true,true,true,true))
        assertFalse(ProLicenseRoute.offerCheckout(true,false,true,false))
        assertFalse(ProLicenseRoute.offerCheckout(true,true,false,false))
        assertTrue(ProLicenseRoute.keepTestAccess(true,false,"unknown",false,false,false,true))
        assertFalse(ProLicenseRoute.keepTestAccess(true,true,"unknown",false,false,false,true))
        assertFalse(ProLicenseRoute.keepTestAccess(true,false,"paid",true,false,false,false))
        assertFalse(ProLicenseRoute.keepTestAccess(true,false,"unknown",false,true,false,true))
        assertFalse(ProLicenseRoute.keepTestAccess(true,false,"unknown",false,false,true,true))
    }
}
