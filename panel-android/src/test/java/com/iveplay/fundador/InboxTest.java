package com.iveplay.fundador;

import android.app.Application;
import android.app.Notification;
import android.app.NotificationManager;
import android.content.Context;
import org.json.*;
import org.junit.*;
import org.junit.runner.RunWith;
import org.robolectric.*;
import org.robolectric.annotation.Config;
import java.util.*;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=28,application=Application.class)
public class InboxTest {
    Context c;
    NotificationManager manager;
    String id(int n){return String.format(Locale.ROOT,"%032x",n);}
    @Before public void init(){
        c=RuntimeEnvironment.getApplication();
        Alerts.prefs(c).edit().clear().commit();
        Alerts.channels(c);
        manager=Alerts.manager(c);
        manager.cancelAll();
    }
    void feed(int... values)throws Exception{
        JSONArray events=new JSONArray();
        for(int n:values)events.put(new JSONObject().put("id",id(n)).put("kind","stream_trial_ready")
            .put("detail","Premium · MAC final AC:6D · 22:33\nTeste grátis. Lista de teste disponível no app."));
        Alerts.accept(c,new JSONObject().put("events",events));
    }
    @Test public void dismissedAlertStaysDismissedAcrossPushAndMonitor()throws Exception{
        feed(1,1);
        assertEquals(1,manager.getActiveNotifications().length);
        Notification notice=manager.getActiveNotifications()[0].getNotification();
        assertTrue(notice.extras.getCharSequence(Notification.EXTRA_BIG_TEXT).toString().contains("MAC final AC:6D"));
        manager.cancelAll();
        feed();
        feed(1);
        assertEquals(0,manager.getActiveNotifications().length);
        feed(1,2);
        assertEquals(1,manager.getActiveNotifications().length);
        assertEquals(id(2),manager.getActiveNotifications()[0].getTag());
    }
    @Test public void upgradeRetainsPreviouslySeenIds()throws Exception{
        Alerts.prefs(c).edit().putStringSet("shown",Collections.singleton(id(1))).commit();
        feed();feed(1);
        assertEquals(0,manager.getActiveNotifications().length);
    }
    @Test public void rotationKeepsRecentIds()throws Exception{
        Set<String> prior=new HashSet<>();
        for(int i=0;i<191;i++)prior.add(id(i));
        Alerts.prefs(c).edit().putStringSet("shown",prior).commit();
        feed(191);
        manager.cancelAll();
        feed(190,191,192);
        assertEquals(1,manager.getActiveNotifications().length);
        assertEquals(id(192),manager.getActiveNotifications()[0].getTag());
    }
}
