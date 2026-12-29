package com.iveplay.fundador;
import android.app.Application;
import android.app.Service;
import android.webkit.WebView;
import org.junit.*;
import org.junit.runner.RunWith;
import org.robolectric.*;
import org.robolectric.annotation.Config;
import static org.junit.Assert.*;

@RunWith(RobolectricTestRunner.class)
@Config(sdk=33,application=Application.class)
public class RecoveryTest {
    @Test public void rendererExitKeepsPairingAndIgnoresRepeatedCallback() throws Exception {
        var ctrl=Robolectric.buildActivity(MainActivity.class).create();
        MainActivity app=ctrl.get();
        Alerts.prefs(app).edit().putBoolean("paired",true).commit();
        var field=MainActivity.class.getDeclaredField("web");field.setAccessible(true);
        WebView view=(WebView)field.get(app);
        assertNotNull(view);
        assertTrue(app.rendererLost(view));
        assertNull(field.get(app));
        assertTrue(app.rendererLost(view));
        assertTrue(Alerts.paired(app));
        ctrl.destroy();
    }
    @Test public void noRestartLoop(){
        var ctrl=Robolectric.buildService(WatchService.class).create();
        assertEquals(Service.START_NOT_STICKY,ctrl.get().onStartCommand(null,0,1));
        ctrl.destroy();
    }
    @Test public void diagnosticExcludesMessages(){
        Throwable cause=new IllegalStateException("private-data");
        assertEquals("IllegalStateException • RecoveryTest:"+cause.getStackTrace()[0].getLineNumber(),CrashNote.code(new RuntimeException("secret",cause)));
    }
}
