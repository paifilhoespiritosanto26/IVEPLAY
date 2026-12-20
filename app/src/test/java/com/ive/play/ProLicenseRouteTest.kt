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
}
