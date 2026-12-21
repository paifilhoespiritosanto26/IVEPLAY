package com.ive.play

import org.junit.Assert.*
import org.junit.Test

class UltraRouteTest {
    @Test fun inactiveOrTrialChecksCommerce() {
        assertTrue(UltraRoute.consult(false,false,false,"unknown"))
        assertTrue(UltraRoute.consult(true,false,true,"paid"))
        assertTrue(UltraRoute.consult(true,false,false,"trial"))
    }
    @Test fun neverOverrideBlock() {
        assertFalse(UltraRoute.consult(false,true,true,"unknown"))
        assertFalse(UltraRoute.consult(true,false,false,"founder_permanent"))
    }
    @Test fun paidOnly() {
        assertTrue(UltraRoute.paid("paid",false,101,100))
        assertFalse(UltraRoute.paid("paid",true,101,100))
        assertFalse(UltraRoute.paid("trial",false,101,100))
        assertFalse(UltraRoute.paid("paid",false,100,100))
        assertFalse(UltraRoute.paid("paid",false,101,0))
    }
}
