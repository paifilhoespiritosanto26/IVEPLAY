package com.iveplay.fundador;

import android.app.Application;
import android.content.Context;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicBoolean;

public final class ChefApp extends Application implements FounderMessaging.Inbox {
    @Override public void onCreate(){
        super.onCreate();
        CrashNote.install(this);
    }
    static void register(Context context) {
        // Keep polling available if WorkManager cannot schedule registration.
        try { FounderMessaging.paired(context); }
        catch (IllegalStateException unavailable) { android.util.Log.w("Chef","Sync unavailable"); }
    }

    @Override public boolean refresh(Context context) throws InterruptedException {
        if (!Alerts.paired(context) || !Alerts.allowed(context)) return true;
        // Called on the worker thread. The monitor and pushes share Alerts.NETWORK and shown.
        CountDownLatch complete = new CountDownLatch(1);
        AtomicBoolean success = new AtomicBoolean();
        Alerts.check(context, null, ok -> {
            success.set(ok);
            complete.countDown();
        });
        return complete.await(40, TimeUnit.SECONDS) && success.get();
    }
}
