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
    private android.widget.FrameLayout stage(MainActivity a){
        return org.robolectric.util.ReflectionHelpers.getField(a,"stage");
    }
    private void ready(MainActivity a){
        org.robolectric.util.ReflectionHelpers.setField(a,"pageReady",true);
        a.revealPanel();
    }
    @Test public void panelLoadsBehindIntroThenOpensDirectly(){
        var ctrl=Robolectric.buildActivity(MainActivity.class).create().start().resume();
        MainActivity a=ctrl.get();
        WebView first=panel(a);assertNotNull(first);
        assertEquals(2,stage(a).getChildCount());
        assertTrue(stage(a).getChildAt(1) instanceof android.widget.VideoView);
        ready(a);
        assertEquals(android.view.View.INVISIBLE,stage(a).getChildAt(0).getVisibility());
        a.finishIntro();
        assertSame(first,panel(a));assertEquals(1,stage(a).getChildCount());
        assertEquals(android.view.View.VISIBLE,stage(a).getChildAt(0).getVisibility());
        ctrl.pause().resume();assertSame(first,panel(a));assertEquals(1,stage(a).getChildCount());
        ctrl.pause().stop().destroy();
    }
    @Test public void latePanelKeepsIntroUntilReady(){
        var ctrl=Robolectric.buildActivity(MainActivity.class).create().start().resume();
        MainActivity a=ctrl.get();a.finishIntro();
        assertTrue(stage(a).getChildAt(1) instanceof android.widget.VideoView);
        ready(a);assertEquals(1,stage(a).getChildCount());
        ctrl.pause().stop().destroy();
    }
    @Test public void slowStartOffersManualRetry(){
        var ctrl=Robolectric.buildActivity(MainActivity.class).create().start().resume();
        MainActivity a=ctrl.get();a.finishIntro();
        advance(25001);
        assertEquals(1,stage(a).getChildCount());
        assertNotNull(org.robolectric.util.ReflectionHelpers.getField(a,"error"));
        ctrl.pause().stop().destroy();
    }
    @Test public void distinguishExitSignals(){
        assertEquals("W1",MainActivity.exitCode(true));
        assertEquals("W2",MainActivity.exitCode(false));
    }
    @Test public void unlockWithoutLogoKeepsW2Local(){
        var ctrl=Robolectric.buildActivity(MainActivity.class).create().start().resume();
        MainActivity a=ctrl.get();a.finishIntro();
        ctrl.pause();
        org.robolectric.util.ReflectionHelpers.setField(a,"reason","W2");
        int before=org.robolectric.shadows.ShadowToast.shownToastCount();
        a.rendererLost(panel(a));ctrl.resume();
        assertEquals("W2",a.getSharedPreferences("chef_diag",0).getString("last_renderer",""));
        android.widget.Button retry=org.robolectric.util.ReflectionHelpers.getField(a,"recovery");
        assertEquals(android.view.View.GONE,retry.getVisibility());
        assertEquals(1,stage(a).getChildCount());
        advance(1500);assertNotNull(panel(a));
        assertEquals(1,stage(a).getChildCount());
        assertEquals(before,org.robolectric.shadows.ShadowToast.shownToastCount());
        a.rendererLost(panel(a));
        assertEquals(1,stage(a).getChildCount());
        retry=org.robolectric.util.ReflectionHelpers.getField(a,"recovery");
        assertEquals(android.view.View.VISIBLE,retry.getVisibility());
        assertEquals("Reabrir painel",retry.getText().toString());
        assertEquals(before,org.robolectric.shadows.ShadowToast.shownToastCount());
        ctrl.pause().stop().destroy();
    }
    private WebView panel(MainActivity a){
        return org.robolectric.util.ReflectionHelpers.getField(a,"web");
    }
    private void advance(long ms){
        Shadows.shadowOf(android.os.Looper.getMainLooper()).idleFor(java.time.Duration.ofMillis(ms));
    }
    @Test public void automaticOnlyOnceThenManual(){
        var ctrl=Robolectric.buildActivity(MainActivity.class).create().start().resume();
        MainActivity a=ctrl.get();a.finishIntro();
        WebView first=panel(a);
        Alerts.prefs(a).edit().putBoolean("paired",true).commit();
        a.rendererLost(first);
        advance(1499);assertNull(panel(a));
        advance(1);
        WebView next=panel(a);assertNotNull(next);assertNotSame(first,next);
        assertEquals("https://iveplay-painel-homologacao.onrender.com/admin?panel=super_admin",next.getUrl());
        assertFalse(next.getSettings().getAllowFileAccess());
        a.rendererLost(first);assertSame(next,panel(a));
        a.rendererLost(next);advance(65000);assertNull(panel(a));
        android.widget.Button button=org.robolectric.util.ReflectionHelpers.getField(a,"recovery");
        button.performClick();assertNotNull(panel(a));assertTrue(Alerts.paired(a));
        ctrl.pause().stop().destroy();
    }
    @Test public void backgroundDefersUntilVisibleAndDestroyCancels(){
        var ctrl=Robolectric.buildActivity(MainActivity.class).create().start().resume();
        MainActivity a=ctrl.get();a.finishIntro();
        a.rendererLost(panel(a));ctrl.pause();advance(5000);assertNull(panel(a));
        ctrl.resume();advance(1500);assertNotNull(panel(a));
        ctrl.pause().stop().destroy();
        var other=Robolectric.buildActivity(MainActivity.class).create().start().resume();
        MainActivity b=other.get();b.finishIntro();b.rendererLost(panel(b));
        other.pause().stop().destroy();advance(5000);assertNull(panel(b));
    }
    @Test public void stableMinuteAllowsNewAutomaticRecovery(){
        var ctrl=Robolectric.buildActivity(MainActivity.class).create().start().resume();
        MainActivity a=ctrl.get();a.finishIntro();a.rendererLost(panel(a));advance(1500);
        org.robolectric.util.ReflectionHelpers.setField(a,"pageReady",true);
        ctrl.pause().resume();advance(60000);
        a.rendererLost(panel(a));advance(1500);assertNotNull(panel(a));
        ctrl.pause().stop().destroy();
    }
    @Test public void rendererExitKeepsPairingAndIgnoresRepeatedCallback() throws Exception {
        var ctrl=Robolectric.buildActivity(MainActivity.class).create().start().resume();
        MainActivity app=ctrl.get();app.finishIntro();
        Alerts.prefs(app).edit().putBoolean("paired",true).commit();
        var field=MainActivity.class.getDeclaredField("web");field.setAccessible(true);
        WebView view=(WebView)field.get(app);
        assertNotNull(view);
        assertTrue(app.rendererLost(view));
        assertNull(field.get(app));
        assertTrue(app.rendererLost(view));
        assertTrue(Alerts.paired(app));
        ctrl.pause().stop().destroy();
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
