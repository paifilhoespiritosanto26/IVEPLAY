package com.iveplay.fundador;
import org.junit.Test;
import static org.junit.Assert.*;
public class NoticeTest {
    @Test public void paymentAndDeliveryRemainSeparate() {
        String head="Premium · MAC final AC:6D · 22:33\n";
        String trial=head+"Teste grátis. Lista de teste disponível no app.";
        String paid=head+"Pix confirmado. Licença ativa. Vencimento 29/03/2027.";
        assertEquals(trial,Alerts.description("stream_trial_ready",trial));
        assertEquals(paid,Alerts.description("license_pix",paid));
        assertNotEquals(Alerts.description("stream_month_ready",""),Alerts.description("license_pix",""));
    }
    @Test public void rejectUnmaskedIdentityOrLink(){
        String head="Pro · MAC final 59:4E · 21:32\n";
        for(String text:new String[]{head+"https://example.test/list?a=b",head+"teste@example.test",head.replace("59:4E","02:00:00:00:59:4E")+"Teste grátis."})
            assertEquals(Alerts.description("player_registered",""),Alerts.description("player_registered",text));
    }
    @Test public void confirmationHasCurrentVersion(){
        assertTrue(Alerts.description("test","").contains("1.4.7"));
    }
}
