package com.ive.play

import org.junit.Assert.*
import org.junit.Test

class IveEnrollmentDiagnosticTest {
    @Test fun validIdentityRequiresExactShape() {
        assertTrue(IveEnrollmentDiagnostic.validIdentity("a".repeat(32), "02:AA:BB:CC:DD:EE"))
        assertFalse(IveEnrollmentDiagnostic.validIdentity("a".repeat(31), "02:AA:BB:CC:DD:EE"))
        assertFalse(IveEnrollmentDiagnostic.validIdentity("a".repeat(32), "03:AA:BB:CC:DD:EE"))
    }
    @Test fun fingerprintMatchesServerDigest() {
        assertEquals("ffe054fe7ae0cb6dc65c3af9b61d5209f439851db43d0ba5997337df154668eb",
            IveEnrollmentDiagnostic.fingerprint("a".repeat(64).toByteArray(Charsets.US_ASCII)))
    }
    @Test fun invalidSecretFailsClosed() {
        assertNull(IveEnrollmentDiagnostic.fingerprint("z".repeat(64).toByteArray()))
        assertNull(IveEnrollmentDiagnostic.fingerprint(ByteArray(0)))
    }
}
